"""Telemetría GUI sintética, independiente de la radio y de las mediciones de campo.

El modo normal usa el perfil regional en telemetry.soil_telemetry. La API de
rangos uniformes se conserva para compatibilidad de pruebas de software.
Ninguno de los dos modos comparte RNG con el modelo radioeléctrico.
"""
from dataclasses import dataclass
from datetime import datetime
from numbers import Integral
import numpy as np
from simulator.geometry import POSITIONS
from simulator.simulation import SyntheticSensorConfig
from telemetry.soil_telemetry import (
    NOTICE, SOURCE, QUITO_TIME, SoilTelemetryConfig, soil_reading,
)

EXPLANATION = (
    'Durante esta etapa, humedad y temperatura son datos sintéticos utilizados para verificar '
    'el flujo de telemetría. En el prototipo físico estos valores serán reemplazados por las '
    'lecturas de los sensores instalados en el suelo.'
)


@dataclass(frozen=True)
class SyntheticTelemetrySample:
    sequence: int
    position: str
    timestamp: datetime
    soil_moisture_percent: float
    soil_temperature_c: float
    telemetry_source: str = 'synthetic'

    def __post_init__(self):
        if isinstance(self.sequence, bool) or not isinstance(self.sequence, Integral):
            raise TypeError('sequence debe ser entero.')
        if self.sequence < 1 or self.position not in POSITIONS:
            raise ValueError('Secuencia o posición de telemetría inválida.')
        if not isinstance(self.timestamp, datetime):
            raise TypeError('timestamp debe ser datetime.')
        SyntheticSensorConfig(
            (self.soil_moisture_percent, self.soil_moisture_percent),
            (self.soil_temperature_c, self.soil_temperature_c),
        )


def parse_sensor_ranges(moisture_min, moisture_max, temperature_min, temperature_max):
    """Cuatro textos obligatorios; humedad %, temperatura °C; sin rangos implícitos."""
    try:
        values = [float(text.strip()) for text in
                  (moisture_min, moisture_max, temperature_min, temperature_max)]
    except (ValueError, AttributeError) as exc:
        raise ValueError('Ingrese los cuatro límites numéricos de telemetría; use punto decimal.') from exc
    return SyntheticSensorConfig(tuple(values[:2]), tuple(values[2:]))


def telemetry_seed(execution_seed):
    """Seed vacío usa 42 SOLO para telemetría, nunca para la radio."""
    seed = 42 if execution_seed is None else execution_seed
    if isinstance(seed, bool) or not isinstance(seed, Integral):
        raise TypeError('La semilla de telemetría debe ser entera.')
    if seed < 0:
        raise ValueError('La semilla de telemetría debe ser no negativa.')
    return int(seed)


def generate_telemetry(packets, config, *, seed):
    """Una muestra por paquete; no lee RSSI, SNR, canales ni received.

    Igual semilla/rangos/metadatos produce la misma fuente en ambos escenarios.
    Las muestras generadas se conservan aunque falle la recepción.
    """
    if isinstance(config, SoilTelemetryConfig):
        samples = []
        for packet in packets:
            reading = soil_reading(packet.timestamp, config, seed=seed)
            samples.append(SyntheticTelemetrySample(
                packet.sequence, packet.position, packet.timestamp,
                reading.soil_moisture_percent, reading.soil_temperature_c, SOURCE))
        return tuple(samples)
    if not isinstance(config, SyntheticSensorConfig):
        raise TypeError('Se requieren rangos SyntheticSensorConfig explícitos.')
    packets = tuple(packets)
    rng = np.random.default_rng(np.random.SeedSequence(telemetry_seed(seed), spawn_key=(831,)))
    draws = rng.random((len(packets), 2))
    samples = []
    for packet, (u, v) in zip(packets, draws):
        # Interpolación convexa evita desbordar max-min en rangos finitos amplios.
        lo, hi = config.moisture_range_percent
        moisture = float((1-u)*lo + u*hi) if lo != hi else float(lo)
        lo, hi = config.temperature_range_c
        temperature = float((1-v)*lo + v*hi) if lo != hi else float(lo)
        samples.append(SyntheticTelemetrySample(
            packet.sequence, packet.position, packet.timestamp, moisture, temperature))
    return tuple(samples)


def validate_association(packets, samples):
    """Rechaza muestras truncadas, desplazadas o con metadatos de otra corrida."""
    if len(packets) != len(samples):
        raise ValueError('Debe existir exactamente una muestra por paquete.')
    for packet, sample in zip(packets, samples):
        if not isinstance(sample, SyntheticTelemetrySample):
            raise TypeError('Se requieren objetos SyntheticTelemetrySample.')
        if (packet.sequence, packet.position, packet.timestamp) != (
            sample.sequence, sample.position, sample.timestamp
        ):
            raise ValueError('La telemetría no corresponde a secuencia, posición o timestamp.')


def display_values(packet, sample):
    """Distingue valor generado y recibido; no cambia el estado de recepción."""
    if sample is None:
        return dict(moisture='—', temperature='—', received='Sin telemetría configurada')
    validate_association((packet,), (sample,))
    moisture = f'{sample.soil_moisture_percent:.1f} %'
    temperature = f'{sample.soil_temperature_c:.1f} °C'
    return dict(moisture=moisture, temperature=temperature,
                received=f'{moisture} · {temperature}' if packet.received else 'NO RECIBIDO')


def plot_telemetry(axes, packets, samples):
    """Dos unidades separadas, valores generados, transiciones P1–P6 y pérdidas."""
    if samples:
        validate_association(packets, samples)
    regional = bool(samples) and samples[0].telemetry_source == SOURCE
    specs = (
        ('soil_moisture_percent', 'Humedad del suelo simulada', 'Humedad (%)'),
        ('soil_temperature_c', 'Temperatura del suelo simulada', 'Temperatura (°C)'),
    )
    for ax, (field, title, unit) in zip(axes, specs):
        ax.clear()
        ax.set_title(title, fontsize=10)
        ax.set_xlabel('Tiempo simulado · Quito (UTC−05)' if regional else 'Secuencia del paquete')
        ax.set_ylabel(unit)
        ax.grid(alpha=0.2)
        if not samples:
            ax.text(0.5, 0.5, 'Sin telemetría configurada', transform=ax.transAxes, ha='center')
            continue
        if regional:
            from matplotlib import dates
            x = [dates.date2num(s.timestamp.replace(tzinfo=QUITO_TIME)
                 if s.timestamp.tzinfo is None else s.timestamp) for s in samples]
            locator = dates.AutoDateLocator(minticks=3, maxticks=5)
            ax.xaxis.set_major_locator(locator)
            ax.xaxis.set_major_formatter(dates.DateFormatter('%d/%m\\n%H:%M', tz=QUITO_TIME))
        else:
            x = [s.sequence for s in samples]
        y = [getattr(s, field) for s in samples]
        ax.plot(x, y, color='#386998', linewidth=0.8, label='Generado por nodo')
        lost = [i for i, packet in enumerate(packets) if not packet.received]
        if lost:
            ax.scatter([x[i] for i in lost], [y[i] for i in lost], color='#b3261e',
                       marker='x', s=16, label='NO RECIBIDO', zorder=3)
        start = 0
        for end in range(1, len(samples)+1):
            if end == len(samples) or samples[end].position != samples[start].position:
                if start:
                    ax.axvline((x[start-1]+x[start])/2, color='#777777', linestyle=':', linewidth=0.7)
                ax.text((x[start]+x[end-1])/2, 0.98, samples[start].position,
                        transform=ax.get_xaxis_transform(), ha='center', va='top', fontsize=8)
                start = end
        ax.margins(y=0.18)
        ax.legend(loc='lower right', fontsize=8)
