"""Pérdida seleccionable (FSPL/log-distance) + shadowing de simulación.

Los parámetros del entorno deberán ajustarse o contrastarse posteriormente
con resultados experimentales. El shadowing es normal en dB (log-normal en
escala lineal). Aquí se suponen muestras independientes entre posiciones,
sin modelar correlación espacial ni temporal.

Unidades: distancias en m, frecuencia en MHz, BW en Hz, potencias en dBm,
ganancias de antena en dBi y shadowing, figura de ruido y SNR en dB.
Sigma y NF se suministran explícitamente; este módulo no carga el YAML.
"""

from dataclasses import dataclass
from math import isfinite, log10
from numbers import Integral, Real

import numpy as np

from simulator.lora_phy import LoRaConfig
from simulator.propagation import get_position_propagation, received_power_dbm


def _validate_finite_real(name: str, value: float) -> None:
    """Rechaza tipos no reales, booleanos, NaN e infinitos."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser un número real.")
    if not isfinite(value):
        raise ValueError(f"{name} debe ser finito.")


def sample_shadowing_db(
    sigma_db: float, *, size: int = 1, seed: int | None = None
) -> np.ndarray:
    """Genera size muestras X ~ Normal(0, sigma_db) en dB.

    sigma_db es la desviación estándar, no la varianza; debe ser >= 0.
    size es un entero positivo. seed es None o un entero no negativo.
    Se utiliza un generador local, sin alterar el estado aleatorio global.
    Con sigma_db = 0 se devuelven ceros exactos.
    """
    _validate_finite_real("sigma_db", sigma_db)
    if sigma_db < 0:
        raise ValueError("sigma_db debe ser mayor o igual que cero.")
    if isinstance(size, bool) or not isinstance(size, Integral):
        raise TypeError("size debe ser un entero positivo.")
    if size <= 0:
        raise ValueError("size debe ser mayor que cero.")
    if seed is not None:
        if isinstance(seed, bool) or not isinstance(seed, Integral):
            raise TypeError("seed debe ser None o un entero no negativo.")
        if seed < 0:
            raise ValueError("seed debe ser mayor o igual que cero.")
    rng = np.random.default_rng(seed)
    if sigma_db == 0:
        return np.zeros(size, dtype=float)
    return rng.normal(loc=0.0, scale=sigma_db, size=size)


def apply_shadowing(
    deterministic_power_dbm: float, sigma_db: float, *, seed: int | None = None
) -> float:
    """Devuelve RSSI en dBm = Pr determinística en dBm + X_sigma en dB."""
    _validate_finite_real("deterministic_power_dbm", deterministic_power_dbm)
    shadowing_db = float(sample_shadowing_db(sigma_db, seed=seed)[0])
    return deterministic_power_dbm + shadowing_db


def thermal_noise_dbm(bandwidth_hz: float, noise_figure_db: float) -> float:
    """Calcula N en dBm = -174 + 10*log10(BW_Hz) + NF_dB.

    Usa la densidad de referencia -174 dBm/Hz de la fórmula inicial.
    BW debe ser positivo; NF es una entrada explícita pendiente de calibración.
    """
    _validate_finite_real("bandwidth_hz", bandwidth_hz)
    _validate_finite_real("noise_figure_db", noise_figure_db)
    if bandwidth_hz <= 0:
        raise ValueError("bandwidth_hz debe ser mayor que cero.")
    return -174.0 + 10.0 * log10(bandwidth_hz) + noise_figure_db


def snr_db(rssi_dbm: float, noise_dbm: float) -> float:
    """Devuelve SNR en dB = RSSI en dBm - ruido en dBm."""
    _validate_finite_real("rssi_dbm", rssi_dbm)
    _validate_finite_real("noise_dbm", noise_dbm)
    return rssi_dbm - noise_dbm


@dataclass(frozen=True)
class PositionChannel:
    """Resultado de canal por posición; las unidades figuran en cada campo."""

    position_name: str
    distance_m: float
    frequency_mhz: float
    fspl_db: float
    deterministic_power_dbm: float
    shadowing_db: float
    rssi_dbm: float
    noise_dbm: float
    snr_db: float
    path_loss_db: float
    path_loss_model: str


def get_position_channel(
    *,
    sigma_db: float,
    noise_figure_db: float,
    tx_gain_dbi: float,
    rx_gain_dbi: float,
    extra_loss_db: float,
    lora_config: LoRaConfig | None = None,
    frequency_mhz: float = 917.5,
    seed: int | None = None,
    path_loss_model: str = "fspl",
    reference_distance_m: float = 1.0,
    path_loss_exponent: float = 3.5,
) -> list[PositionChannel]:
    """Evalúa P1–P6 secuencialmente para un solo nodo, sin evaluar paquetes.

    Las distancias, FSPL y pérdida seleccionada provienen de get_position_propagation(), que
    reutiliza geometry. BW y potencia TX provienen de LoRaConfig.
    Sigma, NF, ganancias y pérdidas extra se requieren explícitamente.
    Una sola secuencia aleatoria genera las seis muestras en orden P1–P6.
    La misma semilla y entradas reproducen el conjunto de resultados.
    """
    if lora_config is None:
        lora_config = LoRaConfig()
    elif not isinstance(lora_config, LoRaConfig):
        raise TypeError("lora_config debe ser una instancia de LoRaConfig o None.")
    noise = thermal_noise_dbm(lora_config.bandwidth_hz, noise_figure_db)
    propagation = get_position_propagation(
        frequency_mhz, path_loss_model=path_loss_model,
        reference_distance_m=reference_distance_m, path_loss_exponent=path_loss_exponent,
    )
    powers = [
        received_power_dbm(
            propagation_loss_db=p.path_loss_db,
            tx_gain_dbi=tx_gain_dbi,
            rx_gain_dbi=rx_gain_dbi,
            extra_loss_db=extra_loss_db,
            tx_power_dbm=lora_config.tx_power_dbm,
        )
        for p in propagation
    ]
    samples = sample_shadowing_db(sigma_db, size=len(propagation), seed=seed)
    results = []
    for p, power, sample in zip(propagation, powers, samples):
        shadowing = float(sample)
        rssi = power + shadowing
        results.append(
            PositionChannel(
                position_name=p.position_name,
                distance_m=p.distance_m,
                frequency_mhz=p.frequency_mhz,
                fspl_db=p.fspl_db,
                path_loss_db=p.path_loss_db,
                path_loss_model=p.path_loss_model,
                deterministic_power_dbm=power,
                shadowing_db=shadowing,
                rssi_dbm=rssi,
                noise_dbm=noise,
                snr_db=snr_db(rssi, noise),
            )
        )
    return results

