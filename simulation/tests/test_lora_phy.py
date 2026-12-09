"""Pruebas de configuración y duración de símbolo: BW en Hz, Ts en s y ms."""

from dataclasses import FrozenInstanceError

import pytest

from simulator.lora_phy import LoRaConfig, compare_symbol_durations, symbol_duration


EXPECTED_DURATION_MS = {
    7: 1.024,
    8: 2.048,
    9: 4.096,
    10: 8.192,
    11: 16.384,
    12: 32.768,
}


def test_initial_config():
    config = LoRaConfig()
    assert config.region == "AU915"
    assert config.bandwidth_hz == 125_000.0
    assert config.coding_rate == "4/5"
    assert config.spreading_factor == 7
    assert config.tx_power_dbm == 14.0


@pytest.mark.parametrize("sf, expected_ms", EXPECTED_DURATION_MS.items())
def test_symbol_duration_in_seconds_and_milliseconds(sf, expected_ms):
    duration = symbol_duration(LoRaConfig(spreading_factor=sf))
    assert duration.seconds == pytest.approx(expected_ms / 1000, rel=1e-12)
    assert duration.milliseconds == pytest.approx(expected_ms, rel=1e-12)


def test_compare_sf7_through_sf12():
    durations = compare_symbol_durations()
    assert list(durations) == [7, 8, 9, 10, 11, 12]
    assert {sf: d.milliseconds for sf, d in durations.items()} == pytest.approx(
        EXPECTED_DURATION_MS, rel=1e-12
    )
    for sf in range(7, 12):
        assert durations[sf + 1].seconds == pytest.approx(2 * durations[sf].seconds)


def test_bandwidth_is_in_hertz():
    # Al duplicar BW, la duración del símbolo se reduce a la mitad.
    duration = symbol_duration(LoRaConfig(spreading_factor=7, bandwidth_hz=250_000))
    assert duration.seconds == pytest.approx(0.000512)
    assert duration.milliseconds == pytest.approx(0.512)


@pytest.mark.parametrize("sf", [-1, 0, 6])
def test_rejects_sf_below_7(sf):
    with pytest.raises(ValueError, match="spreading_factor"):
        LoRaConfig(spreading_factor=sf)


@pytest.mark.parametrize("sf", [13, 14, 100])
def test_rejects_sf_above_12(sf):
    with pytest.raises(ValueError, match="spreading_factor"):
        LoRaConfig(spreading_factor=sf)


@pytest.mark.parametrize("sf", [True, False, 7.0, 7.5, "7", None, float("nan"), float("inf")])
def test_rejects_noninteger_sf(sf):
    with pytest.raises(TypeError, match="spreading_factor"):
        LoRaConfig(spreading_factor=sf)


@pytest.mark.parametrize("bandwidth_hz", [0, -1, -125_000])
def test_rejects_nonpositive_bandwidth(bandwidth_hz):
    with pytest.raises(ValueError, match="bandwidth_hz"):
        LoRaConfig(bandwidth_hz=bandwidth_hz)


@pytest.mark.parametrize("field", ["bandwidth_hz", "tx_power_dbm"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_rejects_nonfinite_parameters(field, value):
    with pytest.raises(ValueError, match=field):
        LoRaConfig(**{field: value})


@pytest.mark.parametrize("field", ["bandwidth_hz", "tx_power_dbm"])
@pytest.mark.parametrize("value", [True, False, "14", None, 1 + 2j, []])
def test_rejects_invalid_numeric_types(field, value):
    with pytest.raises(TypeError, match=field):
        LoRaConfig(**{field: value})


@pytest.mark.parametrize("power_dbm", [-10, 0, 14, 14.5, 100])
def test_accepts_finite_power_without_arbitrary_limits(power_dbm):
    # Verifica la escala dBm, sin afirmar que el valor sea admisible en hardware.
    config = LoRaConfig(tx_power_dbm=power_dbm)
    assert config.tx_power_dbm == power_dbm
    assert symbol_duration(config).milliseconds == pytest.approx(1.024)


@pytest.mark.parametrize("field", ["region", "coding_rate"])
@pytest.mark.parametrize("value", [None, 1, True])
def test_rejects_invalid_label_types(field, value):
    with pytest.raises(TypeError, match=field):
        LoRaConfig(**{field: value})


@pytest.mark.parametrize("field", ["region", "coding_rate"])
@pytest.mark.parametrize("value", ["", "   "])
def test_rejects_empty_labels(field, value):
    with pytest.raises(ValueError, match=field):
        LoRaConfig(**{field: value})


def test_config_cannot_be_mutated_after_validation():
    config = LoRaConfig()
    with pytest.raises(FrozenInstanceError):
        config.spreading_factor = 13
