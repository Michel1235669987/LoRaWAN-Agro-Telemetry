"""Hata original 150–1500 MHz, 1–20 km, hb 30–200 m, hm 1–10 m.

M. Hata, IEEE Trans. Vehicular Technology 29(3), 317–325, 1980,
doi:10.1109/T-VT.1980.23859. Ecuaciones contrastadas con el código de ns-3:
https://www.nsnam.org/docs/release/3.21/doxygen-old/okumura-hata-propagation-loss-model_8cc_source.html
Se implementa ciudad pequeña/mediana y correcciones suburbana y abierta/rural.
No intercambia alturas: gateway=base, nodo=móvil. Fuera del dominio devuelve
extrapolación SOLO comparativa y expone advertencias; no recorta entradas.
"""
from math import log10
from warnings import warn
from simulator.propagation import _validate_finite_real


class HataApplicabilityWarning(UserWarning):
    """Extrapolación del dominio empírico, no una validación del emplazamiento."""


def _validate(distance_m, frequency_mhz, node_height_m, gateway_height_m, environment):
    for name, value in (("distance_m", distance_m), ("frequency_mhz", frequency_mhz),
                        ("node_height_m", node_height_m), ("gateway_height_m", gateway_height_m)):
        _validate_finite_real(name, value)
        if value <= 0:
            raise ValueError(f"{name} debe ser > 0.")
    if environment not in ("urban", "suburban", "rural"):
        raise ValueError("environment debe ser urban, suburban o rural.")


def hata_applicability(distance_m, frequency_mhz, *, node_height_m, gateway_height_m,
                       environment="urban"):
    _validate(distance_m, frequency_mhz, node_height_m, gateway_height_m, environment)
    checks = (
        (150 <= frequency_mhz <= 1500, "frecuencia fuera de 150–1500 MHz"),
        (1000 <= distance_m <= 20000, "distancia fuera de 1–20 km"),
        (30 <= gateway_height_m <= 200, "altura gateway/base fuera de 30–200 m"),
        (1 <= node_height_m <= 10, "altura nodo/móvil fuera de 1–10 m"),
    )
    return tuple("Hata: " + message + "; extrapolación comparativa." for ok, message in checks if not ok)


def okumura_hata_path_loss(distance_m, frequency_mhz, *, node_height_m,
                           gateway_height_m, environment="urban", emit_warning=True):
    """Pérdida mediana en dB, distancias m, frecuencia MHz, alturas m."""
    messages = hata_applicability(distance_m, frequency_mhz, node_height_m=node_height_m,
                                 gateway_height_m=gateway_height_m, environment=environment)
    if messages and emit_warning:
        warn(" ".join(messages), HataApplicabilityWarning, stacklevel=2)
    lf = log10(frequency_mhz)
    correction = (1.1 * lf - 0.7) * node_height_m - (1.56 * lf - 0.8)
    urban = (69.55 + 26.16 * lf - 13.82 * log10(gateway_height_m) - correction
             + (44.9 - 6.55 * log10(gateway_height_m)) * log10(distance_m / 1000))
    if environment == "suburban":
        return urban - 2 * log10(frequency_mhz / 28)**2 - 5.4
    if environment == "rural":
        return urban - 4.78 * lf**2 + 18.33 * lf - 40.94
    return urban
