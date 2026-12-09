"""Geometría cartesiana del escenario; todas las coordenadas están en metros."""

from dataclasses import dataclass
from math import hypot, isfinite
from numbers import Real
from types import MappingProxyType
from typing import Mapping


# Parcela: 0 <= x <= 40 m, 0 <= y <= 25 m; área de 1000 m².
PARCEL_WIDTH_M = 40.0
PARCEL_HEIGHT_M = 25.0
PARCEL_AREA_M2 = PARCEL_WIDTH_M * PARCEL_HEIGHT_M


@dataclass(frozen=True)
class Position:
    """Posición (x, y) en metros con coordenadas reales finitas."""

    x_m: float
    y_m: float

    def __post_init__(self) -> None:
        for name, value in (("x_m", self.x_m), ("y_m", self.y_m)):
            if isinstance(value, bool) or not isinstance(value, Real):
                raise TypeError(f"{name} debe ser un número real en metros.")
            if not isfinite(value):
                raise ValueError(f"{name} debe ser finito (sin NaN ni infinito).")


# Se evalúa UN solo nodo físico secuencialmente en estas seis posiciones.
# El mapa es de solo lectura y conserva el orden P1–P6.
POSITIONS: Mapping[str, Position] = MappingProxyType(
    {
        "P1": Position(5.0, 6.25),
        "P2": Position(20.0, 6.25),
        "P3": Position(35.0, 6.25),
        "P4": Position(5.0, 18.75),
        "P5": Position(20.0, 18.75),
        "P6": Position(35.0, 18.75),
    }
)

# El gateway está fuera de la parcela; las coordenadas negativas son válidas.
GATEWAY = Position(20.0, -250.5)


def distance_to_gateway(position: Position, gateway: Position = GATEWAY) -> float:
    """Calcula sqrt((x - x_G)² + (y - y_G)²) en metros, sin redondear."""
    return hypot(position.x_m - gateway.x_m, position.y_m - gateway.y_m)


def get_distances() -> dict[str, float]:
    """Devuelve las distancias al gateway en metros, en orden de P1 a P6."""
    return {name: distance_to_gateway(position) for name, position in POSITIONS.items()}
