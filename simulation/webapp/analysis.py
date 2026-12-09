"""Análisis de presentación que reutiliza motores y ecuaciones existentes."""
from copy import deepcopy
from statistics import fmean
import numpy as np
from simulator.geometry import POSITIONS, Position, GATEWAY
from simulator.layouts import node_layout, spatial_indicators
from simulator.link_geometry import horizontal_distance_m, distance_3d_m
from simulator.propagation_models import PropagationModel, MODELS
from simulator.au915 import get_uplink_channels
from simulator.propagation import received_power_dbm
from simulator.channel import thermal_noise_dbm, snr_db
from simulator.reception import evaluate_reception
from webapp.services import run_experiment

def compare_models(**options):
    """Misma geometría 3D/radio/semilla: solo cambia la estrategia indicada.

    Log-Distance + Shadowing incluye sus componentes estocásticas; las otras
    cuatro estrategias son determinísticas. El baseline Ideal separado conserva
    su distancia horizontal y frecuencia fija, por lo que no se confunden.
    """
    options=deepcopy(options)
    if options.get("scenario","realistic_nominal")!="realistic_nominal":
        raise ValueError("Comparar modelos requiere el modo realista (misma geometría 3D). Ideal se compara por separado.")
    options.pop("model",None)
    options.pop("sensors",None)
    runs={model:run_experiment(model=model,sensors=False,**options).to_store() for model in MODELS}
    rows=[dict(model=model,label=MODELS[model],**run["summary"]["TOTAL"],
               warnings=list(run["warnings"])) for model,run in runs.items()]
    return dict(rows=rows,runs=runs,note="Geometría 3D y radio constantes; solo Log-Distance + Shadowing activa el shadowing.")

def position_comparison(run):
    """Métricas ya calculadas y distancias de referencia, sin nueva recepción."""
    rows=[]
    for name,geometry in run["fresnel"].items():
        rows.append(dict(position=name,**run["summary"][name],
            distance_2d_m=geometry["horizontal_distance_m"],distance_3d_m=geometry["distance_3d_m"]))
    return rows

def compare_layouts(**options):
    """N enlaces secuenciales independientes; N×96 es una proyección de tráfico.

    No simula N transmisores concurrentes. El máximo de distancia a la muestra
    más cercana solo describe resolución geométrica, sin radio de sensor asumido.
    """
    options=deepcopy(options)
    if options.get("scenario","realistic_nominal")!="realistic_nominal":
        raise ValueError("Dimensionamiento usa el modo realista; el baseline Ideal mantiene P1–P6.")
    options.pop("sensors",None)
    options.pop("positions",None)
    runs={};rows=[]
    for count in (4,6,8,12):
        result=run_experiment(**options,positions=node_layout(count),sensors=False).to_store()
        runs[str(count)]=result
        geometry=list(result["fresnel"].values())
        rows.append(dict(**spatial_indicators(count),**result["summary"]["TOTAL"],
            distance_2d_mean_m=fmean(g["horizontal_distance_m"] for g in geometry),
            distance_3d_mean_m=fmean(g["distance_3d_m"] for g in geometry),
            distance_3d_max_m=max(g["distance_3d_m"] for g in geometry)))
    return dict(rows=rows,runs=runs,note=(
        "96 eventos por ubicación, evaluados secuencialmente. Tráfico N×96 eventos/día: "
        "proyección para N dispositivos; no modela transmisiones simultáneas, MAC ni colisiones. "
        "Complejidad relativa = N/6, indicador de cantidad de equipos, no costo medido. "
        "Área/nodo y distancia a la muestra más cercana no demuestran cobertura agronómica."))

def deterministic_heatmap(run, *, resolution=21):
    """Evalúa el modelo base en una malla; jamás interpola seis RSSI aleatorios.

    Frecuencia de referencia: primer canal habilitado (o frecuencia fija Ideal).
    Sin campo aleatorio espacial continuo ni inventario de obstáculos en la malla.
    Los puntos medidos por el motor se superponen con sus medias independientes.
    """
    if isinstance(resolution,bool) or not isinstance(resolution,int) or not 3<=resolution<=61:
        raise ValueError("Resolución entera entre 3 y 61.")
    p=run["parameters"];ideal=run["scenario"]=="ideal"
    frequency=(run["packets"][0]["frequency_mhz"] if ideal else
               get_uplink_channels(p["enabled_channels"])[0].frequency_mhz)
    model=PropagationModel(run["model"],p["reference_distance_m"],p["path_loss_exponent"],
                           p["node_height_m"],p["gateway_height_m"],p["hata_environment"])
    xs=np.linspace(0,p["parcel_width_m"],resolution)
    ys=np.linspace(0,p["parcel_height_m"],resolution)
    grid=np.empty((3,resolution,resolution))
    noise=thermal_noise_dbm(p["bandwidth_hz"],p["noise_figure_db"])
    for iy,y in enumerate(ys):
        for ix,x in enumerate(xs):
            point=Position(float(x),float(y))
            d=horizontal_distance_m(point) if ideal else distance_3d_m(point,
                node_height_m=p["node_height_m"],gateway_height_m=p["gateway_height_m"])
            power=received_power_dbm(propagation_loss_db=model(d,frequency),
                tx_gain_dbi=p["tx_gain_dbi"],rx_gain_dbi=p["rx_gain_dbi"],
                extra_loss_db=p["extra_loss_db"],tx_power_dbm=p["tx_power_dbm"])
            snr=snr_db(power,noise)
            reception=evaluate_reception(rssi_dbm=power,snr_db=snr,spreading_factor=p["spreading_factor"],
                receiver_sensitivity_dbm=p["receiver_sensitivity_dbm"],snr_threshold_db=p["snr_threshold_db"])
            grid[:,iy,ix]=(power,snr,int(reception.received))
    return dict(x=xs.tolist(),y=ys.tolist(),rssi=grid[0].tolist(),snr=grid[1].tolist(),
        condition=grid[2].tolist(),model=run["model"],frequency_mhz=frequency,
        scenario=run["scenario"],positions=deepcopy(p["positions"]),
        samples={name:deepcopy(run["summary"][name]) for name in p["positions"]},
        scope="Modelo base determinístico, frecuencia de referencia fija. No interpola P1–P6; "
              "sin shadowing ni pérdidas de obstáculos en la malla. Marcadores: medias de la corrida, "
              "que sí pueden incluirlos. No es una medición ni probabilidad de recepción.")
