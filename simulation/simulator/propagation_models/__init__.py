"""Registro V2 de modelos deterministas; shadowing sigue en su capa existente."""
from dataclasses import dataclass
from simulator.propagation import fspl, log_distance_path_loss
from .two_ray import two_ray_ground_path_loss, crossover_distance_m
from .hata import okumura_hata_path_loss, hata_applicability

MODELS = {
    "fspl": "FSPL / Friis · referencia ideal",
    "log_distance": "Log-Distance · determinista",
    "log_distance_shadowing": "Log-Distance + Shadowing",
    "two_ray": "Two-Ray Ground · Friis / d⁻⁴",
    "hata": "Okumura-Hata · comparativo",
}


@dataclass(frozen=True)
class PropagationModel:
    key: str
    reference_distance_m: float = 1.0
    path_loss_exponent: float = 3.5
    node_height_m: float = 1.5
    gateway_height_m: float = 15.0
    environment: str = "urban"

    def __post_init__(self):
        if not isinstance(self.key, str) or self.key not in MODELS:
            raise ValueError("Modelo de propagación desconocido.")

    def __call__(self, distance_m, frequency_mhz):
        if self.key == "fspl":
            return fspl(distance_m, frequency_mhz)
        if self.key in ("log_distance", "log_distance_shadowing"):
            return log_distance_path_loss(distance_m, frequency_mhz,
                                         reference_distance_m=self.reference_distance_m,
                                         path_loss_exponent=self.path_loss_exponent)
        if self.key == "two_ray":
            return two_ray_ground_path_loss(distance_m, frequency_mhz,
                                           node_height_m=self.node_height_m,
                                           gateway_height_m=self.gateway_height_m)
        return okumura_hata_path_loss(distance_m, frequency_mhz, node_height_m=self.node_height_m,
                                     gateway_height_m=self.gateway_height_m,
                                     environment=self.environment, emit_warning=False)

    def warnings(self, distance_m, frequency_mhz):
        if self.key == "hata":
            return hata_applicability(distance_m, frequency_mhz, node_height_m=self.node_height_m,
                                      gateway_height_m=self.gateway_height_m, environment=self.environment)
        if self.key == "two_ray":
            cross = crossover_distance_m(frequency_mhz, self.node_height_m, self.gateway_height_m)
            if distance_m <= cross:
                return ("Two-Ray: enlace por debajo de d_cross; se aplica la rama Friis de corta distancia.",)
        return ()
