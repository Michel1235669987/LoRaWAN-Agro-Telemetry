"""Obstáculos y despeje geométrico independientes de la simulación de paquetes.

No se inventan obstáculos ni pérdidas por tipo: deben registrarse a partir de
observación de campo, fotografías o mediciones. Se usa un perfil vertical plano
sin extensión lateral; ver las convenciones y aproximaciones de fresnel.py.
Un resultado de LOS obstruida NO implica automáticamente pérdida del paquete.
"""

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass

from simulator.fresnel import (
    FresnelClearance, _height, _positive, _validate_link, analyze_fresnel_clearance,
)
from simulator.geometry import POSITIONS, get_distances


@dataclass(frozen=True)
class Obstacle:
    """Altura superior y distancia horizontal al nodo, ambas en metros.

    height_m usa el mismo plano de referencia que ambas antenas. No es la altura
    relativa al suelo local si éste tiene otra cota. enabled=False excluye del
    análisis; los tipos solo describen el objeto y no asignan pérdida alguna.
    """

    name: str
    obstacle_type: str
    distance_from_node_m: float
    height_m: float
    enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not isinstance(self.obstacle_type, str):
            raise TypeError("name y obstacle_type deben ser texto.")
        if not self.name.strip():
            raise ValueError("name no puede estar vacío.")
        if self.obstacle_type not in ("wall", "building", "vegetation", "other"):
            raise ValueError("obstacle_type debe ser wall, building, vegetation u other.")
        _positive("distance_from_node_m", self.distance_from_node_m)
        _height("height_m", self.height_m)
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled debe ser booleano.")


@dataclass(frozen=True)
class ObstacleAnalysis(FresnelClearance):
    """Identidad del obstáculo y métricas de Fresnel; sin campos de pérdida en dB."""

    name: str
    obstacle_type: str


def analyze_path(
    *, total_distance_m: float, frequency_hz: float,
    node_height_m: float, gateway_height_m: float,
    obstacles: Iterable[Obstacle], fresnel_clearance_fraction: float = 0.60,
) -> list[ObstacleAnalysis]:
    """Analiza obstáculos habilitados en el orden recibido; devuelve datos.

    total_distance_m y las distancias a obstáculos son proyecciones horizontales.
    Cada obstáculo habilitado debe estar estrictamente entre las antenas.
    Valida el enlace incluso si la lista de obstáculos está vacía.
    """
    _validate_link(total_distance_m, frequency_hz, node_height_m, gateway_height_m,
                   fresnel_clearance_fraction)
    results = []
    for obstacle in obstacles:
        if not isinstance(obstacle, Obstacle):
            raise TypeError("obstacles debe contener objetos Obstacle.")
        if not obstacle.enabled:
            continue
        geometry = analyze_fresnel_clearance(
            total_distance_m=total_distance_m,
            distance_from_node_m=obstacle.distance_from_node_m,
            frequency_hz=frequency_hz, node_height_m=node_height_m,
            gateway_height_m=gateway_height_m, obstacle_height_m=obstacle.height_m,
            fresnel_clearance_fraction=fresnel_clearance_fraction,
        )
        results.append(ObstacleAnalysis(name=obstacle.name, obstacle_type=obstacle.obstacle_type,
                                        **asdict(geometry)))
    return results


def analyze_positions(
    obstacles_by_position: Mapping[str, Iterable[Obstacle]], *, frequency_hz: float,
    node_height_m: float, gateway_height_m: float,
    fresnel_clearance_fraction: float = 0.60,
) -> dict[str, list[ObstacleAnalysis]]:
    """Analiza P1–P6 con sus distancias horizontales originales de geometry.

    Una posición omitida tiene una lista vacía, no obstáculos inferidos. Las seis
    posiciones pertenecen al mismo nodo reubicado secuencialmente. No carga YAML.
    """
    if not isinstance(obstacles_by_position, Mapping):
        raise TypeError("obstacles_by_position debe ser un mapa de posiciones a obstáculos.")
    if any(name not in POSITIONS for name in obstacles_by_position):
        raise ValueError("Solo se admiten posiciones P1–P6.")
    return {
        name: analyze_path(
            total_distance_m=distance, frequency_hz=frequency_hz,
            node_height_m=node_height_m, gateway_height_m=gateway_height_m,
            obstacles=obstacles_by_position.get(name, ()),
            fresnel_clearance_fraction=fresnel_clearance_fraction,
        )
        for name, distance in get_distances().items()
    }
