"""Parámetros matemáticos controlados, no valores finales del entorno."""

from dataclasses import replace
from math import exp, isfinite, log10, sqrt
from pathlib import Path

import pytest
import yaml

from simulator.environment import Obstacle, analyze_path, analyze_positions
from simulator.fresnel import SPEED_OF_LIGHT_M_S
from simulator.excess_loss import (
    VegetationParameters, calculate_obstacle_excess_loss, knife_edge_loss_db,
    knife_edge_parameter, vegetation_attenuation_db,
)


def geometry(kind="wall", height=5):
    result, = analyze_path(total_distance_m=100, frequency_hz=SPEED_OF_LIGHT_M_S,
                           node_height_m=5, gateway_height_m=5,
                           obstacles=[Obstacle("Prueba", kind, 50, height)])
    return result


def test_zero_depth_and_zero_gamma():
    assert vegetation_attenuation_db(0, 0.5, 10) == 0
    assert vegetation_attenuation_db(100, 0, 10) == 0


def test_known_vegetation_attenuation():
    assert vegetation_attenuation_db(20, 0.5, 10) == pytest.approx(10 * (1 - exp(-1)))


def test_vegetation_grows_and_saturates_at_am():
    losses = [vegetation_attenuation_db(d, 0.5, 10) for d in (0, 1, 10, 20, 100, 1000)]
    assert all(left < right for left, right in zip(losses, losses[1:]))
    assert all(0 <= loss <= 10 for loss in losses)
    assert losses[-1] == pytest.approx(10)


def test_vegetation_short_path_precision_and_large_finite_values():
    assert vegetation_attenuation_db(1e-12, 0.5, 10) == pytest.approx(5e-13, rel=1e-10, abs=0)
    assert vegetation_attenuation_db(1e308, 2, 1e308) == pytest.approx(1e308 * (1 - exp(-2)))


@pytest.mark.parametrize("field, value", [("depth_m", -1), ("gamma_db_per_m", -1),
                                          ("max_attenuation_db", 0), ("max_attenuation_db", -1)])
def test_rejects_invalid_vegetation_ranges(field, value):
    params = dict(depth_m=1, gamma_db_per_m=0.5, max_attenuation_db=10)
    params[field] = value
    with pytest.raises(ValueError, match=field):
        vegetation_attenuation_db(**params)
    with pytest.raises(ValueError, match=field):
        VegetationParameters(**params)


@pytest.mark.parametrize("field", ["depth_m", "gamma_db_per_m", "max_attenuation_db"])
@pytest.mark.parametrize("value, error", [(float("nan"), ValueError), (float("inf"), ValueError),
                                         (-float("inf"), ValueError), (True, TypeError),
                                         ("1", TypeError), (1j, TypeError)])
def test_rejects_vegetation_nonfinite_and_invalid_types(field, value, error):
    params = dict(depth_m=1, gamma_db_per_m=0.5, max_attenuation_db=10)
    params[field] = value
    with pytest.raises(error, match=field):
        vegetation_attenuation_db(**params)
    with pytest.raises(error, match=field):
        VegetationParameters(**params)


@pytest.mark.parametrize("field", ["depth_m", "gamma_db_per_m", "max_attenuation_db"])
def test_direct_vegetation_formula_requires_numbers(field):
    params = dict(depth_m=1, gamma_db_per_m=0.5, max_attenuation_db=10)
    params[field] = None
    with pytest.raises(TypeError):
        vegetation_attenuation_db(**params)


def test_known_v_sign_and_fresnel_identity():
    assert knife_edge_parameter(5, SPEED_OF_LIGHT_M_S, 50, 50) == pytest.approx(sqrt(2))
    assert knife_edge_parameter(-5, SPEED_OF_LIGHT_M_S, 50, 50) == pytest.approx(-sqrt(2))
    assert knife_edge_parameter(0, 917.5e6, 50, 50) == 0


def test_v_depends_on_frequency_and_distances():
    v = knife_edge_parameter(1, 917.5e6, 50, 50)
    assert knife_edge_parameter(1, 4 * 917.5e6, 50, 50) == pytest.approx(2 * v)
    assert knife_edge_parameter(1, 917.5e6, 200, 200) == pytest.approx(v / 2)


@pytest.mark.parametrize("v, expected", [(0, 6.0328522086), (0.1, 6.9), (1, 13.9257289349)])
def test_known_knife_edge_loss(v, expected):
    assert knife_edge_loss_db(v) == pytest.approx(expected, abs=1e-8)


@pytest.mark.parametrize("v", [-0.77, -0.5, 0, 1, 2, 10])
def test_knife_edge_stable_form_matches_requested_equation(v):
    expected = 6.9 + 20 * log10(sqrt((v - 0.1)**2 + 1) + v - 0.1)
    assert knife_edge_loss_db(v) == pytest.approx(expected)


def test_higher_v_increases_loss():
    losses = [knife_edge_loss_db(v) for v in (-0.77, -0.5, 0, 1, 2, 10)]
    assert all(a < b for a, b in zip(losses, losses[1:]))


@pytest.mark.parametrize("v", [-1e6, -1, -0.78])
def test_sufficient_clearance_returns_zero(v):
    assert knife_edge_loss_db(v) == 0


def test_very_large_v_remains_finite():
    assert isfinite(knife_edge_loss_db(1e308))


@pytest.mark.parametrize("field", ["effective_height_m", "frequency_hz", "d1_m", "d2_m"])
@pytest.mark.parametrize("value, error", [(float("nan"), ValueError), (float("inf"), ValueError),
                                         (-float("inf"), ValueError), (None, TypeError),
                                         (True, TypeError), ("1", TypeError), (1j, TypeError)])
def test_rejects_invalid_v_inputs(field, value, error):
    params = dict(effective_height_m=1, frequency_hz=917.5e6, d1_m=50, d2_m=50)
    params[field] = value
    with pytest.raises(error):
        knife_edge_parameter(**params)


@pytest.mark.parametrize("field", ["frequency_hz", "d1_m", "d2_m"])
@pytest.mark.parametrize("value", [0, -1])
def test_v_requires_positive_distances_and_frequency(field, value):
    params = dict(effective_height_m=1, frequency_hz=917.5e6, d1_m=50, d2_m=50)
    params[field] = value
    with pytest.raises(ValueError):
        knife_edge_parameter(**params)


@pytest.mark.parametrize("value, error", [(float("nan"), ValueError), (float("inf"), ValueError),
                                         (-float("inf"), ValueError), (None, TypeError),
                                         (True, TypeError), ("1", TypeError), (1j, TypeError)])
def test_rejects_invalid_v_for_loss(value, error):
    with pytest.raises(error):
        knife_edge_loss_db(value)


@pytest.mark.parametrize("kind", ["wall", "building", "other"])
def test_environment_geometry_controls_diffraction_not_type(kind):
    at_los = calculate_obstacle_excess_loss(geometry(kind, 5))
    above = calculate_obstacle_excess_loss(geometry(kind, 7))
    intruding = calculate_obstacle_excess_loss(geometry(kind, 4))
    clear = calculate_obstacle_excess_loss(geometry(kind, 0))
    assert at_los.obstacle_name == "Prueba"
    assert at_los.obstacle_type == kind
    assert at_los.diffraction_loss_db == pytest.approx(6.0328522086)
    assert above.diffraction_loss_db > at_los.diffraction_loss_db
    assert 0 < intruding.diffraction_loss_db < at_los.diffraction_loss_db
    assert clear.total_excess_loss_db == 0
    assert at_los.method == "itu_r_p526_knife_edge"
    assert at_los.vegetation_loss_db == 0
    assert at_los.total_excess_loss_db == at_los.diffraction_loss_db + at_los.vegetation_loss_db
    assert at_los == calculate_obstacle_excess_loss(geometry(kind, 5))


def test_geometry_based_v_matches_standalone_calculation():
    result = calculate_obstacle_excess_loss(geometry(height=7))
    assert result.diffraction_parameter_v == knife_edge_parameter(2, SPEED_OF_LIGHT_M_S, 50, 50)


def test_vegetation_uses_only_p833_even_when_above_los():
    params = VegetationParameters(20, 0.5, 10)
    result = calculate_obstacle_excess_loss(geometry("vegetation", 10), vegetation=params)
    assert result.method == "itu_r_p833"
    assert result.status == "calculated"
    assert result.diffraction_loss_db == 0
    assert result.diffraction_parameter_v is None
    assert result.vegetation_loss_db == pytest.approx(10 * (1 - exp(-1)))
    assert result.total_excess_loss_db == result.diffraction_loss_db + result.vegetation_loss_db


@pytest.mark.parametrize("params", [None, VegetationParameters(), VegetationParameters(10),
    VegetationParameters(None, 0.5, 10), VegetationParameters(10, None, 10),
    VegetationParameters(10, 0.5, None)])
def test_missing_vegetation_parameters_stay_pending(params):
    result = calculate_obstacle_excess_loss(geometry("vegetation", 10), vegetation=params)
    assert result.status == "not_configured"
    assert result.vegetation_loss_db is None
    assert result.total_excess_loss_db is None
    assert result.diffraction_loss_db == 0


def test_explicit_zero_depth_needs_no_invented_coefficients():
    result = calculate_obstacle_excess_loss(geometry("vegetation"), vegetation=VegetationParameters(0))
    assert result.status == "calculated"
    assert result.total_excess_loss_db == 0


def test_rejects_accidental_combination_on_same_obstacle():
    with pytest.raises(ValueError, match="solo"):
        calculate_obstacle_excess_loss(geometry("wall"), vegetation=VegetationParameters(20, 0.5, 10))


def test_models_can_be_disabled_explicitly():
    result = calculate_obstacle_excess_loss(geometry(), diffraction_enabled=False)
    assert result.total_excess_loss_db == 0
    assert result.status == "disabled"
    result = calculate_obstacle_excess_loss(geometry("vegetation"), vegetation_enabled=False)
    assert result.total_excess_loss_db == 0
    assert result.status == "disabled"


@pytest.mark.parametrize("flag", ["diffraction_enabled", "vegetation_enabled"])
@pytest.mark.parametrize("value", [None, 1, "true"])
def test_enabled_flags_require_boolean(flag, value):
    with pytest.raises(TypeError):
        calculate_obstacle_excess_loss(geometry(), **{flag: value})


def test_invalid_integration_types():
    with pytest.raises(TypeError):
        calculate_obstacle_excess_loss(None)
    with pytest.raises(TypeError):
        calculate_obstacle_excess_loss(geometry("vegetation"), vegetation={"depth_m": 10})


def test_six_position_environment_results_can_be_evaluated_individually():
    obstacle = Obstacle("Referencia", "other", 50, 6)
    results = analyze_positions({f"P{i}": [obstacle] for i in range(1, 7)},
                               frequency_hz=917.5e6, node_height_m=1, gateway_height_m=6)
    for position_results in results.values():
        loss = calculate_obstacle_excess_loss(position_results[0])
        assert loss.total_excess_loss_db > 0


def test_disabled_obstacles_remain_excluded_by_environment():
    obstacle = Obstacle("Ignorar", "wall", 50, 100, enabled=False)
    results = analyze_path(total_distance_m=100, frequency_hz=917.5e6,
                           node_height_m=1, gateway_height_m=6, obstacles=[obstacle])
    assert [calculate_obstacle_excess_loss(result) for result in results] == []


def test_yaml_keeps_vegetation_coefficients_pending():
    path = Path(__file__).resolve().parents[1] / "config" / "simulation_realistic.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))["excess_loss"]
    assert config == {
        "diffraction": {"enabled": True, "model": "itu_r_p526_knife_edge"},
        "vegetation": {"enabled": True, "model": "itu_r_p833",
                       "gamma_db_per_m": None, "max_attenuation_db": None},
    }
