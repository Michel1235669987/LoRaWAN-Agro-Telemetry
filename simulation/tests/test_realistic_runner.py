"""Pruebas de presentación/exportación; no alteran parámetros ni perfiles reales."""

from collections import Counter
import csv
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from simulator import realistic_runner as runner
from simulator.excess_loss import ExcessLossResult
from simulator.realistic_simulation import (
    DEFAULT_PROFILE_PATH, run_realistic_simulation, summarize_realistic_simulation,
)

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2026, 10, 18)
NODE = "NODE-REALISTIC-01"
REQUIRED_FIELDS = (
    "scenario", "node_id", "position", "sequence", "position_sequence", "timestamp",
    "horizontal_distance_m", "distance_3d_m", "channel_index", "frequency_mhz",
    "bandwidth_hz", "spreading_factor", "tx_power_dbm", "path_loss_db",
    "spatial_shadowing_db", "temporal_shadowing_db", "total_shadowing_db",
    "excess_loss_db", "rssi_dbm", "noise_dbm", "snr_db",
    "receiver_sensitivity_dbm", "snr_threshold_db", "received",
)


@pytest.fixture(scope="module")
def packets():
    # Sin override de semilla: respeta exactamente el escenario nominal del YAML.
    return run_realistic_simulation(start_time=START, node_id=NODE)


def cli_args(*extra):
    return ["--start-time", START.isoformat(), "--node-id", NODE,
            "--config", str(DEFAULT_PROFILE_PATH), *map(str, extra)]


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


def test_records_have_nominal_scenario_and_exact_position_counts(packets):
    records = runner.packets_to_records(packets)
    assert len(records) == 576
    assert {row["scenario"] for row in records} == {"realistic_nominal"}
    assert Counter(row["position"] for row in records) == {f"P{i}": 96 for i in range(1, 7)}
    assert {row["node_id"] for row in records} == {NODE}
    assert [row["sequence"] for row in records] == list(range(1, 577))
    assert [row["position_sequence"] for row in records] == list(range(1, 97)) * 6


def test_record_values_match_every_original_packet_without_rounding(packets):
    records = runner.packets_to_records(packets)
    for packet, record in zip(packets, records):
        for field in runner.CSV_FIELDS:
            if field == "scenario":
                assert record[field] == "realistic_nominal"
            elif field == "timestamp":
                assert record[field] == packet.timestamp.isoformat()
            elif field == "pending_excess_loss_obstacles":
                assert json.loads(record[field]) == []
            else:
                assert record[field] == getattr(packet, field)


def test_csv_headers_and_all_exported_values_match_packets(packets, tmp_path):
    output = tmp_path / "data" / "realistic_nominal.csv"
    assert runner.export_packets_csv(packets, output) == 576
    headers, rows = read_csv(output)
    assert headers == list(runner.CSV_FIELDS)
    assert len(headers) == len(set(headers))
    assert set(REQUIRED_FIELDS).issubset(headers)
    assert len(rows) == 576
    for packet, row in zip(packets, rows):
        assert row["scenario"] == "realistic_nominal"
        for field in headers:
            if field == "timestamp":
                assert datetime.fromisoformat(row[field]) == packet.timestamp
            elif field == "pending_excess_loss_obstacles":
                assert row[field] == "[]"
            elif field != "scenario":
                assert row[field] == str(getattr(packet, field))
        assert float(row["rssi_dbm"]) == packet.rssi_dbm
        assert float(row["snr_db"]) == packet.snr_db


def test_csv_preserves_unicode_escaping_timezone_and_lost_packets(packets, tmp_path):
    packet = replace(packets[0], node_id='nodo-á,"uno"\nsegunda línea', received=False,
                     timestamp=START.replace(tzinfo=timezone.utc))
    output = tmp_path / "special.csv"
    runner.export_packets_csv([packet], output)
    _, rows = read_csv(output)
    assert rows[0]["node_id"] == packet.node_id
    assert rows[0]["received"] == "False"
    assert rows[0]["timestamp"] == "2026-10-18T00:00:00+00:00"


def test_cli_same_configuration_and_seed_produce_identical_csv(tmp_path, capsys):
    first, second = tmp_path / "a.csv", tmp_path / "b.csv"
    assert runner.main(cli_args("--seed", 42, "--output", first)) == 0
    assert runner.main(cli_args("--seed", 42, "--output", second)) == 0
    assert first.read_bytes() == second.read_bytes()
    assert len(read_csv(first)[1]) == 576


def test_cli_default_config_and_yaml_seeds_preserve_nominal_run(packets, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    output = tmp_path / "nominal.csv"
    assert runner.main(["--start-time", START.isoformat(), "--node-id", NODE,
                        "--output", str(output)]) == 0
    expected = tmp_path / "direct.csv"
    runner.export_packets_csv(packets, expected)
    assert output.read_bytes() == expected.read_bytes()
    console = capsys.readouterr().out
    assert "realistic_nominal" in console
    assert "previo a calibración de campo" in console
    assert "No implica reproducción exacta del sitio" in console
    lines = [line.split("|")[0].strip() for line in console.splitlines() if "|" in line]
    assert lines[1:] == ["P1", "P2", "P3", "P4", "P5", "P6", "TOTAL"]
    assert "576 registros" in console


def test_cli_forwards_inputs_and_uses_existing_summary(packets, tmp_path, monkeypatch, capsys):
    simulate = Mock(return_value=packets)
    summarize = Mock(wraps=summarize_realistic_simulation)
    monkeypatch.setattr(runner, "run_realistic_simulation", simulate)
    monkeypatch.setattr(runner, "summarize_realistic_simulation", summarize)
    config = tmp_path / "custom.yaml"
    start = "2031-02-03T04:05:06-05:00"
    assert runner.main(["--start-time", start, "--node-id", "custom-node",
                        "--config", str(config), "--seed", "17"]) == 0
    simulate.assert_called_once_with(start_time=datetime.fromisoformat(start),
                                    node_id="custom-node", config_path=config, seed=17)
    summarize.assert_called_once_with(packets)


def test_cli_without_output_writes_no_files(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert runner.main(cli_args()) == 0
    assert list(tmp_path.iterdir()) == []


def test_runner_does_not_modify_existing_profiles_or_simulation_modules(tmp_path, capsys):
    paths = [ROOT / "config" / name for name in ("simulation.yaml", "simulation_realistic.yaml")]
    paths += [ROOT / "simulator" / name for name in (
        "simulation.py", "realistic_simulation.py", "propagation.py", "channel.py", "reception.py")]
    before = {path: path.read_bytes() for path in paths}
    runner.main(cli_args("--output", tmp_path / "nominal.csv"))
    assert {path: path.read_bytes() for path in paths} == before


def test_console_metrics_are_correct_and_do_not_force_a_pdr(packets):
    sample = [replace(packets[0], rssi_dbm=-110.0, snr_db=-10.0, received=False),
              replace(packets[1], rssi_dbm=-100.0, snr_db=0.0, received=True)]
    text = runner.format_summary(summarize_realistic_simulation(sample))
    rows = {parts[0]: parts for line in text.splitlines() if "|" in line
            for parts in [[part.strip() for part in line.split("|")]]}
    expected = ["2", "1", "1", "50.00", "50.00", "-105.00", "-110.00", "-100.00",
                "-5.00", "-10.00", "0.00"]
    assert rows["P1"][1:] == expected
    assert rows["TOTAL"][1:] == expected
    assert rows["P2"][1:] == ["0", "0", "0"] + ["N/A"] * 8


def test_pending_vegetation_is_identified_in_export_and_summary(packets):
    pending = ExcessLossResult("Cobertura", "vegetation", 0.0, None, "itu_r_p833", "not_configured")
    packet = replace(packets[0], excess_loss_results=(pending,), excess_loss_complete=False)
    record = runner.packets_to_records([packet])[0]
    assert record["excess_loss_complete"] is False
    assert json.loads(record["pending_excess_loss_obstacles"]) == ["Cobertura"]
    assert "balance incompleto" in runner.format_summary(summarize_realistic_simulation([packet]))


def test_module_entry_point_runs_against_real_profile(tmp_path):
    output = tmp_path / "entry.csv"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    result = subprocess.run([sys.executable, "-B", "-m", "simulator.realistic_runner",
                             *cli_args("--output", output)], cwd=ROOT, env=env,
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stderr
    assert "realistic_nominal" in result.stdout
    assert "TOTAL" in result.stdout
    assert len(read_csv(output)[1]) == 576


@pytest.mark.parametrize("option,value", [
    ("--seed", "-1"), ("--seed", "nan"), ("--seed", "1.5"),
    ("--start-time", "not-a-date"), ("--node-id", ""),
])
def test_cli_rejects_invalid_inputs(option, value, capsys):
    with pytest.raises(SystemExit) as exc:
        runner.main([*cli_args(), option, value])
    assert exc.value.code == 2


def test_cli_reports_missing_profile(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        runner.main([*cli_args(), "--config", str(tmp_path / "missing.yaml")])
    assert exc.value.code == 2


def test_output_cannot_overwrite_yaml(packets, tmp_path):
    path = tmp_path / "profile.yaml"
    path.write_text("profile: ideal\n", encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ValueError, match=".csv"):
        runner.export_packets_csv(packets, path)
    assert path.read_bytes() == before


def test_cli_cannot_overwrite_input_profile_even_if_named_csv(tmp_path, capsys):
    path = tmp_path / "profile.csv"
    path.write_bytes(DEFAULT_PROFILE_PATH.read_bytes())
    before = path.read_bytes()
    with pytest.raises(SystemExit) as exc:
        runner.main([*cli_args(), "--config", str(path), "--output", str(path)])
    assert exc.value.code == 2
    assert path.read_bytes() == before


def test_invalid_packet_does_not_truncate_existing_csv(tmp_path):
    path = tmp_path / "existing.csv"
    path.write_text("existing\n", encoding="utf-8")
    with pytest.raises(TypeError, match="RealisticPacket"):
        runner.export_packets_csv([object()], path)
    assert path.read_text(encoding="utf-8") == "existing\n"
