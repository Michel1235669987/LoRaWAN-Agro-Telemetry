"""Pérdidas excesivas independientes, exclusivas del perfil REALISTA.

Vegetation es cobertura vegetal genérica, sin asociarla a un cultivo. Se usa la
ley de saturación de ITU-R P.833-10, anexo 1, sección 2.1, ecuación (1), cuyo
contexto original es un terminal dentro de vegetación extensa. No es un modelo
universal para cualquier geometría vegetal: su aplicabilidad y parámetros deben
contrastarse con observación y mediciones de campo. gamma y Am dependen del tipo,
densidad y condiciones de vegetación; no se eligen para forzar un PDR objetivo.
https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.833-10-202109-I!!PDF-E.pdf

Knife-edge estima difracción por UN borde idealizado según ITU-R P.526 (ver
P.526-8, sección 4.1, ecuaciones 13 y 17; corte -0.78 también en sección 4.5).
No modela transmisión por materiales ni difracción por múltiples obstáculos.
https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.526-8-200304-S!!PDF-E.pdf
La integración conserva la aproximación vertical/casi horizontal de fresnel.py.

Política contra doble conteo: vegetation usa SOLO P.833; wall/building/other usan
SOLO knife-edge. No se suman automáticamente resultados de varios obstáculos.
Combinar mecanismos distintos requerirá justificar su independencia física y
comprobar que el modelo de propagación calibrado no incluya ya esas pérdidas.
No se integra con paquetes, shadowing, RSSI ni recepción en esta etapa.
"""

from dataclasses import dataclass, field
from math import asinh, exp, expm1, isfinite, log, sqrt

from simulator.environment import ObstacleAnalysis
from simulator.fresnel import _finite_real, _positive, first_fresnel_radius_m


def _nonnegative(name: str, value: float) -> None:
    _finite_real(name, value)
    if value < 0:
        raise ValueError(f"{name} debe ser no negativo.")


def vegetation_attenuation_db(
    depth_m: float, gamma_db_per_m: float, max_attenuation_db: float,
) -> float:
    """Aev = Am*(1-exp(-d*gamma/Am)), en dB; d en m y gamma en dB/m.

    d y gamma son >= 0; Am > 0. gamma=0 implica atenuación cero para toda d.
    Para gamma>0 crece con la profundidad y tiende a Am (puede alcanzarlo por
    redondeo de punto flotante). expm1 evita cancelación para profundidades cortas.
    Los tres parámetros se suministran explícitamente; None no es un valor físico.
    """
    _nonnegative("depth_m", depth_m)
    _nonnegative("gamma_db_per_m", gamma_db_per_m)
    _positive("max_attenuation_db", max_attenuation_db)
    if depth_m == 0 or gamma_db_per_m == 0:
        return 0.0
    exponent = float(depth_m) * float(gamma_db_per_m) / float(max_attenuation_db)
    if not isfinite(exponent) or exponent == 0:
        # Recupera cocientes representables si el producto intermedio desborda.
        log_exponent = log(depth_m) + log(gamma_db_per_m) - log(max_attenuation_db)
        if log_exponent > log(745.0):
            return float(max_attenuation_db)
        exponent = exp(log_exponent)
        if exponent == 0:
            # Límite de trayecto corto: Aev ~ d*gamma, sin dividir entre Am.
            return float(depth_m) * float(gamma_db_per_m)
    loss = -float(max_attenuation_db) * expm1(-exponent)
    _nonnegative("vegetation_loss_db calculada", loss)
    return loss


def _parameter_from_radius(effective_height_m: float, radius_m: float) -> float:
    _finite_real("effective_height_m", effective_height_m)
    _positive("fresnel_radius_m", radius_m)
    value = sqrt(2.0) * (effective_height_m / radius_m)
    _finite_real("v calculado", value)
    return value


def knife_edge_parameter(
    effective_height_m: float, frequency_hz: float, d1_m: float, d2_m: float,
) -> float:
    """v = h*sqrt(2*(d1+d2)/(lambda*d1*d2)) = sqrt(2)*h/r1.

    Frecuencia en Hz; distancias en m, positivas. h es altura sobre LOS: admite
    signo negativo si el borde queda por debajo. v es adimensional. Reutiliza
    fresnel.py para calcular lambda y r1, sin duplicar sus cálculos.
    """
    return _parameter_from_radius(
        effective_height_m, first_fresnel_radius_m(d1_m, d2_m, frequency_hz),
    )


def knife_edge_loss_db(v: float) -> float:
    """J(v) en dB: 0 para v <= -0.78 (despeje suficiente según este modelo).

    Para v > -0.78: 6.9 + 20*log10(sqrt((v-0.1)**2+1)+v-0.1).
    Se usa la identidad log(sqrt(x²+1)+x)=asinh(x), equivalente y estable.
    El corte corresponde a clearance/r1 >= 0.78/sqrt(2), aproximadamente 0.552;
    no se confunde con la métrica geométrica independiente de despeje del 60%.
    """
    _finite_real("v", v)
    if v <= -0.78:
        return 0.0
    return 6.9 + (20.0 / log(10.0)) * asinh(v - 0.1)


@dataclass(frozen=True)
class VegetationParameters:
    """Datos opcionales asociados explícitamente a UN obstáculo vegetation.

    No modifica Obstacle ni infiere profundidad a partir de su altura o nombre.
    None significa pendiente de bibliografía específica o calibración de campo.
    """

    depth_m: float | None = None
    gamma_db_per_m: float | None = None
    max_attenuation_db: float | None = None

    def __post_init__(self) -> None:
        for name in ("depth_m", "gamma_db_per_m"):
            value = getattr(self, name)
            if value is not None:
                _nonnegative(name, value)
        if self.max_attenuation_db is not None:
            _positive("max_attenuation_db", self.max_attenuation_db)


@dataclass(frozen=True)
class ExcessLossResult:
    """Pérdidas en dB y modelo aplicado a un obstáculo.

    status='not_configured' usa vegetation_loss_db=None y total=None; representa
    un cálculo pendiente, NO una pérdida física nula. Un mecanismo deshabilitado
    aporta 0 al cálculo solicitado y se identifica con status='disabled'.
    Cuando ambas pérdidas son conocidas, total es su suma exacta.
    """

    obstacle_name: str
    obstacle_type: str
    diffraction_loss_db: float
    vegetation_loss_db: float | None
    method: str
    status: str
    diffraction_parameter_v: float | None = None
    total_excess_loss_db: float | None = field(init=False)

    def __post_init__(self) -> None:
        _nonnegative("diffraction_loss_db", self.diffraction_loss_db)
        if self.vegetation_loss_db is None:
            total = None
        else:
            _nonnegative("vegetation_loss_db", self.vegetation_loss_db)
            total = self.diffraction_loss_db + self.vegetation_loss_db
            _nonnegative("total_excess_loss_db", total)
        object.__setattr__(self, "total_excess_loss_db", total)


def calculate_obstacle_excess_loss(
    analysis: ObstacleAnalysis, *, vegetation: VegetationParameters | None = None,
    diffraction_enabled: bool = True, vegetation_enabled: bool = True,
) -> ExcessLossResult:
    """Evalúa un resultado de environment.analyze_path()/analyze_positions().

    Usa h=altura_obstáculo-altura_LOS y el r1 ya calculado por fresnel.py. Los
    obstáculos deshabilitados ya son omitidos por environment. Un radio calculado
    para otra frecuencia requiere repetir el análisis geométrico.

    vegetation nunca recibe knife-edge, ni siquiera si cruza LOS. Si d=0 explícito,
    Aev=0 aunque gamma/Am estén pendientes. En otro caso, cualquier parámetro
    ausente deja el resultado pendiente. Para otros tipos no se aceptan parámetros
    vegetales: no se suma un mecanismo adicional por conveniencia numérica.
    """
    if not isinstance(analysis, ObstacleAnalysis):
        raise TypeError("analysis debe ser ObstacleAnalysis de environment.")
    if vegetation is not None and not isinstance(vegetation, VegetationParameters):
        raise TypeError("vegetation debe ser VegetationParameters o None.")
    if not isinstance(diffraction_enabled, bool) or not isinstance(vegetation_enabled, bool):
        raise TypeError("Las opciones enabled deben ser booleanos.")
    if analysis.obstacle_type not in ("wall", "building", "other", "vegetation"):
        raise ValueError("obstacle_type desconocido.")
    if analysis.obstacle_type == "vegetation":
        if not vegetation_enabled:
            return ExcessLossResult(analysis.name, analysis.obstacle_type, 0.0, 0.0,
                                    "none", "disabled")
        params = vegetation if vegetation is not None else VegetationParameters()
        if params.depth_m == 0:
            loss = 0.0
        elif any(value is None for value in (
            params.depth_m, params.gamma_db_per_m, params.max_attenuation_db,
        )):
            return ExcessLossResult(analysis.name, analysis.obstacle_type, 0.0, None,
                                    "itu_r_p833", "not_configured")
        else:
            loss = vegetation_attenuation_db(
                params.depth_m, params.gamma_db_per_m, params.max_attenuation_db,
            )
        return ExcessLossResult(analysis.name, analysis.obstacle_type, 0.0, loss,
                                "itu_r_p833", "calculated")
    if vegetation is not None:
        raise ValueError("Los parámetros vegetales solo se admiten para vegetation.")
    if not diffraction_enabled:
        return ExcessLossResult(analysis.name, analysis.obstacle_type, 0.0, 0.0,
                                "none", "disabled")
    _finite_real("obstacle_height_m", analysis.obstacle_height_m)
    _finite_real("los_height_m", analysis.los_height_m)
    v = _parameter_from_radius(
        analysis.obstacle_height_m - analysis.los_height_m, analysis.fresnel_radius_m,
    )
    return ExcessLossResult(analysis.name, analysis.obstacle_type, knife_edge_loss_db(v), 0.0,
                            "itu_r_p526_knife_edge", "calculated", v)
