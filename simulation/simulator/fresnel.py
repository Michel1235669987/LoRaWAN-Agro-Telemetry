"""Geometría de la primera zona de Fresnel; metros y frecuencia en Hz.

El análisis es un perfil vertical plano: distancias proyectadas horizontalmente
sobre el trayecto y alturas sobre un MISMO plano de referencia. Se usa el radio
paraxial sqrt(lambda*d1*d2/(d1+d2)) con esas distancias, aproximación habitual para
enlaces casi horizontales. No es un análisis 3D exacto para pendientes grandes,
ni incorpora relieve, curvatura terrestre, refracción o desplazamiento lateral.
El clearance solicitado es vertical, no la distancia perpendicular a una LOS
inclinada. Es una métrica geométrica, no una pérdida en dB ni decisión de recepción.
"""

from dataclasses import dataclass
from math import isfinite, sqrt
from numbers import Real


SPEED_OF_LIGHT_M_S = 299792458.0


def _finite_real(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser un número real.")
    if not isfinite(value):
        raise ValueError(f"{name} debe ser finito.")


def _positive(name: str, value: float) -> None:
    _finite_real(name, value)
    if value <= 0:
        raise ValueError(f"{name} debe ser mayor que cero.")


def _height(name: str, value: float) -> None:
    _finite_real(name, value)
    if value < 0:
        raise ValueError(f"{name} debe ser no negativo sobre el plano de referencia.")


def _fraction(value: float) -> None:
    _finite_real("fresnel_clearance_fraction", value)
    if not 0 <= value <= 1:
        raise ValueError("fresnel_clearance_fraction debe estar entre 0 y 1.")


def _validate_link(total_distance_m, frequency_hz, node_height_m, gateway_height_m, fraction):
    _positive("total_distance_m", total_distance_m)
    _positive("frequency_hz", frequency_hz)
    _height("node_height_m", node_height_m)
    _height("gateway_height_m", gateway_height_m)
    _fraction(fraction)


def wavelength_m(frequency_hz: float) -> float:
    """lambda = c/f en metros; f debe suministrarse en Hz, no en MHz."""
    _positive("frequency_hz", frequency_hz)
    result = SPEED_OF_LIGHT_M_S / frequency_hz
    _positive("wavelength_m calculada", result)
    return result


def first_fresnel_radius_m(d1_m: float, d2_m: float, frequency_hz: float) -> float:
    """Radio r1 en metros para un punto interior: d1 > 0 y d2 > 0.

    d1 y d2 son distancias a los extremos, usando una misma convención.
    Se evalúa d1*d2/(d1+d2) sin productos o sumas susceptibles de desbordarse.
    """
    _positive("d1_m", d1_m)
    _positive("d2_m", d2_m)
    small, large = sorted((d1_m, d2_m))
    effective_distance = small / (1.0 + small / large)
    radius = sqrt(wavelength_m(frequency_hz)) * sqrt(effective_distance)
    _positive("fresnel_radius_m calculado", radius)
    return radius


def los_height_m(
    total_distance_m: float, distance_from_node_m: float,
    node_height_m: float, gateway_height_m: float,
) -> float:
    """Altura LOS interpolada verticalmente en un punto interior del enlace.

    Distancias horizontales en metros: 0 < distance_from_node_m < total_distance_m.
    Los extremos no se admiten en este análisis de obstáculos (radio Fresnel cero).
    """
    _positive("total_distance_m", total_distance_m)
    _positive("distance_from_node_m", distance_from_node_m)
    _height("node_height_m", node_height_m)
    _height("gateway_height_m", gateway_height_m)
    if distance_from_node_m >= total_distance_m:
        raise ValueError("El obstáculo debe estar estrictamente dentro del trayecto.")
    weight = distance_from_node_m / total_distance_m
    result = (1.0 - weight) * node_height_m + weight * gateway_height_m
    _height("los_height_m calculada", result)
    return result


@dataclass(frozen=True)
class FresnelClearance:
    """Resultado geométrico en metros; clearance_ratio es adimensional.

    los_intersected incluye el contacto exacto con LOS (clearance <= 0).
    fresnel_60_clear siempre evalúa 60%, incluso si se solicita otra fracción.
    """

    distance_from_node_m: float
    distance_to_gateway_m: float
    los_height_m: float
    obstacle_height_m: float
    fresnel_radius_m: float
    fresnel_60_radius_m: float
    clearance_m: float
    clearance_ratio: float
    fresnel_60_clear: bool
    los_intersected: bool
    fresnel_clearance_fraction: float
    required_clearance_m: float
    meets_clearance_requirement: bool


def analyze_fresnel_clearance(
    *, total_distance_m: float, distance_from_node_m: float,
    frequency_hz: float, node_height_m: float, gateway_height_m: float,
    obstacle_height_m: float, fresnel_clearance_fraction: float = 0.60,
) -> FresnelClearance:
    """Despeje vertical del extremo superior de un obstáculo sobre el trayecto.

    Se supone que el obstáculo ocupa desde el plano de referencia hasta su altura.
    No se convierte la obstrucción en pérdida ni se infiere recepción de paquetes.
    """
    _validate_link(total_distance_m, frequency_hz, node_height_m, gateway_height_m,
                   fresnel_clearance_fraction)
    _height("obstacle_height_m", obstacle_height_m)
    los = los_height_m(total_distance_m, distance_from_node_m, node_height_m, gateway_height_m)
    d2 = total_distance_m - distance_from_node_m
    radius = first_fresnel_radius_m(distance_from_node_m, d2, frequency_hz)
    clearance = los - obstacle_height_m
    ratio = clearance / radius
    _finite_real("clearance_ratio calculado", ratio)
    sixty_percent = 0.60 * radius
    required = fresnel_clearance_fraction * radius
    return FresnelClearance(
        distance_from_node_m=distance_from_node_m, distance_to_gateway_m=d2,
        los_height_m=los, obstacle_height_m=obstacle_height_m,
        fresnel_radius_m=radius, fresnel_60_radius_m=sixty_percent,
        clearance_m=clearance, clearance_ratio=ratio,
        fresnel_60_clear=clearance >= sixty_percent,
        los_intersected=clearance <= 0,
        fresnel_clearance_fraction=fresnel_clearance_fraction,
        required_clearance_m=required, meets_clearance_requirement=clearance >= required,
    )
