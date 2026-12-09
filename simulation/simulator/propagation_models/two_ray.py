"""Two-Ray Ground asintótico con rama Friis antes del cruce, como ns-3/NS-2.

Referencia: https://www.nsnam.org/docs/release/3.25/models/html/propagation.html
Dos rayos sobre suelo plano liso, alturas positivas sobre ese plano. No calcula
coeficiente dieléctrico ni interferencia coherente exacta ni relieve. La rama d^-4
solo se usa más allá de d_cross=4*pi*ht*hr/lambda; cerca se usa Friis exacto.
Ganancias y pérdidas de sistema se aplican fuera de este modelo.
No cambia la FSPL histórica (constante 32.44) del baseline.
"""
from math import log10, pi
from simulator.fresnel import wavelength_m
from simulator.propagation import _validate_finite_real


def _positive(name, value):
    _validate_finite_real(name, value)
    if value <= 0:
        raise ValueError(f"{name} debe ser > 0.")


def crossover_distance_m(frequency_mhz, node_height_m, gateway_height_m):
    for name, value in (("frequency_mhz", frequency_mhz), ("node_height_m", node_height_m),
                        ("gateway_height_m", gateway_height_m)):
        _positive(name, value)
    return 4 * pi * node_height_m * gateway_height_m / wavelength_m(frequency_mhz * 1e6)


def two_ray_ground_path_loss(distance_m, frequency_mhz, *, node_height_m, gateway_height_m):
    """Distancia entre antenas en m, frecuencia MHz, alturas m; salida dB."""
    _positive("distance_m", distance_m)
    cross = crossover_distance_m(frequency_mhz, node_height_m, gateway_height_m)
    if distance_m <= cross:
        return 20 * log10(4 * pi * distance_m / wavelength_m(frequency_mhz * 1e6))
    return 40 * log10(distance_m) - 20 * log10(node_height_m) - 20 * log10(gateway_height_m)
