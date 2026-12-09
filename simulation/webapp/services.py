"""Servicios V2: configuración en memoria, motor existente y datos de presentación.

Sin fórmulas RF duplicadas ni escrituras en YAML/CSV/SQLite. La geografía general
de Quito solo pertenece a figures.py y nunca llega al motor.
"""
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from math import isfinite
from numbers import Real
from statistics import fmean

from gui.simulation_service import load_ideal_configuration, summarize_ideal
from simulator.acceptance import meets_reception_target
from simulator.au915 import get_uplink_channels
from simulator.environment import analyze_path
from simulator.fresnel import first_fresnel_radius_m
from simulator.geometry import POSITIONS, GATEWAY, PARCEL_WIDTH_M, PARCEL_HEIGHT_M
from simulator.link_geometry import get_position_link_geometry
from simulator.lora_phy import LoRaConfig
from simulator.propagation_models import PropagationModel, MODELS
from simulator.realistic_shadowing import RealisticShadowingConfig
from simulator.realistic_simulation import (
    DEFAULT_PROFILE_PATH, load_realistic_profile, run_realistic_simulation,
    summarize_realistic_simulation, _obstacles_by_position,
)
from simulator.reception import ReceptionThresholds
from simulator.simulation import run_simulation
from telemetry.soil_telemetry import with_soil_telemetry

FIELDS = {
    "spreading_factor": ("radio", "spreading_factor"),
    "bandwidth_hz": ("radio", "bandwidth_hz"),
    "coding_rate": ("radio", "coding_rate"),
    "tx_power_dbm": ("radio", "tx_power_dbm"),
    "noise_figure_db": ("channel", "noise_figure_db"),
    "receiver_sensitivity_dbm": ("reception", "receiver_sensitivity_dbm"),
    "snr_threshold_db": ("reception", "snr_threshold_db"),
    "tx_gain_dbi": ("link_budget", "tx_gain_dbi"),
    "rx_gain_dbi": ("link_budget", "rx_gain_dbi"),
    "extra_loss_db": ("link_budget", "extra_loss_db"),
    "node_height_m": ("geometry", "node_height_m"),
    "gateway_height_m": ("geometry", "gateway_height_m"),
    "path_loss_exponent": ("propagation", "path_loss_exponent"),
    "reference_distance_m": ("propagation", "reference_distance_m"),
    "spatial_sigma_db": ("realistic_shadowing", "spatial_sigma_db"),
    "temporal_sigma_db": ("realistic_shadowing", "temporal_sigma_db"),
    "temporal_rho": ("realistic_shadowing", "temporal_rho"),
    "enabled_channels": ("au915", "enabled_channels"),
}
EXTRA_FIELDS = {"hata_environment", "diffraction_enabled", "vegetation_enabled", "combine_excess_losses"}
SCENARIOS = ("ideal", "realistic_nominal")


def _json_native(value):
    """Tuplas de dataclasses a listas JSON; conserva todos los valores de radio."""
    if isinstance(value, dict):
        return {k:_json_native(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):
        return [_json_native(v) for v in value]
    return value


def form_defaults(scenario="realistic_nominal", config_path=DEFAULT_PROFILE_PATH, *, profile=None, ideal_profile=None):
    if scenario not in SCENARIOS:
        raise ValueError("Escenario desconocido.")
    profile = load_realistic_profile(config_path) if profile is None else deepcopy(profile)
    values = {name: deepcopy(profile[section][key]) for name, (section, key) in FIELDS.items()}
    if scenario == "ideal":
        ideal = load_ideal_configuration() if ideal_profile is None else deepcopy(ideal_profile)
        for name, (section, key) in FIELDS.items():
            if section in ideal and key in ideal[section]:
                values[name] = deepcopy(ideal[section][key])
        values.update(spatial_sigma_db=0.0, temporal_sigma_db=0.0, temporal_rho=0.0, extra_loss_db=0.0)
    values.update(hata_environment="urban", diffraction_enabled=True, vegetation_enabled=True,
                  combine_excess_losses=False)
    return values


def _real(name, value, *, positive=False, nonnegative=False):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name}: ingrese un número real.")
    if not isfinite(value) or (positive and value <= 0) or (nonnegative and value < 0):
        raise ValueError(f"{name}: valor fuera del dominio permitido.")
    return value


def _prepare(scenario, overrides, config_path, *, profile=None, ideal_profile=None):
    if scenario not in SCENARIOS:
        raise ValueError("Escenario desconocido.")
    overrides = {} if overrides is None else dict(overrides)
    if set(overrides) - (set(FIELDS) | EXTRA_FIELDS):
        raise ValueError("Parámetro no reconocido: " + ", ".join(sorted(set(overrides) - set(FIELDS) - EXTRA_FIELDS)))
    values = form_defaults(scenario, config_path, profile=profile, ideal_profile=ideal_profile)
    values.update(overrides)
    # Los valores enteros de dcc.Input pueden llegar como float exacto.
    sf = values["spreading_factor"]
    _real("spreading_factor", sf)
    if int(sf) != sf:
        raise ValueError("SF debe ser entero.")
    values["spreading_factor"] = int(sf)
    radio = {k: values[k] for k in ("bandwidth_hz", "coding_rate", "spreading_factor", "tx_power_dbm")}
    LoRaConfig(region="AU915", **radio)
    if values["coding_rate"] not in ("4/5", "4/6", "4/7", "4/8"):
        raise ValueError("CR debe estar entre 4/5 y 4/8.")
    ReceptionThresholds(values["receiver_sensitivity_dbm"], values["snr_threshold_db"])
    RealisticShadowingConfig(values["spatial_sigma_db"], values["temporal_sigma_db"], values["temporal_rho"])
    for name in ("noise_figure_db", "tx_gain_dbi", "rx_gain_dbi"):
        _real(name, values[name])
    for name in ("extra_loss_db", "node_height_m", "gateway_height_m"):
        _real(name, values[name], nonnegative=True)
    for name in ("reference_distance_m", "path_loss_exponent"):
        _real(name, values[name], positive=True)
    channels = get_uplink_channels(values["enabled_channels"])
    if any(c.bandwidth_hz != 125000 for c in channels):
        raise ValueError("Canales V2: seleccione uplinks BW125; el canal 65 BW500 permanece separado.")
    if scenario != "ideal" and values["bandwidth_hz"] != 125000:
        raise ValueError("El perfil multicanal AU915 exige BW125. Puede explorar BW en el baseline analítico Ideal.")
    for name in ("diffraction_enabled", "vegetation_enabled", "combine_excess_losses"):
        if not isinstance(values[name], bool):
            raise TypeError(f"{name} debe ser booleano.")
    if values["hata_environment"] not in ("urban", "suburban", "rural"):
        raise ValueError("Entorno Hata desconocido.")
    return values


@dataclass(frozen=True)
class ExperimentResult:
    scenario: str
    model: str
    parameters: dict
    packets: tuple
    summary: dict
    warnings: tuple
    fresnel: dict

    def to_store(self):
        rows = []
        for p in self.packets:
            row = asdict(p)
            row["timestamp"] = p.timestamp.isoformat()
            rows.append(_json_native(row))
        summary = {}
        for position, metric in self.summary.items():
            group = self.packets if position == "TOTAL" else tuple(p for p in self.packets if p.position == position)
            summary[position] = {name: getattr(metric, name) for name in
                ("sent", "received", "lost", "pdr_percent", "loss_percent",
                 "rssi_mean_dbm", "rssi_min_dbm", "rssi_max_dbm", "snr_mean_db", "snr_min_db", "snr_max_db")}
            summary[position].update(
                rssi_margin_mean_db=fmean(p.rssi_margin_db for p in group),
                snr_margin_mean_db=fmean(p.snr_margin_db for p in group),
                meets_target=meets_reception_target(metric.loss_percent))
        return dict(scenario=self.scenario, model=self.model, parameters=deepcopy(self.parameters),
                    packets=rows, summary=summary, warnings=list(self.warnings), fresnel=deepcopy(self.fresnel))


def run_experiment(*, scenario="realistic_nominal", model=None, overrides=None,
                   start_time, node_id, seed=42, config_path=DEFAULT_PROFILE_PATH, sensors=True,
                   profile=None, ideal_profile=None, positions=None):
    """576 eventos del mismo nodo; el botón invoca esto una sola vez por corrida."""
    if not isinstance(start_time, datetime):
        raise TypeError("start_time debe ser datetime.")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("La semilla debe ser un entero no negativo.")
    if not isinstance(node_id, str) or not node_id.strip():
        raise ValueError("node_id no puede estar vacío.")
    from simulator.layouts import validate_positions
    selected = POSITIONS if positions is None else validate_positions(positions)
    if scenario=="ideal" and selected!=dict(POSITIONS):
        raise ValueError("Dimensionamiento: utilice el perfil realista para nuevas ubicaciones; Ideal conserva P1–P6.")
    values = _prepare(scenario, overrides, config_path, profile=profile, ideal_profile=ideal_profile)
    key = "fspl" if scenario == "ideal" else (model or "log_distance_shadowing")
    if key not in MODELS:
        raise ValueError("Modelo de propagación desconocido.")
    messages = [
        "n, sigma, NF, alturas y ganancias son parámetros iniciales; pendientes de calibración de campo.",
        "Un nodo reubicado en seis posiciones; selección multicanal simplificada, sin MAC completo ni colisiones.",
    ]
    if values["spreading_factor"] != 7:
        messages.append("SF modificado: sensibilidad y umbral SNR siguen siendo explícitos; revise referencias del hardware para este SF.")
    if values["coding_rate"] != "4/5":
        messages.append("CR es un parámetro registrado; el motor no simula FEC, PER ni airtime completo.")
    geometries = {g.position_name: g for g in get_position_link_geometry(
        node_height_m=values["node_height_m"], gateway_height_m=values["gateway_height_m"], positions=selected)}
    profile = load_realistic_profile(config_path) if profile is None else deepcopy(profile)
    ideal_profile = load_ideal_configuration() if ideal_profile is None else deepcopy(ideal_profile)
    if selected != dict(POSITIONS):
        profile["environment"]["positions"] = {name:{"obstacles":[]} for name in selected}
        messages.append("Distribución alternativa: sin inventario de obstáculos en estas coordenadas; no se trasladan los de P1–P6.")
        messages[1] = f"Evaluación secuencial independiente de {len(selected)} ubicaciones; sin MAC simultáneo ni colisiones."
    for name, (section, field) in FIELDS.items():
        profile[section][field] = deepcopy(values[name])
    profile["excess_loss"]["diffraction"]["enabled"] = values["diffraction_enabled"]
    profile["excess_loss"]["vegetation"]["enabled"] = values["vegetation_enabled"]
    model_object = PropagationModel(key, values["reference_distance_m"], values["path_loss_exponent"],
                                    values["node_height_m"], values["gateway_height_m"], values["hata_environment"])
    if scenario == "ideal":
        cfg = deepcopy(ideal_profile)
        radio = dict(cfg["radio"])
        for name in radio:
            if name in values:
                radio[name] = values[name]
        packets = run_simulation(start_time=start_time, node_id=node_id, seed=seed,
            lora_config=LoRaConfig(**radio), sigma_db=0.0,
            thresholds_by_sf={radio["spreading_factor"]: ReceptionThresholds(
                values["receiver_sensitivity_dbm"],values["snr_threshold_db"])},
            noise_figure_db=values["noise_figure_db"], frequency_mhz=cfg["propagation"]["frequency_mhz"],
            path_loss_model="fspl", tx_gain_dbi=values["tx_gain_dbi"], rx_gain_dbi=values["rx_gain_dbi"],
            extra_loss_db=0.0)
        summary = summarize_ideal(packets)
        values.update(spatial_sigma_db=0.0, temporal_sigma_db=0.0, temporal_rho=0.0,
                      extra_loss_db=0.0, diffraction_enabled=False, vegetation_enabled=False)
        messages.append("IDEAL / BASELINE: FSPL horizontal, frecuencia de referencia fija, shadowing y pérdidas adicionales desactivados.")
        if values["bandwidth_hz"] != 125000:
            messages.append("BW del baseline analítico modificado; no representa el bloque multicanal AU915 BW125.")
    else:
        if key != "log_distance_shadowing":
            profile["realistic_shadowing"].update(spatial_sigma_db=0.0, temporal_sigma_db=0.0)
            values.update(spatial_sigma_db=0.0, temporal_sigma_db=0.0)
        engine_kwargs = dict(start_time=start_time, node_id=node_id, seed=seed, profile=profile,
                             combine_excess_losses=values["combine_excess_losses"])
        # La ruta nominal original no pasa por un evaluador alternativo.
        if key != "log_distance_shadowing":
            engine_kwargs.update(path_loss_evaluator=model_object, path_loss_label=key)
        if positions is not None:
            engine_kwargs["positions"] = selected
        packets = run_realistic_simulation(**engine_kwargs)
        summary = summarize_realistic_simulation(packets, position_names=selected)
        for packet in packets:
            messages.extend(model_object.warnings(packet.distance_3d_m, packet.frequency_mhz))
        if any(not p.excess_loss_complete for p in packets):
            messages.append("Balance incompleto: hay vegetación sin parámetros suficientes. No se inventó su atenuación.")
    if sensors:
        packets = with_soil_telemetry(packets, seed=seed)
    # Geometría de Fresnel con la frecuencia del primer paquete de cada posición.
    obstacles = _obstacles_by_position(profile["environment"], profile["excess_loss"]["vegetation"], selected)
    fresnel = {}
    for position, geometry in geometries.items():
        packet = next(p for p in packets if p.position == position)
        analyses = [] if scenario == "ideal" else analyze_path(
            total_distance_m=geometry.horizontal_distance_m, frequency_hz=packet.frequency_mhz * 1e6,
            node_height_m=geometry.node_height_m, gateway_height_m=geometry.gateway_height_m,
            obstacles=obstacles[position][0],
            fresnel_clearance_fraction=profile["environment"]["fresnel_clearance_fraction"])
        fresnel[position] = dict(
            horizontal_distance_m=geometry.horizontal_distance_m, distance_3d_m=geometry.distance_3d_m,
            node_height_m=geometry.node_height_m, gateway_height_m=geometry.gateway_height_m,
            frequency_mhz=packet.frequency_mhz,
            midpoint_radius_m=first_fresnel_radius_m(geometry.horizontal_distance_m/2,
                geometry.horizontal_distance_m/2, packet.frequency_mhz*1e6),
            obstacles=[asdict(a) for a in analyses])
    values.update(seed=seed, node_id=node_id, start_time=start_time.isoformat(), region="AU915",
                  model=key, area_m2=PARCEL_WIDTH_M*PARCEL_HEIGHT_M,
                  parcel_width_m=PARCEL_WIDTH_M, parcel_height_m=PARCEL_HEIGHT_M,
                  gateway_x_m=GATEWAY.x_m, gateway_y_m=GATEWAY.y_m,
                  channel_selection_mode=profile["au915"]["selection_mode"],
                  config_path=str(config_path),
                  positions={k:asdict(v) for k,v in selected.items()},
                  engine_profile=deepcopy(profile), ideal_profile=deepcopy(ideal_profile),
                  vegetation_parameters_configured=all(profile["excess_loss"]["vegetation"].get(k) is not None
                    for k in ("gamma_db_per_m", "max_attenuation_db")))
    return ExperimentResult(scenario,key,values,tuple(packets),summary,tuple(dict.fromkeys(messages)),fresnel)


def run_sweep(*, losses, **options):
    """Barrido reproducible controlado; no es Monte Carlo y no altera resultados previos."""
    if options.get("scenario") == "ideal":
        raise ValueError("Para el barrido seleccione el perfil realista; Ideal fija pérdida extra a cero.")
    if isinstance(losses, (str, bytes)):
        raise TypeError("losses debe ser una colección numérica.")
    values = tuple(losses)
    if not values:
        raise ValueError("Ingrese al menos una atenuación.")
    if len(values) > 60:
        raise ValueError("Use como máximo 60 puntos por barrido local.")
    for value in values:
        _real("extra_loss_db", value, nonnegative=True)
    rows = []
    base = dict(options.pop("overrides", {}) or {})
    for value in values:
        result = run_experiment(**options, overrides={**base,"extra_loss_db":value}, sensors=False).to_store()
        for position, metric in result["summary"].items():
            rows.append(dict(scenario="sensitivity_analysis",extra_loss_db=value,position=position,**metric))
    return rows
