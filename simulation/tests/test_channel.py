"""Pruebas matemáticas; los valores de sigma y NF no calibran el entorno."""

import numpy as np
import pytest

from simulator.channel import (
    apply_shadowing,
    get_position_channel,
    sample_shadowing_db,
    snr_db,
    thermal_noise_dbm,
)
from simulator.geometry import get_distances
from simulator.lora_phy import LoRaConfig
from simulator.propagation import get_position_propagation, received_power_dbm


# Valores de prueba explícitos, sin dependencia de config/simulation.yaml.
CHANNEL_INPUTS = {
    "sigma_db": 3.0,
    "noise_figure_db": 0.0,
    "tx_gain_dbi": 2.0,
    "rx_gain_dbi": 3.0,
    "extra_loss_db": 1.5,
    "seed": 42,
}


@pytest.mark.parametrize("power", [-123.456789, -66.0, 0.0, 14.0])
def test_zero_sigma_preserves_exact_deterministic_power(power):
    assert apply_shadowing(power, sigma_db=0, seed=42) == power
    np.testing.assert_array_equal(sample_shadowing_db(0, size=6), np.zeros(6))


def test_same_seed_reproduces_shadowing_and_rssi():
    first = sample_shadowing_db(3.0, size=100, seed=42)
    second = sample_shadowing_db(3.0, size=100, seed=42)
    np.testing.assert_array_equal(first, second)
    assert apply_shadowing(-66.0, 3.0, seed=42) == apply_shadowing(-66.0, 3.0, seed=42)
    assert apply_shadowing(-66.0, 3.0, seed=42) == -66.0 + first[0]


def test_different_seeds_can_produce_different_samples():
    first = sample_shadowing_db(3.0, size=100, seed=42)
    second = sample_shadowing_db(3.0, size=100, seed=43)
    assert not np.array_equal(first, second)


def test_shadowing_mean_and_standard_deviation_for_large_sample():
    sigma = 3.0
    samples = sample_shadowing_db(sigma, size=100_000, seed=2026)
    # Seis errores estándar de la media; semilla fija para evitar pruebas variables.
    assert abs(samples.mean()) < 6 * sigma / np.sqrt(samples.size)
    assert samples.std() == pytest.approx(sigma, abs=0.05)


def test_optional_seed():
    samples = sample_shadowing_db(3.0, size=6)
    assert samples.shape == (6,)
    assert np.isfinite(samples).all()


def test_known_thermal_noise():
    assert thermal_noise_dbm(125_000, 0) == pytest.approx(-123.03, rel=0, abs=0.01)


def test_noise_figure_and_bandwidth_are_configurable():
    baseline = thermal_noise_dbm(125_000, 0)
    assert thermal_noise_dbm(125_000, 5) == pytest.approx(baseline + 5)
    assert thermal_noise_dbm(250_000, 0) - baseline == pytest.approx(3.01029995664)


@pytest.mark.parametrize(
    "rssi, noise, expected", [(-100, -123, 23), (-130, -123, -7), (-123, -123, 0)]
)
def test_known_snr(rssi, noise, expected):
    assert snr_db(rssi, noise) == expected


def test_integration_with_all_six_positions():
    results = get_position_channel(**CHANNEL_INPUTS)
    propagation = get_position_propagation()
    distances = get_distances()
    config = LoRaConfig()
    samples = np.random.default_rng(42).normal(0, 3.0, size=6)
    assert [r.position_name for r in results] == list(distances)
    for result, p, sample in zip(results, propagation, samples):
        assert result.distance_m == distances[result.position_name]
        assert result.frequency_mhz == p.frequency_mhz
        assert result.fspl_db == p.fspl_db
        power = received_power_dbm(
            propagation_loss_db=p.fspl_db,
            tx_gain_dbi=2, rx_gain_dbi=3, extra_loss_db=1.5,
            tx_power_dbm=config.tx_power_dbm,
        )
        assert result.deterministic_power_dbm == power
        assert result.shadowing_db == sample
        assert result.rssi_dbm == power + sample
        assert result.noise_dbm == thermal_noise_dbm(config.bandwidth_hz, 0)
        assert result.snr_db == result.rssi_dbm - result.noise_dbm


def test_integration_reproducibility_and_separate_draws():
    first = get_position_channel(**CHANNEL_INPUTS)
    assert first == get_position_channel(**CHANNEL_INPUTS)
    second = get_position_channel(**{**CHANNEL_INPUTS, "seed": 43})
    assert [r.shadowing_db for r in first] != [r.shadowing_db for r in second]
    assert len({r.shadowing_db for r in first}) == 6


def test_integration_with_zero_sigma():
    results = get_position_channel(**{**CHANNEL_INPUTS, "sigma_db": 0})
    assert all(r.shadowing_db == 0 for r in results)
    assert all(r.rssi_dbm == r.deterministic_power_dbm for r in results)


def test_integration_reuses_configurable_lora_bandwidth_and_power():
    baseline = get_position_channel(**{**CHANNEL_INPUTS, "sigma_db": 0})
    changed = get_position_channel(
        **{**CHANNEL_INPUTS, "sigma_db": 0, "noise_figure_db": 5},
        lora_config=LoRaConfig(bandwidth_hz=250_000, tx_power_dbm=20),
    )
    for before, after in zip(baseline, changed):
        assert after.deterministic_power_dbm == pytest.approx(
            before.deterministic_power_dbm + 6
        )
        assert after.noise_dbm == pytest.approx(before.noise_dbm + 5 + 3.01029995664)


def test_integration_frequency_is_configurable():
    results = get_position_channel(**CHANNEL_INPUTS, frequency_mhz=1835.0)
    for result, expected in zip(results, get_position_propagation(1835.0)):
        assert result.frequency_mhz == 1835.0
        assert result.fspl_db == expected.fspl_db


@pytest.mark.parametrize("bandwidth", [0, -1, -125_000])
def test_rejects_nonpositive_bandwidth(bandwidth):
    with pytest.raises(ValueError, match="bandwidth_hz"):
        thermal_noise_dbm(bandwidth, 0)


@pytest.mark.parametrize("sigma", [-0.1, -3])
def test_rejects_negative_sigma(sigma):
    with pytest.raises(ValueError, match="sigma_db"):
        sample_shadowing_db(sigma)
    with pytest.raises(ValueError, match="sigma_db"):
        apply_shadowing(-66, sigma)
    with pytest.raises(ValueError, match="sigma_db"):
        get_position_channel(**{**CHANNEL_INPUTS, "sigma_db": sigma})


# Cada argumento numérico público se comprueba sin depender del YAML.
NUMERIC_CASES = [
    ("sigma_db", lambda value: sample_shadowing_db(value)),
    ("sigma_db", lambda value: apply_shadowing(-66, value)),
    ("deterministic_power_dbm", lambda value: apply_shadowing(value, 3)),
    ("bandwidth_hz", lambda value: thermal_noise_dbm(value, 0)),
    ("noise_figure_db", lambda value: thermal_noise_dbm(125_000, value)),
    ("rssi_dbm", lambda value: snr_db(value, -123)),
    ("noise_dbm", lambda value: snr_db(-100, value)),
]


@pytest.mark.parametrize("field, operation", NUMERIC_CASES)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_rejects_nonfinite_numbers(field, operation, value):
    with pytest.raises(ValueError, match=field):
        operation(value)


@pytest.mark.parametrize("field, operation", NUMERIC_CASES)
@pytest.mark.parametrize("value", [True, False, "3", None, 1 + 2j, []])
def test_rejects_invalid_numeric_types(field, operation, value):
    with pytest.raises(TypeError, match=field):
        operation(value)


@pytest.mark.parametrize(
    "field",
    ["sigma_db", "noise_figure_db", "tx_gain_dbi", "rx_gain_dbi",
     "extra_loss_db", "frequency_mhz"],
)
@pytest.mark.parametrize(
    "value, error",
    [(float("nan"), ValueError), (float("inf"), ValueError),
     (-float("inf"), ValueError), (True, TypeError), ("3", TypeError), (None, TypeError)],
)
def test_integration_rejects_invalid_parameters(field, value, error):
    with pytest.raises(error, match=field):
        get_position_channel(**{**CHANNEL_INPUTS, field: value})


@pytest.mark.parametrize("seed", [True, 1.5, "42", float("nan"), float("inf"), []])
def test_rejects_invalid_seed_types(seed):
    with pytest.raises(TypeError, match="seed"):
        sample_shadowing_db(3, seed=seed)


def test_rejects_negative_seed():
    with pytest.raises(ValueError, match="seed"):
        sample_shadowing_db(0, seed=-1)


@pytest.mark.parametrize("size", [0, -1])
def test_rejects_nonpositive_sample_size(size):
    with pytest.raises(ValueError, match="size"):
        sample_shadowing_db(3, size=size)


@pytest.mark.parametrize("size", [True, 1.5, "6", None])
def test_rejects_invalid_sample_size_types(size):
    with pytest.raises(TypeError, match="size"):
        sample_shadowing_db(3, size=size)


@pytest.mark.parametrize("config", [True, {}, "LoRaConfig"])
def test_rejects_invalid_lora_config(config):
    with pytest.raises(TypeError, match="lora_config"):
        get_position_channel(**CHANNEL_INPUTS, lora_config=config)

