"""FSPL ideal y log-distance como modelos deterministas seleccionables.

No incluyen shadowing: se añade exclusivamente en channel.py.
n=3.5 y sigma=4.47 dB son parámetros bibliográficos iniciales indicados para
este diseño, no valores calibrados en el sitio. La referencia concreta deberá
consignarse en la tesis y los valores contrastarse con mediciones de campo.
Unidades: distancia en m, frecuencia en MHz, pérdidas en dB, ganancias de
antena en dBi y potencias en dBm. No se redondean los resultados.
"""

from dataclasses import dataclass
from math import isfinite, log10
from numbers import Real

from simulator.geometry import get_distances
from simulator.lora_phy import LoRaConfig


def _validate_finite_real(name: str, value: float) -> None:
    """Exige un número real finito; los booleanos no son entradas numéricas."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser un número real.")
    if not isfinite(value):
        raise ValueError(f"{name} debe ser finito.")


def fspl(distance_m: float, frequency_mhz: float = 917.5) -> float:
    """Devuelve la pérdida ideal en espacio libre en dB.

    FSPL = 32.44 + 20*log10(d_km) + 20*log10(f_MHz).
    distance_m se recibe en metros y se convierte a kilómetros.
    frequency_mhz se recibe en MHz: 917.5 es el valor inicial configurable
    de referencia del diseño AU915, no una frecuencia obligatoria.
    Ambas entradas deben ser reales, finitas y mayores que cero.
    """
    for name, value in (("distance_m", distance_m), ("frequency_mhz", frequency_mhz)):
        _validate_finite_real(name, value)
        if value <= 0:
            raise ValueError(f"{name} debe ser mayor que cero.")
    distance_km = distance_m / 1000.0
    return 32.44 + 20.0 * log10(distance_km) + 20.0 * log10(frequency_mhz)


def log_distance_path_loss(
    distance_m: float,
    frequency_mhz: float = 917.5,
    *,
    reference_distance_m: float = 1.0,
    path_loss_exponent: float = 3.5,
) -> float:
    """PL(d) = FSPL(d0) + 10*n*log10(d/d0), en dB, sin shadowing.

    d y d0 en metros, frecuencia en MHz y n adimensional, real, finito y > 0.
    Se exige d >= d0: no se extrapola el modelo por debajo de su referencia.
    Para n=2 coincide con FSPL (dentro de la precisión de punto flotante).
    n=3.5 es un valor bibliográfico inicial, pendiente de contraste de campo.
    """
    for name, value in (
        ("distance_m", distance_m), ("frequency_mhz", frequency_mhz),
        ("reference_distance_m", reference_distance_m),
        ("path_loss_exponent", path_loss_exponent),
    ):
        _validate_finite_real(name, value)
        if value <= 0:
            raise ValueError(f"{name} debe ser mayor que cero.")
    if distance_m < reference_distance_m:
        raise ValueError("distance_m debe ser mayor o igual que reference_distance_m.")
    reference_loss_db = fspl(reference_distance_m, frequency_mhz)
    # La diferencia de logaritmos evita desbordar el cociente d/d0.
    loss = reference_loss_db + 10.0 * path_loss_exponent * (
        log10(distance_m) - log10(reference_distance_m)
    )
    if not isfinite(loss):
        raise ValueError("path_loss_exponent y las distancias producen una pérdida no finita.")
    return loss


def calculate_path_loss(
    distance_m: float,
    frequency_mhz: float = 917.5,
    *,
    path_loss_model: str = "fspl",
    reference_distance_m: float = 1.0,
    path_loss_exponent: float = 3.5,
) -> float:
    """Selecciona fspl o log_distance; FSPL conserva el comportamiento previo.

    d0 y n solo intervienen cuando se selecciona log_distance.
    """
    if not isinstance(path_loss_model, str):
        raise TypeError("path_loss_model debe ser texto.")
    if path_loss_model == "fspl":
        return fspl(distance_m, frequency_mhz)
    if path_loss_model == "log_distance":
        return log_distance_path_loss(
            distance_m, frequency_mhz, reference_distance_m=reference_distance_m,
            path_loss_exponent=path_loss_exponent,
        )
    raise ValueError("path_loss_model debe ser 'fspl' o 'log_distance'.")


def received_power_dbm(
    *,
    propagation_loss_db: float,
    tx_gain_dbi: float,
    rx_gain_dbi: float,
    extra_loss_db: float,
    tx_power_dbm: float = LoRaConfig().tx_power_dbm,
) -> float:
    """Calcula Pr = Pt + Gt + Gr - Lprop - Lextra, en dBm.

    Pt se expresa en dBm (inicialmente 14, reutilizado de LoRaConfig).
    Gt y Gr son las ganancias del nodo y del gateway en dBi.
    Lprop y Lextra son pérdidas en dB, restadas en el balance.
    Las ganancias y pérdidas adicionales se proporcionan explícitamente:
    no se asignan valores definitivos ni se presuponen antenas concretas.
    Todos los argumentos deben ser números reales finitos.
    """
    parameters = {
        "tx_power_dbm": tx_power_dbm,
        "tx_gain_dbi": tx_gain_dbi,
        "rx_gain_dbi": rx_gain_dbi,
        "propagation_loss_db": propagation_loss_db,
        "extra_loss_db": extra_loss_db,
    }
    for name, value in parameters.items():
        _validate_finite_real(name, value)
    return tx_power_dbm + tx_gain_dbi + rx_gain_dbi - propagation_loss_db - extra_loss_db


@dataclass(frozen=True)
class PositionPropagation:
    """Geometría y pérdidas en dB; fspl_db siempre conserva la referencia ideal."""

    position_name: str
    distance_m: float
    frequency_mhz: float
    fspl_db: float
    path_loss_db: float
    path_loss_model: str


def get_position_propagation(
    frequency_mhz: float = 917.5,
    *,
    path_loss_model: str = "fspl",
    reference_distance_m: float = 1.0,
    path_loss_exponent: float = 3.5,
) -> list[PositionPropagation]:
    """Devuelve P1–P6 con FSPL de referencia y pérdida seleccionada separadas.

    Reutiliza las distancias sin redondear de geometry.get_distances().
    Son ubicaciones secuenciales de un solo nodo. Esta función es determinista.
    """
    return [
        PositionPropagation(
            position_name=name,
            distance_m=distance_m,
            frequency_mhz=frequency_mhz,
            fspl_db=fspl(distance_m, frequency_mhz),
            path_loss_db=calculate_path_loss(
                distance_m, frequency_mhz, path_loss_model=path_loss_model,
                reference_distance_m=reference_distance_m,
                path_loss_exponent=path_loss_exponent,
            ),
            path_loss_model=path_loss_model,
        )
        for name, distance_m in get_distances().items()
    ]
