"""Ejecutor REALISTA independiente: un nodo, seis posiciones, 576 uplinks.

Lee simulation_realistic.yaml sin modificarlo ni tomar valores del perfil ideal.
Los parámetros bibliográficos siguen pendientes de calibración de campo. Las
alturas, sigmas y rho null deben suministrarse; recepción y balance de enlace se
leen de secciones opcionales reception/link_budget o de argumentos explícitos.
No se divide la referencia sigma=4.47 ni se fuerza un PDR objetivo.

Path loss usa distancia 3D; environment/fresnel usan su perfil horizontal y
altura vertical aproximados. Las pérdidas vegetales no configuradas NO se
inventan: se omiten del balance aplicado y quedan marcadas en el paquete. Las
métricas de tales paquetes describen un balance incompleto, no calibrado.

No suma automáticamente varios obstáculos: combine_excess_losses=True acepta
explícitamente la hipótesis de mecanismos independientes en obstáculos distintos.
No sustituye un modelo de difracción multiborde ni justifica por sí solo esa
hipótesis; tampoco debe duplicar pérdidas ya contenidas en un path loss calibrado.
No integra MQTT, SQLite, sensores ni tráfico simultáneo.
"""

from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from math import isfinite
from numbers import Real
from pathlib import Path
from statistics import fmean

import numpy as np
import yaml

from simulator.au915 import ChannelSelector, get_uplink_channels
from simulator.channel import snr_db, thermal_noise_dbm
from simulator.environment import Obstacle, analyze_path
from simulator.excess_loss import ExcessLossResult, VegetationParameters, calculate_obstacle_excess_loss
from simulator.geometry import POSITIONS
from simulator.link_geometry import get_position_link_geometry
from simulator.lora_phy import LoRaConfig
from simulator.propagation import log_distance_path_loss, received_power_dbm
from simulator.realistic_shadowing import RealisticShadowingConfig, generate_realistic_shadowing
from simulator.reception import ReceptionThresholds, evaluate_reception
from simulator.simulation import Metrics


DEFAULT_PROFILE_PATH = Path(__file__).resolve().parents[1] / "config" / "simulation_realistic.yaml"
UPLINKS_PER_POSITION = 96
TRANSMISSION_INTERVAL = timedelta(minutes=15)


def _mapping(value, name):
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} debe ser un mapa de configuración.")
    return value


def _required(section, name, override=None):
    value = override if override is not None else section.get(name)
    if value is None:
        raise ValueError(f"Falta {name}: suminístrelo explícitamente; no se infiere un valor.")
    return value


def _finite(name, value):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser real.")
    if not isfinite(value):
        raise ValueError(f"{name} debe ser finito.")


def load_realistic_profile(config_path=DEFAULT_PROFILE_PATH) -> dict:
    """Carga YAML seguro; no completa parámetros científicos ausentes."""
    with Path(config_path).open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    _mapping(config, "profile")
    if config.get("profile") != "realistic":
        raise ValueError("Se requiere profile: realistic.")
    for name in ("radio", "propagation", "channel", "geometry", "au915",
                 "realistic_shadowing", "environment", "excess_loss"):
        _mapping(config.get(name), name)
    return dict(config)


@dataclass(frozen=True)
class RealisticPacket:
    """Mensaje generado, recibido o perdido; SI para m/Hz, potencias dBm y pérdidas dB.

    excess_loss_db suma solo pérdidas conocidas aplicadas. Si
    excess_loss_complete=False, consultar excess_loss_results: None significa
    pérdida no evaluada, NO evidencia de ausencia de atenuación.
    """

    node_id: str
    position: str
    sequence: int
    position_sequence: int
    timestamp: datetime
    horizontal_distance_m: float
    distance_3d_m: float
    node_height_m: float
    gateway_height_m: float
    channel_index: int
    frequency_mhz: float
    bandwidth_hz: float
    spreading_factor: int
    tx_power_dbm: float
    path_loss_model: str
    path_loss_db: float
    spatial_shadowing_db: float
    temporal_shadowing_db: float
    total_shadowing_db: float
    excess_loss_db: float
    rssi_dbm: float
    noise_dbm: float
    snr_db: float
    receiver_sensitivity_dbm: float
    snr_threshold_db: float
    received: bool
    deterministic_power_dbm: float
    rssi_margin_db: float
    snr_margin_db: float
    tx_gain_dbi: float
    rx_gain_dbi: float
    extra_loss_db: float
    excess_loss_complete: bool
    excess_loss_results: tuple[ExcessLossResult, ...]


def _obstacles_by_position(config, vegetation_defaults, position_names=None):
    """Lee obstáculos existentes y sus parámetros opcionales sin modificar Obstacle.

    Campos YAML adicionales por obstáculo: vegetation_depth_m,
    vegetation_gamma_db_per_m, vegetation_max_attenuation_db. gamma/Am ausentes
    heredan excess_loss.vegetation; null explícito sigue pendiente. No se infiere d.
    """
    names = tuple(POSITIONS if position_names is None else position_names)
    positions = _mapping(config.get("positions"), "environment.positions")
    if any(name not in names for name in positions):
        raise ValueError("Posición de obstáculo desconocida; se admiten P1–P6.")
    result = {}
    for name in names:
        entry = _mapping(positions.get(name, {"obstacles": []}), f"environment.{name}")
        raw = _required(entry, "obstacles")
        if not isinstance(raw, list):
            raise TypeError("obstacles debe ser una lista.")
        obstacles, vegetation = [], {}
        for item in raw:
            values = dict(_mapping(item, "obstacle"))
            params = {
                "depth_m": values.pop("vegetation_depth_m", None),
                "gamma_db_per_m": values.pop("vegetation_gamma_db_per_m", vegetation_defaults.get("gamma_db_per_m")),
                "max_attenuation_db": values.pop("vegetation_max_attenuation_db", vegetation_defaults.get("max_attenuation_db")),
            }
            vegetation_keys = any(key.startswith("vegetation_") for key in item)
            obstacle = Obstacle(**values)
            if any(old.name == obstacle.name for old in obstacles):
                raise ValueError(f"Nombre de obstáculo duplicado en {name}: {obstacle.name}.")
            if obstacle.obstacle_type == "vegetation":
                vegetation[obstacle.name] = VegetationParameters(**params)
            elif vegetation_keys:
                raise ValueError("Parámetros vegetales solo se admiten para vegetation.")
            obstacles.append(obstacle)
        result[name] = (obstacles, vegetation)
    return result


def run_realistic_simulation(
    *, start_time: datetime, node_id: str, config_path=DEFAULT_PROFILE_PATH,
    node_height_m=None, gateway_height_m=None,
    spatial_sigma_db=None, temporal_sigma_db=None, temporal_rho=None,
    receiver_sensitivity_dbm=None, snr_threshold_db=None,
    tx_gain_dbi=None, rx_gain_dbi=None, extra_loss_db=None,
    seed: int | None = None, combine_excess_losses: bool = False,
    profile: Mapping | None = None, path_loss_evaluator=None, path_loss_label: str | None = None,
    positions=None,
) -> list[RealisticPacket]:
    """Genera 96 uplinks por posición, cada 15 min durante 6 días consecutivos.

    V2 admite profile como copia en memoria y path_loss_evaluator como estrategia
    determinística opcional (m, MHz -> dB). Sin ellos se conserva la ruta original.
    path_loss_label solo identifica la estrategia en el paquete.
    positions opcional permite enlaces secuenciales adicionales para dimensionar;
    None conserva exactamente P1–P6, sus semillas y resultados originales.
    Todos los argumentos científicos None usan el YAML; si siguen ausentes/null,
    fallan de forma explícita. Ruido, n, d0 y radio siempre proceden del YAML.
    reception opcional usa receiver_sensitivity_dbm/snr_threshold_db para el SF
    seleccionado; link_budget opcional usa tx_gain_dbi/rx_gain_dbi/extra_loss_db.

    seed explícita domina ambas fuentes aleatorias y deriva ramas separadas.
    Sin argumento seed, realistic_shadowing.random_seed es la semilla principal;
    au915.random_seed, si no es null, selecciona un flujo de canales independiente.
    None en ambas permite realizaciones nuevas. Mismos datos y semillas enteras
    reproducen todos los resultados. Timestamps con zona avanzan en UTC.
    """
    if not isinstance(start_time, datetime):
        raise TypeError("start_time debe ser datetime.")
    if not isinstance(node_id, str):
        raise TypeError("node_id debe ser texto.")
    if not node_id.strip():
        raise ValueError("node_id no puede estar vacío.")
    if not isinstance(combine_excess_losses, bool):
        raise TypeError("combine_excess_losses debe ser booleano.")
    config = load_realistic_profile(config_path) if profile is None else deepcopy(dict(_mapping(profile, "profile")))
    if profile is not None:
        if config.get("profile") != "realistic":
            raise ValueError("Se requiere profile: realistic.")
        for section in ("radio", "propagation", "channel", "geometry", "au915",
                        "realistic_shadowing", "environment", "excess_loss"):
            _mapping(config.get(section), section)
    if path_loss_evaluator is not None and not callable(path_loss_evaluator):
        raise TypeError("path_loss_evaluator debe ser invocable.")
    if path_loss_label is not None and (not isinstance(path_loss_label, str) or not path_loss_label.strip()):
        raise ValueError("path_loss_label debe ser texto no vacío.")
    radio = config["radio"]
    for name in ("region", "bandwidth_hz", "coding_rate", "spreading_factor", "tx_power_dbm"):
        _required(radio, name)
    lora = LoRaConfig(**radio)
    if lora.region != "AU915":
        raise ValueError("El perfil realista requiere AU915.")
    propagation = config["propagation"]
    if propagation.get("model") != "log_distance":
        raise ValueError("El ejecutor realista requiere propagation.model: log_distance.")
    d0 = _required(propagation, "reference_distance_m")
    exponent = _required(propagation, "path_loss_exponent")
    from simulator.layouts import validate_positions
    selected = POSITIONS if positions is None else validate_positions(positions)
    geometries = {g.position_name: g for g in get_position_link_geometry(
        node_height_m=_required(config["geometry"], "node_height_m", node_height_m),
        gateway_height_m=_required(config["geometry"], "gateway_height_m", gateway_height_m),
        positions=selected,
    )}
    thresholds_config = _mapping(config.get("reception", {}), "reception")
    thresholds = ReceptionThresholds(
        _required(thresholds_config, "receiver_sensitivity_dbm", receiver_sensitivity_dbm),
        _required(thresholds_config, "snr_threshold_db", snr_threshold_db),
    )
    budget = _mapping(config.get("link_budget", {}), "link_budget")
    tx_gain = _required(budget, "tx_gain_dbi", tx_gain_dbi)
    rx_gain = _required(budget, "rx_gain_dbi", rx_gain_dbi)
    base_extra = _required(budget, "extra_loss_db", extra_loss_db)
    for name, value in (("tx_gain_dbi", tx_gain), ("rx_gain_dbi", rx_gain), ("extra_loss_db", base_extra)):
        _finite(name, value)
    shadow = config["realistic_shadowing"]
    if shadow.get("model") != "spatial_temporal_ar1":
        raise ValueError("Modelo de realistic_shadowing desconocido.")
    shadow_config = RealisticShadowingConfig(
        _required(shadow, "spatial_sigma_db", spatial_sigma_db),
        _required(shadow, "temporal_sigma_db", temporal_sigma_db),
        _required(shadow, "temporal_rho", temporal_rho),
        random_seed=shadow.get("random_seed") if seed is None else seed,
    )
    channel_branch, shadow_branch = np.random.SeedSequence(shadow_config.random_seed).spawn(2)
    channel_seed = int(channel_branch.generate_state(1)[0])
    if seed is None and config["au915"].get("random_seed") is not None:
        channel_seed = config["au915"]["random_seed"]
    shadow_config = replace(shadow_config, random_seed=int(shadow_branch.generate_state(1)[0]))
    channels = get_uplink_channels(_required(config["au915"], "enabled_channels"))
    if any(channel.bandwidth_hz != lora.bandwidth_hz for channel in channels):
        raise ValueError("El BW de los canales habilitados debe coincidir con radio.bandwidth_hz.")
    if lora.bandwidth_hz != 125000:
        raise ValueError("El perfil principal AU915 admite BW125; BW500 permanece separado y deshabilitado.")
    selector = ChannelSelector(channels, mode=_required(config["au915"], "selection_mode"), seed=channel_seed)
    noise = thermal_noise_dbm(lora.bandwidth_hz, _required(config["channel"], "noise_figure_db"))
    excess_config = config["excess_loss"]
    diffraction = _mapping(excess_config.get("diffraction"), "excess_loss.diffraction")
    vegetation_config = _mapping(excess_config.get("vegetation"), "excess_loss.vegetation")
    for settings, model in ((diffraction, "itu_r_p526_knife_edge"), (vegetation_config, "itu_r_p833")):
        if settings.get("model") != model:
            raise ValueError(f"Modelo de excess_loss inválido; se requiere {model}.")
        if not isinstance(settings.get("enabled"), bool):
            raise TypeError("excess_loss.enabled debe ser booleano.")
    # Valida parámetros globales incluso si aún no hay obstáculos vegetation.
    VegetationParameters(gamma_db_per_m=vegetation_config.get("gamma_db_per_m"),
                         max_attenuation_db=vegetation_config.get("max_attenuation_db"))
    obstacles = _obstacles_by_position(config["environment"], vegetation_config, selected)
    fraction = _required(config["environment"], "fresnel_clearance_fraction")
    aware = start_time.utcoffset() is not None
    origin = start_time.astimezone(timezone.utc) if aware else start_time
    try:
        origin + TRANSMISSION_INTERVAL * UPLINKS_PER_POSITION * len(selected)
    except OverflowError as exc:
        raise ValueError("start_time excede el rango del experimento de seis días.") from exc
    samples = generate_realistic_shadowing(shadow_config, samples_per_position=UPLINKS_PER_POSITION, position_names=selected)
    packets = []
    for index, sample in enumerate(samples):
        geometry = geometries[sample.position]
        channel = selector.select_channel()
        path_loss = (log_distance_path_loss(
            geometry.distance_3d_m, channel.frequency_mhz,
            reference_distance_m=d0, path_loss_exponent=exponent,
        ) if path_loss_evaluator is None else path_loss_evaluator(
            geometry.distance_3d_m, channel.frequency_mhz))
        _finite("path_loss calculado", path_loss)
        position_obstacles, vegetation_params = obstacles[sample.position]
        # analyze_path reutiliza fresnel.py con la frecuencia REAL del canal.
        analyses = analyze_path(
            total_distance_m=geometry.horizontal_distance_m, frequency_hz=channel.frequency_mhz * 1e6,
            node_height_m=geometry.node_height_m, gateway_height_m=geometry.gateway_height_m,
            obstacles=position_obstacles, fresnel_clearance_fraction=fraction,
        )
        losses = tuple(calculate_obstacle_excess_loss(
            analysis, vegetation=vegetation_params.get(analysis.name),
            diffraction_enabled=diffraction["enabled"], vegetation_enabled=vegetation_config["enabled"],
        ) for analysis in analyses)
        known = [loss.total_excess_loss_db for loss in losses if loss.total_excess_loss_db is not None]
        if sum(value > 0 for value in known) > 1 and not combine_excess_losses:
            raise ValueError("Varios obstáculos aportan pérdidas: justificar independencia y usar combine_excess_losses=True.")
        excess_loss = sum(known, 0.0)
        power = received_power_dbm(
            propagation_loss_db=path_loss, tx_gain_dbi=tx_gain, rx_gain_dbi=rx_gain,
            extra_loss_db=base_extra + excess_loss, tx_power_dbm=lora.tx_power_dbm,
        )
        rssi = power + sample.total_shadowing_db
        reception = evaluate_reception(
            rssi_dbm=rssi, snr_db=snr_db(rssi, noise), spreading_factor=lora.spreading_factor,
            receiver_sensitivity_dbm=thresholds.receiver_sensitivity_dbm, snr_threshold_db=thresholds.snr_threshold_db,
        )
        timestamp = origin + index * TRANSMISSION_INTERVAL
        if aware:
            timestamp = timestamp.astimezone(start_time.tzinfo)
        packets.append(RealisticPacket(
            node_id=node_id, position=sample.position, sequence=index + 1,
            position_sequence=sample.position_sequence, timestamp=timestamp,
            horizontal_distance_m=geometry.horizontal_distance_m, distance_3d_m=geometry.distance_3d_m,
            node_height_m=geometry.node_height_m, gateway_height_m=geometry.gateway_height_m,
            channel_index=channel.channel_index, frequency_mhz=channel.frequency_mhz,
            bandwidth_hz=channel.bandwidth_hz, spreading_factor=lora.spreading_factor,
            tx_power_dbm=lora.tx_power_dbm, path_loss_model=path_loss_label or propagation["model"], path_loss_db=path_loss,
            spatial_shadowing_db=sample.spatial_shadowing_db, temporal_shadowing_db=sample.temporal_shadowing_db,
            total_shadowing_db=sample.total_shadowing_db, excess_loss_db=excess_loss,
            rssi_dbm=reception.rssi_dbm, noise_dbm=noise, snr_db=reception.snr_db,
            receiver_sensitivity_dbm=reception.receiver_sensitivity_dbm, snr_threshold_db=reception.snr_threshold_db,
            received=reception.received, deterministic_power_dbm=power,
            rssi_margin_db=reception.rssi_margin_db, snr_margin_db=reception.snr_margin_db,
            tx_gain_dbi=tx_gain, rx_gain_dbi=rx_gain, extra_loss_db=base_extra,
            excess_loss_complete=len(known) == len(losses), excess_loss_results=losses,
        ))
    return packets


@dataclass(frozen=True)
class RealisticMetrics(Metrics):
    """Estadísticas sobre TODOS los uplinks, incluidos los perdidos por radio.

    Hereda conteos/PDR/pérdida de Metrics; sin mensajes, porcentajes y estadísticas
    son None. incomplete_excess_loss_packets identifica balances incompletos.
    """

    rssi_mean_dbm: float | None
    rssi_min_dbm: float | None
    rssi_max_dbm: float | None
    snr_mean_db: float | None
    snr_min_db: float | None
    snr_max_db: float | None
    incomplete_excess_loss_packets: int


def calculate_realistic_metrics(packets: Iterable[RealisticPacket]) -> RealisticMetrics:
    """No modifica resultados ni evalúa el objetivo como condición de simulación."""
    items = list(packets)
    for item in items:
        if not isinstance(item, RealisticPacket):
            raise TypeError("Se requieren objetos RealisticPacket.")
        if not isinstance(item.received, bool):
            raise TypeError("received debe ser booleano.")
        _finite("rssi_dbm", item.rssi_dbm)
        _finite("snr_db", item.snr_db)
    rssi = [item.rssi_dbm for item in items]
    snr = [item.snr_db for item in items]
    return RealisticMetrics(
        sent=len(items), received=sum(item.received for item in items),
        rssi_mean_dbm=fmean(rssi) if items else None,
        rssi_min_dbm=min(rssi) if items else None, rssi_max_dbm=max(rssi) if items else None,
        snr_mean_db=fmean(snr) if items else None,
        snr_min_db=min(snr) if items else None, snr_max_db=max(snr) if items else None,
        incomplete_excess_loss_packets=sum(not item.excess_loss_complete for item in items),
    )


def summarize_realistic_simulation(packets: Iterable[RealisticPacket], *, position_names=None) -> dict[str, RealisticMetrics]:
    """Devuelve P1–P6 y TOTAL; admite iteradores de una sola pasada."""
    groups = {name: [] for name in (POSITIONS if position_names is None else position_names)}
    all_packets = []
    for packet in packets:
        if not isinstance(packet, RealisticPacket):
            raise TypeError("Se requieren objetos RealisticPacket.")
        if packet.position not in groups:
            raise ValueError("Posición desconocida.")
        groups[packet.position].append(packet)
        all_packets.append(packet)
    summary = {name: calculate_realistic_metrics(group) for name, group in groups.items()}
    summary["TOTAL"] = calculate_realistic_metrics(all_packets)
    return summary
