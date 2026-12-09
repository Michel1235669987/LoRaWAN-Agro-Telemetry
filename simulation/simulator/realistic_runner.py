"""CLI y CSV del escenario realistic_nominal, sin alterar el modelo de radio.

Uso desde la raíz del proyecto:
python -m simulator.realistic_runner --start-time "2026-10-18T00:00:00" --node-id "NODE-REALISTIC-01" --output data/realistic_nominal.csv

Sin --seed se conservan las semillas del YAML. Una semilla explícita se pasa
sin cambios a run_realistic_simulation(). No hay aleatoriedad adicional ni fecha
actual en los registros; los mismos datos y semillas producen el mismo CSV.
Solo se redondea la presentación en consola, nunca los valores exportados.
"""

import argparse
from collections.abc import Iterable, Mapping
import csv
from datetime import datetime
import json
from pathlib import Path

import yaml

from simulator.geometry import POSITIONS
from simulator.realistic_simulation import (
    RealisticMetrics, RealisticPacket, run_realistic_simulation,
    summarize_realistic_simulation,
)


SCENARIO = "realistic_nominal"
DEFAULT_CONFIG = Path("config/simulation_realistic.yaml")
CSV_FIELDS = (
    "scenario", "node_id", "position", "sequence", "position_sequence", "timestamp",
    "horizontal_distance_m", "distance_3d_m", "channel_index", "frequency_mhz",
    "bandwidth_hz", "spreading_factor", "tx_power_dbm", "path_loss_db",
    "spatial_shadowing_db", "temporal_shadowing_db", "total_shadowing_db",
    "excess_loss_db", "rssi_dbm", "noise_dbm", "snr_db",
    "receiver_sensitivity_dbm", "snr_threshold_db", "received",
    # Campos de auditoría: misma información escalar del paquete, sin recalcular.
    "node_height_m", "gateway_height_m", "path_loss_model", "deterministic_power_dbm",
    "rssi_margin_db", "snr_margin_db", "tx_gain_dbi", "rx_gain_dbi", "extra_loss_db",
    "excess_loss_complete", "pending_excess_loss_obstacles",
)


def packets_to_records(packets: Iterable[RealisticPacket]) -> list[dict]:
    """Registros ordenados, timestamp ISO 8601 y números sin redondeo.

    received y excess_loss_complete permanecen booleanos (CSV: True/False).
    pending_excess_loss_obstacles es una lista JSON de nombres pendientes;
    evita presentar la ausencia de parámetros vegetales como pérdida nula medida.
    Se conservan tanto paquetes recibidos como perdidos.
    """
    records = []
    for packet in packets:
        if not isinstance(packet, RealisticPacket):
            raise TypeError("Se requieren objetos RealisticPacket.")
        if not isinstance(packet.timestamp, datetime):
            raise TypeError("timestamp debe ser datetime.")
        row = {}
        for field in CSV_FIELDS:
            if field == "scenario":
                row[field] = SCENARIO
            elif field == "timestamp":
                row[field] = packet.timestamp.isoformat()
            elif field == "pending_excess_loss_obstacles":
                row[field] = json.dumps(
                    [loss.obstacle_name for loss in packet.excess_loss_results
                     if loss.total_excess_loss_db is None], ensure_ascii=False, separators=(",", ":"),
                )
            else:
                row[field] = getattr(packet, field)
        records.append(row)
    return records


def _csv_path(output) -> Path:
    path = Path(output)
    if path.suffix.lower() != ".csv":
        raise ValueError("--output debe ser un archivo .csv; no se sobrescriben perfiles YAML.")
    return path


def export_packets_csv(packets: Iterable[RealisticPacket], output) -> int:
    """Escribe CSV UTF-8 con cabecera estable y devuelve la cantidad de filas.

    Crea carpetas de salida si faltan y reemplaza un CSV existente. Valida los
    registros antes de abrir el archivo. Separador coma y saltos LF explícitos
    para exportaciones reproducibles; csv se encarga de escapar texto.
    """
    path = _csv_path(output)
    records = packets_to_records(packets)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def format_summary(summary: Mapping[str, RealisticMetrics]) -> str:
    """Tabla de P1–P6 y TOTAL; porcentajes heredados de Metrics, sin recalcular."""
    headers = ("Posición", "Enviados", "Recibidos", "Perdidos", "PDR %", "Pérdida %",
               "RSSI prom", "RSSI mín", "RSSI máx", "SNR prom", "SNR mín", "SNR máx")
    rows = []
    for position in (*POSITIONS, "TOTAL"):
        metric = summary[position]
        numbers = (metric.pdr_percent, metric.loss_percent, metric.rssi_mean_dbm,
                   metric.rssi_min_dbm, metric.rssi_max_dbm,
                   metric.snr_mean_db, metric.snr_min_db, metric.snr_max_db)
        rows.append((position, str(metric.sent), str(metric.received), str(metric.lost),
                     *("N/A" if value is None else f"{value:.2f}" for value in numbers)))
    widths = [max(len(row[index]) for row in [headers, *rows]) for index in range(len(headers))]
    lines = [
        f"Escenario: {SCENARIO}",
        "Escenario nominal de referencia con parámetros realistas de propagación, previo a calibración de campo.",
        "No implica reproducción exacta del sitio. RSSI en dBm; SNR en dB.",
    ]
    for index, row in enumerate([headers, *rows]):
        lines.append(" | ".join(value.ljust(widths[i]) if i == 0 else value.rjust(widths[i])
                                for i, value in enumerate(row)))
        if index == 0:
            lines.append("-+-".join("-" * width for width in widths))
    pending = summary["TOTAL"].incomplete_excess_loss_packets
    if pending:
        lines.append(f"Pérdidas adicionales pendientes de evaluar en {pending} paquetes; balance incompleto.")
    return "\n".join(lines)


def _seed(value: str) -> int:
    seed = int(value)
    if seed < 0:
        raise argparse.ArgumentTypeError("--seed debe ser un entero no negativo.")
    return seed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Ejecuta y exporta el escenario realistic_nominal.")
    parser.add_argument("--start-time", required=True, type=datetime.fromisoformat,
                        help="Instante inicial ISO 8601; admite zona horaria.")
    parser.add_argument("--node-id", required=True, help="Identificador del único nodo físico.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG,
                        help="Perfil YAML (defecto: config/simulation_realistic.yaml).")
    parser.add_argument("--seed", type=_seed, default=None,
                        help="Semilla explícita; si se omite se usan las semillas del YAML.")
    parser.add_argument("--output", type=Path, help="CSV de paquetes; si se omite, solo muestra el resumen.")
    args = parser.parse_args(argv)
    try:
        if args.output is not None:
            _csv_path(args.output)
            if args.output.resolve() == args.config.resolve():
                raise ValueError("El archivo de salida no puede ser el perfil de entrada.")
        packets = run_realistic_simulation(
            start_time=args.start_time, node_id=args.node_id, config_path=args.config, seed=args.seed,
        )
        summary = summarize_realistic_simulation(packets)
        if args.output is not None:
            count = export_packets_csv(packets, args.output)
    except (OSError, ValueError, TypeError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    print(format_summary(summary))
    if args.output is not None:
        print(f"CSV: {args.output} ({count} registros)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
