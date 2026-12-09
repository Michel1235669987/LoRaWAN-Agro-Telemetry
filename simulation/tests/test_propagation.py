"""Pruebas de FSPL ideal y balance de potencia; no modelan un enlace real."""

import pytest

from simulator.geometry import get_distances
from simulator.lora_phy import LoRaConfig
from simulator.propagation import fspl, get_position_propagation, received_power_dbm


EXPECTED_FSPL_DB = {
    "P1": 79.90,
    "P2": 79.88,
    "P3": 79.90,
    "P4": 80.31,
    "P5": 80.30,
    "P6": 80.31,
}

# Valores exclusivamente para comprobar la aritmética; no definen el diseño.
POWER_EXAMPLE = {
    "tx_power_dbm": 14.0,
    "tx_gain_dbi": 2.0,
    "rx_gain_dbi": 3.0,
    "propagation_loss_db": 80.0,
    "extra_loss_db": 1.5,
}


@pytest.mark.parametrize(
    "distance_m, frequency_mhz, expected_db",
    [(1000.0, 1000.0, 92.44), (100.0, 100.0, 52.44)],
)
def test_fspl_at_known_distances(distance_m, frequency_mhz, expected_db):
    assert fspl(distance_m, frequency_mhz) == pytest.approx(expected_db, abs=1e-10)


def test_initial_frequency():
    assert fspl(1000.0) == fspl(1000.0, frequency_mhz=917.5)


def test_all_positions_reuse_geometry_distances():
    results = get_position_propagation()
    distances = get_distances()
    assert [result.position_name for result in results] == list(EXPECTED_FSPL_DB)
    for result in results:
        assert result.distance_m == distances[result.position_name]
        assert result.frequency_mhz == 917.5
        assert result.fspl_db == pytest.approx(
            EXPECTED_FSPL_DB[result.position_name], rel=0, abs=0.05
        )


def test_frequency_is_configurable_for_every_position():
    initial = get_position_propagation()
    changed = get_position_propagation(frequency_mhz=1835.0)
    for before, after in zip(initial, changed):
        assert after.position_name == before.position_name
        assert after.distance_m == before.distance_m
        assert after.frequency_mhz == 1835.0
        # Duplicar la frecuencia aumenta FSPL aproximadamente 6.0206 dB.
        assert after.fspl_db - before.fspl_db == pytest.approx(6.020599913, abs=1e-9)


def test_doubling_distance_increases_fspl():
    assert fspl(2000.0) - fspl(1000.0) == pytest.approx(6.020599913, abs=1e-9)


def test_received_power_arithmetic():
    assert received_power_dbm(**POWER_EXAMPLE) == pytest.approx(-62.5)


def test_default_tx_power_reuses_initial_lora_config():
    assert LoRaConfig().tx_power_dbm == 14.0
    result = received_power_dbm(
        tx_gain_dbi=0, rx_gain_dbi=0, propagation_loss_db=80, extra_loss_db=0
    )
    assert result == pytest.approx(-66.0)


@pytest.mark.parametrize(
    "field, value, expected_dbm",
    [
        ("tx_power_dbm", 20.0, -56.5),
        ("tx_gain_dbi", -2.0, -66.5),
        ("rx_gain_dbi", 5.0, -60.5),
        ("extra_loss_db", 3.0, -64.0),
        ("propagation_loss_db", 90.0, -72.5),
    ],
)
def test_power_budget_parameters_are_configurable(field, value, expected_dbm):
    parameters = {**POWER_EXAMPLE, field: value}
    assert received_power_dbm(**parameters) == pytest.approx(expected_dbm)


def test_received_power_can_use_fspl_result():
    loss_db = fspl(distance_m=1000, frequency_mhz=1000)
    result = received_power_dbm(
        propagation_loss_db=loss_db, tx_gain_dbi=0, rx_gain_dbi=0, extra_loss_db=0
    )
    assert result == pytest.approx(-78.44)


@pytest.mark.parametrize("field", ["distance_m", "frequency_mhz"])
@pytest.mark.parametrize("value", [0, -1, -1000])
def test_rejects_nonpositive_fspl_inputs(field, value):
    parameters = {"distance_m": 1000.0, "frequency_mhz": 917.5, field: value}
    with pytest.raises(ValueError, match=field):
        fspl(**parameters)


@pytest.mark.parametrize("field", ["distance_m", "frequency_mhz"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_rejects_nonfinite_fspl_inputs(field, value):
    parameters = {"distance_m": 1000.0, "frequency_mhz": 917.5, field: value}
    with pytest.raises(ValueError, match=field):
        fspl(**parameters)


@pytest.mark.parametrize("field", ["distance_m", "frequency_mhz"])
@pytest.mark.parametrize("value", [True, False, "917.5", None, 1 + 2j, []])
def test_rejects_invalid_fspl_types(field, value):
    parameters = {"distance_m": 1000.0, "frequency_mhz": 917.5, field: value}
    with pytest.raises(TypeError, match=field):
        fspl(**parameters)


@pytest.mark.parametrize("field", list(POWER_EXAMPLE))
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_rejects_nonfinite_power_parameters(field, value):
    with pytest.raises(ValueError, match=field):
        received_power_dbm(**{**POWER_EXAMPLE, field: value})


@pytest.mark.parametrize("field", list(POWER_EXAMPLE))
@pytest.mark.parametrize("value", [True, False, "14", None, 1 + 2j, []])
def test_rejects_invalid_power_types(field, value):
    with pytest.raises(TypeError, match=field):
        received_power_dbm(**{**POWER_EXAMPLE, field: value})


@pytest.mark.parametrize("frequency_mhz", [0, -1, float("nan"), float("inf")])
def test_position_integration_rejects_invalid_frequency(frequency_mhz):
    with pytest.raises(ValueError, match="frequency_mhz"):
        get_position_propagation(frequency_mhz=frequency_mhz)


@pytest.mark.parametrize("frequency_mhz", [True, "917.5", None])
def test_position_integration_rejects_invalid_frequency_type(frequency_mhz):
    with pytest.raises(TypeError, match="frequency_mhz"):
        get_position_propagation(frequency_mhz=frequency_mhz)
