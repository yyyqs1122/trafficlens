import pytest

from trafficlens.analytics import (
    FlowAnalyzer,
    classify_level,
    compute_congestion,
    smooth_speed,
)
from trafficlens.config import parse_config


def toy_data(*, speed=False, bottom_limit=None):
    data = {
        "name": "Toy two-zone scenario",
        "coordinate_space": [1000, 600],
        "model": {"weights": "dummy.pt", "classes": [2, 3]},
        "zones": [
            {
                "id": "TOP",
                "name": "Top",
                "polygon": [[0, 0], [1000, 0], [1000, 299], [0, 299]],
                "capacity": 4,
                "allowed_directions": ["Down"],
            },
            {
                "id": "BOTTOM",
                "name": "Bottom",
                "polygon": [[0, 301], [1000, 301], [1000, 600], [0, 600]],
                "capacity": 4,
                "allowed_directions": ["Down"],
                "speed_limit_kmh": bottom_limit,
            },
        ],
        "lines": [
            {
                "id": "L1",
                "p1": [100, 300],
                "p2": [900, 300],
                "positive_direction": "Down",
                "negative_direction": "Up",
            }
        ],
        "speed": {"enabled": False},
        "analytics": {
            "free_flow_kmh": 60,
            "congestion_thresholds": [0.3, 0.6],
            "congestion_weights": [0.55, 0.45],
            "track_ttl_seconds": 6.0,
            "max_crossing_gap_seconds": 2.0,
            "track_history_seconds": 2.5,
        },
    }
    if speed:
        data["speed"] = {
            "enabled": True,
            "window_seconds": 0.8,
            "min_interval_seconds": 0.25,
            "smoothing": 0.5,
            "max_kmh": 160,
            "homography": {
                "image_points": [[100, 100], [900, 100], [900, 500], [100, 500]],
                "world_points": [[0, 0], [32, 0], [32, 16], [0, 16]],
            },
        }
        data["analytics"]["speeding_tolerance_kmh"] = 5
        data["analytics"]["speeding_min_streak"] = 3
        data["analytics"]["speeding_min_y_ratio"] = 0.5
    return data


def det(tid, cx, bottom_y, cls="car", cls_id=2, w=40, h=60, conf=0.9):
    return {
        "track_id": tid,
        "class_id": cls_id,
        "class_name": cls,
        "confidence": conf,
        "xyxy": (cx - w / 2, bottom_y - h, cx + w / 2, bottom_y),
    }


def test_classify_level_boundaries():
    t = (0.3, 0.6)
    assert classify_level(0.0, t) == "Free"
    assert classify_level(0.2999, t) == "Free"
    assert classify_level(0.3, t) == "Slow"
    assert classify_level(0.5999, t) == "Slow"
    assert classify_level(0.6, t) == "Congested"
    assert classify_level(1.0, t) == "Congested"


def test_compute_congestion_density_only_and_fused_score():
    thresholds = (0.3, 0.6)
    score, level = compute_congestion(0, 10, None, 80, thresholds)
    assert score == pytest.approx(0.0) and level == "Free"
    score, level = compute_congestion(5, 10, None, 80, thresholds)
    assert score == pytest.approx(0.5) and level == "Slow"
    # Density 0.5, speed 40 vs free flow 80 => (0.55*0.5 + 0.45*0.5)
    score, level = compute_congestion(5, 10, 40, 80, thresholds, (0.55, 0.45))
    assert score == pytest.approx(0.5) and level == "Slow"
    score, level = compute_congestion(10, 10, 0, 80, thresholds)
    assert score == pytest.approx(1.0) and level == "Congested"
    # Speeds above free flow are clipped, leaving only the density term.
    score, level = compute_congestion(2, 10, 120, 80, thresholds, (0.55, 0.45))
    assert score == pytest.approx(0.11) and level == "Free"
    # Weights are normalized by their sum.
    score, _ = compute_congestion(5, 10, 0, 80, thresholds, (1.0, 1.0))
    assert score == pytest.approx(0.75)
    # Active count and capacity are clipped to [0, 1].
    score, _ = compute_congestion(30, 10, None, 80, thresholds)
    assert score == pytest.approx(1.0)
    with pytest.raises(ValueError):
        compute_congestion(1, 0, None, 80, thresholds)


def test_smooth_speed_ema():
    assert smooth_speed(None, 42.0, 0.5) == 42.0
    assert smooth_speed(40.0, 50.0, 0.5) == pytest.approx(45.0)
    assert smooth_speed(40.0, 50.0, 0.2) == pytest.approx(42.0)


def test_line_crossing_counts_once_and_assigns_direction_zone_class():
    cfg = parse_config(toy_data())
    an = FlowAnalyzer(cfg)
    assert cfg.total_capacity == 8

    # One car moves down across the line: frame 0..10, y from 250 to 350.
    for i in range(11):
        y = 250 + 10 * i
        an.update(i, 0.1 * i, [det(1, 500, y, "car", 2)])

    events = [e for e in an.events if e["type"] == "crossing"]
    assert len(events) == 1
    ev = events[0]
    assert ev["track_id"] == 1
    assert ev["direction"] == "Down"
    assert ev["line_id"] == "L1"
    assert ev["zone_id"] == "BOTTOM"
    assert ev["class_name"] == "car"
    assert an.total_count == 1
    assert dict(an.counted_by_direction) == {"Down": 1}
    assert an.zone_stats["BOTTOM"]["total"] == 1
    assert an.alerts.get("wrong_way", 0) == 0

    # Reverse the same track ID: deduplicated by (track_id, line_id).
    for i in range(11, 21):
        y = 350 - 10 * (i - 10)
        an.update(i, 0.1 * i, [det(1, 500, y, "car", 2)])
    assert an.total_count == 1
    assert len([e for e in an.events if e["type"] == "crossing"]) == 1


def test_wrong_way_alert_when_crossing_direction_not_allowed():
    cfg = parse_config(toy_data())
    an = FlowAnalyzer(cfg)
    # Track 7 moves upward: from BOTTOM across the line into TOP (allowed: Down).
    for i in range(9):
        y = 360 - 15 * i  # 360 -> 240, crossing y=300 between frames 4 and 5
        an.update(i, 0.1 * i, [det(7, 400, y, "truck", 3)])

    crossing = [e for e in an.events if e["type"] == "crossing"]
    wrong = [e for e in an.events if e["type"] == "wrong_way"]
    assert len(crossing) == 1 and crossing[0]["direction"] == "Up"
    assert crossing[0]["zone_id"] == "TOP"
    assert crossing[0]["class_name"] == "truck"
    assert len(wrong) == 1
    assert an.alerts["wrong_way"] == 1
    # Counted as a crossing as well.
    assert an.total_count == 1


def test_track_stopping_on_line_then_reversing_is_not_counted():
    cfg = parse_config(toy_data())
    an = FlowAnalyzer(cfg)
    # Approach, land exactly on y=300, then retreat to the original side.
    for i, y in enumerate([250, 275, 300, 275, 250]):
        an.update(i, 0.1 * i, [det(8, 500, y)])
    assert an.total_count == 0
    assert an.alerts.get("wrong_way", 0) == 0
    # The track is remembered as still being on the original side.
    assert an.tracks[8].line_sides["L1"] < 0


def test_no_double_count_across_ttl_and_reused_track_id():
    cfg = parse_config(toy_data())
    an = FlowAnalyzer(cfg)
    for i in range(11):
        an.update(i, 0.1 * i, [det(3, 500, 250 + 10 * i)])
    assert an.total_count == 1
    # Keep updating with no detections until the track is pruned after TTL=6s.
    t = 1.0
    while t < 9.0:
        t = round(t + 0.5, 3)
        an.update(int(t * 10), t, [])
    assert 3 not in an.tracks
    # Same track ID reappears and crosses upward: already counted for L1.
    an.update(95, 9.5, [det(3, 500, 350)])
    an.update(96, 9.6, [det(3, 500, 250)])
    assert an.total_count == 1
    assert an.alerts.get("wrong_way", 0) == 0


def test_speed_estimation_with_known_affine_homography_and_crossing_event():
    # 25 px/frame at 10 fps, 0.04 m/px => 1 m / 0.1 s = 10 m/s = 36 km/h.
    cfg = parse_config(toy_data(speed=True))
    an = FlowAnalyzer(cfg)
    assert an.mapper.mode == "homography"
    for i in range(18):
        y = 60 + 25 * i  # 60, 85, ..., 310 (crosses y=300 at frame 10)
        an.update(i, round(0.1 * i, 3), [det(5, 500, y)])

    crossing = [e for e in an.events if e["type"] == "crossing"]
    assert len(crossing) == 1
    assert crossing[0]["frame"] == 10
    assert crossing[0]["speed_kmh"] == pytest.approx(36.0, abs=4.0)
    # The final smoothed speed should be close to the true 36 km/h.
    row = an.update(18, 1.8, [det(5, 500, 60 + 25 * 18)])
    assert row["mean_speed_kmh"] == pytest.approx(36.0, abs=4.0)


def test_speeding_requires_streak_and_minimum_y():
    cfg = parse_config(toy_data(speed=True, bottom_limit=20))
    assert cfg.zones[0].speed_limit_kmh is None
    assert cfg.zones[1].speed_limit_kmh == 20
    an = FlowAnalyzer(cfg)
    # Start above the minimum y; at 36 km/h every frame exceeds 20+5.
    for i in range(18):
        y = 60 + 25 * i
        an.update(i, round(0.1 * i, 3), [det(5, 500, y)])

    speeding = [e for e in an.events if e["type"] == "speeding"]
    assert len(speeding) == 1
    ev = speeding[0]
    # Frame 10 is at y=310; streak reaches 3 at frame 12.
    assert ev["frame"] == 12
    assert ev["zone_id"] == "BOTTOM"
    assert ev["y"] > 300
    assert an.alerts["speeding"] == 1
    # Reported only once per track.
    for i in range(18, 22):
        an.update(i, round(0.1 * i, 3), [det(5, 500, 60 + 25 * i)])
    assert len([e for e in an.events if e["type"] == "speeding"]) == 1


def test_far_from_camera_does_not_trigger_speeding():
    data = toy_data(speed=True, bottom_limit=20)
    # Give TOP a low limit too; y is below min_y (300) while in TOP, so no alert.
    data["zones"][0]["speed_limit_kmh"] = 20
    cfg = parse_config(data)
    an = FlowAnalyzer(cfg)
    for i in range(9):  # frames 0..8, y up to 260 (all in TOP, y < 300)
        an.update(i, round(0.1 * i, 3), [det(5, 500, 60 + 25 * i)])
    assert [e for e in an.events if e["type"] == "speeding"] == []


def test_keypoint_speed_rejects_teleport_and_clips_max():
    data = toy_data(speed=True)
    data["speed"]["max_kmh"] = 100  # teleport threshold = 150 km/h
    cfg = parse_config(data)
    an = FlowAnalyzer(cfg)
    an.update(0, 0.0, [det(9, 500, 100)])
    an.update(1, 0.1, [det(9, 500, 110)])
    an.update(2, 0.2, [det(9, 500, 120)])
    an.update(3, 0.3, [det(9, 500, 130)])
    prev_speed = an.tracks[9].speed_kmh
    assert prev_speed is not None and prev_speed > 0
    # Jump from y=100 (t=0) to y=580 (t=0.4): 19.2 m / 0.4 s = 172.8 km/h > 150 => ignored.
    an.update(4, 0.4, [det(9, 500, 580)])
    assert an.tracks[9].speed_kmh == prev_speed

    # A second track with a fast but plausible jump (118.8 km/h) is clipped to max_kmh.
    an.update(0, 0.0, [det(10, 500, 100)])
    an.update(1, 0.1, [det(10, 500, 110)])
    an.update(2, 0.2, [det(10, 500, 120)])
    an.update(3, 0.3, [det(10, 500, 130)])
    an.update(4, 0.4, [det(10, 500, 430)])
    # Raw 118.8 km/h is clipped to max_kmh=100, then EMA-smoothed with the previous 14.4 km/h.
    assert an.tracks[10].speed_kmh == pytest.approx(0.5 * 100.0 + 0.5 * 14.4)


def test_frame_rows_congestion_and_summary_fields():
    cfg = parse_config(toy_data())
    an = FlowAnalyzer(cfg)
    # Two vehicles in zones (TOP and BOTTOM), capacity total 8, no speed configured.
    res = an.update(0, 0.0, [det(1, 300, 100), det(2, 700, 500)])
    row = res["row"]
    assert row["active_vehicles"] == 2
    assert row["in_zone_vehicles"] == 2
    assert row["congestion_index"] == pytest.approx(25.0)  # 2/8 density
    assert row["congestion_level"] == "Free"
    assert row["avg_speed_kmh"] is None

    # Three active in zone => 3/8 = 37.5 => Slow.
    res = an.update(1, 0.1, [det(1, 300, 110), det(2, 700, 510), det(3, 320, 150)])
    assert res["row"]["congestion_index"] == pytest.approx(37.5)
    assert res["row"]["congestion_level"] == "Slow"
    assert res["row"]["counted_cars"] == 0
    assert res["row"]["active_cars"] == 3

    # Move track 4 down across the line; final summary links rows, counts, events and durations.
    for i in range(12):
        an.update(2 + i, round(0.1 * (2 + i), 3), [det(4, 600, 250 + 10 * i, "truck", 3)])
    summary = an.summary(
        {
            "duration_sec": 1.4,
            "frame_interval_sec": 0.1,
            "video": {"filename": "toy.mp4"},
            "model": {"weights": "dummy.pt"},
            "runtime": {"elapsed_sec": 0.5},
        }
    )
    assert summary["scenario"] == "Toy two-zone scenario"
    assert summary["totals"]["crossed_vehicles"] == 1
    assert summary["totals"]["unique_tracked_crossed"] == 1
    assert summary["totals"]["by_class"] == {"truck": 1}
    assert summary["totals"]["by_direction"] == {"Down": 1}
    assert summary["totals"]["by_line"]["L1"]["Down"] == 1
    assert summary["totals"]["flow_rate_vph"] == pytest.approx(1 / 1.4 * 3600, abs=0.1)
    assert summary["totals"]["in_zone_peak"] >= 3
    assert summary["speed"]["enabled"] is False
    assert summary["speed"]["avg_kmh"] is None
    assert summary["congestion"]["peak_level"] == "Slow"
    assert sum(summary["congestion"]["level_duration_sec"].values()) == pytest.approx(1.4, abs=0.05)
    assert len(summary["timeline"]) <= 90
    assert len(summary["events"]) == len(an.events)
    zone_bottom = [z for z in summary["zones"] if z["id"] == "BOTTOM"][0]
    assert zone_bottom["total"] == 1 and zone_bottom["by_class"] == {"truck": 1}


def test_update_handles_empty_detections_and_prunes_stale_tracks():
    cfg = parse_config(toy_data())
    an = FlowAnalyzer(cfg)
    an.update(0, 0.0, [det(1, 300, 100)])
    assert 1 in an.tracks
    res = an.update(1, 3.0, [])
    assert res["row"]["active_vehicles"] == 0
    assert 1 in an.tracks  # 3s < TTL 6s
    an.update(2, 7.0, [])
    assert 1 not in an.tracks  # pruned after TTL