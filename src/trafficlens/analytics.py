"""Stateful traffic analytics: line crossing, lane assignment, speed, alerts and congestion."""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from statistics import mean
from typing import Any, Iterable

import numpy as np

from .config import AppConfig
from .geometry import (
    GroundPlaneMapper,
    Point,
    anchor_point,
    crossing_at_point,
    detect_line_crossing,
    find_zone,
    point_in_polygon,
    side_of_line,
)

LEVEL_FREE = "Free"
LEVEL_SLOW = "Slow"
LEVEL_CONGESTED = "Congested"
LEVEL_LABELS_ZH = {LEVEL_FREE: "畅通", LEVEL_SLOW: "缓行", LEVEL_CONGESTED: "拥堵"}


def classify_level(score: float, thresholds: tuple[float, float]) -> str:
    """Classify a normalized congestion score in [0, 1]."""
    if score < thresholds[0]:
        return LEVEL_FREE
    if score < thresholds[1]:
        return LEVEL_SLOW
    return LEVEL_CONGESTED


def compute_congestion(
    active_in_zone: int,
    capacity: int,
    mean_speed_kmh: float | None,
    free_flow_kmh: float,
    thresholds: tuple[float, float],
    weights: tuple[float, float] = (0.55, 0.45),
) -> tuple[float, str]:
    """Compute a 0..1 congestion score from density and speed ratio.

    density = min(1, active_in_zone / capacity)
    speed_ratio = clip(mean_speed / free_flow, 0, 1)
    score = w_density * density + w_speed * (1 - speed_ratio)

    If speed is unavailable, the score falls back to density only so that missing
    calibration does not artificially trigger congestion.
    """
    if capacity <= 0:
        raise ValueError("capacity must be positive")
    density = min(1.0, max(0.0, active_in_zone / float(capacity)))
    if mean_speed_kmh is None:
        score = density
    else:
        speed_ratio = min(1.0, max(0.0, mean_speed_kmh / float(free_flow_kmh)))
        wd, ws = weights
        total_w = wd + ws
        score = (wd * density + ws * (1.0 - speed_ratio)) / total_w
    score = min(1.0, max(0.0, score))
    return score, classify_level(score, thresholds)


def smooth_speed(previous: float | None, measurement: float, alpha: float) -> float:
    """Exponential moving average where alpha is the weight of the new measurement."""
    if previous is None:
        return float(measurement)
    return float(alpha * measurement + (1.0 - alpha) * previous)


@dataclass
class TrackState:
    track_id: int
    class_id: int
    class_name: str
    anchor: Point
    last_time: float
    last_frame: int
    zone_id: str | None
    history: deque[tuple[float, float, float, float | None, float | None]] = field(default_factory=deque)
    speed_kmh: float | None = None
    speeding_streak: int = 0
    speeding_reported: bool = False
    xyxy: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    confidence: float = 0.0
    # Last non-zero signed side per counting line; lets a track that lands
    # exactly on a line for one frame still be counted when it moves off it.
    line_sides: dict[str, float] = field(default_factory=dict)


class FlowAnalyzer:
    """Consumes per-frame tracked detections and produces traffic analytics."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.mapper = GroundPlaneMapper(
            homography_image_points=config.speed.homography_image_points,
            homography_world_points=config.speed.homography_world_points,
            meters_per_pixel=config.speed.meters_per_pixel,
        )
        self.tracks: dict[int, TrackState] = {}
        self.events: list[dict[str, Any]] = []
        self.frame_rows: list[dict[str, Any]] = []
        self.counted_pairs: set[tuple[int, str]] = set()
        self.total_count = 0
        self.counted_by_class: Counter[str] = Counter()
        self.counted_by_direction: Counter[str] = Counter()
        self.counted_by_line: dict[str, Counter[str]] = {line.id: Counter() for line in config.lines}
        self.zone_config = {z.id: z for z in config.zones}
        self.zone_stats: dict[str, dict[str, Any]] = {
            z.id: {
                "id": z.id,
                "name": z.name,
                "capacity": z.capacity,
                "total": 0,
                "by_class": Counter(),
                "by_direction": Counter(),
                "speed_sum": 0.0,
                "speed_n": 0,
                "active_max": 0,
            }
            for z in config.zones
        }
        self.alerts = Counter()
        self.peak_active = 0
        self._event_seq = 0

    # ------------------------------------------------------------------ events
    def _add_event(self, event_type: str, track: TrackState, **payload: Any) -> dict[str, Any]:
        self._event_seq += 1
        event = {
            "event_id": self._event_seq,
            "type": event_type,
            "track_id": track.track_id,
            "class_name": track.class_name,
            "speed_kmh": round(track.speed_kmh, 1) if track.speed_kmh is not None else None,
            **payload,
        }
        self.events.append(event)
        return event

    # ------------------------------------------------------------------- speed
    def _estimate_speed(self, track: TrackState, now: float, anchor: Point) -> float | None:
        if not (self.config.speed.enabled and self.mapper.calibrated):
            return None
        min_dt = self.config.speed.min_interval_seconds
        target = now - self.config.speed.window_seconds
        candidates = [h for h in track.history if now - h[0] >= min_dt and now - h[0] > 0]
        if not candidates:
            return None
        # Pick the sample whose timestamp is closest to the target age.
        sample = min(candidates, key=lambda h: abs(h[0] - target))
        dt = now - sample[0]
        if dt <= 1e-6:
            return None
        world_now = self.mapper.to_world(anchor)
        if world_now is None:
            return None
        if sample[3] is not None and sample[4] is not None:
            dist = float(np.hypot(world_now[0] - sample[3], world_now[1] - sample[4]))
        else:
            prev_world = self.mapper.to_world((sample[1], sample[2]))
            if prev_world is None:
                return None
            dist = float(np.hypot(world_now[0] - prev_world[0], world_now[1] - prev_world[1]))
        raw_kmh = dist / dt * 3.6
        # Reject teleport-like jumps caused by tracker ID switches or bad boxes.
        if not np.isfinite(raw_kmh) or raw_kmh > self.config.speed.max_kmh * 1.5:
            return None
        raw_kmh = min(raw_kmh, self.config.speed.max_kmh)
        return smooth_speed(track.speed_kmh, raw_kmh, self.config.speed.smoothing)

    # ------------------------------------------------------------------ update
    def update(self, frame_idx: int, time_sec: float, detections: Iterable[dict[str, Any]]) -> dict[str, Any]:
        detections = list(detections)
        a = self.config.analytics
        active_ids: set[int] = set()
        active_boxes: list[dict[str, Any]] = []
        zone_active: Counter[str] = Counter()
        active_class: Counter[str] = Counter()
        active_speeds: list[float] = []

        for det in detections:
            tid = int(det["track_id"])
            xyxy = tuple(float(v) for v in det["xyxy"])
            anchor = anchor_point(xyxy)
            class_name = str(det["class_name"])
            zone_id = find_zone(anchor, self.config.zones)
            active_ids.add(tid)
            track = self.tracks.get(tid)

            if track is None:
                track = TrackState(
                    track_id=tid,
                    class_id=int(det["class_id"]),
                    class_name=class_name,
                    anchor=anchor,
                    last_time=time_sec,
                    last_frame=frame_idx,
                    zone_id=zone_id,
                )
                self.tracks[tid] = track
            else:
                prev_anchor = track.anchor
                gap = time_sec - track.last_time

                # 1) Update speed from the trajectory history before appending now.
                measured = self._estimate_speed(track, time_sec, anchor)
                if measured is not None:
                    track.speed_kmh = measured

                # 2) Count line crossings using the previous ground anchor.
                if 0 < gap <= a.max_crossing_gap_seconds:
                    self._check_crossings(track, frame_idx, time_sec, prev_anchor, anchor)

                # 3) Update identity / class fields (class may flicker between car/truck).
                track.class_id = int(det["class_id"])
                track.class_name = class_name
                track.anchor = anchor
                track.last_time = time_sec
                track.last_frame = frame_idx
                track.zone_id = zone_id

            track.xyxy = xyxy  # type: ignore[assignment]
            track.confidence = float(det.get("confidence", 0.0))

            # Append the current sample to history.
            world = self.mapper.to_world(anchor) if self.mapper.calibrated else None
            track.history.append(
                (time_sec, anchor[0], anchor[1], world[0] if world else None, world[1] if world else None)
            )
            while track.history and time_sec - track.history[0][0] > a.track_history_seconds:
                track.history.popleft()

            # Active zone statistics and speeding rule (with hysteresis streak).
            if zone_id is not None:
                zone_active[zone_id] += 1
                zstat = self.zone_stats[zone_id]
                zstat["active_max"] = max(zstat["active_max"], zone_active[zone_id])
                if track.speed_kmh is not None:
                    zstat["speed_sum"] += track.speed_kmh
                    zstat["speed_n"] += 1
                    active_speeds.append(track.speed_kmh)
                limit = self.zone_config[zone_id].speed_limit_kmh
                min_y = a.speeding_min_y_ratio * self.config.coordinate_space[1]
                if limit is not None and track.speed_kmh is not None and anchor[1] >= min_y:
                    if track.speed_kmh > limit + a.speeding_tolerance_kmh:
                        track.speeding_streak += 1
                    else:
                        track.speeding_streak = 0
                    if track.speeding_streak >= a.speeding_min_streak and not track.speeding_reported:
                        track.speeding_reported = True
                        self.alerts["speeding"] += 1
                        self._add_event(
                            "speeding",
                            track,
                            frame=frame_idx,
                            time_sec=round(time_sec, 3),
                            line_id=None,
                            zone_id=zone_id,
                            direction=None,
                            x=round(anchor[0], 1),
                            y=round(anchor[1], 1),
                            detail=f"{track.speed_kmh:.1f} > {limit:.0f}+{a.speeding_tolerance_kmh:.0f} km/h",
                        )
                else:
                    # Do not accumulate speeding evidence while the vehicle is far
                    # from the camera where perspective amplifies small pixel jitter.
                    track.speeding_streak = 0

            active_class[class_name] += 1
            active_boxes.append(
                {
                    "track_id": tid,
                    "class_name": class_name,
                    "class_id": track.class_id,
                    "confidence": track.confidence,
                    "xyxy": xyxy,
                    "anchor": anchor,
                    "zone_id": zone_id,
                    "speed_kmh": track.speed_kmh,
                }
            )

        # Prune stale tracks (counted pairs remain so a returning ID cannot double count).
        stale = [
            tid
            for tid, tr in self.tracks.items()
            if tid not in active_ids and time_sec - tr.last_time > a.track_ttl_seconds
        ]
        for tid in stale:
            del self.tracks[tid]

        in_zone = sum(zone_active.values())
        self.peak_active = max(self.peak_active, in_zone)
        mean_speed = float(mean(active_speeds)) if active_speeds else None
        score, level = compute_congestion(
            in_zone,
            self.config.total_capacity,
            mean_speed,
            a.free_flow_kmh,
            a.congestion_thresholds,
            a.congestion_weights,
        )

        row: dict[str, Any] = {
            "frame": frame_idx,
            "time_sec": round(time_sec, 3),
            "active_vehicles": len(active_boxes),
            "in_zone_vehicles": in_zone,
            "counted_total": self.total_count,
            "counted_cars": self.counted_by_class.get("car", 0),
            "counted_trucks": self.counted_by_class.get("truck", 0),
            "counted_buses": self.counted_by_class.get("bus", 0),
            "counted_motorcycles": self.counted_by_class.get("motorcycle", 0),
            "active_cars": active_class.get("car", 0),
            "active_trucks": active_class.get("truck", 0),
            "active_buses": active_class.get("bus", 0),
            "active_motorcycles": active_class.get("motorcycle", 0),
            "avg_speed_kmh": round(mean_speed, 1) if mean_speed is not None else None,
            "congestion_index": round(score * 100.0, 1),
            "congestion_level": level,
        }
        for z in self.config.zones:
            row[f"active_{z.id}"] = zone_active.get(z.id, 0)

        self.frame_rows.append(row)
        return {
            "row": row,
            "active_boxes": active_boxes,
            "zone_active": dict(zone_active),
            "congestion_score": score,
            "congestion_level": level,
            "mean_speed_kmh": mean_speed,
            "total_count": self.total_count,
        }

    def _check_crossings(
        self,
        track: TrackState,
        frame_idx: int,
        time_sec: float,
        prev_anchor: Point,
        anchor: Point,
    ) -> None:
        eps = 1e-7
        for line in self.config.lines:
            prev_side = side_of_line(prev_anchor, line.p1, line.p2)
            curr_side = side_of_line(anchor, line.p1, line.p2)
            if abs(curr_side) <= eps:
                # Anchor sits exactly on the line; wait for the next off-line
                # frame while remembering which side it came from.
                continue
            remembered_side = track.line_sides.get(line.id)
            track.line_sides[line.id] = curr_side

            key = (track.track_id, line.id)
            if key in self.counted_pairs:
                continue
            if abs(prev_side) > eps:
                crossing = detect_line_crossing(prev_anchor, anchor, line.p1, line.p2)
            elif remembered_side is not None and remembered_side * curr_side < 0:
                # The previous anchor landed exactly on the line: the crossing
                # point is that anchor and the direction follows the new side.
                crossing = crossing_at_point(
                    prev_anchor, 1 if curr_side > 0 else -1, line.p1, line.p2
                )
            else:
                crossing = None
            if crossing is None:
                continue
            self.counted_pairs.add(key)
            zone_id = find_zone(crossing.point, self.config.zones) or find_zone(anchor, self.config.zones)
            direction = line.positive_direction if crossing.direction_sign > 0 else line.negative_direction

            # Update counters.
            self.total_count += 1
            self.counted_by_class[track.class_name] += 1
            self.counted_by_direction[direction] += 1
            self.counted_by_line[line.id][direction] += 1
            self.counted_by_line[line.id]["total"] += 1
            if zone_id is not None:
                zstat = self.zone_stats[zone_id]
                zstat["total"] += 1
                zstat["by_class"][track.class_name] += 1
                zstat["by_direction"][direction] += 1
            payload = {
                "frame": frame_idx,
                "time_sec": round(time_sec, 3),
                "line_id": line.id,
                "zone_id": zone_id or "unassigned",
                "direction": direction,
                "x": round(crossing.point[0], 1),
                "y": round(crossing.point[1], 1),
                "detail": f"u={crossing.u:.2f}",
            }
            self._add_event("crossing", track, **payload)

            # Wrong-way rule: crossing direction not in the lane's allowed list.
            if zone_id is not None:
                allowed = self.zone_config[zone_id].allowed_directions
                if allowed and direction not in allowed:
                    self.alerts["wrong_way"] += 1
                    self._add_event("wrong_way", track, **{**payload, "detail": f"allowed={','.join(allowed)}"})

    # ----------------------------------------------------------------- summary
    def summary(self, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        meta = meta or {}
        rows = self.frame_rows
        duration = float(meta.get("duration_sec") or (rows[-1]["time_sec"] - rows[0]["time_sec"] + meta.get("frame_interval_sec", 0.0) if rows else 0.0))
        duration = max(duration, 0.0)
        speed_values = [float(r["avg_speed_kmh"]) for r in rows if r.get("avg_speed_kmh") is not None]
        frame_speed_samples = [float(e["speed_kmh"]) for e in self.events if e["type"] == "crossing" and e.get("speed_kmh") is not None]

        peak_row = max(rows, key=lambda r: r["congestion_index"]) if rows else None
        dt = float(meta.get("frame_interval_sec") or (duration / len(rows) if rows else 0.0))
        level_duration = {LEVEL_FREE: 0.0, LEVEL_SLOW: 0.0, LEVEL_CONGESTED: 0.0}
        for r in rows:
            level_duration[r["congestion_level"]] = level_duration.get(r["congestion_level"], 0.0) + dt

        zones_summary: list[dict[str, Any]] = []
        for z in self.config.zones:
            zs = self.zone_stats[z.id]
            avg_speed = round(zs["speed_sum"] / zs["speed_n"], 1) if zs["speed_n"] else None
            zones_summary.append(
                {
                    "id": z.id,
                    "name": z.name,
                    "capacity": z.capacity,
                    "allowed_directions": list(z.allowed_directions),
                    "speed_limit_kmh": z.speed_limit_kmh,
                    "total": zs["total"],
                    "by_class": dict(zs["by_class"]),
                    "by_direction": dict(zs["by_direction"]),
                    "avg_speed_kmh": avg_speed,
                    "active_max": zs["active_max"],
                    "flow_vph": round(zs["total"] / duration * 3600.0, 1) if duration > 0 else 0.0,
                }
            )

        unique_crossed = len({e["track_id"] for e in self.events if e["type"] == "crossing"})
        by_line = {
            line.id: {
                "total": int(self.counted_by_line[line.id].get("total", 0)),
                "positive_direction": line.positive_direction,
                "negative_direction": line.negative_direction,
                line.positive_direction: int(self.counted_by_line[line.id].get(line.positive_direction, 0)),
                line.negative_direction: int(self.counted_by_line[line.id].get(line.negative_direction, 0)),
            }
            for line in self.config.lines
        }

        all_speeds = speed_values or frame_speed_samples
        speed_stats = {
            "enabled": bool(self.config.speed.enabled and self.mapper.calibrated),
            "calibration": self.mapper.mode,
            "avg_kmh": round(float(np.mean(all_speeds)), 1) if all_speeds else None,
            "max_kmh": round(float(np.max(all_speeds)), 1) if all_speeds else None,
            "p95_kmh": round(float(np.percentile(all_speeds, 95)), 1) if all_speeds else None,
            "samples": len(all_speeds),
            "crossing_samples": len(frame_speed_samples),
            "crossing_avg_kmh": round(float(np.mean(frame_speed_samples)), 1) if frame_speed_samples else None,
        }

        timeline = _downsample_rows(rows, 90)
        summary: dict[str, Any] = {
            "scenario": self.config.name,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "video": meta.get("video", {}),
            "model": meta.get("model", {}),
            "runtime": meta.get("runtime", {}),
            "totals": {
                "crossed_vehicles": self.total_count,
                "unique_tracked_crossed": unique_crossed,
                "flow_rate_vph": round(self.total_count / duration * 3600.0, 1) if duration > 0 else 0.0,
                "by_class": {k: int(v) for k, v in sorted(self.counted_by_class.items())},
                "by_direction": dict(self.counted_by_direction),
                "by_line": by_line,
                "in_zone_avg": round(float(np.mean([r["in_zone_vehicles"] for r in rows])), 2) if rows else 0.0,
                "in_zone_peak": self.peak_active,
                "alerts": {"wrong_way": int(self.alerts.get("wrong_way", 0)), "speeding": int(self.alerts.get("speeding", 0))},
            },
            "zones": zones_summary,
            "speed": speed_stats,
            "congestion": {
                "free_flow_kmh": self.config.analytics.free_flow_kmh,
                "thresholds": list(self.config.analytics.congestion_thresholds),
                "weights": list(self.config.analytics.congestion_weights),
                "avg_index": round(float(np.mean([r["congestion_index"] for r in rows])), 1) if rows else 0.0,
                "peak_index": peak_row["congestion_index"] if peak_row else 0.0,
                "peak_time_sec": peak_row["time_sec"] if peak_row else 0.0,
                "peak_level": peak_row["congestion_level"] if peak_row else LEVEL_FREE,
                "level_duration_sec": {k: round(v, 2) for k, v in level_duration.items()},
                "level_labels_zh": LEVEL_LABELS_ZH,
            },
            "timeline": timeline,
            "events": self.events,
        }
        return summary


def _downsample_rows(rows: list[dict[str, Any]], max_points: int) -> list[dict[str, Any]]:
    if not rows:
        return []
    if len(rows) <= max_points:
        chosen = rows
    else:
        idx = np.linspace(0, len(rows) - 1, max_points).round().astype(int)
        idx = np.unique(idx)
        chosen = [rows[int(i)] for i in idx]
    return [
        {
            "t": r["time_sec"],
            "active": r["in_zone_vehicles"],
            "speed": r["avg_speed_kmh"],
            "index": r["congestion_index"],
            "level": r["congestion_level"],
            "counted": r["counted_total"],
        }
        for r in chosen
    ]


def zone_at_point(point: Point, config: AppConfig) -> str | None:
    """Public helper to locate a zone id for a point (used by debug tools/tests)."""
    for zone in config.zones:
        if point_in_polygon(point, zone.polygon):
            return zone.id
    return None