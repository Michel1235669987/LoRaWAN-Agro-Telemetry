"""Log-distance determinista e integración; parámetros iniciales NO calibrados."""

from datetime import datetime
from math import log10
from pathlib import Path

import pytest
import yaml

from simulator.channel import get_position_channel, sample_shadowing_db
from simulator.geometry import get_distances
from simulator.propagation import (
    calculate_path_loss, fspl, get_position_propagation, log_distance_path_loss,
)
from simulator.reception import ReceptionThresholds, evaluate_reception, get_position_reception
from simulator.simulation import calculate_metrics, run_simulation, run_simulation_from_yaml
from telemetry.mqtt_publisher import serialize_packet
import json


CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "simulation.yaml"
CHANNEL = {
    "sigma_db": 4.47, "noise_figure_db": 6.0,
    "tx_gain_dbi": 0.0, "rx_gain_dbi": 0.0, "extra_loss_db": 0.0, "seed": 42,
}
THRESHOLDS = {7: ReceptionThresholds(-125.0, -7.5)}
START = datetime(2030, 1, 1)


@pytest.mark.parametrize("d0", [1.0, 5.0, 10.0])
@pytest.mark.parametrize("n", [2.0, 3.5, 4.0])
def test_reference_distance_matches_fspl_reference(d0, n):
    assert log_distance_path_loss(
        d0, reference_distance_m=d0, path_loss_exponent=n
    ) == fspl(d0)


def test_known_analytical_values():
    assert log_distance_path_loss(1000, 1000) == pytest.approx(137.44)
    assert log_distance_path_loss(1000, 1000, reference_distance_m=10) == pytest.approx(122.44)


def test_loss_increases_with_distance_and_by_ten_n_per_decade():
    losses = [log_distance_path_loss(d) for d in [1, 10, 100, 1000]]
    assert all(a < b for a, b in zip(losses, losses[1:]))
    assert [b - a for a, b in zip(losses, losses[1:])] == pytest.approx([35, 35, 35])


@pytest.mark.parametrize("d0", [1.0, 10.0])
@pytest.mark.parametrize("distance", [10.0, 100.0, 257.1878, 1000.0])
@pytest.mark.parametrize("frequency", [917.5, 1000.0])
def test_n_two_matches_fspl(distance, frequency, d0):
    assert log_distance_path_loss(
        distance, frequency, reference_distance_m=d0, path_loss_exponent=2
    ) == pytest.approx(fspl(distance, frequency), rel=0, abs=1e-12)


def test_n_three_point_five_exceeds_n_two_beyond_reference():
    assert log_distance_path_loss(100, path_loss_exponent=3.5) > log_distance_path_loss(
        100, path_loss_exponent=2
    )
    assert log_distance_path_loss(100, path_loss_exponent=3.5) - log_distance_path_loss(
        100, path_loss_exponent=2
    ) == pytest.approx(30)


def test_frequency_and_reference_distance_are_configurable():
    assert log_distance_path_loss(100, 1835) - log_distance_path_loss(100, 917.5) == pytest.approx(
        20 * log10(2)
    )
    assert log_distance_path_loss(100, reference_distance_m=10) == pytest.approx(
        fspl(10) + 35
    )


FIELDS = ["distance_m", "frequency_mhz", "reference_distance_m", "path_loss_exponent"]
VALID = {"distance_m": 100, "frequency_mhz": 917.5, "reference_distance_m": 1, "path_loss_exponent": 3.5}


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("value", [0, -1, float("nan"), float("inf"), -float("inf")])
def test_invalid_numeric_parameters(field, value):
    with pytest.raises(ValueError, match=field):
        log_distance_path_loss(**{**VALID, field: value})


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("value", [True, False, "3.5", None, 1 + 2j, []])
def test_invalid_parameter_types(field, value):
    with pytest.raises(TypeError, match=field):
        log_distance_path_loss(**{**VALID, field: value})


def test_no_extrapolation_below_reference():
    with pytest.raises(ValueError, match="reference_distance_m"):
        log_distance_path_loss(0.5, reference_distance_m=1)


@pytest.mark.parametrize("model", ["", "rayleigh", "unknown"])
def test_unknown_model_rejected(model):
    with pytest.raises(ValueError, match="path_loss_model"):
        calculate_path_loss(100, path_loss_model=model)


@pytest.mark.parametrize("model", [None, True, 1])
def test_invalid_model_type(model):
    with pytest.raises(TypeError, match="path_loss_model"):
        calculate_path_loss(100, path_loss_model=model)


def test_fspl_remains_default_and_selectable():
    assert calculate_path_loss(100) == fspl(100)
    assert calculate_path_loss(100, path_loss_model="fspl") == fspl(100)
    assert calculate_path_loss(100, path_loss_model="log_distance") == log_distance_path_loss(100)
    for row in get_position_propagation():
        assert row.path_loss_db == row.fspl_db
        assert row.path_loss_model == "fspl"


def test_integration_with_six_positions_keeps_baseline_separate():
    distances = get_distances()
    results = get_position_propagation(path_loss_model="log_distance")
    assert [r.position_name for r in results] == list(distances)
    assert results == get_position_propagation(path_loss_model="log_distance")
    for row in results:
        assert row.distance_m == distances[row.position_name]
        assert row.fspl_db == fspl(row.distance_m)
        assert row.path_loss_db == pytest.approx(fspl(1) + 35 * log10(row.distance_m))
        assert row.path_loss_db > row.fspl_db
        assert row.path_loss_model == "log_distance"


def test_channel_uses_selected_loss_and_shadowing_exactly_once():
    ideal = get_position_channel(**CHANNEL)
    changed = get_position_channel(**CHANNEL, path_loss_model="log_distance")
    samples = sample_shadowing_db(4.47, size=6, seed=42)
    assert changed == get_position_channel(**CHANNEL, path_loss_model="log_distance")
    for old, new, sample in zip(ideal, changed, samples):
        assert new.fspl_db == old.fspl_db
        assert new.shadowing_db == old.shadowing_db == sample
        assert new.deterministic_power_dbm == pytest.approx(14 - new.path_loss_db)
        assert new.rssi_dbm == new.deterministic_power_dbm + sample
        assert new.noise_dbm == old.noise_dbm
        assert new.snr_db == new.rssi_dbm - new.noise_dbm
        assert new.rssi_dbm < old.rssi_dbm


def test_reception_passes_model_and_configurable_reference():
    result = get_position_reception(
        **CHANNEL, thresholds_by_sf=THRESHOLDS,
        path_loss_model="log_distance", reference_distance_m=10, path_loss_exponent=3,
    )
    for row in result:
        assert row.path_loss_db == log_distance_path_loss(
            row.distance_m, reference_distance_m=10, path_loss_exponent=3
        )
        assert row.path_loss_model == "log_distance"
        expected = evaluate_reception(
            rssi_dbm=row.rssi_dbm, snr_db=row.snr_db, spreading_factor=7,
            receiver_sensitivity_dbm=-125, snr_threshold_db=-7.5,
        )
        assert row.received is expected.received


def test_full_simulation_selects_model_without_changing_random_draws():
    kwargs = dict(**CHANNEL, start_time=START, node_id="one-node", thresholds_by_sf=THRESHOLDS)
    baseline = run_simulation(**kwargs)
    changed = run_simulation(**kwargs, path_loss_model="log_distance")
    assert len(changed) == 576
    assert changed == run_simulation(**kwargs, path_loss_model="log_distance")
    expected_samples = sample_shadowing_db(4.47, size=576, seed=42)
    for old, new, sample in zip(baseline, changed, expected_samples):
        assert new.timestamp == old.timestamp and new.sequence == old.sequence
        assert new.shadowing_db == old.shadowing_db == sample
        assert new.fspl_db == old.fspl_db
        assert new.path_loss_db == log_distance_path_loss(new.distance_m)
        assert new.deterministic_power_dbm == pytest.approx(14 - new.path_loss_db)
        assert new.rssi_dbm == new.deterministic_power_dbm + sample
        assert new.received is (new.rssi_dbm >= -125 and new.snr_db >= -7.5)


def test_existing_json_serializer_preserves_model_metadata_without_mqtt_changes():
    packet = run_simulation(
        **CHANNEL, start_time=START, node_id="one-node", thresholds_by_sf=THRESHOLDS,
        path_loss_model="log_distance", duration_hours=1, interval_minutes=60,
    )[0]
    data = json.loads(serialize_packet(packet))
    assert data["path_loss_model"] == "log_distance"
    assert data["path_loss_db"] == packet.path_loss_db
    assert data["fspl_db"] == fspl(packet.distance_m)
    assert data["received"] is packet.received


def read_config():
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def write_config(tmp_path, config):
    path = tmp_path / "simulation.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return path


def test_saved_initial_parameters():
    config = read_config()
    assert config["radio"] == {
        "region": "AU915", "bandwidth_hz": 125000, "coding_rate": "4/5",
        "spreading_factor": 7, "tx_power_dbm": 14,
    }
    assert config["propagation"] == {
        "path_loss_model": "log_distance", "frequency_mhz": 917.5,
        "reference_distance_m": 1, "path_loss_exponent": 3.5,
    }
    assert config["channel"] == {
        "shadowing_sigma_db": 4.47, "noise_figure_db": 6, "random_seed": None,
    }
    assert config["reception"] == {"receiver_sensitivity_dbm": -125, "snr_threshold_db": -7.5}
    assert config["link_budget"] == {"tx_gain_dbi": 0, "rx_gain_dbi": 0, "extra_loss_db": 0}


def test_yaml_reproducible_scenario_matches_explicit_api():
    kwargs = dict(start_time=START, node_id="one-node", seed=42)
    actual = run_simulation_from_yaml(**kwargs, config_path=CONFIG_PATH)
    expected = run_simulation(
        start_time=START, node_id="one-node", **CHANNEL, thresholds_by_sf=THRESHOLDS,
        path_loss_model="log_distance",
    )
    assert actual == expected
    assert actual == run_simulation_from_yaml(**kwargs, config_path=CONFIG_PATH)


def test_yaml_can_select_fspl_and_supplies_seed(tmp_path):
    config = read_config()
    config["propagation"]["path_loss_model"] = "fspl"
    config["channel"]["random_seed"] = 42
    path = write_config(tmp_path, config)
    actual = run_simulation_from_yaml(start_time=START, node_id="one-node", config_path=path)
    expected = run_simulation(start_time=START, node_id="one-node", **CHANNEL, thresholds_by_sf=THRESHOLDS)
    assert actual == expected


def test_explicit_seed_overrides_yaml_seed(tmp_path):
    config = read_config()
    config["channel"]["random_seed"] = 99
    path = write_config(tmp_path, config)
    actual = run_simulation_from_yaml(start_time=START, node_id="one-node", config_path=path, seed=42)
    assert actual == run_simulation_from_yaml(start_time=START, node_id="one-node", config_path=CONFIG_PATH, seed=42)


def test_no_forced_reception_or_loss_target(tmp_path):
    config = read_config()
    config["reception"]["receiver_sensitivity_dbm"] = 100
    path = write_config(tmp_path, config)
    packets = run_simulation_from_yaml(start_time=START, node_id="one-node", config_path=path, seed=42)
    assert all(not packet.received for packet in packets)
    assert calculate_metrics(packets).loss_percent == 100


@pytest.mark.parametrize("section", ["radio", "propagation", "channel", "reception", "link_budget"])
def test_yaml_missing_section_does_not_silently_fall_back(tmp_path, section):
    config = read_config()
    del config[section]
    path = write_config(tmp_path, config)
    with pytest.raises(ValueError, match=section):
        run_simulation_from_yaml(start_time=START, node_id="one-node", config_path=path)


def test_yaml_typo_is_not_ignored(tmp_path):
    config = read_config()
    config["propagation"]["exponent_typo"] = 3
    path = write_config(tmp_path, config)
    with pytest.raises(ValueError, match="propagation"):
        run_simulation_from_yaml(start_time=START, node_id="one-node", config_path=path)


@pytest.mark.parametrize("value", [float("nan"), -1, "3.5", None])
def test_yaml_invalid_exponent_reaches_validation(tmp_path, value):
    config = read_config()
    config["propagation"]["path_loss_exponent"] = value
    path = write_config(tmp_path, config)
    with pytest.raises((ValueError, TypeError), match="path_loss_exponent"):
        run_simulation_from_yaml(start_time=START, node_id="one-node", config_path=path)

