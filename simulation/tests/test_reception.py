"""Valores controlados para probar lógica y aritmética; no son datos de hardware."""

from dataclasses import FrozenInstanceError

import pytest

from simulator.channel import get_position_channel
from simulator.lora_phy import LoRaConfig
from simulator.reception import (
    ReceptionResult,
    ReceptionThresholds,
    evaluate_reception,
    get_position_reception,
)


RECEPTION_INPUTS = {
    "rssi_dbm": -110.0,
    "snr_db": -5.0,
    "spreading_factor": 7,
    "receiver_sensitivity_dbm": -120.0,
    "snr_threshold_db": -7.5,
}
CHANNEL_INPUTS = {
    "sigma_db": 0.0,
    "noise_figure_db": 0.0,
    "tx_gain_dbi": 0.0,
    "rx_gain_dbi": 0.0,
    "extra_loss_db": 0.0,
    "seed": 42,
}
# Umbrales sintéticos para comprobar decisiones distintas con las seis geometrías.
TEST_TABLE = {7: ReceptionThresholds(-66.1, 56.9)}


@pytest.mark.parametrize(
    "rssi, snr, expected",
    [
        (-110, -5, True),       # Supera ambos umbrales.
        (-121, -5, False),      # Falla solo RSSI.
        (-110, -8, False),      # Falla solo SNR.
        (-121, -8, False),      # Fallan ambos.
        (-120, -7.5, True),     # Igualdad exacta con ambos umbrales.
        (-120, -5, True),       # Igualdad solo en RSSI.
        (-110, -7.5, True),     # Igualdad solo en SNR.
        (-120.000001, -5, False),
        (-110, -7.500001, False),
    ],
)
def test_reception_requires_both_inclusive_thresholds(rssi, snr, expected):
    result = evaluate_reception(**{**RECEPTION_INPUTS, "rssi_dbm": rssi, "snr_db": snr})
    assert isinstance(result, ReceptionResult)
    assert result.received is expected


def test_margins_and_preserved_inputs():
    result = evaluate_reception(**RECEPTION_INPUTS)
    assert result.rssi_margin_db == 10.0
    assert result.snr_margin_db == 2.5
    for field, value in RECEPTION_INPUTS.items():
        assert getattr(result, field) == value


def test_negative_margins():
    result = evaluate_reception(**{**RECEPTION_INPUTS, "rssi_dbm": -121, "snr_db": -8})
    assert result.rssi_margin_db == -1.0
    assert result.snr_margin_db == -0.5


def test_zero_margins():
    result = evaluate_reception(**{**RECEPTION_INPUTS, "rssi_dbm": -120, "snr_db": -7.5})
    assert result.rssi_margin_db == 0
    assert result.snr_margin_db == 0
    assert result.received is True


@pytest.mark.parametrize("sf", range(7, 13))
def test_accepts_sf7_through_sf12(sf):
    result = evaluate_reception(**{**RECEPTION_INPUTS, "spreading_factor": sf})
    assert result.spreading_factor == sf
    assert result.received is True


@pytest.mark.parametrize("sf", [-1, 0, 6, 13, 100])
def test_rejects_sf_outside_range(sf):
    with pytest.raises(ValueError, match="spreading_factor"):
        evaluate_reception(**{**RECEPTION_INPUTS, "spreading_factor": sf})


@pytest.mark.parametrize("sf", [True, False, 7.0, "7", None, float("nan"), float("inf")])
def test_rejects_invalid_sf_types(sf):
    with pytest.raises(TypeError, match="spreading_factor"):
        evaluate_reception(**{**RECEPTION_INPUTS, "spreading_factor": sf})


NUMERIC_FIELDS = ["rssi_dbm", "snr_db", "receiver_sensitivity_dbm", "snr_threshold_db"]


@pytest.mark.parametrize("field", NUMERIC_FIELDS)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_rejects_nonfinite_inputs(field, value):
    with pytest.raises(ValueError, match=field):
        evaluate_reception(**{**RECEPTION_INPUTS, field: value})


@pytest.mark.parametrize("field", NUMERIC_FIELDS)
@pytest.mark.parametrize("value", [True, False, "-110", None, 1 + 2j, []])
def test_rejects_invalid_numeric_types(field, value):
    with pytest.raises(TypeError, match=field):
        evaluate_reception(**{**RECEPTION_INPUTS, field: value})


@pytest.mark.parametrize("field", ["receiver_sensitivity_dbm", "snr_threshold_db"])
@pytest.mark.parametrize(
    "value, error",
    [(float("nan"), ValueError), (float("inf"), ValueError),
     (-float("inf"), ValueError), (True, TypeError), (None, TypeError), ("-120", TypeError)],
)
def test_threshold_configuration_is_validated(field, value, error):
    parameters = {"receiver_sensitivity_dbm": -120, "snr_threshold_db": -7.5, field: value}
    with pytest.raises(error, match=field):
        ReceptionThresholds(**parameters)


def test_results_cannot_be_changed_after_evaluation():
    result = evaluate_reception(**RECEPTION_INPUTS)
    with pytest.raises(FrozenInstanceError):
        result.received = False


@pytest.mark.parametrize("field", ["receiver_sensitivity_dbm", "snr_threshold_db"])
def test_thresholds_must_be_supplied_explicitly(field):
    parameters = dict(RECEPTION_INPUTS)
    del parameters[field]
    with pytest.raises(TypeError, match=field):
        evaluate_reception(**parameters)


def test_integration_with_six_positions_preserves_channel_data():
    channel_results = get_position_channel(**CHANNEL_INPUTS)
    results = get_position_reception(thresholds_by_sf=TEST_TABLE, **CHANNEL_INPUTS)
    assert [r.position_name for r in results] == ["P1", "P2", "P3", "P4", "P5", "P6"]
    assert [r.received for r in results] == [True, True, True, False, False, False]
    for result, channel in zip(results, channel_results):
        assert result.distance_m == channel.distance_m
        assert result.fspl_db == channel.fspl_db
        assert result.rssi_dbm == channel.rssi_dbm
        assert result.snr_db == channel.snr_db
        expected = evaluate_reception(
            rssi_dbm=channel.rssi_dbm,
            snr_db=channel.snr_db,
            spreading_factor=7,
            receiver_sensitivity_dbm=-66.1,
            snr_threshold_db=56.9,
        )
        assert result.rssi_margin_db == expected.rssi_margin_db
        assert result.snr_margin_db == expected.snr_margin_db
        assert result.received is expected.received


def test_same_channel_seed_reproduces_reception_results():
    parameters = {**CHANNEL_INPUTS, "sigma_db": 3.0}
    first = get_position_reception(thresholds_by_sf=TEST_TABLE, **parameters)
    second = get_position_reception(thresholds_by_sf=TEST_TABLE, **parameters)
    assert first == second
    channel_results = get_position_channel(**parameters)
    assert [r.rssi_dbm for r in first] == [c.rssi_dbm for c in channel_results]


@pytest.mark.parametrize("sf", range(7, 13))
def test_selects_individual_thresholds_for_each_sf(sf):
    # Tabla matemática deliberadamente variable; no representa un receptor.
    table = {key: ReceptionThresholds(-100.0 + key, 100.0 - key) for key in range(7, 13)}
    results = get_position_reception(
        thresholds_by_sf=table, lora_config=LoRaConfig(spreading_factor=sf), **CHANNEL_INPUTS
    )
    for result in results:
        assert result.spreading_factor == sf
        assert result.receiver_sensitivity_dbm == table[sf].receiver_sensitivity_dbm
        assert result.snr_threshold_db == table[sf].snr_threshold_db
        assert result.received is (
            result.rssi_dbm >= table[sf].receiver_sensitivity_dbm
            and result.snr_db >= table[sf].snr_threshold_db
        )


def test_integration_passes_frequency_bandwidth_and_power_to_channel():
    parameters = {
        **CHANNEL_INPUTS,
        "frequency_mhz": 1835.0,
        "lora_config": LoRaConfig(bandwidth_hz=250_000, tx_power_dbm=20),
    }
    results = get_position_reception(thresholds_by_sf=TEST_TABLE, **parameters)
    channels = get_position_channel(**parameters)
    for result, channel in zip(results, channels):
        assert result.fspl_db == channel.fspl_db
        assert result.rssi_dbm == channel.rssi_dbm
        assert result.snr_db == channel.snr_db


@pytest.mark.parametrize("table", [{}, {8: ReceptionThresholds(-120, -7.5)}])
def test_missing_sf_has_no_implicit_fallback(table):
    with pytest.raises(ValueError, match="SF7"):
        get_position_reception(thresholds_by_sf=table, **CHANNEL_INPUTS)


@pytest.mark.parametrize("table", [None, [], "table", True])
def test_rejects_invalid_table_types(table):
    with pytest.raises(TypeError, match="thresholds_by_sf"):
        get_position_reception(thresholds_by_sf=table, **CHANNEL_INPUTS)


@pytest.mark.parametrize(
    "sf, error", [(6, ValueError), (13, ValueError), ("7", TypeError), (True, TypeError)]
)
def test_rejects_invalid_sf_table_keys(sf, error):
    with pytest.raises(error, match="spreading_factor"):
        get_position_reception(
            thresholds_by_sf={sf: ReceptionThresholds(-120, -7.5)}, **CHANNEL_INPUTS
        )


@pytest.mark.parametrize("thresholds", [None, {}, (-120, -7.5), "pending"])
def test_rejects_invalid_table_values(thresholds):
    with pytest.raises(TypeError, match="ReceptionThresholds"):
        get_position_reception(thresholds_by_sf={7: thresholds}, **CHANNEL_INPUTS)


@pytest.mark.parametrize("config", [True, {}, "LoRaConfig"])
def test_rejects_invalid_lora_config(config):
    with pytest.raises(TypeError, match="lora_config"):
        get_position_reception(
            thresholds_by_sf=TEST_TABLE, lora_config=config, **CHANNEL_INPUTS
        )

