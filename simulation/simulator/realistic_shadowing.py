"""Shadowing espacial-temporal exclusivo del perfil REALISTA, en dB.

S_p representa diferencias persistentes por posición, entorno y obstrucciones
locales; se sortea una vez por posición. T_p[k] representa cambios de corto plazo
alrededor de una posición fija. No se modelan pérdidas de obstáculos concretos.
Cada posición tiene su propia realización temporal, pues se reubica un único nodo.

Se suponen componentes independientes y S_p independientes entre posiciones;
no se implementa un campo espacial correlacionado. La varianza marginal total
es spatial_sigma_db**2 + temporal_sigma_db**2. No se impone que coincida con
4.47**2: 4.47 dB es una referencia bibliográfica inicial, no una calibración de
esta parcela ni una división conocida entre componentes. Las sigmas y rho deben
estimarse o ajustarse con mediciones de campo. rho es adimensional y corresponde
al intervalo entre muestras (15 minutos en el experimento de 96 mensajes/día).

No modifica channel.py, no carga YAML y no calcula RSSI ni recepción.
"""

from dataclasses import dataclass, field
from math import isfinite, sqrt
from numbers import Integral, Real

import numpy as np

from simulator.geometry import POSITIONS


def _validate_real(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser un número real.")
    if not isfinite(value):
        raise ValueError(f"{name} debe ser finito.")


def _validate_sigma(name: str, value: float) -> None:
    _validate_real(name, value)
    if value < 0:
        raise ValueError(f"{name} debe ser no negativo.")


def _validate_rho(value: float) -> None:
    _validate_real("temporal_rho", value)
    if not 0 <= value < 1:
        raise ValueError("temporal_rho debe cumplir 0 <= rho < 1.")


def _validate_seed(seed: int | None) -> None:
    if seed is not None:
        if isinstance(seed, bool) or not isinstance(seed, Integral):
            raise TypeError("random_seed debe ser un entero no negativo o None.")
        if seed < 0:
            raise ValueError("random_seed debe ser no negativo.")


def _validate_size(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise TypeError(f"{name} debe ser un entero positivo.")
    if value <= 0:
        raise ValueError(f"{name} debe ser mayor que cero.")


@dataclass(frozen=True)
class RealisticShadowingConfig:
    """Sigmas en dB y rho explícitos, sin valores experimentales implícitos.

    random_seed es una semilla principal; None permite nuevas realizaciones.
    Los null pendientes de calibración del YAML no son parámetros ejecutables.
    """

    spatial_sigma_db: float
    temporal_sigma_db: float
    temporal_rho: float
    random_seed: int | None = None

    def __post_init__(self) -> None:
        _validate_sigma("spatial_sigma_db", self.spatial_sigma_db)
        _validate_sigma("temporal_sigma_db", self.temporal_sigma_db)
        _validate_rho(self.temporal_rho)
        _validate_seed(self.random_seed)


@dataclass(frozen=True)
class ShadowingSample:
    """Componentes en dB por transmisión; secuencia local comienza en 1."""

    position: str
    position_sequence: int
    spatial_shadowing_db: float
    temporal_shadowing_db: float
    total_shadowing_db: float = field(init=False)

    def __post_init__(self) -> None:
        _validate_real("spatial_shadowing_db", self.spatial_shadowing_db)
        _validate_real("temporal_shadowing_db", self.temporal_shadowing_db)
        total = self.spatial_shadowing_db + self.temporal_shadowing_db
        _validate_real("total_shadowing_db", total)
        object.__setattr__(self, "total_shadowing_db", total)


def _sample_ar1(sigma: float, rho: float, size: int, rng: np.random.Generator) -> np.ndarray:
    if sigma == 0:
        return np.zeros(size, dtype=float)
    innovations = rng.normal(loc=0.0, scale=sigma, size=size)
    temporal = innovations.copy()
    # T[0] ~ Normal(0, sigma): arranque estacionario, sin transitorio desde cero.
    # Var(T[k]) = rho²*sigma² + (1-rho²)*sigma² = sigma².
    # La forma factorizada es estable cuando rho se aproxima a 1.
    factor = sqrt((1.0 - rho) * (1.0 + rho))
    for k in range(1, size):
        temporal[k] = rho * temporal[k - 1] + factor * innovations[k]
    if not np.isfinite(temporal).all():
        raise ValueError("La serie temporal calculada debe ser finita.")
    return temporal


def sample_temporal_shadowing_db(
    temporal_sigma_db: float, temporal_rho: float,
    *, size: int = 96, seed: int | None = None,
) -> np.ndarray:
    """Una realización AR(1) estacionaria en dB para una posición fija.

    T[k] = rho*T[k-1] + sqrt(1-rho²)*epsilon[k], epsilon ~ N(0, sigma).
    T[0] es independiente de las innovaciones posteriores y tiene varianza sigma².
    rho=0 genera muestras independientes; sigma=0 devuelve ceros exactos.
    Utiliza un generador local y no altera el estado aleatorio global de NumPy.
    """
    _validate_sigma("temporal_sigma_db", temporal_sigma_db)
    _validate_rho(temporal_rho)
    _validate_size("size", size)
    _validate_seed(seed)
    return _sample_ar1(temporal_sigma_db, temporal_rho, size, np.random.default_rng(seed))


def generate_realistic_shadowing(
    config: RealisticShadowingConfig, *, samples_per_position: int = 96, position_names=None,
) -> list[ShadowingSample]:
    """Devuelve P1–P6 en orden, con 96 muestras por posición por defecto.

    SeedSequence deriva flujos separados para cada posición y componente.
    S_p se sortea una sola vez y la serie T_p reinicia en régimen estacionario.
    Cambiar el número de muestras no cambia S_p ni el prefijo temporal de ninguna
    posición; cambiar sigma espacial tampoco consume aleatoriedad temporal.
    Una nueva llamada con la misma configuración y semilla reproduce la lista.
    Las posiciones son evaluaciones secuenciales de un único nodo físico.
    """
    if not isinstance(config, RealisticShadowingConfig):
        raise TypeError("config debe ser RealisticShadowingConfig.")
    _validate_size("samples_per_position", samples_per_position)
    names = tuple(POSITIONS if position_names is None else position_names)
    if not names or any(not isinstance(n,str) or not n.strip() for n in names) or len(set(names))!=len(names):
        raise ValueError("Nombres de posición vacíos o duplicados.")
    position_seeds = np.random.SeedSequence(config.random_seed).spawn(len(names))
    results = []
    for position, position_seed in zip(names, position_seeds):
        spatial_seed, temporal_seed = position_seed.spawn(2)
        spatial_rng = np.random.default_rng(spatial_seed)
        spatial = (0.0 if config.spatial_sigma_db == 0 else
                   float(spatial_rng.normal(0.0, config.spatial_sigma_db)))
        temporal = _sample_ar1(
            config.temporal_sigma_db, config.temporal_rho, samples_per_position,
            np.random.default_rng(temporal_seed),
        )
        results.extend(
            ShadowingSample(position, index, spatial, float(value))
            for index, value in enumerate(temporal, start=1)
        )
    return results
