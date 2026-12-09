"""Geometría controlada de Fresnel; no prueba pérdidas ni recepción."""

import pytest

from simulator.fresnel import (
    SPEED_OF_LIGHT_M_S, analyze_fresnel_clearance, first_fresnel_radius_m,
    los_height_m, wavelength_m,
)


@pytest.fixture
def geometry():
    # f=c Hz da lambda=1 m; d1=d2=50 m da r1=5 m exactamente.
    return dict(total_distance_m=100, distance_from_node_m=50,
                frequency_hz=SPEED_OF_LIGHT_M_S, node_height_m=5,
                gateway_height_m=5, obstacle_height_m=1)


def test_known_wavelength():
    assert SPEED_OF_LIGHT_M_S == 299792458
    assert wavelength_m(1e9) == pytest.approx(0.299792458)
    assert wavelength_m(917.5e6) == pytest.approx(0.3267492730)


def test_known_fresnel_radius():
    assert first_fresnel_radius_m(50, 50, SPEED_OF_LIGHT_M_S) == pytest.approx(5)
    assert first_fresnel_radius_m(100, 100, 1e9)**2 == pytest.approx(14.9896229)


def test_radius_maximum_at_midpoint_and_symmetry():
    radii = [first_fresnel_radius_m(d, 100 - d, 917.5e6) for d in range(1, 100)]
    assert radii.index(max(radii)) == 49
    assert radii == pytest.approx(list(reversed(radii)))
    assert radii[49] > radii[24]


def test_los_with_equal_heights():
    for distance in (1, 25, 50, 99):
        assert los_height_m(100, distance, 6, 6) == pytest.approx(6)


def test_los_interpolation_for_sloping_link():
    assert los_height_m(100, 25, 1, 9) == 3
    assert los_height_m(100, 50, 1, 9) == 5
    assert los_height_m(100, 75, 1, 9) == 7
    assert los_height_m(100, 25, 9, 1) == 7


@pytest.mark.parametrize("height, clearance, clear, intersected", [
    (1, 4, True, False),    # Más de 60%.
    (2, 3, True, False),    # Igualdad exacta: 60% es suficiente.
    (3, 2, False, False),   # LOS libre, pero despeje insuficiente.
    (5, 0, False, True),    # Contacto con LOS.
    (6, -1, False, True),   # Obstáculo supera la LOS.
])
def test_clearance_and_los_are_separate_metrics(geometry, height, clearance, clear, intersected):
    result = analyze_fresnel_clearance(**dict(geometry, obstacle_height_m=height))
    assert result.los_height_m == 5
    assert result.distance_from_node_m == result.distance_to_gateway_m == 50
    assert result.obstacle_height_m == height
    assert result.fresnel_radius_m == 5
    assert result.fresnel_60_radius_m == 3
    assert result.clearance_m == clearance
    assert result.clearance_ratio == clearance / 5
    assert result.fresnel_60_clear is clear
    assert result.los_intersected is intersected
    assert result.meets_clearance_requirement is clear


def test_custom_fraction_preserves_fixed_sixty_percent_metric(geometry):
    result = analyze_fresnel_clearance(**dict(geometry, obstacle_height_m=2),
                                       fresnel_clearance_fraction=0.8)
    assert result.fresnel_60_clear is True
    assert result.fresnel_60_radius_m == 3
    assert result.required_clearance_m == 4
    assert result.meets_clearance_requirement is False


@pytest.mark.parametrize("distance", [0, -1, 100, 101])
def test_obstacle_must_be_strictly_inside_link(geometry, distance):
    with pytest.raises(ValueError):
        analyze_fresnel_clearance(**dict(geometry, distance_from_node_m=distance))


@pytest.mark.parametrize("field", ["total_distance_m", "frequency_hz"])
@pytest.mark.parametrize("value", [0, -1])
def test_rejects_nonpositive_link_inputs(geometry, field, value):
    with pytest.raises(ValueError):
        analyze_fresnel_clearance(**dict(geometry, **{field: value}))


@pytest.mark.parametrize("field", ["node_height_m", "gateway_height_m", "obstacle_height_m"])
def test_rejects_negative_heights(geometry, field):
    with pytest.raises(ValueError, match=field):
        analyze_fresnel_clearance(**dict(geometry, **{field: -1}))


@pytest.mark.parametrize("field", ["total_distance_m", "distance_from_node_m", "frequency_hz",
                                   "node_height_m", "gateway_height_m", "obstacle_height_m",
                                   "fresnel_clearance_fraction"])
@pytest.mark.parametrize("value, error", [(float("nan"), ValueError),
                                         (float("inf"), ValueError), (-float("inf"), ValueError),
                                         (None, TypeError), (True, TypeError),
                                         ("1", TypeError), (1j, TypeError)])
def test_rejects_nonfinite_or_invalid_types(geometry, field, value, error):
    with pytest.raises(error, match=field):
        analyze_fresnel_clearance(**dict(geometry, **{field: value}))


@pytest.mark.parametrize("fraction", [-0.1, 1.1])
def test_fraction_must_be_between_zero_and_one(geometry, fraction):
    with pytest.raises(ValueError):
        analyze_fresnel_clearance(**geometry, fresnel_clearance_fraction=fraction)


@pytest.mark.parametrize("value, error", [(0, ValueError), (-1, ValueError),
                                         (float("nan"), ValueError), (float("inf"), ValueError),
                                         (None, TypeError), (True, TypeError), ("1", TypeError)])
def test_basic_functions_validate_inputs(value, error):
    with pytest.raises(error):
        wavelength_m(value)
    with pytest.raises(error):
        first_fresnel_radius_m(value, 50, 917.5e6)
    with pytest.raises(error):
        first_fresnel_radius_m(50, value, 917.5e6)
    with pytest.raises(error):
        first_fresnel_radius_m(50, 50, value)


def test_large_distances_avoid_intermediate_overflow():
    assert first_fresnel_radius_m(1e200, 1e200, SPEED_OF_LIGHT_M_S) == pytest.approx(7.071067811865475e99)
