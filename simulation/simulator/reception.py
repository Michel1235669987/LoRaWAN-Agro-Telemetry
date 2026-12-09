"""Decisión ideal de recepción por umbrales configurables, sin pérdidas impuestas.

La sensibilidad y el umbral SNR deben proceder posteriormente de datos del
hardware o referencias científicas, para el SF y demás condiciones del receptor.
No hay valores predeterminados para estos parámetros ni una tasa de éxito
impuesta. El objetivo de pérdida de la tesis es una métrica futura de evaluación.

Se evalúa un único nodo secuencialmente en P1–P6, con una condición de enlace
por posición; no se genera una serie temporal de paquetes.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from math import isfinite
from numbers import Real

from simulator.channel import get_position_channel
from simulator.lora_phy import LoRaConfig


def _validate_finite_real(name: str, value: float) -> None:
    """Exige un número real finito, excluyendo booleanos."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser un número real.")
    if not isfinite(value):
        raise ValueError(f"{name} debe ser finito.")


@dataclass(frozen=True)
class ReceptionThresholds:
    """Parámetros explícitos para un SF: sensibilidad en dBm y umbral en dB.

    Una tabla puede representarse como dict[int, ReceptionThresholds],
    con claves 7, 8, 9, 10, 11 y 12. Puede contener solo los SF disponibles.
    No se supone que esta tabla siga siendo válida si cambia el hardware,
    BW u otra condición para la que se caracterizaron los umbrales.
    """

    receiver_sensitivity_dbm: float
    snr_threshold_db: float

    def __post_init__(self) -> None:
        _validate_finite_real("receiver_sensitivity_dbm", self.receiver_sensitivity_dbm)
        _validate_finite_real("snr_threshold_db", self.snr_threshold_db)


@dataclass(frozen=True)
class ReceptionResult:
    """Entradas y decisión: potencias en dBm, SNR y márgenes en dB, SF entero.

    Los campos derivados se calculan automáticamente para mantener coherencia
    entre los valores de entrada, los márgenes y el estado de recepción.
    """

    rssi_dbm: float
    snr_db: float
    spreading_factor: int
    receiver_sensitivity_dbm: float
    snr_threshold_db: float
    rssi_margin_db: float = field(init=False)
    snr_margin_db: float = field(init=False)
    received: bool = field(init=False)

    def __post_init__(self) -> None:
        # Reutiliza la validación de SF entero entre 7 y 12 del módulo existente.
        LoRaConfig(spreading_factor=self.spreading_factor)
        _validate_finite_real("rssi_dbm", self.rssi_dbm)
        _validate_finite_real("snr_db", self.snr_db)
        ReceptionThresholds(self.receiver_sensitivity_dbm, self.snr_threshold_db)
        object.__setattr__(
            self, "rssi_margin_db", self.rssi_dbm - self.receiver_sensitivity_dbm
        )
        object.__setattr__(self, "snr_margin_db", self.snr_db - self.snr_threshold_db)
        object.__setattr__(
            self,
            "received",
            bool(
                self.rssi_dbm >= self.receiver_sensitivity_dbm
                and self.snr_db >= self.snr_threshold_db
            ),
        )


def evaluate_reception(
    *,
    rssi_dbm: float,
    snr_db: float,
    spreading_factor: int,
    receiver_sensitivity_dbm: float,
    snr_threshold_db: float,
) -> ReceptionResult:
    """Recibe si RSSI >= sensibilidad Y SNR >= umbral SNR, incluida la igualdad.

    Los dos umbrales son obligatorios y deben corresponder al SF suministrado.
    Esta función no infiere sensibilidad ni umbral a partir del SF.
    """
    return ReceptionResult(
        rssi_dbm=rssi_dbm,
        snr_db=snr_db,
        spreading_factor=spreading_factor,
        receiver_sensitivity_dbm=receiver_sensitivity_dbm,
        snr_threshold_db=snr_threshold_db,
    )


@dataclass(frozen=True)
class PositionReception(ReceptionResult):
    """Resultado de recepción con nombre, distancia en m y FSPL en dB."""

    position_name: str
    distance_m: float
    fspl_db: float
    path_loss_db: float
    path_loss_model: str


def _thresholds_for_sf(
    thresholds_by_sf: Mapping[int, ReceptionThresholds], spreading_factor: int
) -> ReceptionThresholds:
    """Valida la tabla y exige parámetros para el SF seleccionado."""
    if not isinstance(thresholds_by_sf, Mapping):
        raise TypeError("thresholds_by_sf debe ser un diccionario o Mapping.")
    for sf, thresholds in thresholds_by_sf.items():
        LoRaConfig(spreading_factor=sf)
        if not isinstance(thresholds, ReceptionThresholds):
            raise TypeError("Cada valor de thresholds_by_sf debe ser ReceptionThresholds.")
    if spreading_factor not in thresholds_by_sf:
        raise ValueError(f"Faltan parámetros de recepción para SF{spreading_factor}.")
    return thresholds_by_sf[spreading_factor]


def get_position_reception(
    *,
    thresholds_by_sf: Mapping[int, ReceptionThresholds],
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
) -> list[PositionReception]:
    """Evalúa una condición de recepción por posición P1–P6, en ese orden.

    Selecciona sensibilidad y umbral desde thresholds_by_sf usando el SF de
    LoRaConfig (SF7 inicialmente). channel calcula distancia, FSPL, RSSI y SNR.
    El generador aleatorio y la semilla pertenecen exclusivamente a channel;
    la decisión de recepción no añade aleatoriedad.
    """
    if lora_config is None:
        lora_config = LoRaConfig()
    elif not isinstance(lora_config, LoRaConfig):
        raise TypeError("lora_config debe ser una instancia de LoRaConfig o None.")
    thresholds = _thresholds_for_sf(thresholds_by_sf, lora_config.spreading_factor)
    channels = get_position_channel(
        sigma_db=sigma_db,
        noise_figure_db=noise_figure_db,
        tx_gain_dbi=tx_gain_dbi,
        rx_gain_dbi=rx_gain_dbi,
        extra_loss_db=extra_loss_db,
        lora_config=lora_config,
        frequency_mhz=frequency_mhz,
        seed=seed,
        path_loss_model=path_loss_model,
        reference_distance_m=reference_distance_m,
        path_loss_exponent=path_loss_exponent,
    )
    return [
        PositionReception(
            position_name=c.position_name,
            distance_m=c.distance_m,
            fspl_db=c.fspl_db,
            path_loss_db=c.path_loss_db,
            path_loss_model=c.path_loss_model,
            rssi_dbm=c.rssi_dbm,
            snr_db=c.snr_db,
            spreading_factor=lora_config.spreading_factor,
            receiver_sensitivity_dbm=thresholds.receiver_sensitivity_dbm,
            snr_threshold_db=thresholds.snr_threshold_db,
        )
        for c in channels
    ]

