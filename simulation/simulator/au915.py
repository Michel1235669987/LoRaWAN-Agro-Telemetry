"""Canales uplink AU915 y selección independiente del simulador ideal.

Frecuencia en MHz, ancho de banda en Hz. Plan LoRa AU915 de RP002-1.0.3,
sección AU915-928 Channel Frequencies:
https://lora-alliance.org/wp-content/uploads/2021/05/RP-2-1.0.3.pdf
Los canales 0–63 usan 915.2 + 0.2*i MHz y BW125; 64–71 usan
915.9 + 1.6*(i-64) MHz y BW500. No se modelan ADR ni colisiones.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from math import isclose, isfinite
from numbers import Integral, Real

import numpy as np


DEFAULT_CHANNEL_INDICES = tuple(range(8, 16))


def _channel_parameters(channel_index: int) -> tuple[float, int]:
    if isinstance(channel_index, bool) or not isinstance(channel_index, Integral):
        raise TypeError("channel_index debe ser un entero.")
    if not 0 <= channel_index <= 71:
        raise ValueError("channel_index uplink AU915 debe estar entre 0 y 71.")
    if channel_index < 64:
        return (9152 + 2 * int(channel_index)) / 10, 125000
    return (9159 + 16 * (int(channel_index) - 64)) / 10, 500000


@dataclass(frozen=True)
class AU915Channel:
    """Canal del plan uplink LoRa AU915; enabled es un booleano explícito."""

    channel_index: int
    frequency_mhz: float
    bandwidth_hz: float
    enabled: bool = True

    def __post_init__(self) -> None:
        expected_frequency, expected_bandwidth = _channel_parameters(self.channel_index)
        for name in ("frequency_mhz", "bandwidth_hz"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, Real):
                raise TypeError(f"{name} debe ser un número real.")
            if not isfinite(value) or value <= 0:
                raise ValueError(f"{name} debe ser finito y mayor que cero.")
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled debe ser booleano.")
        if not isclose(self.frequency_mhz, expected_frequency, rel_tol=0, abs_tol=1e-9):
            raise ValueError("frequency_mhz no corresponde al índice de canal AU915.")
        if self.bandwidth_hz != expected_bandwidth:
            raise ValueError("bandwidth_hz no corresponde al índice de canal AU915.")


def get_uplink_channels(
    enabled_channels: Iterable[int] = DEFAULT_CHANNEL_INDICES,
) -> tuple[AU915Channel, ...]:
    """Construye la lista habilitada en el orden suministrado (inicialmente 8–15).

    Permite elegir otros índices uplink AU915 explícitamente. No añade BW500.
    Rechaza listas vacías e índices repetidos para no sesgar la selección.
    """
    channels = tuple(
        AU915Channel(index, *_channel_parameters(index)) for index in enabled_channels
    )
    if not channels:
        raise ValueError("La lista de canales no puede estar vacía.")
    if len({channel.channel_index for channel in channels}) != len(channels):
        raise ValueError("La lista contiene canales duplicados.")
    return channels


DEFAULT_UPLINK_CHANNELS = get_uplink_channels()
# Canal 500 kHz asociado al bloque 8–15. Nunca se agrega a la lista inicial.
ASSOCIATED_500KHZ_CHANNEL = AU915Channel(65, 917.5, 500000, enabled=False)


class ChannelSelector:
    """Selector con estado: una llamada a select_channel() por transmisión.

    random usa un único numpy.random.default_rng(seed), sin reinicializarlo en
    cada selección. round_robin conserva el orden de los canales habilitados.
    La lista se copia al construir el selector; reconstruirlo para cambiarla.
    No selecciona canales BW500 salvo que se suministren y habiliten explícitamente.
    """

    def __init__(
        self, channels: Iterable[AU915Channel] = DEFAULT_UPLINK_CHANNELS,
        *, mode: str = "random", seed: int | None = None,
    ):
        if mode not in ("random", "round_robin"):
            raise ValueError("mode debe ser random o round_robin.")
        if seed is not None:
            if isinstance(seed, bool) or not isinstance(seed, Integral):
                raise TypeError("seed debe ser un entero no negativo o None.")
            if seed < 0:
                raise ValueError("seed debe ser no negativo.")
        channels = tuple(channels)
        if any(not isinstance(channel, AU915Channel) for channel in channels):
            raise TypeError("channels debe contener objetos AU915Channel.")
        if len({channel.channel_index for channel in channels}) != len(channels):
            raise ValueError("La lista contiene canales duplicados.")
        self.channels = tuple(channel for channel in channels if channel.enabled)
        if not self.channels:
            raise ValueError("Se requiere al menos un canal habilitado.")
        self.mode = mode
        self._rng = np.random.default_rng(seed)
        self._next_index = 0

    def select_channel(self) -> AU915Channel:
        """Devuelve un canal habilitado y avanza el estado del selector."""
        if self.mode == "random":
            index = int(self._rng.integers(len(self.channels)))
        else:
            index = self._next_index
            self._next_index = (index + 1) % len(self.channels)
        return self.channels[index]


def select_channels(
    count: int, channels: Iterable[AU915Channel] = DEFAULT_UPLINK_CHANNELS,
    *, mode: str = "random", seed: int | None = None,
) -> list[AU915Channel]:
    """Selecciona count canales; misma lista, modo y semilla reproducen la secuencia.

    Para selección transmisión a transmisión se reutiliza ChannelSelector.
    count=0 devuelve una lista vacía, pero exige una configuración válida.
    """
    if isinstance(count, bool) or not isinstance(count, Integral):
        raise TypeError("count debe ser entero.")
    if count < 0:
        raise ValueError("count debe ser no negativo.")
    selector = ChannelSelector(channels, mode=mode, seed=seed)
    return [selector.select_channel() for _ in range(count)]
