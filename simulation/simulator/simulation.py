"""Experimento secuencial de un solo nodo, sin tráfico simultáneo.

Por defecto: seis posiciones, 24 h por posición, intervalo de 15 min,
96 mensajes por posición y 576 en total. Se transmite al inicio de cada
ventana [inicio, inicio + duración), excluyendo su extremo final.

FSPL + shadowing y la decisión por umbrales siguen siendo modelos por
contrastar experimentalmente. No se impone una tasa de pérdida.
Los sensores opcionales son datos sintéticos para probar software y deberán
sustituirse por mediciones reales; no son resultados agronómicos.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite
from numbers import Real

import numpy as np

from simulator.channel import sample_shadowing_db, snr_db, thermal_noise_dbm
from simulator.geometry import POSITIONS
from simulator.lora_phy import LoRaConfig
from simulator.reception import (
    ReceptionThresholds,
    evaluate_reception,
    get_position_reception,
)


def _validate_finite_real(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser un número real.")
    if not isfinite(value):
        raise ValueError(f"{name} debe ser finito.")


def _positive_timedelta(name: str, value: float, *, seconds_per_unit: int) -> timedelta:
    """Convierte una magnitud positiva a la resolución de datetime (microsegundos)."""
    _validate_finite_real(name, value)
    if value <= 0:
        raise ValueError(f"{name} debe ser mayor que cero.")
    try:
        result = timedelta(seconds=float(value) * seconds_per_unit)
    except OverflowError as exc:
        raise ValueError(f"{name} excede el rango de timedelta.") from exc
    if result <= timedelta(0):
        raise ValueError(f"{name} es menor que la resolución de datetime.")
    return result


@dataclass(frozen=True)
class SyntheticSensorConfig:
    """Rangos explícitos para datos de prueba, NO para predicción agronómica.

    Humedad en porcentaje [0, 100] y temperatura en grados Celsius.
    Cada rango es (mínimo, máximo). No se asignan rangos predeterminados:
    el usuario elige valores de prueba adecuados para su flujo de software.
    El muestreo uniforme no representa procesos del suelo ni del cultivo.
    """

    moisture_range_percent: tuple[float, float]
    temperature_range_c: tuple[float, float]

    def __post_init__(self) -> None:
        for name, bounds in (
            ("moisture_range_percent", self.moisture_range_percent),
            ("temperature_range_c", self.temperature_range_c),
        ):
            if not isinstance(bounds, tuple) or len(bounds) != 2:
                raise TypeError(f"{name} debe ser una tupla (mínimo, máximo).")
            for value in bounds:
                _validate_finite_real(name, value)
            if bounds[0] > bounds[1]:
                raise ValueError(f"{name}: el mínimo no puede superar al máximo.")
        if not 0 <= self.moisture_range_percent[0] <= self.moisture_range_percent[1] <= 100:
            raise ValueError("moisture_range_percent debe estar entre 0 y 100.")


@dataclass(frozen=True)
class Packet:
    """Un mensaje generado, conservado tanto si se recibe como si se pierde.

    sequence es global; position_sequence reinicia en cada posición.
    Los campos de enlace adicionales permiten auditar la decisión de recepción.
    Los sensores, cuando están presentes, son exclusivamente sintéticos.
    """

    node_id: str
    position: str
    sequence: int
    position_sequence: int
    timestamp: datetime
    distance_m: float
    spreading_factor: int
    tx_power_dbm: float
    rssi_dbm: float
    snr_db: float
    received: bool
    frequency_mhz: float
    fspl_db: float
    deterministic_power_dbm: float
    shadowing_db: float
    noise_dbm: float
    receiver_sensitivity_dbm: float
    snr_threshold_db: float
    rssi_margin_db: float
    snr_margin_db: float
    soil_moisture_percent: float | None = None
    soil_temperature_c: float | None = None
    # fspl_db sigue siendo ideal; estos campos registran el modelo aplicado.
    path_loss_db: float | None = None
    path_loss_model: str = "fspl"


def run_simulation(
    *,
    start_time: datetime,
    node_id: str,
    thresholds_by_sf: Mapping[int, ReceptionThresholds],
    sigma_db: float,
    noise_figure_db: float,
    tx_gain_dbi: float,
    rx_gain_dbi: float,
    extra_loss_db: float,
    duration_hours: float = 24.0,
    interval_minutes: float = 15.0,
    lora_config: LoRaConfig | None = None,
    frequency_mhz: float = 917.5,
    seed: int | None = None,
    sensor_config: SyntheticSensorConfig | None = None,
    path_loss_model: str = "fspl",
    reference_distance_m: float = 1.0,
    path_loss_exponent: float = 3.5,
) -> list[Packet]:
    """Genera los mensajes ordenados cronológicamente de P1 a P6.

    La duración corresponde a CADA posición. Si no es múltiplo del intervalo,
    se incluyen solo transmisiones estrictamente anteriores al fin de ventana.
    Para fechas con zona, los intervalos se calculan en UTC y los timestamps
    conservan la zona original: cada día de experimento dura 24 horas reales.

    La misma configuración y semilla entera reproduce los resultados.
    Los sensores usan una secuencia separada: activarlos no cambia el canal.
    Los parámetros científicos pendientes se suministran explícitamente.
    """
    if not isinstance(start_time, datetime):
        raise TypeError("start_time debe ser un datetime.")
    if not isinstance(node_id, str):
        raise TypeError("node_id debe ser una cadena de texto.")
    if not node_id.strip():
        raise ValueError("node_id no puede estar vacío.")
    duration = _positive_timedelta("duration_hours", duration_hours, seconds_per_unit=3600)
    interval = _positive_timedelta("interval_minutes", interval_minutes, seconds_per_unit=60)
    if lora_config is None:
        lora_config = LoRaConfig()
    elif not isinstance(lora_config, LoRaConfig):
        raise TypeError("lora_config debe ser LoRaConfig o None.")
    if sensor_config is not None and not isinstance(sensor_config, SyntheticSensorConfig):
        raise TypeError("sensor_config debe ser SyntheticSensorConfig o None.")

    # Estado determinista por posición: reutiliza geometry, propagation, channel
    # y la selección de umbrales de reception. No son paquetes adicionales.
    baselines = get_position_reception(
        thresholds_by_sf=thresholds_by_sf,
        sigma_db=0,
        noise_figure_db=noise_figure_db,
        tx_gain_dbi=tx_gain_dbi,
        rx_gain_dbi=rx_gain_dbi,
        extra_loss_db=extra_loss_db,
        lora_config=lora_config,
        frequency_mhz=frequency_mhz,
        seed=0,
        path_loss_model=path_loss_model,
        reference_distance_m=reference_distance_m,
        path_loss_exponent=path_loss_exponent,
    )
    noise = thermal_noise_dbm(lora_config.bandwidth_hz, noise_figure_db)
    quotient, remainder = divmod(duration, interval)
    per_position = quotient + int(remainder > timedelta(0))
    total = per_position * len(baselines)
    aware = start_time.utcoffset() is not None
    origin = start_time.astimezone(timezone.utc) if aware else start_time
    try:
        origin + duration * len(baselines)
    except OverflowError as exc:
        raise ValueError("start_time y duration_hours exceden el rango de datetime.") from exc

    # Una secuencia completa; no se reinicia la semilla por paquete o posición.
    shadowing = sample_shadowing_db(sigma_db, size=total, seed=seed)
    moisture = temperature = None
    if sensor_config is not None:
        # Rama aleatoria separada de la secuencia usada por channel.
        sensor_rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(1,)))
        moisture = sensor_rng.uniform(*sensor_config.moisture_range_percent, size=total)
        temperature = sensor_rng.uniform(*sensor_config.temperature_range_c, size=total)

    packets = []
    for position_index, baseline in enumerate(baselines):
        position_start = origin + position_index * duration
        for local_index in range(per_position):
            index = len(packets)
            timestamp = position_start + local_index * interval
            if aware:
                timestamp = timestamp.astimezone(start_time.tzinfo)
            sample = float(shadowing[index])
            rssi = baseline.rssi_dbm + sample
            reception = evaluate_reception(
                rssi_dbm=rssi,
                snr_db=snr_db(rssi, noise),
                spreading_factor=lora_config.spreading_factor,
                receiver_sensitivity_dbm=baseline.receiver_sensitivity_dbm,
                snr_threshold_db=baseline.snr_threshold_db,
            )
            packets.append(
                Packet(
                    node_id=node_id,
                    position=baseline.position_name,
                    sequence=index + 1,
                    position_sequence=local_index + 1,
                    timestamp=timestamp,
                    distance_m=baseline.distance_m,
                    spreading_factor=lora_config.spreading_factor,
                    tx_power_dbm=lora_config.tx_power_dbm,
                    rssi_dbm=reception.rssi_dbm,
                    snr_db=reception.snr_db,
                    received=reception.received,
                    frequency_mhz=frequency_mhz,
                    fspl_db=baseline.fspl_db,
                    path_loss_db=baseline.path_loss_db,
                    path_loss_model=baseline.path_loss_model,
                    deterministic_power_dbm=baseline.rssi_dbm,
                    shadowing_db=sample,
                    noise_dbm=noise,
                    receiver_sensitivity_dbm=reception.receiver_sensitivity_dbm,
                    snr_threshold_db=reception.snr_threshold_db,
                    rssi_margin_db=reception.rssi_margin_db,
                    snr_margin_db=reception.snr_margin_db,
                    soil_moisture_percent=None if moisture is None else float(moisture[index]),
                    soil_temperature_c=None if temperature is None else float(temperature[index]),
                )
            )
    return packets


@dataclass(frozen=True)
class Metrics:
    """Conteos y porcentajes de 0 a 100; sin mensajes, porcentajes indefinidos (None)."""

    sent: int
    received: int

    def __post_init__(self) -> None:
        for name, value in (("sent", self.sent), ("received", self.received)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} debe ser un entero.")
        if not 0 <= self.received <= self.sent:
            raise ValueError("Se requiere 0 <= received <= sent.")

    @property
    def lost(self) -> int:
        return self.sent - self.received

    @property
    def pdr_percent(self) -> float | None:
        return self.received / self.sent * 100.0 if self.sent else None

    @property
    def loss_percent(self) -> float | None:
        return self.lost / self.sent * 100.0 if self.sent else None


def calculate_metrics(packets: Iterable[Packet]) -> Metrics:
    """Calcula métricas sobre todos los mensajes suministrados, incluidos los perdidos."""
    sent = received = 0
    for packet in packets:
        if not isinstance(packet, Packet):
            raise TypeError("packets debe contener objetos Packet.")
        if not isinstance(packet.received, bool):
            raise TypeError("Packet.received debe ser booleano.")
        sent += 1
        received += int(packet.received)
    return Metrics(sent=sent, received=received)


def summarize_simulation(packets: Iterable[Packet]) -> dict[str, Metrics]:
    """Devuelve P1–P6 y TOTAL con conteos, PDR (%) y pérdida (%).

    Admite iteradores de una sola pasada. Una posición sin mensajes tiene
    conteos cero y porcentajes None; no se inventa un PDR para un denominador cero.
    """
    groups: dict[str, list[Packet]] = {name: [] for name in POSITIONS}
    for packet in packets:
        if not isinstance(packet, Packet):
            raise TypeError("packets debe contener objetos Packet.")
        if packet.position not in groups:
            raise ValueError(f"Posición desconocida: {packet.position}.")
        groups[packet.position].append(packet)
    summary = {name: calculate_metrics(group) for name, group in groups.items()}
    summary["TOTAL"] = Metrics(
        sent=sum(item.sent for item in summary.values()),
        received=sum(item.received for item in summary.values()),
    )
    return summary


def meets_loss_target(loss_percent: float, target_percent: float = 5.0) -> bool:
    """Evalúa pérdida < objetivo, estrictamente; no cambia los resultados."""
    from simulator.acceptance import meets_reception_target
    # API y mensajes históricos conservados; la decisión está centralizada.
    for name, value in (("loss_percent", loss_percent), ("target_percent", target_percent)):
        _validate_finite_real(name, value)
        if not 0 <= value <= 100:
            raise ValueError(f"{name} debe estar entre 0 y 100.")
    return meets_reception_target(loss_percent, metric="loss", target_loss_percent=target_percent)



def run_simulation_from_yaml(
    *,
    start_time: datetime,
    node_id: str,
    config_path="config/simulation.yaml",
    seed: int | None = None,
) -> list[Packet]:
    """Carga el escenario YAML explícitamente y genera sus 576 paquetes.

    La API run_simulation() conserva FSPL por defecto para compatibilidad.
    Esta entrada usa el modelo indicado en YAML, sin importar parámetros
    implícitamente al cargar los módulos. PyYAML se necesita solo para leer YAML.
    Una semilla explícita sustituye random_seed; None utiliza el valor del YAML.
    La fecha inicial y el identificador del nodo siempre los elige el llamador.
    """
    from pathlib import Path
    import yaml

    with Path(config_path).open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, Mapping):
        raise ValueError("La configuración YAML debe ser un diccionario.")
    required = {
        "radio": {"region", "bandwidth_hz", "coding_rate", "spreading_factor", "tx_power_dbm"},
        "propagation": {"frequency_mhz", "path_loss_model", "reference_distance_m", "path_loss_exponent"},
        "channel": {"shadowing_sigma_db", "noise_figure_db", "random_seed"},
        "link_budget": {"tx_gain_dbi", "rx_gain_dbi", "extra_loss_db"},
        "reception": {"receiver_sensitivity_dbm", "snr_threshold_db"},
    }
    for section, keys in required.items():
        values = config.get(section)
        if not isinstance(values, Mapping) or not keys.issubset(values):
            raise ValueError(f"Sección YAML incompleta o inválida: {section}.")
        if set(values) - keys:
            raise ValueError(f"Parámetros YAML desconocidos en {section}.")
    lora_config = LoRaConfig(**config["radio"])
    thresholds = ReceptionThresholds(**config["reception"])
    channel = config["channel"]
    return run_simulation(
        start_time=start_time, node_id=node_id,
        thresholds_by_sf={lora_config.spreading_factor: thresholds},
        sigma_db=channel["shadowing_sigma_db"],
        noise_figure_db=channel["noise_figure_db"],
        seed=channel["random_seed"] if seed is None else seed,
        lora_config=lora_config,
        **config["propagation"],
        **config["link_budget"],
    )
