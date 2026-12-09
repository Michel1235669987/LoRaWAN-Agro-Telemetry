"""Sensibilidad controlada: reutiliza el modelo y nunca calibra contra un PDR deseado."""

from collections import Counter
import csv
from dataclasses import fields
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock, patch

import pytest
import yaml

from simulator import sensitivity_runner as runner
from simulator.realistic_simulation import (
    DEFAULT_PROFILE_PATH, RealisticPacket, load_realistic_profile,
    run_realistic_simulation, summarize_realistic_simulation,
)

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2026, 10, 18)
NODE = "NODE-SENSITIVITY-01"
LOSSES = (0, 5, 10, 15, 18, 20, 22, 25, 30)
REQUIRED_FIELDS = (
    "scenario", "extra_loss_db", "position", "sent", "received", "lost",
    "pdr_percent", "loss_percent", "rssi_mean_dbm", "rssi_min_dbm",
    "snr_mean_db", "snr_min_db", "meets_pdr_target",
)


def analyze(**overrides):
    args = dict(start_time=START, node_id=NODE, losses=LOSSES, seed=42)
    args.update(overrides)
    return runner.run_sensitivity_analysis(**args)


@pytest.fixture(scope="module")
def sweep():
    captured = {}
    def record(**kwargs):
        packets = run_realistic_simulation(**kwargs)
        captured[kwargs["extra_loss_db"]] = packets
        return packets
    with patch.object(runner, "run_realistic_simulation", side_effect=record) as simulate:
        with patch.object(runner, "summarize_realistic_simulation",
                          wraps=summarize_realistic_simulation) as summarize:
            rows = analyze()
    return rows, captured, simulate, summarize


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


def cli_args(*extra):
    return ["--start-time", START.isoformat(), "--node-id", NODE,
            "--losses", "0", "20", "30", *map(str, extra)]


def test_counts_and_scenario_for_every_loss_and_position(sweep):
    rows, packets, _, _ = sweep
    assert len(rows) == 7 * len(LOSSES)
    assert {row["scenario"] for row in rows} == {"sensitivity_analysis"}
    for loss in LOSSES:
        group = [row for row in rows if row["extra_loss_db"] == loss]
        assert [row["position"] for row in group] == ["P1", "P2", "P3", "P4", "P5", "P6", "TOTAL"]
        assert [row["sent"] for row in group] == [96] * 6 + [576]
        assert len(packets[loss]) == 576
        assert Counter(p.position for p in packets[loss]) == {f"P{i}": 96 for i in range(1, 7)}


def test_zero_db_reproduces_nominal_with_identical_explicit_seed(sweep):
    nominal = run_realistic_simulation(start_time=START, node_id=NODE, seed=42)
    assert sweep[1][0] == nominal


def test_zero_db_reproduces_nominal_using_unchanged_yaml_seeds():
    nominal = run_realistic_simulation(start_time=START, node_id=NODE)
    with patch.object(runner, "run_realistic_simulation", wraps=run_realistic_simulation) as simulate:
        rows = analyze(losses=[0], seed=None)
    simulate.assert_called_once_with(start_time=START, node_id=NODE,
                                     config_path=DEFAULT_PROFILE_PATH, seed=None, extra_loss_db=0.0)
    summary = summarize_realistic_simulation(nominal)
    for row in rows:
        metric = summary[row["position"]]
        assert row["received"] == metric.received
        assert row["rssi_min_dbm"] == metric.rssi_min_dbm
        assert row["snr_min_db"] == metric.snr_min_db


def test_only_extra_loss_argument_varies_and_existing_summarizer_is_used(sweep):
    _, packets, simulate, summarize = sweep
    assert simulate.call_count == summarize.call_count == len(LOSSES)
    for loss, call in zip(LOSSES, simulate.call_args_list):
        assert call.kwargs == dict(start_time=START, node_id=NODE,
                                   config_path=DEFAULT_PROFILE_PATH, seed=42, extra_loss_db=float(loss))
    for loss, call in zip(LOSSES, summarize.call_args_list):
        assert call.args == (packets[loss],)


def test_channels_shadowing_geometry_and_all_unaffected_packet_fields_are_identical(sweep):
    packets = sweep[1]
    affected = {"extra_loss_db", "deterministic_power_dbm", "rssi_dbm", "snr_db",
                "rssi_margin_db", "snr_margin_db", "received"}
    unchanged = [field.name for field in fields(RealisticPacket) if field.name not in affected]
    for loss in LOSSES[1:]:
        for baseline, stressed in zip(packets[0], packets[loss]):
            for name in unchanged:
                assert getattr(stressed, name) == getattr(baseline, name), name


def test_rssi_and_snr_decrease_by_exact_added_db_and_reception_cannot_improve(sweep):
    packets = sweep[1]
    for low, high in zip(LOSSES, LOSSES[1:]):
        for before, after in zip(packets[low], packets[high]):
            assert after.rssi_dbm <= before.rssi_dbm
            assert after.rssi_dbm == pytest.approx(before.rssi_dbm - (high - low), abs=1e-10)
            assert after.snr_db == pytest.approx(before.snr_db - (high - low), abs=1e-10)
            assert not after.received or before.received


def test_summary_matches_packet_counts_and_metrics_without_manipulating_pdr(sweep):
    rows, packets, _, _ = sweep
    for row in rows:
        all_packets = packets[row["extra_loss_db"]]
        selected = [p for p in all_packets if row["position"] == "TOTAL" or p.position == row["position"]]
        received = sum(p.received for p in selected)
        sent = len(selected)
        assert row["received"] == received
        assert row["lost"] == sent - received
        assert row["sent"] == row["received"] + row["lost"]
        assert row["pdr_percent"] == received / sent * 100
        assert row["loss_percent"] == (sent - received) / sent * 100
        assert row["pdr_percent"] + row["loss_percent"] == pytest.approx(100)
        assert row["meets_pdr_target"] is (row["pdr_percent"] > 95)
        assert row["rssi_mean_dbm"] == pytest.approx(sum(p.rssi_dbm for p in selected) / sent)
        assert row["rssi_min_dbm"] == min(p.rssi_dbm for p in selected)
        assert row["snr_mean_db"] == pytest.approx(sum(p.snr_db for p in selected) / sent)
        assert row["snr_min_db"] == min(p.snr_db for p in selected)
    # No se fuerza ni se exige un porcentaje de pérdida intermedio específico.


@pytest.mark.parametrize("pdr,expected", [(0, False), (94.999999, False), (95, False),
                                          (95.000001, True), (100, True), (None, False)])
def test_target_boundary_is_strict_and_not_rounded(pdr, expected):
    assert runner.meets_pdr_target(pdr) is expected


def test_same_seed_produces_same_summary_and_csv(sweep, tmp_path):
    second = analyze()
    assert second == sweep[0]
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    runner.export_summary_csv(sweep[0], a)
    runner.export_summary_csv(second, b)
    assert a.read_bytes() == b.read_bytes()


def test_csv_contains_all_headers_and_exact_summary_values(sweep, tmp_path):
    path = tmp_path / "data" / "sensitivity_analysis.csv"
    assert runner.export_summary_csv(sweep[0], path) == 63
    headers, exported = read_csv(path)
    assert headers == list(runner.CSV_FIELDS)
    assert set(REQUIRED_FIELDS).issubset(headers)
    assert len(headers) == len(set(headers))
    assert len(exported) == 63
    for row, source in zip(exported, sweep[0]):
        for name in headers:
            assert row[name] == str(source[name])


def test_analysis_and_export_preserve_profiles_and_nominal_csv(tmp_path):
    paths = [ROOT / "config" / "simulation_realistic.yaml", ROOT / "config" / "simulation.yaml",
             ROOT / "data" / "realistic_nominal.csv"]
    before = {path: path.read_bytes() if path.exists() else None for path in paths}
    runner.export_summary_csv(analyze(losses=[0, 30]), tmp_path / "sensitivity.csv")
    assert {path: path.read_bytes() if path.exists() else None for path in paths} == before


def test_export_refuses_to_overwrite_any_existing_file_including_nominal(sweep, tmp_path):
    nominal = tmp_path / "realistic_nominal.csv"
    nominal.write_text("scenario\nrealistic_nominal\n", encoding="utf-8")
    before = nominal.read_bytes()
    with pytest.raises(FileExistsError):
        runner.export_summary_csv(sweep[0], nominal)
    assert nominal.read_bytes() == before


def test_cli_runs_requested_sweep_with_module_entry_point(tmp_path):
    output = tmp_path / "sensitivity.csv"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    result = subprocess.run(
        [sys.executable, "-B", "-m", "simulator.sensitivity_runner", *cli_args(),
         "--seed", "42", "--losses", *map(str, LOSSES), "--output", str(output)],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "sensitivity_analysis" in result.stdout
    assert "NO representa pérdidas medidas" in result.stdout
    assert "TOTAL" in result.stdout
    assert len(read_csv(output)[1]) == 63


def test_cli_forwards_config_seed_start_node_and_losses(sweep, tmp_path, monkeypatch, capsys):
    simulate = Mock(return_value=sweep[0])
    monkeypatch.setattr(runner, "run_sensitivity_analysis", simulate)
    custom = tmp_path / "custom.yaml"
    assert runner.main(cli_args("--config", custom, "--seed", 17)) == 0
    simulate.assert_called_once_with(start_time=START, node_id=NODE, config_path=custom,
                                     seed=17, losses=[0.0, 20.0, 30.0])


def test_explicit_seed_controls_calibratable_temporal_shadowing_without_changing_obstacles(tmp_path):
    config = load_realistic_profile()
    config["realistic_shadowing"].update(random_seed=None, temporal_sigma_db=1.0, temporal_rho=0.7)
    config["au915"]["random_seed"] = None
    config["link_budget"]["extra_loss_db"] = 7.0
    config["environment"]["positions"]["P1"]["obstacles"] = [
        dict(name="Cobertura pendiente", obstacle_type="vegetation", distance_from_node_m=50,
             height_m=2, enabled=True, vegetation_depth_m=4)]
    path = tmp_path / "custom.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    before = path.read_bytes()
    rows = analyze(config_path=path, losses=[0, 10])
    assert rows == analyze(config_path=path, losses=[0, 10])
    assert path.read_bytes() == before
    for baseline, stressed in zip(rows[:7], rows[7:]):
        assert stressed["rssi_mean_dbm"] == pytest.approx(baseline["rssi_mean_dbm"] - 10)
        assert stressed["incomplete_excess_loss_packets"] == baseline["incomplete_excess_loss_packets"]
    assert rows[0]["incomplete_excess_loss_packets"] == 96
    direct = run_realistic_simulation(start_time=START, node_id=NODE, seed=42,
                                     config_path=path, extra_loss_db=0)
    assert rows[0]["rssi_min_dbm"] == summarize_realistic_simulation(direct)["P1"].rssi_min_dbm
    with pytest.raises(ValueError, match="--seed"):
        analyze(config_path=path, losses=[0, 10], seed=None)


@pytest.mark.parametrize("losses,error", [([], ValueError), ([-1], ValueError),
    ([float("nan")], ValueError), ([float("inf")], ValueError), ([float("-inf")], ValueError),
    ([True], TypeError), (["5"], TypeError), ([None], TypeError), ("5", TypeError)])
def test_invalid_losses_are_rejected_before_running_any_scenario(losses, error, monkeypatch):
    simulate = Mock()
    monkeypatch.setattr(runner, "run_realistic_simulation", simulate)
    with pytest.raises(error):
        analyze(losses=losses)
    simulate.assert_not_called()


@pytest.mark.parametrize("seed,error", [(-1, ValueError), (True, TypeError), (1.5, TypeError)])
def test_invalid_seed(seed, error):
    with pytest.raises(error):
        analyze(seed=seed)


@pytest.mark.parametrize("pdr,error", [(-1, ValueError), (101, ValueError),
    (float("nan"), ValueError), (float("inf"), ValueError), (True, TypeError), ("95", TypeError)])
def test_invalid_pdr(pdr, error):
    with pytest.raises(error):
        runner.meets_pdr_target(pdr)


@pytest.mark.parametrize("args", [["--losses", "-1"], ["--losses", "nan"],
                                  ["--losses", "inf"], ["--seed", "-1"]])
def test_cli_rejects_invalid_inputs(args, capsys):
    with pytest.raises(SystemExit) as exc:
        runner.main([*cli_args(), *args])
    assert exc.value.code == 2


def test_cli_cannot_overwrite_profile(tmp_path, capsys):
    path = tmp_path / "profile.yaml"
    path.write_bytes(DEFAULT_PROFILE_PATH.read_bytes())
    before = path.read_bytes()
    with pytest.raises(SystemExit) as exc:
        runner.main(cli_args("--output", path))
    assert exc.value.code == 2
    assert path.read_bytes() == before
