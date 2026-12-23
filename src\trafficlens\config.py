"""Scenario configuration models, validation and helpers."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable

import yaml


class ConfigError(ValueError):
    """Raised when a scenario configuration is malformed."""


@dataclass(frozen=True)
class ModelConfig:
    weights: str = "yolo11n.pt"
    confidence: float = 0.35
    iou: float = 0.50
    imgsz: int = 960
    classes: tuple[int, ...] = (2, 3, 5, 7)
    tracker: str = "bytetrack.yaml"
    device: str = "cpu"


@dataclass(frozen=True)
class ZoneConfig:
    id: str
    name: str
    polygon: tuple[tuple[float, float], ...]
    capacity: int = 3
    allowed_directions: tuple[str, ...] = ()
    speed_limit_kmh: float | None = None


@dataclass(frozen=True)
class LineConfig:
    id: str
    name: str
    p1: tuple[float, float]
    p2: tuple[float, float]
    positive_direction: str = "Positive"
    negative_direction: str = "Negative"


@dataclass(frozen=True)
class SpeedConfig:
    enabled: bool = True
    window_seconds: float = 0.8
    min_interval_seconds: float = 0.25
    smoothing: float = 0.45
    max_kmh: float = 160.0
    homography_image_points: tuple[tuple[float, float], ...] = ()
    homography_world_points: tuple[tuple[float, float], ...] = ()
    meters_per_pixel: float | None = None


@dataclass(frozen=True)
class AnalyticsConfig:
    free_flow_kmh: float = 85.0
    congestion_thresholds: tuple[float, float] = (0.35, 0.65)
    congestion_weights: tuple[float, float] = (0.55, 0.45)
    speeding_tolerance_kmh: float = 10.0
    speeding_min_streak: int = 4
    speeding_min_y_ratio: float = 0.50
    track_ttl_seconds: float = 6.0
    max_crossing_gap_seconds: float = 2.0
    track_history_seconds: float = 2.5


@dataclass(frozen=True)
class AppConfig:
    name: str
    coordinate_space: tuple[int, int]
    process_width: int | None
    frame_stride: int
    model: ModelConfig
    zones: tuple[ZoneConfig, ...]
    lines: tuple[LineConfig, ...]
    speed: SpeedConfig
    analytics: AnalyticsConfig
    source_path: str | None = None

    @property
    def total_capacity(self) -> int:
        return sum(z.capacity for z in self.zones)

    def scale(self, sx: float, sy: float) -> "AppConfig":
        """Return a copy whose geometry is scaled from coordinate_space to a frame."""
        if abs(sx - 1.0) < 1e-9 and abs(sy - 1.0) < 1e-9:
            return self
        return replace(
            self,
            coordinate_space=(
                max(1, round(self.coordinate_space[0] * sx)),
                max(1, round(self.coordinate_space[1] * sy)),
            ),
            zones=tuple(
                replace(z, polygon=tuple((x * sx, y * sy) for x, y in z.polygon))
                for z in self.zones
            ),
            lines=tuple(
                replace(
                    line,
                    p1=(line.p1[0] * sx, line.p1[1] * sy),
                    p2=(line.p2[0] * sx, line.p2[1] * sy),
                )
                for line in self.lines
            ),
            speed=replace(
                self.speed,
                homography_image_points=tuple(
                    (x * sx, y * sy) for x, y in self.speed.homography_image_points
                ),
                meters_per_pixel=(
                    self.speed.meters_per_pixel / ((sx + sy) / 2.0)
                    if self.speed.meters_per_pixel is not None
                    else None
                ),
            ),
        )

    def with_overrides(
        self,
        *,
        weights: str | None = None,
        confidence: float | None = None,
        imgsz: int | None = None,
        device: str | None = None,
        tracker: str | None = None,
    ) -> "AppConfig":
        m = self.model
        if weights is not None:
            m = replace(m, weights=weights)
        if confidence is not None:
            m = replace(m, confidence=confidence)
        if imgsz is not None:
            m = replace(m, imgsz=imgsz)
        if device is not None:
            m = replace(m, device=device)
        if tracker is not None:
            m = replace(m, tracker=tracker)
        return replace(self, model=m)


def _pair(value: Any, label: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ConfigError(f"{label} must be a two-element list")
    try:
        return float(value[0]), float(value[1])
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{label} must contain numbers") from exc


def _points(value: Any, label: str, minimum: int = 2) -> tuple[tuple[float, float], ...]:
    if not isinstance(value, (list, tuple)) or len(value) < minimum:
        raise ConfigError(f"{label} must contain at least {minimum} points")
    return tuple(_pair(p, f"{label}[{i}]") for i, p in enumerate(value))


def parse_config(data: dict[str, Any], source_path: str | None = None) -> AppConfig:
    if not isinstance(data, dict):
        raise ConfigError("Configuration root must be a mapping")
    cs = data.get("coordinate_space", [1280, 720])
    if not isinstance(cs, (list, tuple)) or len(cs) != 2 or int(cs[0]) <= 0 or int(cs[1]) <= 0:
        raise ConfigError("coordinate_space must be [width, height] with positive values")
    coordinate_space = (int(cs[0]), int(cs[1]))

    m = data.get("model") or {}
    model = ModelConfig(
        weights=str(m.get("weights", "yolo11n.pt")),
        confidence=float(m.get("confidence", 0.35)),
        iou=float(m.get("iou", 0.50)),
        imgsz=int(m.get("imgsz", 960)),
        classes=tuple(int(c) for c in m.get("classes", [2, 3, 5, 7])),
        tracker=str(m.get("tracker", "bytetrack.yaml")),
        device=str(m.get("device", "cpu")),
    )
    if not 0.0 < model.confidence <= 1.0:
        raise ConfigError("model.confidence must be in (0, 1]")
    if not 0.0 < model.iou <= 1.0:
        raise ConfigError("model.iou must be in (0, 1]")
    if model.imgsz < 160:
        raise ConfigError("model.imgsz must be >= 160")

    zones: list[ZoneConfig] = []
    seen_zone_ids: set[str] = set()
    for i, z in enumerate(data.get("zones") or []):
        zid = str(z.get("id", f"Z{i + 1}"))
        if zid in seen_zone_ids:
            raise ConfigError(f"Duplicate zone id: {zid}")
        seen_zone_ids.add(zid)
        poly = _points(z.get("polygon"), f"zones[{i}].polygon", minimum=3)
        capacity = int(z.get("capacity", 3))
        if capacity <= 0:
            raise ConfigError(f"zones[{i}].capacity must be positive")
        limit = z.get("speed_limit_kmh")
        zones.append(
            ZoneConfig(
                id=zid,
                name=str(z.get("name", zid)),
                polygon=poly,
                capacity=capacity,
                allowed_directions=tuple(str(d) for d in (z.get("allowed_directions") or ())),
                speed_limit_kmh=float(limit) if limit is not None else None,
            )
        )
    if not zones:
        raise ConfigError("At least one zone is required")

    lines: list[LineConfig] = []
    seen_line_ids: set[str] = set()
    for i, ln in enumerate(data.get("lines") or []):
        lid = str(ln.get("id", f"L{i + 1}"))
        if lid in seen_line_ids:
            raise ConfigError(f"Duplicate line id: {lid}")
        seen_line_ids.add(lid)
        p1 = _pair(ln.get("p1"), f"lines[{i}].p1")
        p2 = _pair(ln.get("p2"), f"lines[{i}].p2")
        if abs(p1[0] - p2[0]) + abs(p1[1] - p2[1]) < 1e-6:
            raise ConfigError(f"lines[{i}] endpoints must differ")
        lines.append(
            LineConfig(
                id=lid,
                name=str(ln.get("name", lid)),
                p1=p1,
                p2=p2,
                positive_direction=str(ln.get("positive_direction", "Positive")),
                negative_direction=str(ln.get("negative_direction", "Negative")),
            )
        )
    if not lines:
        raise ConfigError("At least one counting line is required")

    s = data.get("speed") or {}
    hom = s.get("homography") or {}
    img_pts = _points(hom["image_points"], "speed.homography.image_points", 4) if hom.get("image_points") else ()
    world_pts = _points(hom["world_points"], "speed.homography.world_points", 4) if hom.get("world_points") else ()
    if img_pts and len(img_pts) != 4 or world_pts and len(world_pts) != 4:
        raise ConfigError("speed.homography requires exactly 4 image and 4 world points")
    if bool(img_pts) != bool(world_pts):
        raise ConfigError("speed.homography needs both image_points and world_points")
    speed = SpeedConfig(
        enabled=bool(s.get("enabled", True)),
        window_seconds=float(s.get("window_seconds", 0.8)),
        min_interval_seconds=float(s.get("min_interval_seconds", 0.25)),
        smoothing=float(s.get("smoothing", 0.45)),
        max_kmh=float(s.get("max_kmh", 160.0)),
        homography_image_points=img_pts,
        homography_world_points=world_pts,
        meters_per_pixel=float(s["meters_per_pixel"]) if s.get("meters_per_pixel") is not None else None,
    )
    if speed.enabled and not (speed.homography_image_points or speed.meters_per_pixel):
        raise ConfigError("speed is enabled but no calibration (homography or meters_per_pixel) is configured")
    if not 0.0 <= speed.smoothing < 1.0:
        raise ConfigError("speed.smoothing must be in [0, 1)")

    a = data.get("analytics") or {}
    thresholds = _pair(a.get("congestion_thresholds", [0.35, 0.65]), "analytics.congestion_thresholds")
    weights = _pair(a.get("congestion_weights", [0.55, 0.45]), "analytics.congestion_weights")
    if not 0 <= thresholds[0] < thresholds[1] <= 1:
        raise ConfigError("congestion_thresholds must satisfy 0 <= low < high <= 1")
    if weights[0] < 0 or weights[1] < 0 or weights[0] + weights[1] <= 0:
        raise ConfigError("congestion_weights must be non-negative and sum to > 0")
    analytics = AnalyticsConfig(
        free_flow_kmh=float(a.get("free_flow_kmh", 85.0)),
        congestion_thresholds=thresholds,
        congestion_weights=weights,
        speeding_tolerance_kmh=float(a.get("speeding_tolerance_kmh", 10.0)),
        speeding_min_streak=max(1, int(a.get("speeding_min_streak", 4))),
        speeding_min_y_ratio=min(1.0, max(0.0, float(a.get("speeding_min_y_ratio", 0.50)))),
        track_ttl_seconds=float(a.get("track_ttl_seconds", 6.0)),
        max_crossing_gap_seconds=float(a.get("max_crossing_gap_seconds", 2.0)),
        track_history_seconds=float(a.get("track_history_seconds", 2.5)),
    )
    if analytics.free_flow_kmh <= 0:
        raise ConfigError("analytics.free_flow_kmh must be positive")

    return AppConfig(
        name=str(data.get("name", "TrafficLens scenario")),
        coordinate_space=coordinate_space,
        process_width=int(data["process_width"]) if data.get("process_width") else None,
        frame_stride=max(1, int(data.get("frame_stride", 1))),
        model=model,
        zones=tuple(zones),
        lines=tuple(lines),
        speed=speed,
        analytics=analytics,
        source_path=source_path,
    )


def load_config(path: str | Path) -> AppConfig:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return parse_config(data, source_path=str(path))


def build_auto_config(
    width: int,
    height: int,
    *,
    line_y_ratio: float = 0.62,
    capacity: int = 8,
    confidence: float = 0.35,
    weights: str = "yolo11n.pt",
    imgsz: int = 960,
    device: str = "cpu",
) -> AppConfig:
    """Generic two-zone / one-line preset for arbitrary uploaded videos.

    It assumes traffic flows across a horizontal line. For production use,
    calibrate lanes, lines and speed scale in a YAML scenario file.
    """
    if not 0.1 <= line_y_ratio <= 0.9:
        raise ConfigError("line_y_ratio must be between 0.1 and 0.9")
    w, h = int(width), int(height)
    y = int(round(h * line_y_ratio))
    gap = max(4, int(round(h * 0.015)))
    data = {
        "name": "通用双区预设 · 上传视频",
        "coordinate_space": [w, h],
        "process_width": min(w, 1280),
        "model": {
            "weights": weights,
            "confidence": confidence,
            "iou": 0.5,
            "imgsz": imgsz,
            "classes": [2, 3, 5, 7],
            "tracker": "bytetrack.yaml",
            "device": device,
        },
        "zones": [
            {
                "id": "UPPER",
                "name": "画面上方区域",
                "polygon": [[0, 0], [w, 0], [w, max(1, y - gap)], [0, max(1, y - gap)]],
                "capacity": capacity,
                "allowed_directions": [],
            },
            {
                "id": "LOWER",
                "name": "画面下方区域",
                "polygon": [[0, min(h - 1, y + gap)], [w, min(h - 1, y + gap)], [w, h], [0, h]],
                "capacity": capacity,
                "allowed_directions": [],
            },
        ],
        "lines": [
            {
                "id": "LINE-1",
                "name": "LINE-1",
                "p1": [int(w * 0.03), y],
                "p2": [int(w * 0.97), y],
                "positive_direction": "Down",
                "negative_direction": "Up",
            }
        ],
        "speed": {"enabled": False},
        "analytics": {"free_flow_kmh": 60.0, "congestion_thresholds": [0.35, 0.65]},
    }
    return parse_config(data)


def config_to_dict(config: AppConfig) -> dict[str, Any]:
    """Serialize an AppConfig into a JSON-friendly dictionary."""
    return {
        "name": config.name,
        "coordinate_space": list(config.coordinate_space),
        "process_width": config.process_width,
        "frame_stride": config.frame_stride,
        "model": {
            "weights": config.model.weights,
            "confidence": config.model.confidence,
            "iou": config.model.iou,
            "imgsz": config.model.imgsz,
            "classes": list(config.model.classes),
            "tracker": config.model.tracker,
            "device": config.model.device,
        },
        "zones": [
            {
                "id": z.id,
                "name": z.name,
                "polygon": [list(p) for p in z.polygon],
                "capacity": z.capacity,
                "allowed_directions": list(z.allowed_directions),
                "speed_limit_kmh": z.speed_limit_kmh,
            }
            for z in config.zones
        ],
        "lines": [
            {
                "id": line.id,
                "name": line.name,
                "p1": list(line.p1),
                "p2": list(line.p2),
                "positive_direction": line.positive_direction,
                "negative_direction": line.negative_direction,
            }
            for line in config.lines
        ],
        "speed": {
            "enabled": config.speed.enabled,
            "window_seconds": config.speed.window_seconds,
            "min_interval_seconds": config.speed.min_interval_seconds,
            "smoothing": config.speed.smoothing,
            "max_kmh": config.speed.max_kmh,
            "meters_per_pixel": config.speed.meters_per_pixel,
            "homography": {
                "image_points": [list(p) for p in config.speed.homography_image_points],
                "world_points": [list(p) for p in config.speed.homography_world_points],
            },
        },
        "analytics": {
            "free_flow_kmh": config.analytics.free_flow_kmh,
            "congestion_thresholds": list(config.analytics.congestion_thresholds),
            "congestion_weights": list(config.analytics.congestion_weights),
            "speeding_tolerance_kmh": config.analytics.speeding_tolerance_kmh,
            "speeding_min_streak": config.analytics.speeding_min_streak,
            "speeding_min_y_ratio": config.analytics.speeding_min_y_ratio,
            "track_ttl_seconds": config.analytics.track_ttl_seconds,
            "max_crossing_gap_seconds": config.analytics.max_crossing_gap_seconds,
            "track_history_seconds": config.analytics.track_history_seconds,
        },
    }


def iter_zone_ids(config: AppConfig) -> Iterable[str]:
    return (z.id for z in config.zones)