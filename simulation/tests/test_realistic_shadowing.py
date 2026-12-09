"""Parámetros controlados para pruebas, no calibraciones de la parcela."""

from collections import Counter
from dataclasses import replace
from math import sqrt
from pathlib import Path

import numpy as np
import pytest
import yaml

from simulator.geometry import POSITIONS
from simulator.realistic_shadowing import (
    RealisticShadowingConfig,
    generate_realistic_shadowing,
    sample_temporal_shadowing_db,
)


@pytest.fixture
def config():
    return RealisticShadowingConfig(2.0, 1.5, 0.7, random_seed=42)


def test_counts_position_order_and_local_sequence(config):
    samples = generate_realistic_shadowing(config)
    assert len(samples) == 576
    assert Counter(s.position for s in samples) == {p: 96 for p in POSITIONS}
    assert [s.position for s in samples] == [p for p in POSITIONS for _ in range(96)]
    assert [s.position_sequence for s in samples] == list(range(1, 97)) * 6


def test_spatial_constant_once_per_position_and_total_sum(config):
    samples = generate_realistic_shadowing(config)
    spatial = {}
    for position in POSITIONS:
        values = {s.spatial_shadowing_db for s in samples if s.position == position}
        assert len(values) == 1
        spatial[position] = values.pop()
    assert spatial["P1"] != spatial["P2"]
    assert all(s.total_shadowing_db == s.spatial_shadowing_db + s.temporal_shadowing_db
               for s in samples)


def test_main_seed_reproduces_exact_results(config):
    samples = generate_realistic_shadowing(config)
    assert samples == generate_realistic_shadowing(config)
    assert samples != generate_realistic_shadowing(replace(config, random_seed=43))


@pytest.mark.parametrize("spatial, temporal", [(0, 1.5), (2, 0), (0, 0)])
def test_zero_sigmas(config, spatial, temporal):
    samples = generate_realistic_shadowing(replace(
        config, spatial_sigma_db=spatial, temporal_sigma_db=temporal,
    ))
    if spatial == 0:
        assert all(s.spatial_shadowing_db == 0.0 for s in samples)
    if temporal == 0:
        assert all(s.temporal_shadowing_db == 0.0 for s in samples)
    if spatial == temporal == 0:
        assert all(s.total_shadowing_db == 0.0 for s in samples)


def test_positions_restart_and_are_independent_of_series_length(config):
    short = generate_realistic_shadowing(config, samples_per_position=1)
    full = generate_realistic_shadowing(config)
    assert short == [full[index * 96] for index in range(6)]
    assert len({s.temporal_shadowing_db for s in short}) == 6
    # P2 arranca igual aunque P1 haya tenido 1 o 96 muestras: no es continuación.
    assert short[1] == full[96]


def test_changing_spatial_sigma_does_not_change_temporal_streams(config):
    first = generate_realistic_shadowing(config)
    second = generate_realistic_shadowing(replace(config, spatial_sigma_db=0))
    assert [s.temporal_shadowing_db for s in first] == [s.temporal_shadowing_db for s in second]


def test_changing_temporal_parameters_does_not_change_spatial_streams(config):
    first = generate_realistic_shadowing(config)
    second = generate_realistic_shadowing(replace(config, temporal_sigma_db=0, temporal_rho=0))
    assert [s.spatial_shadowing_db for s in first] == [s.spatial_shadowing_db for s in second]


def test_ar1_recursion_and_stationary_initial_sample():
    sigma, rho, size, seed = 2.0, 0.8, 100, 42
    epsilon = np.random.default_rng(seed).normal(0, sigma, size)
    result = sample_temporal_shadowing_db(sigma, rho, size=size, seed=seed)
    assert result[0] == epsilon[0]
    assert result[0] != 0
    for k in range(1, size):
        assert result[k] == pytest.approx(rho * result[k - 1] + sqrt(1 - rho**2) * epsilon[k])


def test_rho_zero_returns_independent_normal_samples():
    actual = sample_temporal_shadowing_db(2.0, 0, size=500, seed=42)
    expected = np.random.default_rng(42).normal(0, 2.0, 500)
    np.testing.assert_array_equal(actual, expected)


@pytest.mark.parametrize("rho", [0.0, 0.9])
def test_stationary_mean_standard_deviation_and_lag_correlation(rho):
    # Serie larga y semilla fija: tolerancias estadísticas holgadas y reproducibles.
    series = sample_temporal_shadowing_db(2.0, rho, size=100000, seed=1234)
    assert np.mean(series) == pytest.approx(0, abs=0.10)
    assert np.std(series) == pytest.approx(2.0, rel=0.05)
    assert np.corrcoef(series[:-1], series[1:])[0, 1] == pytest.approx(rho, abs=0.02)


def test_high_rho_has_stronger_adjacent_correlation():
    independent = sample_temporal_shadowing_db(2.0, 0, size=30000, seed=42)
    correlated = sample_temporal_shadowing_db(2.0, 0.95, size=30000, seed=42)
    corr_low = np.corrcoef(independent[:-1], independent[1:])[0, 1]
    corr_high = np.corrcoef(correlated[:-1], correlated[1:])[0, 1]
    assert abs(corr_low) < 0.05
    assert corr_high > 0.9
    assert corr_high > corr_low


def test_initial_samples_have_stationary_variance():
    initial = [sample_temporal_shadowing_db(2, 0.99, size=1, seed=seed)[0]
               for seed in range(3000)]
    assert np.mean(initial) == pytest.approx(0, abs=0.12)
    assert np.std(initial) == pytest.approx(2, rel=0.06)


def test_spatial_distribution_has_configured_sigma(config):
    values = [generate_realistic_shadowing(replace(config, random_seed=seed),
                                          samples_per_position=1)[0].spatial_shadowing_db
              for seed in range(2000)]
    assert np.mean(values) == pytest.approx(0, abs=0.15)
    assert np.std(values) == pytest.approx(config.spatial_sigma_db, rel=0.07)


def test_rho_just_below_one_and_zero_sigma():
    rho = np.nextafter(1.0, 0.0)
    assert np.isfinite(sample_temporal_shadowing_db(2, rho, seed=42)).all()
    np.testing.assert_array_equal(sample_temporal_shadowing_db(0, rho, seed=42), np.zeros(96))


@pytest.mark.parametrize("rho", [-0.01, 1, 1.01])
def test_rejects_out_of_range_rho(config, rho):
    with pytest.raises(ValueError, match="temporal_rho"):
        replace(config, temporal_rho=rho)
    with pytest.raises(ValueError, match="temporal_rho"):
        sample_temporal_shadowing_db(1, rho)


@pytest.mark.parametrize("field", ["spatial_sigma_db", "temporal_sigma_db"])
def test_rejects_negative_sigma(config, field):
    with pytest.raises(ValueError, match=field):
        replace(config, **{field: -1})
    with pytest.raises(ValueError):
        sample_temporal_shadowing_db(-1, 0)


@pytest.mark.parametrize("field", ["spatial_sigma_db", "temporal_sigma_db", "temporal_rho"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_rejects_nonfinite_parameters(config, field, value):
    with pytest.raises(ValueError, match=field):
        replace(config, **{field: value})
    if field != "spatial_sigma_db":
        params = dict(temporal_sigma_db=1, temporal_rho=0.5)
        params[field] = value
        with pytest.raises(ValueError, match=field):
            sample_temporal_shadowing_db(**params)


@pytest.mark.parametrize("field", ["spatial_sigma_db", "temporal_sigma_db", "temporal_rho"])
@pytest.mark.parametrize("value", [None, True, False, "1", 1j])
def test_rejects_invalid_parameter_types(config, field, value):
    with pytest.raises(TypeError, match=field):
        replace(config, **{field: value})
    if field != "spatial_sigma_db":
        params = dict(temporal_sigma_db=1, temporal_rho=0.5)
        params[field] = value
        with pytest.raises(TypeError, match=field):
            sample_temporal_shadowing_db(**params)


@pytest.mark.parametrize("seed, error", [(-1, ValueError), (True, TypeError),
                                         (1.5, TypeError), ("42", TypeError)])
def test_rejects_invalid_seed(config, seed, error):
    with pytest.raises(error):
        replace(config, random_seed=seed)
    with pytest.raises(error):
        sample_temporal_shadowing_db(1, 0, seed=seed)


@pytest.mark.parametrize("size, error", [(0, ValueError), (-1, ValueError),
                                         (True, TypeError), (1.5, TypeError), (None, TypeError)])
def test_rejects_invalid_sample_counts(config, size, error):
    with pytest.raises(error):
        generate_realistic_shadowing(config, samples_per_position=size)
    with pytest.raises(error):
        sample_temporal_shadowing_db(1, 0, size=size)


def test_requires_explicit_config():
    with pytest.raises(TypeError):
        RealisticShadowingConfig()
    with pytest.raises(TypeError):
        generate_realistic_shadowing(None)


def test_does_not_change_global_numpy_rng(config):
    before = np.random.get_state()
    generate_realistic_shadowing(config)
    sample_temporal_shadowing_db(1, 0.5, seed=42)
    after = np.random.get_state()
    assert before[0] == after[0]
    np.testing.assert_array_equal(before[1], after[1])
    assert before[2:] == after[2:]


def test_yaml_contains_initial_pre_field_shadowing_parameters():
    # 4.47 dB es una referencia bibliográfica inicial, no calibración de la parcela.
    # Antes de campo se asigna provisionalmente a la componente espacial; sigma
    # temporal cero no afirma que la variación temporal real sea inexistente.
    path = Path(__file__).resolve().parents[1] / "config" / "simulation_realistic.yaml"
    settings = yaml.safe_load(path.read_text(encoding="utf-8"))["realistic_shadowing"]
    assert settings == dict(model="spatial_temporal_ar1", sigma_total_reference_db=4.47,
                           spatial_sigma_db=4.47, temporal_sigma_db=0.0,
                           temporal_rho=0.0, random_seed=42)
    config = RealisticShadowingConfig(**{name: settings[name] for name in (
        "spatial_sigma_db", "temporal_sigma_db", "temporal_rho", "random_seed",
    )})
    assert config == RealisticShadowingConfig(4.47, 0.0, 0.0, random_seed=42)
