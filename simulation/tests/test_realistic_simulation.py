"""Integración matemática realista con datos controlados, no calibrados en campo."""

from collections import Counter
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from math import log10, sqrt
from statistics import fmean
from unittest.mock import Mock

import numpy as np
import pytest
import yaml

from simulator import realistic_simulation as module
from simulator.au915 import get_uplink_channels
from simulator.environment import Obstacle, analyze_path
from simulator.excess_loss import VegetationParameters, calculate_obstacle_excess_loss
from simulator.geometry import get_distances
from simulator.realistic_simulation import (
    RealisticPacket, calculate_realistic_metrics, load_realistic_profile,
    run_realistic_simulation, summarize_realistic_simulation,
)
from simulator.simulation import Packet, meets_loss_target


START = datetime(2030, 1, 1, 8, 30, tzinfo=timezone(timedelta(hours=-5)))
EXPLICIT = dict(node_height_m=1, gateway_height_m=6, spatial_sigma_db=2,
                temporal_sigma_db=1.5, temporal_rho=0.7,
                receiver_sensitivity_dbm=-103, snr_threshold_db=-7.5,
                tx_gain_dbi=0, rx_gain_dbi=0, extra_loss_db=0)


@pytest.fixture
def profile():
    config = load_realistic_profile()
    config["geometry"].update(node_height_m=1, gateway_height_m=6)
    config["realistic_shadowing"].update(spatial_sigma_db=2, temporal_sigma_db=1.5, temporal_rho=0.7)
    config["reception"] = dict(receiver_sensitivity_dbm=-103, snr_threshold_db=-7.5)
    config["link_budget"] = dict(tx_gain_dbi=0, rx_gain_dbi=0, extra_loss_db=0)
    return config


@pytest.fixture
def run_profile(tmp_path):
    def run(config, **kwargs):
        path = tmp_path / "simulation_realistic.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")
        options = dict(start_time=START, node_id="unico-nodo", config_path=path)
        options.update(kwargs)
        return run_realistic_simulation(**options)
    return run


@pytest.fixture(scope="module")
def packets():
    return run_realistic_simulation(start_time=START, node_id="unico-nodo", seed=42, **EXPLICIT)


def obstacle(kind="wall", name="Control", height=10, **kwargs):
    return dict(name=name, obstacle_type=kind, distance_from_node_m=50,
                height_m=height, **kwargs)


def test_exact_counts_single_node_and_sequential_positions(packets):
    assert len(packets) == 576
    assert Counter(p.position for p in packets) == {f"P{i}": 96 for i in range(1, 7)}
    assert {p.node_id for p in packets} == {"unico-nodo"}
    assert [p.position for p in packets] == [f"P{i}" for i in range(1, 7) for _ in range(96)]
    assert [p.sequence for p in packets] == list(range(1, 577))
    assert [p.position_sequence for p in packets] == list(range(1, 97)) * 6
    assert isinstance(packets[0], RealisticPacket)
    assert not isinstance(packets[0], Packet)


def test_timestamps_are_fifteen_minutes_and_six_days(packets):
    assert packets[0].timestamp == START
    assert all(b.timestamp - a.timestamp == timedelta(minutes=15) for a, b in zip(packets, packets[1:]))
    for index in range(6):
        assert packets[index * 96].timestamp == START + timedelta(days=index)
        assert packets[index * 96 + 95].timestamp == START + timedelta(days=index, hours=23, minutes=45)
    assert all(p.timestamp.tzinfo == START.tzinfo for p in packets)


def test_actual_frequencies_and_bw_match_enabled_au915_channels(packets):
    channels = {c.channel_index: c for c in get_uplink_channels()}
    assert {p.channel_index for p in packets} == set(channels)
    for packet in packets:
        assert packet.frequency_mhz == channels[packet.channel_index].frequency_mhz
        assert packet.bandwidth_hz == channels[packet.channel_index].bandwidth_hz == 125000
        assert packet.frequency_mhz != 917.5  # No se usa la frecuencia representativa del ideal.


def test_full_power_noise_snr_and_reception_equations(packets):
    horizontal = get_distances()
    for p in packets:
        assert p.horizontal_distance_m == horizontal[p.position]
        expected_distance = sqrt(horizontal[p.position]**2 + 25)
        assert p.distance_3d_m == pytest.approx(expected_distance)
        assert p.distance_3d_m >= p.horizontal_distance_m
        assert p.path_loss_model == "log_distance"
        # Oráculo matemático independiente del ejecutor; parámetros del perfil inicial.
        expected_pl = 32.44 + 20 * log10(0.001) + 20 * log10(p.frequency_mhz) + 35 * log10(expected_distance)
        assert p.path_loss_db == pytest.approx(expected_pl)
        assert p.total_shadowing_db == p.spatial_shadowing_db + p.temporal_shadowing_db
        assert p.excess_loss_db == 0
        assert p.excess_loss_complete
        assert p.excess_loss_results == ()
        assert p.deterministic_power_dbm == pytest.approx(14 - expected_pl)
        assert p.rssi_dbm == pytest.approx(14 - expected_pl + p.total_shadowing_db)
        assert p.noise_dbm == pytest.approx(-174 + 10 * log10(125000) + 6)
        assert p.snr_db == pytest.approx(p.rssi_dbm - p.noise_dbm)
        assert p.received == (p.rssi_dbm >= p.receiver_sensitivity_dbm and p.snr_db >= p.snr_threshold_db)
        assert p.rssi_margin_db == p.rssi_dbm - p.receiver_sensitivity_dbm
        assert p.snr_margin_db == p.snr_db - p.snr_threshold_db


def test_shadowing_spatial_constant_temporal_changes_by_position(packets):
    for index in range(6):
        group = packets[index * 96:(index + 1) * 96]
        assert len({p.spatial_shadowing_db for p in group}) == 1
        assert len({p.temporal_shadowing_db for p in group}) > 1
    assert packets[0].spatial_shadowing_db != packets[96].spatial_shadowing_db


def test_reproducible_packets_and_different_seeds(packets):
    same = run_realistic_simulation(start_time=START, node_id="unico-nodo", seed=42, **EXPLICIT)
    other = run_realistic_simulation(start_time=START, node_id="unico-nodo", seed=43, **EXPLICIT)
    assert packets == same
    assert packets != other
    assert [p.channel_index for p in packets] != [p.channel_index for p in other]
    assert [p.total_shadowing_db for p in packets] != [p.total_shadowing_db for p in other]


def test_yaml_master_seed_is_reproducible(profile, run_profile):
    assert run_profile(profile) == run_profile(profile)


def test_explicit_seed_overrides_both_yaml_seeds(profile, run_profile):
    first = run_profile(profile, seed=42)
    profile["realistic_shadowing"]["random_seed"] = 999
    profile["au915"]["random_seed"] = 111
    assert first == run_profile(profile, seed=42)


def test_changing_selection_does_not_change_shadowing(profile, run_profile):
    first = run_profile(profile)
    profile["au915"].update(enabled_channels=[8, 15], selection_mode="round_robin")
    second = run_profile(profile)
    assert [p.channel_index for p in second] == [8, 15] * 288
    assert [p.total_shadowing_db for p in first] == [p.total_shadowing_db for p in second]
    assert all(p.frequency_mhz in (916.8, 918.2) for p in second)


def test_yaml_physical_values_are_used_without_scientific_fallbacks(profile, run_profile):
    profile["radio"].update(spreading_factor=8, tx_power_dbm=10)
    profile["propagation"].update(path_loss_exponent=2.7, reference_distance_m=10)
    profile["channel"]["noise_figure_db"] = 3
    profile["link_budget"].update(tx_gain_dbi=2, rx_gain_dbi=3, extra_loss_db=1)
    p = run_profile(profile)[0]
    expected = 32.44 + 20 * log10(0.01) + 20 * log10(p.frequency_mhz) + 27 * log10(p.distance_3d_m / 10)
    assert p.path_loss_db == pytest.approx(expected)
    assert p.spreading_factor == 8
    assert p.tx_power_dbm == 10
    assert p.noise_dbm == pytest.approx(-174 + 10 * log10(125000) + 3)
    assert p.rssi_dbm == pytest.approx(10 + 2 + 3 - expected - 1 + p.total_shadowing_db)


def test_wall_excess_uses_current_channel_and_changes_only_its_position(profile, run_profile):
    baseline = run_profile(profile)
    profile["environment"]["positions"]["P1"]["obstacles"] = [obstacle()]
    changed = run_profile(profile)
    assert changed[96:] == baseline[96:]
    for original, p in zip(baseline[:96], changed[:96]):
        analysis, = analyze_path(total_distance_m=p.horizontal_distance_m,
            frequency_hz=p.frequency_mhz * 1e6, node_height_m=1, gateway_height_m=6,
            obstacles=[Obstacle(**obstacle())])
        loss = calculate_obstacle_excess_loss(analysis)
        assert p.excess_loss_results == (loss,)
        assert p.excess_loss_db == loss.total_excess_loss_db
        assert p.rssi_dbm == pytest.approx(original.rssi_dbm - p.excess_loss_db)
        assert p.channel_index == original.channel_index
        assert p.total_shadowing_db == original.total_shadowing_db
    assert len({p.excess_loss_db for p in changed[:96]}) > 1


def test_missing_vegetation_parameters_do_not_create_loss(profile, run_profile):
    baseline = run_profile(profile)
    profile["environment"]["positions"]["P1"]["obstacles"] = [obstacle("vegetation", vegetation_depth_m=10)]
    changed = run_profile(profile)
    assert [p.rssi_dbm for p in changed] == [p.rssi_dbm for p in baseline]
    assert all(p.excess_loss_db == 0 for p in changed)
    assert all(not p.excess_loss_complete for p in changed[:96])
    assert all(p.excess_loss_results[0].status == "not_configured" for p in changed[:96])
    assert all(p.excess_loss_results[0].total_excess_loss_db is None for p in changed[:96])
    assert summarize_realistic_simulation(changed)["TOTAL"].incomplete_excess_loss_packets == 96


def test_vegetation_requires_depth_even_with_global_coefficients(profile, run_profile):
    profile["excess_loss"]["vegetation"].update(gamma_db_per_m=0.5, max_attenuation_db=10)
    profile["environment"]["positions"]["P1"]["obstacles"] = [obstacle("vegetation")]
    p = run_profile(profile)[0]
    assert not p.excess_loss_complete
    assert p.excess_loss_db == 0


def test_explicit_vegetation_uses_only_p833(profile, run_profile):
    profile["environment"]["positions"]["P1"]["obstacles"] = [obstacle("vegetation",
        vegetation_depth_m=20, vegetation_gamma_db_per_m=0.5, vegetation_max_attenuation_db=10)]
    p = run_profile(profile)[0]
    expected = calculate_obstacle_excess_loss(
        analyze_path(total_distance_m=p.horizontal_distance_m, frequency_hz=p.frequency_mhz * 1e6,
            node_height_m=1, gateway_height_m=6, obstacles=[Obstacle(**obstacle("vegetation"))])[0],
        vegetation=VegetationParameters(20, 0.5, 10))
    assert p.excess_loss_complete
    assert p.excess_loss_db == expected.total_excess_loss_db
    assert p.excess_loss_results[0].diffraction_loss_db == 0


def test_disabled_obstacle_and_disabled_model_produce_no_applied_loss(profile, run_profile):
    profile["environment"]["positions"]["P1"]["obstacles"] = [obstacle(enabled=False)]
    assert all(p.excess_loss_db == 0 for p in run_profile(profile))
    profile["environment"]["positions"]["P1"]["obstacles"][0]["enabled"] = True
    profile["excess_loss"]["diffraction"]["enabled"] = False
    assert all(p.excess_loss_db == 0 for p in run_profile(profile))


def test_multiple_losses_require_explicit_combination(profile, run_profile):
    profile["environment"]["positions"]["P1"]["obstacles"] = [
        obstacle(name="Borde"), obstacle("vegetation", name="Cobertura", vegetation_depth_m=20,
            vegetation_gamma_db_per_m=0.5, vegetation_max_attenuation_db=10),
    ]
    with pytest.raises(ValueError, match="combine_excess_losses"):
        run_profile(profile)
    p = run_profile(profile, combine_excess_losses=True)[0]
    assert p.excess_loss_db == sum(loss.total_excess_loss_db for loss in p.excess_loss_results)


def test_reception_is_delegated_for_all_576_packets(profile, run_profile, monkeypatch):
    evaluator = Mock(wraps=module.evaluate_reception)
    monkeypatch.setattr(module, "evaluate_reception", evaluator)
    packets = run_profile(profile)
    assert evaluator.call_count == 576
    assert all(p.received == (p.rssi_margin_db >= 0 and p.snr_margin_db >= 0) for p in packets)


def test_all_lost_or_all_received_without_forcing_pdr(profile, run_profile):
    profile["reception"].update(receiver_sensitivity_dbm=100, snr_threshold_db=100)
    lost = summarize_realistic_simulation(run_profile(profile))["TOTAL"]
    assert lost.loss_percent == 100
    assert not meets_loss_target(lost.loss_percent)
    profile["reception"].update(receiver_sensitivity_dbm=-1000, snr_threshold_db=-1000)
    received = summarize_realistic_simulation(run_profile(profile))["TOTAL"]
    assert received.pdr_percent == 100
    assert meets_loss_target(received.loss_percent)


def test_metrics_each_position_and_total(packets):
    summary = summarize_realistic_simulation(iter(packets))
    assert list(summary) == [f"P{i}" for i in range(1, 7)] + ["TOTAL"]
    for name, metrics in summary.items():
        group = packets if name == "TOTAL" else [p for p in packets if p.position == name]
        assert metrics.sent == len(group)
        assert metrics.received == sum(p.received for p in group)
        assert metrics.lost == sum(not p.received for p in group)
        assert metrics.sent == metrics.received + metrics.lost
        assert metrics.pdr_percent == pytest.approx(metrics.received / metrics.sent * 100)
        assert metrics.loss_percent == pytest.approx(metrics.lost / metrics.sent * 100)
        assert metrics.pdr_percent + metrics.loss_percent == pytest.approx(100)
        assert metrics.rssi_mean_dbm == pytest.approx(fmean(p.rssi_dbm for p in group))
        assert metrics.rssi_min_dbm == min(p.rssi_dbm for p in group)
        assert metrics.rssi_max_dbm == max(p.rssi_dbm for p in group)
        assert metrics.snr_mean_db == pytest.approx(fmean(p.snr_db for p in group))
        assert metrics.snr_min_db == min(p.snr_db for p in group)
        assert metrics.snr_max_db == max(p.snr_db for p in group)
    assert summary["TOTAL"].sent == 576


def test_controlled_metrics_include_lost_messages(packets):
    items = [replace(packets[0], rssi_dbm=-110, snr_db=-10, received=False),
             replace(packets[1], rssi_dbm=-100, snr_db=0, received=True)]
    metrics = calculate_realistic_metrics(iter(items))
    assert (metrics.sent, metrics.received, metrics.lost) == (2, 1, 1)
    assert metrics.pdr_percent == metrics.loss_percent == 50
    assert (metrics.rssi_mean_dbm, metrics.rssi_min_dbm, metrics.rssi_max_dbm) == (-105, -110, -100)
    assert (metrics.snr_mean_db, metrics.snr_min_db, metrics.snr_max_db) == (-5, -10, 0)


def test_empty_metrics_are_not_invented():
    summary = summarize_realistic_simulation([])
    for metrics in summary.values():
        assert metrics.sent == metrics.received == metrics.lost == 0
        assert metrics.pdr_percent is metrics.loss_percent is None
        assert metrics.rssi_mean_dbm is metrics.rssi_min_dbm is metrics.rssi_max_dbm is None
        assert metrics.snr_mean_db is metrics.snr_min_db is metrics.snr_max_db is None


# Valores distintos de la fixture profile, exclusivamente para probar prioridad.
# Los overrides cero también deben prevalecer sobre un YAML con valores no nulos.
REQUIRED_REALISTIC_PARAMETERS = [
    ("geometry", "node_height_m", 0.0),
    ("geometry", "gateway_height_m", 0.0),
    ("realistic_shadowing", "spatial_sigma_db", 0.0),
    ("realistic_shadowing", "temporal_sigma_db", 0.0),
    ("realistic_shadowing", "temporal_rho", 0.0),
    ("reception", "receiver_sensitivity_dbm", -120.0),
    ("reception", "snr_threshold_db", -10.0),
    ("link_budget", "tx_gain_dbi", 2.0),
    ("link_budget", "rx_gain_dbi", 3.0),
    ("link_budget", "extra_loss_db", 1.0),
]


def test_real_profile_runs_using_yaml_without_scientific_overrides():
    settings = load_realistic_profile()
    options = dict(start_time=START, node_id="test")
    actual = run_realistic_simulation(**options)
    assert len(actual) == 576
    configured = {field: settings[section][field]
                  for section, field, _ in REQUIRED_REALISTIC_PARAMETERS}
    # Omitir argumentos o pasar None debe recuperar los valores del YAML.
    assert actual == run_realistic_simulation(**options, **configured)
    assert actual == run_realistic_simulation(**options, **dict.fromkeys(configured))
    for packet in actual:
        for field in ("node_height_m", "gateway_height_m", "receiver_sensitivity_dbm",
                      "snr_threshold_db", "tx_gain_dbi", "rx_gain_dbi", "extra_loss_db"):
            assert getattr(packet, field) == configured[field]
        assert packet.temporal_shadowing_db == 0.0


@pytest.mark.parametrize("section, field, override", REQUIRED_REALISTIC_PARAMETERS)
def test_explicit_override_takes_priority_over_yaml(profile, run_profile, section, field, override):
    baseline = run_profile(profile)
    assert profile[section][field] != override
    actual = run_profile(profile, **{field: override})
    expected_profile = deepcopy(profile)
    expected_profile[section][field] = override
    # Mismo resultado que poner el valor efectivo en un YAML temporal sin override.
    assert actual == run_profile(expected_profile)
    assert actual != baseline


@pytest.mark.parametrize("section, field, override", REQUIRED_REALISTIC_PARAMETERS)
@pytest.mark.parametrize("missing_state", ["null", "absent"])
def test_required_parameter_missing_from_yaml_and_override(
    profile, run_profile, section, field, override, missing_state,
):
    expected_profile = deepcopy(profile)
    expected_profile[section][field] = override
    # Solo se modifica la copia que run_profile escribe en tmp_path.
    if missing_state == "null":
        profile[section][field] = None
    else:
        del profile[section][field]
    with pytest.raises(ValueError, match=field):
        run_profile(profile)
    with pytest.raises(ValueError, match=field):
        run_profile(profile, **{field: None})
    # Un override válido también permite completar un campo ausente/null del YAML.
    assert run_profile(profile, **{field: override}) == run_profile(expected_profile)


@pytest.mark.parametrize("field", ["node_height_m", "gateway_height_m", "spatial_sigma_db",
    "temporal_sigma_db", "temporal_rho", "receiver_sensitivity_dbm", "snr_threshold_db",
    "tx_gain_dbi", "rx_gain_dbi", "extra_loss_db"])
@pytest.mark.parametrize("value, error", [(float("nan"), ValueError), (float("inf"), ValueError),
                                         (True, TypeError), ("1", TypeError)])
def test_rejects_nonfinite_and_invalid_scientific_overrides(field, value, error):
    overrides = dict(EXPLICIT, **{field: value})
    with pytest.raises(error):
        run_realistic_simulation(start_time=START, node_id="test", **overrides)


@pytest.mark.parametrize("section, field, value", [
    ("propagation", "model", "fspl"), ("propagation", "path_loss_exponent", 0),
    ("propagation", "reference_distance_m", -1), ("radio", "region", "EU868"),
    ("radio", "bandwidth_hz", 500000), ("au915", "enabled_channels", []),
    ("au915", "enabled_channels", [65]), ("au915", "selection_mode", "unknown"),
    ("channel", "noise_figure_db", float("nan")), ("realistic_shadowing", "temporal_rho", 1),
    ("realistic_shadowing", "spatial_sigma_db", -1),
])
def test_rejects_invalid_yaml_parameters(profile, run_profile, section, field, value):
    profile[section][field] = value
    with pytest.raises(ValueError):
        run_profile(profile)


@pytest.mark.parametrize("seed, error", [(-1, ValueError), (True, TypeError), ("42", TypeError)])
def test_rejects_invalid_seed(profile, run_profile, seed, error):
    with pytest.raises(error):
        run_profile(profile, seed=seed)


@pytest.mark.parametrize("changes, error", [({"node_id": " "}, ValueError),
    ({"node_id": None}, TypeError), ({"start_time": "2030-01-01"}, TypeError),
    ({"start_time": datetime.max}, ValueError), ({"combine_excess_losses": 1}, TypeError)])
def test_rejects_invalid_execution_arguments(profile, run_profile, changes, error):
    with pytest.raises(error):
        run_profile(profile, **changes)


def test_invalid_profile_root_and_sections(tmp_path):
    path = tmp_path / "invalid.yaml"
    for document in ("[]", "profile: ideal", "profile: realistic"):
        path.write_text(document, encoding="utf-8")
        with pytest.raises(ValueError):
            load_realistic_profile(path)


def test_unknown_and_duplicate_obstacles_are_rejected(profile, run_profile):
    profile["environment"]["positions"]["P7"] = {"obstacles": []}
    with pytest.raises(ValueError):
        run_profile(profile)
    del profile["environment"]["positions"]["P7"]
    profile["environment"]["positions"]["P1"]["obstacles"] = [obstacle(), obstacle()]
    with pytest.raises(ValueError, match="duplicado"):
        run_profile(profile)


def test_metrics_reject_invalid_data(packets):
    with pytest.raises(TypeError):
        calculate_realistic_metrics([None])
    with pytest.raises(TypeError):
        calculate_realistic_metrics([replace(packets[0], received=1)])
    with pytest.raises(ValueError):
        calculate_realistic_metrics([replace(packets[0], rssi_dbm=float("nan"))])
    with pytest.raises(ValueError):
        summarize_realistic_simulation([replace(packets[0], position="P7")])


def test_does_not_mutate_configuration_or_global_rng(profile, run_profile):
    before_config = deepcopy(profile)
    before_rng = np.random.get_state()
    run_profile(profile)
    after_rng = np.random.get_state()
    assert profile == before_config
    assert before_rng[0] == after_rng[0]
    np.testing.assert_array_equal(before_rng[1], after_rng[1])
    assert before_rng[2:] == after_rng[2:]
