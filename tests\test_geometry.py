import math

import pytest

from trafficlens.geometry import (
    GroundPlaneMapper,
    anchor_point,
    detect_line_crossing,
    find_zone,
    point_in_polygon,
    polygon_area,
    polygon_centroid,
    side_of_line,
)


class _Zone:
    def __init__(self, zone_id, polygon):
        self.id = zone_id
        self.polygon = polygon


def test_anchor_point_bottom_center():
    assert anchor_point((10, 20, 50, 100)) == (30.0, 100.0)


def test_point_in_polygon_inside_outside_and_boundary():
    square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert point_in_polygon((5, 5), square)
    assert not point_in_polygon((15, 5), square)
    assert not point_in_polygon((-1, 5), square)
    # Boundary points count as inside by design.
    assert point_in_polygon((0, 5), square)
    assert point_in_polygon((10, 10), square)
    # Concave L-shape.
    l_shape = [(0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10)]
    assert point_in_polygon((2, 8), l_shape)
    assert not point_in_polygon((8, 8), l_shape)


def test_find_zone_returns_first_matching_zone():
    zones = [
        _Zone("TOP", [(0, 0), (100, 0), (100, 49), (0, 49)]),
        _Zone("BOTTOM", [(0, 51), (100, 51), (100, 100), (0, 100)]),
    ]
    assert find_zone((50, 10), zones) == "TOP"
    assert find_zone((50, 90), zones) == "BOTTOM"
    assert find_zone((50, 50), zones) is None


def test_side_of_line_and_horizontal_line_crossing_directions():
    p1, p2 = (0.0, 50.0), (100.0, 50.0)
    # Positive side is below the horizontal line (image y grows downward).
    assert side_of_line((50.0, 80.0), p1, p2) > 0
    assert side_of_line((50.0, 20.0), p1, p2) < 0

    down = detect_line_crossing((50.0, 40.0), (50.0, 60.0), p1, p2)
    assert down is not None
    assert down.direction_sign == 1
    assert math.isclose(down.u, 0.5, abs_tol=1e-6)
    assert math.isclose(down.point[0], 50.0)
    assert math.isclose(down.point[1], 50.0)

    up = detect_line_crossing((25.0, 70.0), (25.0, 30.0), p1, p2)
    assert up is not None
    assert up.direction_sign == -1
    assert math.isclose(up.u, 0.25, abs_tol=1e-6)


def test_vertical_line_crossing_direction():
    # Line pointing downward (p1 top -> p2 bottom): cross(P2-P1, P-P1) = -100 * dx,
    # so the positive side is to the left of the directed line.
    p1, p2 = (50.0, 0.0), (50.0, 100.0)
    right = detect_line_crossing((40.0, 50.0), (60.0, 50.0), p1, p2)
    assert right is not None and right.direction_sign == -1
    assert math.isclose(right.u, 0.5, abs_tol=1e-6)
    left = detect_line_crossing((70.0, 50.0), (30.0, 50.0), p1, p2)
    assert left is not None and left.direction_sign == 1
    assert math.isclose(left.u, 0.5, abs_tol=1e-6)


def test_detect_line_crossing_rejects_non_crossing_and_outside_segment():
    p1, p2 = (0.0, 50.0), (100.0, 50.0)
    # Both points on the same side.
    assert detect_line_crossing((10.0, 10.0), (20.0, 30.0), p1, p2) is None
    # Crossing the infinite line outside the drawn segment.
    assert detect_line_crossing((150.0, 40.0), (150.0, 60.0), p1, p2) is None
    # Touching the line without moving to the other side is not a strict crossing.
    assert detect_line_crossing((10.0, 40.0), (10.0, 50.0), p1, p2) is None
    # Slightly outside the endpoint but within default margin is accepted.
    near_end = detect_line_crossing((-1.0, 40.0), (-1.0, 60.0), p1, p2)
    assert near_end is not None and near_end.u < 0


def test_polygon_area_and_centroid():
    square = [(0, 0), (4, 0), (4, 4), (0, 4)]
    assert polygon_area(square) == pytest.approx(16.0)
    assert polygon_centroid(square) == pytest.approx((2.0, 2.0))
    triangle = [(0, 0), (6, 0), (0, 6)]
    assert polygon_area(triangle) == pytest.approx(18.0)


def test_homography_maps_calibration_points_and_perspective():
    # Trapezoid in the image (far edge narrower) -> 32 m x 16 m ground rectangle.
    img = [(300, 100), (700, 100), (900, 500), (100, 500)]
    world = [(0, 0), (32, 0), (32, 16), (0, 16)]
    mapper = GroundPlaneMapper(homography_image_points=img, homography_world_points=world)
    assert mapper.mode == "homography" and mapper.calibrated
    for (ix, iy), (wx, wy) in zip(img, world):
        got = mapper.to_world((ix, iy))
        assert got == pytest.approx((wx, wy), abs=1e-4)
    # The optical centre of the symmetric trapezoid maps to the centre line.
    centre = mapper.to_world((500, 300))
    assert centre is not None
    assert centre[0] == pytest.approx(16.0, abs=1e-4)
    assert 0.0 < centre[1] < 16.0
    # Perspective compression: equal world distance spans fewer pixels near the far edge.
    near_width = math.dist((100, 500), (900, 500))
    far_width = math.dist((300, 100), (700, 100))
    assert mapper.distance_m((300, 100), (700, 100)) == pytest.approx(32.0, abs=1e-4)
    assert mapper.distance_m((100, 500), (900, 500)) == pytest.approx(32.0, abs=1e-4)
    assert far_width < near_width  # same 32 m, fewer pixels at the far edge


def test_scale_mapper_and_uncalibrated_mapper():
    scale = GroundPlaneMapper(meters_per_pixel=0.05)
    assert scale.mode == "scale"
    assert scale.to_world((100, 200)) == (5.0, 10.0)
    assert scale.distance_m((0, 0), (300, 400)) == pytest.approx(25.0)
    none = GroundPlaneMapper()
    assert not none.calibrated
    assert none.to_world((1, 2)) is None
    assert none.distance_m((1, 2), (3, 4)) is None


def test_homography_requires_four_points():
    with pytest.raises(ValueError):
        GroundPlaneMapper(homography_image_points=[(0, 0)], homography_world_points=[(0, 0)])