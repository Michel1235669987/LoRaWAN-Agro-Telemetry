"""Obstáculos artificiales exclusivamente para verificar el análisis geométrico."""

from dataclasses import asdict, replace
from pathlib import Path

import pytest
import yaml

from simulator.environment import Obstacle, analyze_path, analyze_positions
from simulator.fresnel import SPEED_OF_LIGHT_M_S
from simulator.geometry import get_distances


@pytest.fixture
def link():
    return dict(total_distance_m=100, frequency_hz=SPEED_OF_LIGHT_M_S,
                node_height_m=5, gateway_height_m=5)


@pytest.mark.parametrize("kind", ["wall", "building", "vegetation", "other"])
def test_supported_types_are_descriptive_only(link, kind):
    result, = analyze_path(**link, obstacles=[Obstacle("Prueba", kind, 50, 1)])
    assert result.name == "Prueba"
    assert result.obstacle_type == kind
    assert result.distance_from_node_m == result.distance_to_gateway_m == 50
    assert result.los_height_m == 5
    assert result.obstacle_height_m == 1
    assert result.fresnel_radius_m == 5
    assert result.fresnel_60_radius_m == 3
    assert result.clearance_m == 4
    assert result.clearance_ratio == 0.8
    assert result.fresnel_60_clear
    assert not result.los_intersected
    assert not any("loss" in name or name.endswith("_db") or name == "received" for name in asdict(result))


def test_results_preserve_order_and_include_blocked_obstacle(link):
    results = analyze_path(**link, obstacles=[Obstacle("A", "wall", 25, 1),
                                             Obstacle("B", "building", 75, 6)])
    assert [r.name for r in results] == ["A", "B"]
    assert results[1].los_intersected is True
    assert results[1].clearance_m == -1


def test_disabled_obstacles_are_ignored_even_outside_current_link(link):
    disabled = Obstacle("No evaluar", "other", 1000, 99, enabled=False)
    assert analyze_path(**link, obstacles=[disabled]) == []
    assert analyze_path(**link, obstacles=[]) == []


def test_obstacles_are_independent_per_position():
    distances_before = get_distances()
    inputs = {"P1": [Obstacle("Control P1", "wall", 10, 1)], "P2": []}
    results = analyze_positions(inputs, frequency_hz=917.5e6, node_height_m=1, gateway_height_m=6)
    assert list(results) == [f"P{i}" for i in range(1, 7)]
    assert len(results["P1"]) == 1
    assert all(results[p] == [] for p in ("P2", "P3", "P4", "P5", "P6"))
    assert results["P1"][0].distance_to_gateway_m == distances_before["P1"] - 10
    assert results["P1"][0].los_height_m == pytest.approx(1 + 5 * 10 / distances_before["P1"])
    assert inputs["P2"] == []
    assert get_distances() == distances_before


def test_each_position_uses_its_own_distance():
    obstacles = {p: [Obstacle(p, "other", d / 2, 0)] for p, d in get_distances().items()}
    results = analyze_positions(obstacles, frequency_hz=917.5e6, node_height_m=1, gateway_height_m=6)
    for name, distance in get_distances().items():
        result, = results[name]
        assert result.distance_from_node_m == result.distance_to_gateway_m == distance / 2
        assert result.los_height_m == pytest.approx(3.5)


def test_configurable_clearance_fraction_passes_through(link):
    result, = analyze_path(**link, obstacles=[Obstacle("A", "other", 50, 2)],
                           fresnel_clearance_fraction=0.8)
    assert result.fresnel_60_clear is True
    assert result.meets_clearance_requirement is False
    result = analyze_positions({"P1": [Obstacle("A", "other", 50, 2)]},
                               frequency_hz=917.5e6, node_height_m=5, gateway_height_m=5,
                               fresnel_clearance_fraction=0.8)["P1"][0]
    assert result.required_clearance_m == pytest.approx(0.8 * result.fresnel_radius_m)


@pytest.mark.parametrize("distance", [100, 101])
def test_enabled_obstacle_outside_link_is_rejected(link, distance):
    with pytest.raises(ValueError):
        analyze_path(**link, obstacles=[Obstacle("A", "wall", distance, 1)])


@pytest.mark.parametrize("field", ["distance_from_node_m", "height_m"])
@pytest.mark.parametrize("value, error", [(float("nan"), ValueError),
                                         (float("inf"), ValueError), (-float("inf"), ValueError),
                                         (None, TypeError), (True, TypeError),
                                         ("1", TypeError), (1j, TypeError)])
def test_obstacle_rejects_invalid_numeric_values(field, value, error):
    with pytest.raises(error, match=field):
        replace(Obstacle("A", "wall", 50, 1), **{field: value})


@pytest.mark.parametrize("distance", [0, -1])
def test_obstacle_distance_must_be_positive(distance):
    with pytest.raises(ValueError):
        Obstacle("A", "wall", distance, 1)


def test_height_zero_is_valid_negative_height_is_rejected():
    assert Obstacle("A", "other", 50, 0).height_m == 0
    with pytest.raises(ValueError):
        Obstacle("A", "other", 50, -1)


@pytest.mark.parametrize("updates, error", [({"name": " "}, ValueError),
    ({"name": None}, TypeError), ({"obstacle_type": "unknown"}, ValueError),
    ({"obstacle_type": None}, TypeError), ({"enabled": 1}, TypeError),
    ({"enabled": "false"}, TypeError), ({"enabled": None}, TypeError)])
def test_rejects_invalid_obstacle_metadata(updates, error):
    with pytest.raises(error):
        replace(Obstacle("A", "wall", 50, 1), **updates)


@pytest.mark.parametrize("field, value, error", [
    ("total_distance_m", 0, ValueError), ("total_distance_m", -1, ValueError),
    ("frequency_hz", 0, ValueError), ("frequency_hz", -1, ValueError),
    ("node_height_m", float("nan"), ValueError),
    ("gateway_height_m", float("inf"), ValueError),
    ("frequency_hz", "917.5", TypeError), ("total_distance_m", True, TypeError),
])
def test_even_empty_paths_validate_link(link, field, value, error):
    with pytest.raises(error):
        analyze_path(**dict(link, **{field: value}), obstacles=[])


@pytest.mark.parametrize("obstacles", [[None], ["wall"], [{}], None])
def test_rejects_invalid_obstacle_collections(link, obstacles):
    with pytest.raises(TypeError):
        analyze_path(**link, obstacles=obstacles)


def test_rejects_invalid_position_map():
    kwargs = dict(frequency_hz=917.5e6, node_height_m=1, gateway_height_m=6)
    with pytest.raises(ValueError):
        analyze_positions({"P7": []}, **kwargs)
    with pytest.raises(TypeError):
        analyze_positions([], **kwargs)


def test_realistic_yaml_has_no_invented_obstacles():
    path = Path(__file__).resolve().parents[1] / "config" / "simulation_realistic.yaml"
    environment = yaml.safe_load(path.read_text(encoding="utf-8"))["environment"]
    assert environment["fresnel_clearance_fraction"] == 0.60
    assert environment["positions"] == {f"P{i}": {"obstacles": []} for i in range(1, 7)}
