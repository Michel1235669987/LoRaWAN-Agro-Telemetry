"""Único criterio del proyecto, posterior a la recepción: pérdida < 5 %, PDR > 95 %."""
from math import isfinite
from numbers import Real


def meets_reception_target(value, *, metric="loss", target_loss_percent=5.0):
    """No redondea ni modifica paquetes. None significa porcentaje indefinido."""
    if metric not in ("loss", "pdr"):
        raise ValueError("metric debe ser loss o pdr.")
    for name, number in (("target_loss_percent", target_loss_percent),):
        if isinstance(number, bool) or not isinstance(number, Real):
            raise TypeError(f"{name} debe ser un número real.")
        if not isfinite(number) or not 0 <= number <= 100:
            raise ValueError(f"{name} debe ser finito y estar entre 0 y 100.")
    if value is None:
        return False
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError("El porcentaje debe ser numérico real.")
    if not isfinite(value) or not 0 <= value <= 100:
        raise ValueError("El porcentaje debe ser finito y estar entre 0 y 100.")
    return bool(value < target_loss_percent if metric == "loss"
                else value > 100.0 - target_loss_percent)
