"""Payload edáfico sintético regional, totalmente independiente del modelo radio.

No representa mediciones de la parcela ni un modelo agronómico. Se evalúa una
función continua del timestamp existente, sin crear transmisiones ni otro reloj.
Los puntos pseudoaleatorios se identifican por tiempo absoluto y semilla: recortar,
reordenar o volver a reproducir paquetes no cambia los valores del mismo instante.
"""
from dataclasses import dataclass, fields, replace
from datetime import datetime, timedelta, timezone
from math import cos, floor, isfinite, pi
from numbers import Integral, Real
from pathlib import Path

import numpy as np
import yaml

from simulator.simulation import Packet, run_simulation as _run_radio_simulation
from simulator.realistic_simulation import RealisticPacket

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / 'config' / 'soil_telemetry.yaml'
SOURCE = 'regional_reference_synthetic'
NOTICE = 'TELEMETRÍA EDÁFICA SINTÉTICA BASADA EN REFERENCIAS REGIONALES DE QUITO/PICHINCHA'
QUITO_TIME = timezone(timedelta(hours=-5))


def _number(name, value):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f'{name} debe ser numérico.')
    try:
        valid = isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(f'{name} debe ser finito.')


def _bounds(nominal, normal_min, normal_max, absolute_min, absolute_max):
    if not absolute_min <= normal_min <= nominal <= normal_max <= absolute_max:
        raise ValueError('Se requiere absoluto mín <= normal mín <= nominal <= normal máx <= absoluto máx.')


@dataclass(frozen=True)
class MoistureConfig:
    nominal_percent: float
    normal_min_percent: float
    normal_max_percent: float
    absolute_min_percent: float
    absolute_max_percent: float
    variation_std_percent: float
    knot_interval_hours: float

    def __post_init__(self):
        for field in fields(self):
            _number(field.name, getattr(self, field.name))
        _bounds(self.nominal_percent, self.normal_min_percent, self.normal_max_percent,
                self.absolute_min_percent, self.absolute_max_percent)
        if not 0 <= self.absolute_min_percent <= self.absolute_max_percent <= 100:
            raise ValueError('La humedad porcentual debe quedar entre 0 y 100.')
        if self.variation_std_percent < 0 or self.knot_interval_hours < 1 / 3600:
            raise ValueError('Desviación no negativa e intervalo de puntos >= 1 segundo requeridos.')


@dataclass(frozen=True)
class TemperatureConfig:
    nominal_c: float
    normal_min_c: float
    normal_max_c: float
    absolute_min_c: float
    absolute_max_c: float
    daily_amplitude_c: float
    noise_std_c: float
    peak_hour_local: float
    noise_knot_interval_hours: float

    def __post_init__(self):
        for field in fields(self):
            _number(field.name, getattr(self, field.name))
        _bounds(self.nominal_c, self.normal_min_c, self.normal_max_c,
                self.absolute_min_c, self.absolute_max_c)
        if self.daily_amplitude_c < 0 or self.noise_std_c < 0:
            raise ValueError('Amplitud y desviación deben ser no negativas.')
        if not 0 <= self.peak_hour_local < 24 or self.noise_knot_interval_hours < 1 / 3600:
            raise ValueError('Hora pico en [0,24) e intervalo de puntos >= 1 segundo requeridos.')


@dataclass(frozen=True)
class SoilTelemetryConfig:
    moisture: MoistureConfig
    temperature: TemperatureConfig
    source_type: str = SOURCE
    location_reference: str = 'Quito-Pichincha'
    measured_on_parcel: bool = False

    def __post_init__(self):
        if not isinstance(self.moisture, MoistureConfig) or not isinstance(self.temperature, TemperatureConfig):
            raise TypeError('Configuraciones de humedad y temperatura requeridas.')
        if self.source_type != SOURCE or self.measured_on_parcel is not False:
            raise ValueError('Este generador solo admite telemetría sintética no medida en parcela.')
        if self.location_reference != 'Quito-Pichincha':
            raise ValueError('Este perfil documenta referencias de Quito-Pichincha.')


def load_soil_config(path=DEFAULT_CONFIG):
    """Lee un YAML separado; nunca escribe los perfiles radioeléctricos."""
    with Path(path).open(encoding='utf-8') as stream:
        document = yaml.safe_load(stream)
    if not isinstance(document, dict) or not isinstance(document.get('soil_telemetry'), dict):
        raise ValueError('Falta el mapa soil_telemetry.')
    section = document['soil_telemetry']
    for name in ('source', 'moisture', 'temperature'):
        if not isinstance(section.get(name), dict):
            raise ValueError(f'Falta soil_telemetry.{name}.')
    source = section['source']
    if not {'type', 'location_reference', 'measured_on_parcel'} <= source.keys():
        raise ValueError('La procedencia debe ser explícita.')
    return SoilTelemetryConfig(
        MoistureConfig(**section['moisture']), TemperatureConfig(**section['temperature']),
        source['type'], source['location_reference'], source['measured_on_parcel'])


def soil_seed(seed):
    """Fallback 42 solo para payload; no altera las semillas del simulador."""
    if seed is None:
        return 42
    if isinstance(seed, bool) or not isinstance(seed, Integral):
        raise TypeError('seed debe ser entero.')
    if seed < 0:
        raise ValueError('seed debe ser no negativo.')
    return int(seed)


@dataclass(frozen=True)
class SoilReading:
    soil_moisture_percent: float
    soil_temperature_c: float


def _smooth_noise(seconds, interval_hours, seed, stream):
    """Interpola puntos N(0,1), limitados a ±3; diseño de software no calibrado."""
    coordinate = seconds / (interval_hours * 3600)
    index = floor(coordinate)
    fraction = coordinate - index

    def knot(number):
        rng = np.random.default_rng(np.random.SeedSequence(
            seed, spawn_key=(832, stream, number & 0xffffffff, number >> 32)))
        return float(np.clip(rng.normal(), -3, 3))

    weight = (1 - cos(pi * fraction)) / 2
    return (1 - weight) * knot(index) + weight * knot(index + 1)


def soil_reading(timestamp, config, *, seed=None):
    """Humedad (%) y temperatura (°C) según timestamp, perfil y semilla.

    Datetime sin zona se interpreta como hora local de Quito. Con zona se
    convierte a UTC-05 antes de evaluar la fase diaria. No se consulta hora real.
    La perturbación térmica se suaviza entre puntos horarios; noise_std_c es
    la desviación de esos puntos, no una desviación de campo estimada.
    """
    if not isinstance(timestamp, datetime):
        raise TypeError('timestamp debe ser datetime.')
    if not isinstance(config, SoilTelemetryConfig):
        raise TypeError('Se requiere SoilTelemetryConfig.')
    seed = soil_seed(seed)
    local = timestamp if timestamp.tzinfo is None else timestamp.astimezone(QUITO_TIME)
    hour = local.hour + local.minute / 60 + (local.second + local.microsecond / 1e6) / 3600
    seconds = local.toordinal() * 86400 + hour * 3600
    m, t = config.moisture, config.temperature
    moisture = m.nominal_percent + m.variation_std_percent * _smooth_noise(
        seconds, m.knot_interval_hours, seed, 0)
    temperature = (t.nominal_c + t.daily_amplitude_c * cos(2 * pi * (hour-t.peak_hour_local) / 24)
                   + t.noise_std_c * _smooth_noise(seconds, t.noise_knot_interval_hours, seed, 1))
    # Modo nominal acotado: los límites absolutos contienen a los normales.
    # No hay riego ni otras causas para excursiones fuera del intervalo normal.
    return SoilReading(
        float(np.clip(moisture, m.normal_min_percent, m.normal_max_percent)),
        float(np.clip(temperature, t.normal_min_c, t.normal_max_c)))


@dataclass(frozen=True)
class SoilRealisticPacket(RealisticPacket):
    """Extensión de payload compatible con RealisticPacket, sin campos de radio nuevos."""
    soil_moisture_percent: float
    soil_temperature_c: float


def with_soil_telemetry(packets, config=None, *, seed=None):
    """Copia inmutable de cada paquete; reemplaza únicamente los dos sensores.

    Admite Packet y RealisticPacket. No recalcula ni reevalúa la recepción.
    También conserva los payloads de paquetes perdidos en esta simulación.
    """
    config = load_soil_config() if config is None else config
    if not isinstance(config, SoilTelemetryConfig):
        raise TypeError('Se requiere SoilTelemetryConfig.')
    seed = soil_seed(seed)
    result = []
    for packet in packets:
        if not isinstance(packet, (Packet, RealisticPacket)):
            raise TypeError('Se requiere Packet o RealisticPacket.')
        reading = soil_reading(packet.timestamp, config, seed=seed)
        payload = dict(soil_moisture_percent=reading.soil_moisture_percent,
                       soil_temperature_c=reading.soil_temperature_c)
        if isinstance(packet, Packet):
            result.append(replace(packet, **payload))
        else:
            radio = {field.name: getattr(packet, field.name) for field in fields(RealisticPacket)}
            result.append(SoilRealisticPacket(**radio, **payload))
    return tuple(result)


def run_simulation_with_soil_telemetry(*, soil_config=None, **radio_options):
    """Adaptador CLI MQTT: motor existente primero, payload independiente después.

    Los rangos explícitos antiguos siguen disponibles como modo de pruebas;
    el funcionamiento normal sin rangos utiliza automáticamente el nuevo YAML.
    """
    legacy = radio_options.get('sensor_config') is not None
    config = None if legacy else (load_soil_config() if soil_config is None else soil_config)
    if not legacy and not isinstance(config, SoilTelemetryConfig):
        raise TypeError('Se requiere SoilTelemetryConfig.')
    packets = _run_radio_simulation(**radio_options)
    return packets if legacy else with_soil_telemetry(packets, config, seed=radio_options.get('seed'))
