"""Escenarios JSON versionados: datos declarativos, sin código ni rutas ejecutables."""
from copy import deepcopy
from datetime import datetime
import json
from math import isfinite
from numbers import Real
from simulator.geometry import POSITIONS, GATEWAY
from simulator.realistic_simulation import DEFAULT_PROFILE_PATH, load_realistic_profile, _obstacles_by_position
from simulator.au915 import get_uplink_channels
from simulator.lora_phy import LoRaConfig
from simulator.link_geometry import get_position_link_geometry
from simulator.environment import analyze_path
from simulator.excess_loss import VegetationParameters
from gui.simulation_service import load_ideal_configuration
from webapp import services

SCHEMA_VERSION=1
APPLICATION_VERSION="2.0"
MAX_JSON_BYTES=8_000_000

def _finite_tree(value):
    if isinstance(value,float) and not isfinite(value):
        raise ValueError("JSON no admite NaN o infinito.")
    if isinstance(value,dict):
        for item in value.values():_finite_tree(item)
    elif isinstance(value,list):
        for item in value:_finite_tree(item)

def _map(value,name):
    if not isinstance(value,dict):raise ValueError(f"{name} debe ser un objeto.")
    return value

def _number(value,name,positive=False,nonnegative=False):
    if isinstance(value,bool) or not isinstance(value,Real) or not isfinite(value):
        raise ValueError(f"{name} debe ser numérico y finito.")
    if (positive and value<=0) or (nonnegative and value<0):raise ValueError(f"{name} fuera de rango.")
    return value

def make_scenario(*,scenario="realistic_nominal",model=None,overrides=None,start_time,node_id,seed=42,
                  config_path=DEFAULT_PROFILE_PATH,profile=None,ideal_profile=None,name="Escenario V2"):
    profile=load_realistic_profile(config_path) if profile is None else deepcopy(profile)
    ideal_profile=load_ideal_configuration() if ideal_profile is None else deepcopy(ideal_profile)
    values=services._prepare(scenario,overrides,config_path,profile=profile,ideal_profile=ideal_profile)
    if scenario=="ideal":
        values.update(spatial_sigma_db=0.,temporal_sigma_db=0.,temporal_rho=0.,
                      extra_loss_db=0.,diffraction_enabled=False,vegetation_enabled=False)
    key="fspl" if scenario=="ideal" else (model or "log_distance_shadowing")
    for field,(section,target) in services.FIELDS.items():
        profile[section][target]=deepcopy(values[field])
    profile["excess_loss"]["diffraction"]["enabled"]=values["diffraction_enabled"]
    profile["excess_loss"]["vegetation"]["enabled"]=values["vegetation_enabled"]
    data=dict(schema_version=SCHEMA_VERSION,application_version=APPLICATION_VERSION,name=name,
        mode=scenario,model=key,start_time=start_time.isoformat() if isinstance(start_time,datetime) else start_time,
        node_id=node_id,seed=seed,
        geometry=dict(width_m=40.,height_m=25.,
            positions={k:dict(x_m=p.x_m,y_m=p.y_m) for k,p in POSITIONS.items()},
            gateway=dict(x_m=GATEWAY.x_m,y_m=GATEWAY.y_m)),
        radio_region="AU915",parameters=values,profile=profile,ideal_profile=ideal_profile)
    return validate_scenario(data)

def validate_scenario(document):
    """Valida versión, esquema, rangos y snapshots; nunca modifica el YAML."""
    data=deepcopy(_map(document,"Escenario"))
    _finite_tree(data)
    required={"schema_version","application_version","name","mode","model","start_time","node_id","seed",
              "geometry","radio_region","parameters","profile","ideal_profile"}
    if set(data)!=required:raise ValueError("Estructura de escenario incompleta o con claves desconocidas.")
    if type(data["schema_version"]) is not int or data["schema_version"]!=SCHEMA_VERSION:
        raise ValueError("schema_version no compatible.")
    if data["application_version"]!=APPLICATION_VERSION:raise ValueError("Versión de aplicación no compatible.")
    if not isinstance(data["name"],str) or not data["name"].strip():raise ValueError("Nombre de escenario inválido.")
    if data["mode"] not in services.SCENARIOS:raise ValueError("Modo desconocido.")
    if data["model"] not in services.MODELS:raise ValueError("Modelo desconocido.")
    if data["mode"]=="ideal" and data["model"]!="fspl":raise ValueError("Ideal requiere FSPL.")
    if data["radio_region"]!="AU915":raise ValueError("Este proyecto requiere AU915.")
    if not isinstance(data["node_id"],str) or not data["node_id"].strip():raise ValueError("node_id inválido.")
    if type(data["seed"]) is not int or data["seed"]<0:raise ValueError("Semilla entera no negativa requerida.")
    if not isinstance(data["start_time"],str):raise ValueError("start_time debe ser ISO 8601.")
    try:datetime.fromisoformat(data["start_time"])
    except ValueError as exc:raise ValueError("start_time inválido.") from exc
    g=_map(data["geometry"],"geometry")
    if set(g)!={"width_m","height_m","positions","gateway"}:raise ValueError("Geometría incompleta.")
    _number(g["width_m"],"width_m",positive=True);_number(g["height_m"],"height_m",positive=True)
    if g["width_m"]!=40 or g["height_m"]!=25:raise ValueError("El escenario oficial conserva 40 × 25 m.")
    expected={k:dict(x_m=p.x_m,y_m=p.y_m) for k,p in POSITIONS.items()}
    if g["positions"]!=expected or g["gateway"]!=dict(x_m=GATEWAY.x_m,y_m=GATEWAY.y_m):
        raise ValueError("Guardar/cargar escenarios conserva las posiciones oficiales y el gateway.")
    for point in [*g["positions"].values(),g["gateway"]]:
        for name,value in point.items():_number(value,name)
    parameters=_map(data["parameters"],"parameters")
    if set(parameters)!=set(services.FIELDS)|services.EXTRA_FIELDS:raise ValueError("Parámetros incompletos o desconocidos.")
    profile=_map(data["profile"],"profile")
    if profile.get("profile")!="realistic":raise ValueError("Snapshot realista inválido.")
    for section in ("radio","propagation","channel","geometry","au915","realistic_shadowing",
                    "environment","excess_loss","reception","link_budget"):
        _map(profile.get(section),section)
    values=services._prepare(data["mode"],parameters,DEFAULT_PROFILE_PATH,profile=profile,ideal_profile=data["ideal_profile"])
    for key,(section,name) in services.FIELDS.items():
        if profile[section].get(name)!=values[key]:raise ValueError(f"Snapshot inconsistente: {key}.")
    LoRaConfig(**profile["radio"])
    if profile["radio"].get("region")!="AU915" or profile["propagation"].get("model")!="log_distance":
        raise ValueError("Perfil RF incompatible.")
    if profile["au915"].get("selection_mode") not in ("random","round_robin"):raise ValueError("Selección AU915 inválida.")
    for section in ("au915","realistic_shadowing"):
        s=profile[section].get("random_seed")
        if s is not None and (type(s) is not int or s<0):raise ValueError("Semilla del snapshot inválida.")
    if profile["realistic_shadowing"].get("model")!="spatial_temporal_ar1":raise ValueError("Shadowing incompatible.")
    _number(profile["realistic_shadowing"].get("sigma_total_reference_db"),"sigma_total_reference_db",nonnegative=True)
    for mechanism,model in (("diffraction","itu_r_p526_knife_edge"),("vegetation","itu_r_p833")):
        cfg=_map(profile["excess_loss"].get(mechanism),mechanism)
        if cfg.get("model")!=model or type(cfg.get("enabled")) is not bool:raise ValueError("Efecto inválido.")
        if cfg["enabled"]!=values[mechanism+"_enabled"]:raise ValueError("Efecto inconsistente con parámetros.")
    fraction=profile["environment"].get("fresnel_clearance_fraction")
    _number(fraction,"fresnel_clearance_fraction",positive=True)
    if fraction>1:raise ValueError("Fracción Fresnel fuera de rango.")
    vegetation=profile["excess_loss"]["vegetation"]
    VegetationParameters(gamma_db_per_m=vegetation.get("gamma_db_per_m"),
                         max_attenuation_db=vegetation.get("max_attenuation_db"))
    obstacle_groups=_obstacles_by_position(profile["environment"],vegetation)
    frequency=get_uplink_channels(values["enabled_channels"])[0].frequency_mhz
    for geometry in get_position_link_geometry(node_height_m=values["node_height_m"],
                                               gateway_height_m=values["gateway_height_m"]):
        analyze_path(total_distance_m=geometry.horizontal_distance_m,frequency_hz=frequency*1e6,
            node_height_m=geometry.node_height_m,gateway_height_m=geometry.gateway_height_m,
            obstacles=obstacle_groups[geometry.position_name][0],fresnel_clearance_fraction=fraction)
    ideal=_map(data["ideal_profile"],"ideal_profile")
    for section in ("radio","propagation","channel","reception","link_budget"):_map(ideal.get(section),section)
    if ideal.get("profile")!="ideal":raise ValueError("Snapshot Ideal inválido.")
    LoRaConfig(**ideal["radio"])
    services._prepare("ideal",None,DEFAULT_PROFILE_PATH,profile=profile,ideal_profile=ideal)
    if ideal["radio"]["region"]!="AU915":raise ValueError("Snapshot Ideal debe usar AU915.")
    _number(ideal["propagation"].get("frequency_mhz"),"frequency_mhz",positive=True)
    if data["mode"]=="ideal" and any(values[k]!=0 for k in ("spatial_sigma_db","temporal_sigma_db","extra_loss_db")):
        raise ValueError("El baseline Ideal no aplica shadowing ni pérdidas adicionales.")
    return data

def dumps_scenario(document):
    return json.dumps(validate_scenario(document),ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2)+"\n"

def loads_scenario(text):
    if not isinstance(text,(str,bytes)) or len(text.encode("utf-8") if isinstance(text,str) else text)>MAX_JSON_BYTES:
        raise ValueError("Archivo de escenario inválido o demasiado grande (máximo 8 MB).")
    try:data=json.loads(text)
    except (ValueError,UnicodeError,RecursionError) as exc:raise ValueError("JSON corrupto.") from exc
    try:return validate_scenario(data)
    except (KeyError,TypeError,OverflowError,RecursionError) as exc:raise ValueError(f"Escenario inválido: {exc}") from exc

def scenario_options(document):
    d=validate_scenario(document)
    return dict(scenario=d["mode"],model=d["model"],start_time=datetime.fromisoformat(d["start_time"]),
        node_id=d["node_id"],seed=d["seed"],overrides=d["parameters"],
        profile=d["profile"],ideal_profile=d["ideal_profile"])

def run_saved_scenario(document,**kwargs):
    return services.run_experiment(**scenario_options(document),**kwargs)

def scenario_from_run(run):
    p=run["parameters"]
    return make_scenario(scenario=run["scenario"],model=run["model"],
        overrides={k:p[k] for k in (*services.FIELDS,*services.EXTRA_FIELDS)},
        start_time=p["start_time"],node_id=p["node_id"],seed=p["seed"],
        profile=p["engine_profile"],ideal_profile=p["ideal_profile"])

def thesis_preset(config_path=DEFAULT_PROFILE_PATH):
    values=services.form_defaults(config_path=config_path)
    values.update(spreading_factor=7,bandwidth_hz=125000,coding_rate="4/5",tx_power_dbm=14.,
                  enabled_channels=list(range(8,16)))
    return make_scenario(name="TESIS_OFICIAL",start_time="2026-11-18T00:00:00",node_id="NODE-V2-01",
        seed=42,overrides=values,config_path=config_path,model="log_distance_shadowing")
