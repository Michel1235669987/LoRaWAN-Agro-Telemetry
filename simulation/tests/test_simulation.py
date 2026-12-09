"""Pruebas del experimento secuencial; parámetros de enlace y sensores sintéticos."""

from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from simulator.channel import get_position_channel, sample_shadowing_db
from simulator.lora_phy import LoRaConfig
from simulator.reception import ReceptionThresholds, evaluate_reception
from simulator.simulation import (
    Metrics,
    Packet,
    SyntheticSensorConfig,
    calculate_metrics,
    meets_loss_target,
    run_simulation,
    summarize_simulation,
)


# Fecha y umbrales de prueba; no son una fecha obligatoria ni datos de hardware.
START = datetime(2030, 1, 1, 8, 30)
INPUTS = {
    "start_time": START,
    "node_id": "test-node",
    "thresholds_by_sf": {7: ReceptionThresholds(-66.1, 56.9)},
    "sigma_db": 3.0,
    "noise_figure_db": 0.0,
    "tx_gain_dbi": 0.0,
    "rx_gain_dbi": 0.0,
    "extra_loss_db": 0.0,
    "seed": 42,
}
SENSORS = SyntheticSensorConfig((20.0, 60.0), (10.0, 35.0))


@pytest.fixture(scope="module")
def packets():
    return run_simulation(**INPUTS)


def test_exactly_96_per_position_and_576_total(packets):
    assert len(packets) == 576
    assert Counter(p.position for p in packets) == {f"P{i}": 96 for i in range(1, 7)}
    assert all(isinstance(p, Packet) for p in packets)


def test_positions_are_sequential_days_without_simultaneous_nodes(packets):
    assert [p.position for p in packets] == [f"P{i}" for i in range(1, 7) for _ in range(96)]
    assert len({p.timestamp for p in packets}) == 576
    for i in range(6):
        block = packets[i * 96:(i + 1) * 96]
        assert block[0].timestamp == START + timedelta(days=i)
        assert block[-1].timestamp == START + timedelta(days=i, hours=23, minutes=45)
        assert all(p.timestamp < START + timedelta(days=i + 1) for p in block)


def test_intervals_are_exactly_fifteen_minutes(packets):
    assert packets[0].timestamp == START
    assert all(
        later.timestamp - earlier.timestamp == timedelta(minutes=15)
        for earlier, later in zip(packets, packets[1:])
    )


def test_global_and_local_sequences_and_single_node(packets):
    assert [p.sequence for p in packets] == list(range(1, 577))
    assert [p.position_sequence for p in packets] == list(range(1, 97)) * 6
    assert {p.node_id for p in packets} == {"test-node"}


def test_start_time_and_node_are_configurable():
    start = datetime(2031, 7, 4, 3, 15, tzinfo=timezone(timedelta(hours=-5)))
    result = run_simulation(**{**INPUTS, "start_time": start, "node_id": "one-node"})
    assert result[0].timestamp == start
    assert result[96].timestamp == start + timedelta(hours=24)
    assert all(p.timestamp.tzinfo == start.tzinfo for p in result)
    assert {p.node_id for p in result} == {"one-node"}


def test_configurable_duration_and_interval():
    result = run_simulation(**INPUTS, duration_hours=1, interval_minutes=20)
    assert len(result) == 18
    assert [p.timestamp for p in result] == [
        START + timedelta(hours=day, minutes=minute)
        for day in range(6) for minute in (0, 20, 40)
    ]
    assert [p.position_sequence for p in result] == [1, 2, 3] * 6


def test_nondivisible_duration_uses_half_open_windows():
    result = run_simulation(**INPUTS, duration_hours=1, interval_minutes=40)
    assert len(result) == 12
    assert [p.timestamp for p in result] == [
        START + timedelta(hours=day, minutes=minute)
        for day in range(6) for minute in (0, 40)
    ]


def test_interval_longer_than_duration_generates_one_per_position():
    result = run_simulation(**INPUTS, duration_hours=1, interval_minutes=120)
    assert len(result) == 6
    assert [p.position_sequence for p in result] == [1] * 6


def test_same_seed_reproduces_full_simulation(packets):
    assert packets == run_simulation(**INPUTS)
    with_sensors = run_simulation(**INPUTS, sensor_config=SENSORS)
    assert with_sensors == run_simulation(**INPUTS, sensor_config=SENSORS)


def test_different_seed_changes_shadowing(packets):
    other = run_simulation(**{**INPUTS, "seed": 43})
    assert [p.shadowing_db for p in other] != [p.shadowing_db for p in packets]


def test_shadowing_varies_per_transmission_without_seed_restart(packets):
    expected = sample_shadowing_db(3, size=576, seed=42)
    assert [p.shadowing_db for p in packets] == expected.tolist()
    assert len({p.shadowing_db for p in packets[:96]}) > 1
    assert [p.shadowing_db for p in packets[:96]] != [
        p.shadowing_db for p in packets[96:192]
    ]


def test_each_packet_reuses_channel_and_reception_models(packets):
    baselines = {
        c.position_name: c for c in get_position_channel(
            sigma_db=0, noise_figure_db=0, tx_gain_dbi=0,
            rx_gain_dbi=0, extra_loss_db=0, seed=0,
        )
    }
    for packet in packets:
        baseline = baselines[packet.position]
        assert packet.distance_m == baseline.distance_m
        assert packet.fspl_db == baseline.fspl_db
        assert packet.deterministic_power_dbm == baseline.deterministic_power_dbm
        assert packet.noise_dbm == baseline.noise_dbm
        assert packet.rssi_dbm == baseline.rssi_dbm + packet.shadowing_db
        assert packet.snr_db == packet.rssi_dbm - packet.noise_dbm
        result = evaluate_reception(
            rssi_dbm=packet.rssi_dbm, snr_db=packet.snr_db,
            spreading_factor=packet.spreading_factor,
            receiver_sensitivity_dbm=packet.receiver_sensitivity_dbm,
            snr_threshold_db=packet.snr_threshold_db,
        )
        assert packet.received is result.received
        assert packet.rssi_margin_db == result.rssi_margin_db
        assert packet.snr_margin_db == result.snr_margin_db


def test_zero_sigma_and_custom_lora_configuration():
    config = LoRaConfig(spreading_factor=12, bandwidth_hz=250_000, tx_power_dbm=20)
    result = run_simulation(
        **{**INPUTS, "sigma_db": 0, "thresholds_by_sf": {12: ReceptionThresholds(-80, 0)}},
        lora_config=config, frequency_mhz=1835,
    )
    channel = get_position_channel(
        sigma_db=0, noise_figure_db=0, tx_gain_dbi=0, rx_gain_dbi=0,
        extra_loss_db=0, lora_config=config, frequency_mhz=1835, seed=0,
    )
    for i, baseline in enumerate(channel):
        for packet in result[i * 96:(i + 1) * 96]:
            assert packet.spreading_factor == 12
            assert packet.tx_power_dbm == 20
            assert packet.frequency_mhz == 1835
            assert packet.shadowing_db == 0
            assert packet.rssi_dbm == baseline.rssi_dbm
            assert packet.snr_db == baseline.snr_db


def test_sensors_are_optional_and_do_not_change_link_outcomes(packets):
    assert all(p.soil_moisture_percent is None and p.soil_temperature_c is None for p in packets)
    with_sensors = run_simulation(**INPUTS, sensor_config=SENSORS)
    for plain, synthetic in zip(packets, with_sensors):
        assert 20 <= synthetic.soil_moisture_percent <= 60
        assert 10 <= synthetic.soil_temperature_c <= 35
        assert replace(synthetic, soil_moisture_percent=None, soil_temperature_c=None) == plain


def test_sensor_ranges_can_produce_constant_software_test_data():
    result = run_simulation(
        **INPUTS, duration_hours=1, interval_minutes=60,
        sensor_config=SyntheticSensorConfig((40, 40), (25, 25)),
    )
    assert all(p.soil_moisture_percent == 40 and p.soil_temperature_c == 25 for p in result)


def test_known_pdr_and_loss(packets):
    controlled = [replace(packets[0], received=value) for value in (True, True, True, False)]
    metrics = calculate_metrics(controlled)
    assert metrics.sent == 4
    assert metrics.received == 3
    assert metrics.lost == 1
    assert metrics.pdr_percent == 75
    assert metrics.loss_percent == 25


def test_summary_per_position_and_total(packets):
    summary = summarize_simulation(iter(packets))
    assert list(summary) == ["P1", "P2", "P3", "P4", "P5", "P6", "TOTAL"]
    for name, metrics in summary.items():
        selected = packets if name == "TOTAL" else [p for p in packets if p.position == name]
        assert metrics == calculate_metrics(selected)
        assert metrics.sent == (576 if name == "TOTAL" else 96)
        assert metrics.received == sum(p.received for p in selected)
        assert metrics.lost == sum(not p.received for p in selected)
        assert metrics.sent == metrics.received + metrics.lost
        assert metrics.pdr_percent + metrics.loss_percent == pytest.approx(100)
    assert summary["TOTAL"].received == sum(summary[f"P{i}"].received for i in range(1, 7))


def test_deterministic_positions_have_expected_counts():
    result = run_simulation(**{**INPUTS, "sigma_db": 0})
    summary = summarize_simulation(result)
    for i in range(1, 7):
        assert summary[f"P{i}"].received == (96 if i <= 3 else 0)
    assert summary["TOTAL"] == Metrics(sent=576, received=288)
    assert summary["TOTAL"].pdr_percent == 50
    assert summary["TOTAL"].loss_percent == 50


def test_total_metrics_use_counts_not_mean_of_position_percentages(packets):
    controlled = [
        replace(packets[0], position="P1", received=True),
        *[replace(packets[0], position="P2", received=False) for _ in range(3)],
    ]
    summary = summarize_simulation(controlled)
    assert summary["P1"].pdr_percent == 100
    assert summary["P2"].pdr_percent == 0
    assert summary["TOTAL"].pdr_percent == 25


def test_empty_metrics_do_not_invent_percentages():
    metrics = calculate_metrics([])
    assert metrics == Metrics(sent=0, received=0)
    assert metrics.lost == 0
    assert metrics.pdr_percent is None and metrics.loss_percent is None
    assert all(item == metrics for item in summarize_simulation([]).values())


@pytest.mark.parametrize("loss, expected", [(0, True), (4.99, True), (5, False), (5.01, False), (100, False)])
def test_loss_target_is_strictly_less_than_five_percent(loss, expected):
    assert meets_loss_target(loss) is expected


def test_custom_loss_target():
    assert meets_loss_target(9, target_percent=10) is True
    assert meets_loss_target(10, target_percent=10) is False


def test_total_loss_is_preserved_without_artificial_success():
    result = run_simulation(
        **{**INPUTS, "thresholds_by_sf": {7: ReceptionThresholds(0, 100)}}
    )
    assert all(not p.received for p in result)
    metrics = calculate_metrics(result)
    assert metrics.loss_percent == 100
    assert meets_loss_target(metrics.loss_percent) is False
    assert calculate_metrics(result) == metrics


def test_total_reception_is_preserved_without_artificial_loss():
    result = run_simulation(
        **{**INPUTS, "sigma_db": 0, "thresholds_by_sf": {7: ReceptionThresholds(-200, -200)}}
    )
    assert all(p.received for p in result)
    assert calculate_metrics(result).pdr_percent == 100


@pytest.mark.parametrize("field", ["duration_hours", "interval_minutes"])
@pytest.mark.parametrize("value", [0, -1, -24])
def test_rejects_nonpositive_timing(field, value):
    with pytest.raises(ValueError, match=field):
        run_simulation(**{**INPUTS, field: value})


@pytest.mark.parametrize(
    "field", ["duration_hours", "interval_minutes", "sigma_db", "noise_figure_db",
              "tx_gain_dbi", "rx_gain_dbi", "extra_loss_db", "frequency_mhz"]
)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_rejects_nonfinite_parameters(field, value):
    with pytest.raises(ValueError, match=field):
        run_simulation(**{**INPUTS, field: value})


@pytest.mark.parametrize("field", ["duration_hours", "interval_minutes"])
@pytest.mark.parametrize("value", [True, False, "15", None, 1 + 2j])
def test_rejects_invalid_timing_types(field, value):
    with pytest.raises(TypeError, match=field):
        run_simulation(**{**INPUTS, field: value})


@pytest.mark.parametrize("field", ["duration_hours", "interval_minutes"])
def test_rejects_time_below_datetime_resolution(field):
    with pytest.raises(ValueError, match=field):
        run_simulation(**{**INPUTS, field: 1e-20})


@pytest.mark.parametrize("start", [None, "2030-01-01", 123])
def test_rejects_invalid_start_time(start):
    with pytest.raises(TypeError, match="start_time"):
        run_simulation(**{**INPUTS, "start_time": start})


@pytest.mark.parametrize("node, error", [("", ValueError), ("  ", ValueError), (1, TypeError), (None, TypeError)])
def test_rejects_invalid_node_id(node, error):
    with pytest.raises(error, match="node_id"):
        run_simulation(**{**INPUTS, "node_id": node})


@pytest.mark.parametrize(
    "seed, error", [(-1, ValueError), (True, TypeError), (1.5, TypeError),
                    (float("nan"), TypeError), (float("inf"), TypeError)]
)
def test_rejects_invalid_seed(seed, error):
    with pytest.raises(error, match="seed"):
        run_simulation(**{**INPUTS, "seed": seed})


def test_rejects_missing_thresholds():
    with pytest.raises(ValueError, match="SF7"):
        run_simulation(**{**INPUTS, "thresholds_by_sf": {}})


@pytest.mark.parametrize("config", [True, {}, "LoRaConfig"])
def test_rejects_invalid_lora_config(config):
    with pytest.raises(TypeError, match="lora_config"):
        run_simulation(**INPUTS, lora_config=config)


def test_rejects_invalid_sensor_config():
    with pytest.raises(TypeError, match="sensor_config"):
        run_simulation(**INPUTS, sensor_config={})


@pytest.mark.parametrize(
    "field, value, error",
    [
        ("moisture_range_percent", (-1, 40), ValueError),
        ("moisture_range_percent", (10, 101), ValueError),
        ("moisture_range_percent", (60, 20), ValueError),
        ("temperature_range_c", (35, 10), ValueError),
        ("temperature_range_c", (0, float("nan")), ValueError),
        ("temperature_range_c", (0, float("inf")), ValueError),
        ("moisture_range_percent", (-float("inf"), 40), ValueError),
        ("moisture_range_percent", (True, 40), TypeError),
        ("temperature_range_c", ("10", 35), TypeError),
        ("temperature_range_c", (10,), TypeError),
        ("temperature_range_c", None, TypeError),
    ],
)
def test_rejects_invalid_synthetic_sensor_ranges(field, value, error):
    values = {"moisture_range_percent": (20, 60), "temperature_range_c": (10, 35), field: value}
    with pytest.raises(error, match=field):
        SyntheticSensorConfig(**values)


@pytest.mark.parametrize("field", ["loss_percent", "target_percent"])
@pytest.mark.parametrize(
    "value, error",
    [(-1, ValueError), (101, ValueError), (float("nan"), ValueError),
     (float("inf"), ValueError), (True, TypeError), ("5", TypeError), (None, TypeError)],
)
def test_rejects_invalid_loss_criterion(field, value, error):
    values = {"loss_percent": 1, "target_percent": 5, field: value}
    with pytest.raises(error, match=field):
        meets_loss_target(**values)


def test_rejects_dates_outside_datetime_range():
    with pytest.raises(ValueError, match="datetime"):
        run_simulation(**{**INPUTS, "start_time": datetime.max})


def test_rejects_unknown_summary_position(packets):
    with pytest.raises(ValueError, match="Posición"):
        summarize_simulation([replace(packets[0], position="P7")])


def test_metrics_reject_invalid_reception_state(packets):
    with pytest.raises(TypeError, match="received"):
        calculate_metrics([replace(packets[0], received="False")])

