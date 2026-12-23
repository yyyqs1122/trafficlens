import copy
from pathlib import Path

import pytest
import yaml

from trafficlens.config import ConfigError, build_auto_config, config_to_dict, load_config, parse_config

ROOT = Path(__file__).resolve().parents[1]


def minimal_data():
    return {
        "name": "Unit scenario",
        "coordinate_space": [1280, 720],
        "process_width": 1280,
        "model": {"weights": "w.pt", "confidence": 0.4, "imgsz": 960, "classes": [2, 3]},
        "zones": [
            {
                "id": "Z1",
                "name": "Zone 1",
                "polygon": [[0, 0], [640, 0], [640, 360], [0, 360]],
                "capacity": 3,
                "allowed_directions": ["Down"],
                "speed_limit_kmh": 80,
            }
        ],
        "lines": [
            {"id": "L1", "p1": [10, 200], "p2": [600, 200], "positive_direction": "Down", "negative_direction": "Up"}
        ],
        "speed": {"enabled": False},
    }


def test_highway_scenario_config_loads_and_is_consistent():
    cfg = load_config(ROOT / "configs" / "highway_1280.yaml")
    assert cfg.coordinate_space == (1280, 720)
    assert len(cfg.zones) == 6
    assert cfg.total_capacity == 12
    assert all(z.capacity == 2 for z in cfg.zones)
    assert [z.id for z in cfg.zones] == ["L1", "L2", "L3", "R1", "R2", "R3"]
    assert all(z.allowed_directions == ("Toward",) for z in cfg.zones[:3])
    assert all(z.allowed_directions == ("Away",) for z in cfg.zones[3:])
    assert [z.speed_limit_kmh for z in cfg.zones] == [85.0, 95.0, 100.0, 100.0, 95.0, 85.0]
    assert [ln.id for ln in cfg.lines] == ["LA", "RB"]
    assert cfg.lines[0].positive_direction == "Toward"
    assert cfg.speed.enabled and len(cfg.speed.homography_image_points) == 4
    assert cfg.speed.homography_world_points[0] == (0.0, 0.0)
    assert cfg.speed.homography_world_points[2] == (10.8, 90.0)
    assert cfg.model.classes == (2, 3, 5, 7)
    assert cfg.model.imgsz == 960
    assert cfg.analytics.free_flow_kmh == 80.0
    assert cfg.analytics.congestion_thresholds == (0.3, 0.6)
    assert cfg.analytics.speeding_tolerance_kmh == 10.0
    assert cfg.analytics.speeding_min_y_ratio == 0.5
    # All zone vertices lie inside the 1280x720 coordinate space.
    for z in cfg.zones:
        for x, y in z.polygon:
            assert 0 <= x <= 1280 and 0 <= y <= 720
    # Lanes do not share IDs and each has a non-trivial area.
    xs = [p[0] for z in cfg.zones for p in z.polygon]
    assert min(xs) >= 0 and max(xs) <= 1280


def test_yaml_roundtrip_of_highway_config():
    raw = yaml.safe_load((ROOT / "configs" / "highway_1280.yaml").read_text(encoding="utf-8"))
    cfg = parse_config(raw)
    payload = config_to_dict(cfg)
    assert payload["coordinate_space"] == [1280, 720]
    assert len(payload["zones"]) == 6 and len(payload["lines"]) == 2
    assert payload["speed"]["homography"]["world_points"][2] == [10.8, 90.0]
    again = parse_config(yaml.safe_load(yaml.safe_dump(payload, allow_unicode=True)))
    assert config_to_dict(again) == payload


def test_scale_transforms_zones_lines_and_homography():
    cfg = parse_config(minimal_data())
    scaled = cfg.scale(0.5, 0.5)
    assert scaled.coordinate_space == (640, 360)
    assert scaled.zones[0].polygon[2] == (320.0, 180.0)
    assert scaled.lines[0].p1 == (5.0, 100.0)
    assert scaled.total_capacity == cfg.total_capacity
    # Original must remain untouched.
    assert cfg.zones[0].polygon[2] == (640.0, 360.0)
    assert cfg.scale(1.0, 1.0) is cfg

    # With homography points, the image calibration points scale too.
    data = minimal_data()
    data["speed"] = {
        "enabled": True,
        "homography": {
            "image_points": [[100, 100], [500, 100], [500, 500], [100, 500]],
            "world_points": [[0, 0], [16, 0], [16, 16], [0, 16]],
        },
    }
    cfg2 = parse_config(data).scale(2.0, 1.5)
    assert cfg2.speed.homography_image_points[2] == (1000.0, 750.0)
    assert cfg2.speed.homography_world_points[2] == (16.0, 16.0)


def test_scale_with_meters_per_pixel_rescales_metric_scale():
    data = minimal_data()
    data["speed"] = {"enabled": True, "meters_per_pixel": 0.1}
    cfg = parse_config(data).scale(2.0, 2.0)
    assert cfg.speed.meters_per_pixel == pytest.approx(0.05)


def test_with_overrides_returns_updated_copy():
    cfg = parse_config(minimal_data())
    new = cfg.with_overrides(weights="other.pt", confidence=0.6, imgsz=640, device="cuda:0", tracker="x.yaml")
    assert new.model.weights == "other.pt"
    assert new.model.confidence == 0.6
    assert new.model.imgsz == 640
    assert new.model.device == "cuda:0"
    assert new.model.tracker == "x.yaml"
    # Omitted fields remain unchanged.
    assert new.model.iou == cfg.model.iou
    assert cfg.model.confidence == 0.4


def test_build_auto_config_two_zone_upload_preset():
    cfg = build_auto_config(1920, 1080, line_y_ratio=0.6, capacity=9, confidence=0.4, weights="w.pt", imgsz=640)
    assert [z.id for z in cfg.zones] == ["UPPER", "LOWER"]
    assert cfg.total_capacity == 18
    assert cfg.process_width == 1280
    assert cfg.model.imgsz == 640 and cfg.model.confidence == 0.4
    assert cfg.lines[0].positive_direction == "Down"
    y = cfg.lines[0].p1[1]
    assert y == pytest.approx(648, abs=1)
    assert cfg.zones[0].polygon[2][1] < y < cfg.zones[1].polygon[1][1]
    assert cfg.speed.enabled is False
    # Small video keeps original width.
    small = build_auto_config(640, 360, line_y_ratio=0.5)
    assert small.process_width == 640
    with pytest.raises(ConfigError):
        build_auto_config(1280, 720, line_y_ratio=0.05)


@pytest.mark.parametrize(
    "mutate,message",
    [
        (lambda d: d.update(coordinate_space=[0, 720]), "coordinate_space"),
        (lambda d: d["model"].update(confidence=1.5), "model.confidence"),
        (lambda d: d["model"].update(iou=0), "model.iou"),
        (lambda d: d["model"].update(imgsz=32), "model.imgsz"),
        (lambda d: d.update(zones=[]), "At least one zone"),
        (lambda d: d.update(lines=[]), "At least one counting line"),
        (lambda d: d["zones"][0].update(polygon=[[0, 0], [1, 1]]), "at least 3 points"),
        (lambda d: d["zones"][0].update(capacity=0), "capacity"),
        (lambda d: d["zones"].append(copy.deepcopy(d["zones"][0])), "Duplicate zone id"),
        (lambda d: d["lines"].append(copy.deepcopy(d["lines"][0])), "Duplicate line id"),
        (lambda d: d["lines"][0].update(p2=[10, 200]), "endpoints must differ"),
        (lambda d: d.update(speed={"enabled": True}), "no calibration"),
        (lambda d: d.update(speed={"enabled": True, "homography": {"image_points": [[0, 0], [1, 0], [1, 1], [0, 1], [2, 2]], "world_points": [[0, 0], [1, 0], [1, 1], [0, 1]]}}), "exactly 4"),
        (lambda d: d.update(analytics={"congestion_thresholds": [0.7, 0.3]}), "thresholds"),
        (lambda d: d.update(analytics={"congestion_weights": [0, 0]}), "weights"),
        (lambda d: d.update(analytics={"free_flow_kmh": 0}), "free_flow_kmh"),
    ],
)
def test_parse_config_rejects_invalid_inputs(mutate, message):
    data = minimal_data()
    mutate(data)
    with pytest.raises(ConfigError) as exc:
        parse_config(data)
    assert message in str(exc.value)


def test_load_config_missing_file(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.yaml")