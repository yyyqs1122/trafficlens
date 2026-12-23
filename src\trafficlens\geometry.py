"""Pure geometry helpers: anchors, polygons, line crossing and ground-plane mapping."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np

Point = tuple[float, float]
Polygon = Sequence[Point]


def anchor_point(xyxy: Sequence[float]) -> Point:
    """Ground-contact anchor: horizontal centre, bottom edge of a bounding box."""
    x1, y1, x2, y2 = (float(v) for v in xyxy)
    return ((x1 + x2) / 2.0, y2)


def cross_2d(ax: float, ay: float, bx: float, by: float) -> float:
    return ax * by - ay * bx


def side_of_line(point: Point, p1: Point, p2: Point) -> float:
    """Signed side value: cross(P2-P1, point-P1). >0 is the positive side."""
    return cross_2d(p2[0] - p1[0], p2[1] - p1[1], point[0] - p1[0], point[1] - p1[1])


def point_in_polygon(point: Point, polygon: Polygon) -> bool:
    """Ray-casting point-in-polygon test (boundary points count as inside)."""
    x, y = point
    pts = list(polygon)
    if len(pts) < 3:
        return False
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        # Boundary check with tolerance for projected ground anchors.
        dx, dy = x2 - x1, y2 - y1
        seg_len2 = dx * dx + dy * dy
        if seg_len2 > 0:
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / seg_len2))
            px, py = x1 + t * dx, y1 + t * dy
            if (x - px) ** 2 + (y - py) ** 2 <= 1e-6:
                return True
        if (y1 > y) != (y2 > y):
            x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_cross:
                inside = not inside
    return inside


def find_zone(point: Point, zones: Iterable[object]) -> str | None:
    """Return the id of the first zone containing the point."""
    for zone in zones:
        if point_in_polygon(point, zone.polygon):
            return zone.id
    return None


@dataclass(frozen=True)
class Crossing:
    direction_sign: int  # +1: negative -> positive side, -1: positive -> negative
    u: float  # position along the count line (0 at p1, 1 at p2)
    point: Point  # intersection point in image coordinates


def crossing_at_point(
    point: Point,
    direction_sign: int,
    p1: Point,
    p2: Point,
    *,
    margin: float = 0.015,
) -> Crossing | None:
    """Build a crossing located exactly at ``point`` if it lies on the drawn segment.

    Used when the previous anchor landed exactly on the counting line: the line
    itself is the intersection, and the direction is taken from the side the
    anchor subsequently moves to.
    """
    lx, ly = p2[0] - p1[0], p2[1] - p1[1]
    denom = lx * lx + ly * ly
    if denom <= 0:
        return None
    u = ((point[0] - p1[0]) * lx + (point[1] - p1[1]) * ly) / denom
    if u < -margin or u > 1.0 + margin:
        return None
    return Crossing(direction_sign=1 if direction_sign > 0 else -1, u=u, point=point)


def detect_line_crossing(
    prev: Point,
    curr: Point,
    p1: Point,
    p2: Point,
    *,
    margin: float = 0.015,
) -> Crossing | None:
    """Detect a strict segment/line crossing and whether it falls on the line segment.

    Direction is defined by the sign of cross(P2-P1, anchor-P1):
      +1 => anchor moved from the negative side to the positive side,
      -1 => anchor moved from the positive side to the negative side.
    ``margin`` slightly extends the accepted [0, 1] range along the drawn line.
    """
    s1 = side_of_line(prev, p1, p2)
    s2 = side_of_line(curr, p1, p2)
    if s1 == 0.0 or s2 == 0.0 or s1 * s2 >= 0.0:
        return None
    t = s1 / (s1 - s2)
    ix = prev[0] + t * (curr[0] - prev[0])
    iy = prev[1] + t * (curr[1] - prev[1])
    return crossing_at_point((ix, iy), 1 if s2 > 0 else -1, p1, p2, margin=margin)


def polygon_centroid(polygon: Polygon) -> Point:
    pts = list(polygon)
    if not pts:
        return (0.0, 0.0)
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def polygon_area(polygon: Polygon) -> float:
    pts = list(polygon)
    n = len(pts)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


class GroundPlaneMapper:
    """Map image ground points (pixels) to a metric bird's-eye coordinate system."""

    def __init__(
        self,
        *,
        homography_image_points: Sequence[Point] | None = None,
        homography_world_points: Sequence[Point] | None = None,
        meters_per_pixel: float | None = None,
    ) -> None:
        self.mode = "none"
        self._h: np.ndarray | None = None
        self._mpp: float | None = None
        if homography_image_points and homography_world_points:
            if len(homography_image_points) != 4 or len(homography_world_points) != 4:
                raise ValueError("Homography calibration needs exactly four point pairs")
            import cv2

            src = np.asarray(homography_image_points, dtype=np.float32)
            dst = np.asarray(homography_world_points, dtype=np.float32)
            self._h = cv2.getPerspectiveTransform(src, dst).astype(np.float64)
            self.mode = "homography"
        elif meters_per_pixel is not None and meters_per_pixel > 0:
            self._mpp = float(meters_per_pixel)
            self.mode = "scale"

    @property
    def calibrated(self) -> bool:
        return self.mode != "none"

    def to_world(self, point: Point) -> Point | None:
        if self.mode == "homography" and self._h is not None:
            vec = self._h @ np.array([point[0], point[1], 1.0], dtype=np.float64)
            if abs(vec[2]) < 1e-9:
                return None
            return (float(vec[0] / vec[2]), float(vec[1] / vec[2]))
        if self.mode == "scale" and self._mpp is not None:
            return (point[0] * self._mpp, point[1] * self._mpp)
        return None

    def distance_m(self, a: Point, b: Point) -> float | None:
        wa, wb = self.to_world(a), self.to_world(b)
        if wa is None or wb is None:
            return None
        return math.hypot(wb[0] - wa[0], wb[1] - wa[1])