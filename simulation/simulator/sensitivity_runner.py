"""Análisis de sensibilidad/prueba de estrés del margen del enlace, no del sitio.

Cada pérdida solicitada sustituye extra_loss_db mediante el override existente;
NO se suma al valor del YAML ni se atribuye a muro, vivienda o vegetación.
El resto de entradas y las semillas permanecen iguales durante el barrido.
No añade aleatoriedad, ecuaciones de radio ni pérdidas destinadas a forzar PDR.

Sin --seed se conservan las semillas del perfil, incluida su selección de canales.
Con --seed se usa la semántica del simulador: domina ambas fuentes aleatorias.
0 dB reproduce el nominal con las MISMAS entradas/semillas y extra_loss_db=0.
El umbral PDR > 95 % se evalúa después; no altera la recepción. Equivale al criterio estricto loss < 5 %.
"""

import argparse
import csv
from datetime import datetime
from math import isfinite
from numbers import Real
from pathlib import Path

import yaml

from simulator.geometry import POSITIONS
from simulator.realistic_simulation import (
    DEFAULT_PROFILE_PATH, load_realistic_profile, run_realistic_simulation,
    summarize_realistic_simulation,
)

SCENARIO = "sensitivity_analysis"
CSV_FIELDS = (
    "scenario", "extra_loss_db", "position", "sent", "received", "lost",
    "pdr_percent", "loss_percent", "rssi_mean_dbm", "rssi_min_dbm",
    "snr_mean_db", "snr_min_db", "meets_pdr_target",
    "incomplete_excess_loss_packets",
)


def _nonnegative_finite(value, name):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser numérico real.")
    if not isfinite(value) or value < 0:
        raise ValueError(f"{name} debe ser finito y >= 0.")
    return float(value)


def meets_pdr_target(pdr_percent: float | None) -> bool:
    """Criterio posterior PDR > 95 %, sin redondear; None no acredita el objetivo."""
    from simulator.acceptance import meets_reception_target
    return meets_reception_target(pdr_percent, metric="pdr")


def run_sensitivity_analysis(
    *, start_time: datetime, node_id: str, losses, config_path=DEFAULT_PROFILE_PATH,
    seed: int | None = None,
) -> list[dict]:
    """Devuelve siete filas (P1–P6, TOTAL) por pérdida, en el orden solicitado.

    losses expresa atenuación controlada no negativa en dB. Se valida toda la
    lista antes de simular. Cada corrida reinicia exactamente las mismas semillas.
    Si no hay semilla explícita ni principal en YAML, se rechaza el barrido para
    evitar comparar realizaciones aleatorias diferentes. Nunca escribe perfiles.
    """
    if isinstance(losses, (str, bytes)):
        raise TypeError("losses debe ser una colección de números.")
    values = [_nonnegative_finite(value, "extra_loss_db") for value in losses]
    if not values:
        raise ValueError("losses no puede estar vacío.")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
        raise TypeError("seed debe ser un entero no negativo o None.")
    if seed is not None and seed < 0:
        raise ValueError("seed debe ser no negativo.")
    config = load_realistic_profile(config_path)
    if seed is None and config["realistic_shadowing"].get("random_seed") is None:
        raise ValueError("Se requiere --seed o realistic_shadowing.random_seed para fijar el barrido.")
    rows = []
    for loss in values:
        packets = run_realistic_simulation(
            start_time=start_time, node_id=node_id, config_path=config_path,
            seed=seed, extra_loss_db=loss,
        )
        summary = summarize_realistic_simulation(packets)
        for position in (*POSITIONS, "TOTAL"):
            metric = summary[position]
            rows.append(dict(
                scenario=SCENARIO, extra_loss_db=loss, position=position,
                sent=metric.sent, received=metric.received, lost=metric.lost,
                pdr_percent=metric.pdr_percent, loss_percent=metric.loss_percent,
                rssi_mean_dbm=metric.rssi_mean_dbm, rssi_min_dbm=metric.rssi_min_dbm,
                snr_mean_db=metric.snr_mean_db, snr_min_db=metric.snr_min_db,
                meets_pdr_target=meets_pdr_target(metric.pdr_percent),
                incomplete_excess_loss_packets=metric.incomplete_excess_loss_packets,
            ))
    return rows


def _new_csv_path(output) -> Path:
    path = Path(output)
    if path.suffix.lower() != ".csv":
        raise ValueError("--output debe terminar en .csv.")
    # También protege el CSV nominal: este runner nunca sobrescribe archivos.
    if path.exists():
        raise FileExistsError(f"La salida ya existe; elija otro nombre: {path}")
    return path


def export_summary_csv(rows, output) -> int:
    """Crea un CSV UTF-8 nuevo, sin redondeo y sin sobrescribir salidas previas.

    Una fila por pérdida/posición. incomplete_excess_loss_packets conserva el
    aviso del modelo cuando faltan parámetros de obstáculos/vegetación.
    """
    path = _new_csv_path(output)
    records = list(rows)
    for row in records:
        if set(row) != set(CSV_FIELDS) or row["scenario"] != SCENARIO:
            raise ValueError("Se requieren filas completas de sensitivity_analysis.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def format_summary(rows) -> str:
    """Tabla legible; el redondeo afecta únicamente a la consola."""
    headers = ("Extra dB", "Posición", "Enviados", "Recibidos", "Perdidos", "PDR %",
               "Pérdida %", "RSSI prom", "RSSI mín", "SNR prom", "SNR mín", "PDR>95%")
    table = [headers]
    pending = False
    for row in rows:
        statistics = (row[field] for field in CSV_FIELDS[6:12])
        table.append((str(row["extra_loss_db"]), row["position"], str(row["sent"]),
                      str(row["received"]), str(row["lost"]),
                      *("N/A" if value is None else f"{value:.2f}" for value in statistics),
                      str(row["meets_pdr_target"])))
        pending |= row["incomplete_excess_loss_packets"] > 0
    widths = [max(len(row[i]) for row in table) for i in range(len(headers))]
    lines = [
        f"Escenario: {SCENARIO}",
        "Análisis de sensibilidad o prueba de estrés del margen del enlace.",
        "La atenuación controlada NO representa pérdidas medidas de la parcela ni obstáculos específicos.",
        "RSSI en dBm; SNR en dB. El criterio PDR > 95 % se evalúa después de simular.",
    ]
    for index, row in enumerate(table):
        lines.append(" | ".join(value.rjust(widths[i]) for i, value in enumerate(row)))
        if index == 0:
            lines.append("-+-".join("-" * width for width in widths))
    if pending:
        lines.append("Hay balances incompletos: consulte incomplete_excess_loss_packets en el CSV.")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Prueba de estrés independiente del margen del enlace.")
    parser.add_argument("--start-time", required=True, type=datetime.fromisoformat)
    parser.add_argument("--node-id", required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_PROFILE_PATH,
                        help="Perfil YAML; defecto: config/simulation_realistic.yaml del proyecto.")
    parser.add_argument("--seed", type=int, default=None,
                        help="Semilla común; si se omite se conservan las semillas del YAML.")
    parser.add_argument("--losses", nargs="+", required=True, type=float,
                        help="Valores de extra_loss_db, finitos y >= 0; no pérdidas medidas del sitio.")
    parser.add_argument("--output", type=Path, help="CSV resumen nuevo; no sobrescribe archivos existentes.")
    args = parser.parse_args(argv)
    try:
        if args.output is not None:
            _new_csv_path(args.output)
        rows = run_sensitivity_analysis(
            start_time=args.start_time, node_id=args.node_id, config_path=args.config,
            seed=args.seed, losses=args.losses,
        )
        if args.output is not None:
            export_summary_csv(rows, args.output)
    except (OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    print(format_summary(rows))
    if args.output is not None:
        print(f"CSV: {args.output} ({len(rows)} filas de resumen)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
