"""Geometría 3D adicional; alturas controladas exclusivamente para pruebas."""

from math import hypot

import pytest

from simulator.geometry import GATEWAY, POSITIONS, Position, get_distances
from simulator.link_geometry import (
    distance_3d_m,
    get_position_link_geometry,
    horizontal_distance_m,
)


def test_known_pythagoras():
    node, gateway = Position(3, 4), Position(0, 0)
    assert horizontal_distance_m(node, gateway) == 5.0
    assert distance_3d_m(node, gateway, node_height_m=1, gateway_height_m=13) == 13.0


def test_all_positions_reuse_exact_horizontal_distances():
    before = get_distances()
    results = get_position_link_geometry(node_height_m=1, gateway_height_m=6)
    assert [r.position_name for r in results] == list(POSITIONS)
    for result in results:
        assert result.horizontal_distance_m == before[result.position_name]
        assert result.node_height_m == 1
        assert result.gateway_height_m == 6
        assert result.height_difference_m == 5
        assert result.distance_3d_m == pytest.approx(hypot(before[result.position_name], 5))
        assert result.distance_3d_m >= result.horizontal_distance_m
    assert get_distances() == before


@pytest.mark.parametrize("height", [0, 1, 6])
def test_equal_heights_preserve_exact_horizontal_distance(height):
    results = get_position_link_geometry(node_height_m=height, gateway_height_m=height)
    assert all(r.distance_3d_m == r.horizontal_distance_m for r in results)
    assert all(r.height_difference_m == 0 for r in results)


def test_height_difference_is_signed_but_distance_is_symmetric():
    low = get_position_link_geometry(node_height_m=1, gateway_height_m=6)
    high = get_position_link_geometry(node_height_m=6, gateway_height_m=1)
    for first, second in zip(low, high):
        assert second.height_difference_m == -5
        assert first.distance_3d_m == second.distance_3d_m


def test_coincident_horizontal_positions():
    assert horizontal_distance_m(GATEWAY) == 0
    assert distance_3d_m(GATEWAY, node_height_m=1, gateway_height_m=6) == 5
    assert distance_3d_m(GATEWAY, node_height_m=0, gateway_height_m=0) == 0


@pytest.mark.parametrize("field", ["node_height_m", "gateway_height_m"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), -1])
def test_rejects_invalid_heights(field, value):
    heights = dict(node_height_m=1, gateway_height_m=6)
    heights[field] = value
    with pytest.raises(ValueError, match=field):
        distance_3d_m(POSITIONS["P1"], **heights)
    with pytest.raises(ValueError, match=field):
        get_position_link_geometry(**heights)


@pytest.mark.parametrize("field", ["node_height_m", "gateway_height_m"])
@pytest.mark.parametrize("value", [None, True, False, "1", 1j])
def test_rejects_invalid_height_types(field, value):
    heights = dict(node_height_m=1, gateway_height_m=6)
    heights[field] = value
    with pytest.raises(TypeError, match=field):
        distance_3d_m(POSITIONS["P1"], **heights)
    with pytest.raises(TypeError, match=field):
        get_position_link_geometry(**heights)


def test_heights_have_no_implicit_defaults():
    with pytest.raises(TypeError):
        get_position_link_geometry()
    with pytest.raises(TypeError):
        distance_3d_m(POSITIONS["P1"])


@pytest.mark.parametrize("value", [None, (3, 4), "P1"])
def test_rejects_invalid_horizontal_positions(value):
    with pytest.raises(TypeError):
        horizontal_distance_m(value)
    with pytest.raises(TypeError):
        horizontal_distance_m(POSITIONS["P1"], gateway=value)


def test_large_finite_geometry_avoids_squared_overflow():
    assert distance_3d_m(Position(1e200, 0), Position(0, 0),
                         node_height_m=0, gateway_height_m=1e200) == pytest.approx(hypot(1e200, 1e200))


def test_rejects_unrepresentable_distances():
    with pytest.raises(ValueError):
        horizontal_distance_m(Position(1e308, 0), Position(-1e308, 0))
    with pytest.raises(ValueError):
        distance_3d_m(Position(1.7e308, 0), Position(0, 0),
                      node_height_m=0, gateway_height_m=1.7e308)
