"""Configuración LoRa y duración de símbolo del diseño inicial.

Unidades: ancho de banda en Hz, potencia TX en dBm, duración en s y ms.
La región es una referencia de diseño; no se aplica un plan regional ni
se presuponen límites regulatorios o de hardware para la potencia TX.
"""

from dataclasses import dataclass
from math import isfinite
from numbers import Real


def _validate_finite_real(name: str, value: float) -> None:
    """Rechaza tipos no reales, booleanos, NaN e infinitos."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser un número real.")
    if not isfinite(value):
        raise ValueError(f"{name} debe ser finito.")


@dataclass(frozen=True)
class LoRaConfig:
    """Parámetros iniciales, reemplazables al crear otra configuración.

    region y coding_rate son etiquetas de diseño, por defecto AU915 y 4/5.
    spreading_factor es un entero adimensional entre 7 y 12.
    bandwidth_hz se expresa en Hz y debe ser real, finito y positivo.
    tx_power_dbm se expresa en dBm y debe ser real y finito. Cero y valores
    negativos son válidos en dBm; no se establece un intervalo arbitrario.
    """

    region: str = "AU915"
    bandwidth_hz: float = 125_000.0
    coding_rate: str = "4/5"
    spreading_factor: int = 7
    tx_power_dbm: float = 14.0

    def __post_init__(self) -> None:
        for name, value in (("region", self.region), ("coding_rate", self.coding_rate)):
            if not isinstance(value, str):
                raise TypeError(f"{name} debe ser una cadena de texto.")
            if not value.strip():
                raise ValueError(f"{name} no puede estar vacío.")
        if isinstance(self.spreading_factor, bool) or not isinstance(
            self.spreading_factor, int
        ):
            raise TypeError("spreading_factor debe ser un entero entre 7 y 12.")
        if not 7 <= self.spreading_factor <= 12:
            raise ValueError("spreading_factor debe estar entre 7 y 12.")
        _validate_finite_real("bandwidth_hz", self.bandwidth_hz)
        if self.bandwidth_hz <= 0:
            raise ValueError("bandwidth_hz debe ser mayor que cero, en Hz.")
        _validate_finite_real("tx_power_dbm", self.tx_power_dbm)


@dataclass(frozen=True)
class SymbolDuration:
    """Duración de un símbolo almacenada en segundos (s)."""

    seconds: float

    @property
    def milliseconds(self) -> float:
        """Devuelve la duración en milisegundos (1 s = 1000 ms)."""
        return self.seconds * 1000.0


def symbol_duration(config: LoRaConfig) -> SymbolDuration:
    """Calcula Ts = 2**SF / BW con BW en Hz, sin redondeo explícito.

    El resultado ofrece .seconds y .milliseconds. La región, CR y potencia
    TX no intervienen en esta fórmula de duración de un símbolo.
    """
    return SymbolDuration(seconds=2**config.spreading_factor / config.bandwidth_hz)


def compare_symbol_durations() -> dict[int, SymbolDuration]:
    """Devuelve SF7–SF12 en orden ascendente con BW fijo de 125000 Hz.

    Conserva los valores iniciales de región, CR y potencia TX.
    Cada resultado permite consultar la duración en segundos y milisegundos.
    """
    return {
        sf: symbol_duration(LoRaConfig(spreading_factor=sf, bandwidth_hz=125_000.0))
        for sf in range(7, 13)
    }
