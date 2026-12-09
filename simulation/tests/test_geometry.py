"""Pruebas de geometría con tolerancia absoluta de 0.01 m."""

import pytest

from simulator.geometry import (
    GATEWAY,
    PARCEL_AREA_M2,
    PARCEL_HEIGHT_M,
    PARCEL_WIDTH_M,
    POSITIONS,
    Position,
    distance_to_gateway,
    get_distances,
)


EXPECTED_DISTANCES_M = {
    "P1": 257.19,
    "P2": 256.75,
    "P3": 257.19,
    "P4": 269.67,
    "P5": 269.25,
    "P6": 269.67,
}


def test_scenario_geometry():
    assert PARCEL_WIDTH_M == 40.0
    assert PARCEL_HEIGHT_M == 25.0
    assert PARCEL_AREA_M2 == 1000.0
    assert GATEWAY == Position(20.0, -250.5)
    assert list(POSITIONS) == list(EXPECTED_DISTANCES_M)
    assert [(p.x_m, p.y_m) for p in POSITIONS.values()] == [
        (5.0, 6.25), (20.0, 6.25), (35.0, 6.25),
        (5.0, 18.75), (20.0, 18.75), (35.0, 18.75),
    ]
    assert all(
        0 <= p.x_m <= PARCEL_WIDTH_M and 0 <= p.y_m <= PARCEL_HEIGHT_M
        for p in POSITIONS.values()
    )


@pytest.mark.parametrize("name, expected_m", EXPECTED_DISTANCES_M.items())
def test_distance_to_gateway(name, expected_m):
    assert distance_to_gateway(POSITIONS[name]) == pytest.approx(
        expected_m, rel=0, abs=0.01
    )


def test_get_distances():
    distances = get_distances()
    assert list(distances) == list(EXPECTED_DISTANCES_M)
    assert distances == pytest.approx(EXPECTED_DISTANCES_M, rel=0, abs=0.01)


def test_euclidean_distance():
    assert distance_to_gateway(Position(3, 4), gateway=Position(0, 0)) == 5.0
    assert distance_to_gateway(GATEWAY) == 0.0


@pytest.mark.parametrize("axis", ["x_m", "y_m"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_rejects_nonfinite_coordinates(axis, value):
    coordinates = {"x_m": 0.0, "y_m": 0.0, axis: value}
    with pytest.raises(ValueError, match=axis):
        Position(**coordinates)


@pytest.mark.parametrize("axis", ["x_m", "y_m"])
@pytest.mark.parametrize("value", ["5", None, True, False, 1 + 2j])
def test_rejects_nonreal_coordinates(axis, value):
    coordinates = {"x_m": 0.0, "y_m": 0.0, axis: value}
    with pytest.raises(TypeError, match=axis):
        Position(**coordinates)
