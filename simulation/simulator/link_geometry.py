"""Capa 3D adicional: reutiliza geometry sin modificar el escenario 2D.

Todas las distancias y alturas se expresan en metros. Las alturas se suministran
explícitamente sobre un mismo plano de referencia horizontal (>= 0); no son
altitudes geográficas ni un modelo del relieve. No calcula pérdidas ni RSSI.
"""

from dataclasses import dataclass
from math import hypot, isfinite
from numbers import Real

from simulator.geometry import GATEWAY, POSITIONS, Position, distance_to_gateway


def _validate_height(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser un número real en metros.")
    if not isfinite(value) or value < 0:
        raise ValueError(f"{name} debe ser finito y no negativo.")


def horizontal_distance_m(position: Position, gateway: Position = GATEWAY) -> float:
    """Distancia horizontal en metros, exactamente la del módulo geometry."""
    if not isinstance(position, Position) or not isinstance(gateway, Position):
        raise TypeError("position y gateway deben ser objetos Position.")
    distance = distance_to_gateway(position, gateway)
    if not isfinite(distance):
        raise ValueError("La distancia horizontal calculada debe ser finita.")
    return distance


def _height_difference(node_height_m: float, gateway_height_m: float) -> float:
    _validate_height("node_height_m", node_height_m)
    _validate_height("gateway_height_m", gateway_height_m)
    return gateway_height_m - node_height_m


def distance_3d_m(
    position: Position, gateway: Position = GATEWAY,
    *, node_height_m: float, gateway_height_m: float,
) -> float:
    """sqrt(horizontal² + (altura_gateway - altura_nodo)²), en metros.

    No hay alturas por defecto: los valores deben medirse o indicarse para pruebas.
    hypot evita elevar al cuadrado explícitamente números grandes.
    """
    difference = _height_difference(node_height_m, gateway_height_m)
    distance = hypot(horizontal_distance_m(position, gateway), difference)
    if not isfinite(distance):
        raise ValueError("La distancia 3D calculada debe ser finita.")
    return distance


@dataclass(frozen=True)
class PositionLinkGeometry:
    """Geometría por posición, en metros; diferencia firmada gateway menos nodo."""

    position_name: str
    horizontal_distance_m: float
    node_height_m: float
    gateway_height_m: float
    height_difference_m: float
    distance_3d_m: float


def get_position_link_geometry(
    *, node_height_m: float, gateway_height_m: float, positions=None,
) -> list[PositionLinkGeometry]:
    """P1–P6 en orden: ubicaciones secuenciales de un único nodo físico."""
    from simulator.layouts import validate_positions
    selected = POSITIONS if positions is None else validate_positions(positions)
    difference = _height_difference(node_height_m, gateway_height_m)
    return [
        PositionLinkGeometry(
            position_name=name,
            horizontal_distance_m=horizontal_distance_m(position),
            node_height_m=node_height_m,
            gateway_height_m=gateway_height_m,
            height_difference_m=difference,
            distance_3d_m=distance_3d_m(
                position, node_height_m=node_height_m, gateway_height_m=gateway_height_m,
            ),
        )
        for name, position in selected.items()
    ]
