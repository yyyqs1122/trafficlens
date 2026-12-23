"""OpenCV overlays for annotated traffic videos."""
from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from .config import AppConfig

# BGR colors for OpenCV, hex strings for HTML reports.
CLASS_COLORS_BGR = {
    "car": (74, 222, 128),       # green
    "truck": (255, 159, 67),     # orange
    "bus": (236, 107, 255),      # pink/purple
    "motorcycle": (72, 219, 251),  # yellow
}
CLASS_COLORS_HEX = {
    "car": "#4ade80",
    "truck": "#ff9f43",
    "bus": "#ec6bff",
    "motorcycle": "#48dbfb",
}
ZONE_COLORS_BGR = [
    (80, 200, 255),
    (255, 190, 80),
    (180, 130, 255),
    (90, 230, 180),
    (255, 130, 160),
    (120, 220, 255),
]
LEVEL_COLORS_BGR = {
    "Free": (110, 231, 120),
    "Slow": (40, 190, 255),
    "Congested": (90, 90, 245),
}
LEVEL_COLORS_HEX = {"Free": "#22c55e", "Slow": "#f59e0b", "Congested": "#ef4444"}


def _alpha_rect(frame: np.ndarray, x1: int, y1: int, x2: int, y2: int, color: tuple[int, int, int], alpha: float) -> None:
    x1, y1 = max(0, min(frame.shape[1] - 1, x1)), max(0, min(frame.shape[0] - 1, y1))
    x2, y2 = max(x1 + 1, min(frame.shape[1], x2)), max(y1 + 1, min(frame.shape[0], y2))
    roi = frame[y1:y2, x1:x2]
    overlay = np.empty_like(roi)
    overlay[:] = color
    cv2.addWeighted(overlay, alpha, roi, 1.0 - alpha, 0, roi)


def _alpha_poly(frame: np.ndarray, pts: np.ndarray, color: tuple[int, int, int], alpha: float) -> None:
    overlay = frame.copy()
    cv2.fillPoly(overlay, [pts.astype(np.int32)], color)
    cv2.addWeighted(overlay, alpha, frame, 1.0 - alpha, 0, frame)


def _text_with_bg(
    frame: np.ndarray,
    text: str,
    org: tuple[int, int],
    scale: float = 0.5,
    color: tuple[int, int, int] = (255, 255, 255),
    bg: tuple[int, int, int] = (15, 23, 42),
    thickness: int = 1,
) -> tuple[int, int, int, int]:
    (tw, th), baseline = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)
    x, y = org
    pad_x, pad_y = 6, 4
    _alpha_rect(frame, x, y - th - pad_y, x + tw + pad_x * 2, y + baseline + pad_y, bg, 0.82)
    cv2.putText(frame, text, (x + pad_x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, thickness, cv2.LINE_AA)
    return x, y - th - pad_y, x + tw + pad_x * 2, y + baseline + pad_y


def _outside_label_anchor(centroid: tuple[float, float], pts: np.ndarray, frame_w: int, frame_h: int) -> tuple[int, int]:
    """Place a label near a polygon vertex that is safely inside the frame."""
    candidates = sorted([(float(p[0]), float(p[1])) for p in pts], key=lambda p: p[1])
    x, y = candidates[0]
    x = int(max(60, min(frame_w - 110, x)))
    y = int(max(28, min(frame_h - 12, y - 8)))
    return x, y


def draw_zones(frame: np.ndarray, config: AppConfig, zone_active: dict[str, int]) -> None:
    h, w = frame.shape[:2]
    s = w / 1280.0
    for i, zone in enumerate(config.zones):
        color = ZONE_COLORS_BGR[i % len(ZONE_COLORS_BGR)]
        pts = np.array(zone.polygon, dtype=np.float32)
        _alpha_poly(frame, pts, color, 0.07)
        cv2.polylines(frame, [pts.astype(np.int32)], isClosed=True, color=color, thickness=max(1, int(round(2 * s))), lineType=cv2.LINE_AA)
        active = zone_active.get(zone.id, 0)
        # Lane badge near the average of the polygon vertices: each lane has a
        # distinct centroid, avoiding overlapping labels near the vanishing point.
        cx = int(round(sum(float(p[0]) for p in pts) / len(pts)))
        cy = int(round(sum(float(p[1]) for p in pts) / len(pts)))
        cx = max(int(40 * s), min(w - int(90 * s), cx))
        cy = max(int(34 * s), min(h - int(18 * s), cy))
        label = f"{zone.id}  {active}/{zone.capacity}"
        (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.46 * s, 1)
        _text_with_bg(frame, label, (cx - tw // 2 - 6, cy), scale=0.46 * s, color=color, bg=(8, 15, 30), thickness=1)


def draw_lines(frame: np.ndarray, config: AppConfig, line_counts: dict[str, dict[str, int]]) -> None:
    h, w = frame.shape[:2]
    s = w / 1280.0
    for i, line in enumerate(config.lines):
        p1 = (int(round(line.p1[0])), int(round(line.p1[1])))
        p2 = (int(round(line.p2[0])), int(round(line.p2[1])))
        color = (255, 230, 120) if i == 0 else (160, 255, 255)
        # Dashed glow under the solid line for contrast on bright asphalt.
        cv2.line(frame, p1, p2, (10, 15, 25), max(5, int(round(8 * s))), cv2.LINE_AA)
        # Draw dashes.
        length = float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))
        if length > 1:
            seg = max(12, int(18 * s))
            gap = max(8, int(10 * s))
            n = max(1, int(length // (seg + gap)))
            for k in range(n + 1):
                a = k * (seg + gap) / length
                b = min(1.0, (k * (seg + gap) + seg) / length)
                if a >= 1.0:
                    break
                q1 = (int(p1[0] + (p2[0] - p1[0]) * a), int(p1[1] + (p2[1] - p1[1]) * a))
                q2 = (int(p1[0] + (p2[0] - p1[0]) * b), int(p1[1] + (p2[1] - p1[1]) * b))
                cv2.line(frame, q1, q2, color, max(2, int(round(4 * s))), cv2.LINE_AA)
        # End markers.
        for p in (p1, p2):
            cv2.circle(frame, p, max(5, int(round(7 * s))), (10, 15, 25), -1, cv2.LINE_AA)
            cv2.circle(frame, p, max(3, int(round(4 * s))), color, -1, cv2.LINE_AA)
        counts = line_counts.get(line.id, {})
        total = counts.get("total", 0)
        pos_label = line.positive_direction
        neg_label = line.negative_direction
        pos = counts.get(pos_label, 0)
        neg = counts.get(neg_label, 0)
        mx, my = (p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2
        text = f"{line.name}: {total}  ({pos_label[:1]} {pos} / {neg_label[:1]} {neg})"
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.47 * s, 1)
        _text_with_bg(frame, text, (mx - tw // 2, my - int(14 * s)), scale=0.47 * s, color=color, bg=(8, 15, 30))


def draw_boxes(frame: np.ndarray, active_boxes: list[dict[str, Any]]) -> None:
    h, w = frame.shape[:2]
    s = w / 1280.0
    thickness = max(2, int(round(2.5 * s)))
    font_scale = 0.46 * s
    for box in active_boxes:
        x1, y1, x2, y2 = [int(round(v)) for v in box["xyxy"]]
        cls = box["class_name"]
        color = CLASS_COLORS_BGR.get(cls, (200, 200, 200))
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, thickness, cv2.LINE_AA)
        # Corner accents.
        c = max(8, int(round(12 * s)))
        for (cx, cy, dx, dy) in ((x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)):
            cv2.line(frame, (cx, cy), (cx + dx * c, cy), color, thickness + 1, cv2.LINE_AA)
            cv2.line(frame, (cx, cy), (cx, cy + dy * c), color, thickness + 1, cv2.LINE_AA)
        speed = box.get("speed_kmh")
        label = f"#{box['track_id']} {cls}"
        if speed is not None:
            label += f" {speed:.0f}km/h"
        (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
        ly = y1 - 6
        if ly - th - 4 < 0:
            ly = y1 + th + 8
        _alpha_rect(frame, x1, ly - th - 4, x1 + tw + 10, ly + baseline + 3, color, 0.92)
        cv2.putText(frame, label, (x1 + 5, ly), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (8, 15, 30), 1, cv2.LINE_AA)
        ax, ay = (int(round(box["anchor"][0])), int(round(box["anchor"][1])))
        cv2.circle(frame, (ax, min(h - 1, ay)), max(3, int(round(4 * s))), (8, 15, 30), -1, cv2.LINE_AA)
        cv2.circle(frame, (ax, min(h - 1, ay)), max(2, int(round(2 * s))), color, -1, cv2.LINE_AA)


def draw_hud(frame: np.ndarray, config: AppConfig, result: dict[str, Any], time_sec: float, duration: float, model_tag: str) -> None:
    h, w = frame.shape[:2]
    s = w / 1280.0
    row = result["row"]

    # Main HUD panel (top-left).
    x1, y1, x2, y2 = int(18 * s), int(16 * s), int(430 * s), int(154 * s)
    _alpha_rect(frame, x1, y1, x2, y2, (8, 14, 28), 0.86)
    cv2.rectangle(frame, (x1, y1), (x2, y2), (45, 65, 95), max(1, int(round(1.5 * s))), cv2.LINE_AA)
    # Accent bar.
    cv2.rectangle(frame, (x1, y1), (x1 + int(5 * s), y2), (255, 196, 61), -1)
    pad = int(18 * s)
    cv2.putText(frame, "TRAFFICLENS", (x1 + pad, y1 + int(27 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.62 * s, (255, 210, 85), max(1, int(round(2 * s))), cv2.LINE_AA)
    cv2.putText(frame, f"{time_sec:05.2f}s / {duration:05.2f}s", (x2 - int(112 * s), y1 + int(25 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.43 * s, (170, 185, 205), 1, cv2.LINE_AA)

    # Metric columns.
    col_y = y1 + int(68 * s)
    metrics = [
        ("COUNTED", f"{row['counted_total']:02d}", (120, 235, 150)),
        ("IN ZONE", f"{row['in_zone_vehicles']:02d}", (120, 215, 255)),
        ("AVG SPEED", f"{row['avg_speed_kmh']:.0f}" if row["avg_speed_kmh"] is not None else "--", (255, 195, 120)),
    ]
    col_x = [x1 + pad, x1 + int(110 * s), x1 + int(205 * s)]
    for (label, value, color), cx in zip(metrics, col_x):
        cv2.putText(frame, label, (cx, col_y), cv2.FONT_HERSHEY_SIMPLEX, 0.36 * s, (145, 160, 180), 1, cv2.LINE_AA)
        cv2.putText(frame, value, (cx, col_y + int(34 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.86 * s, color, max(1, int(round(2 * s))), cv2.LINE_AA)

    # Congestion gauge on the right side of the HUD.
    level = result["congestion_level"]
    level_color = LEVEL_COLORS_BGR.get(level, (200, 200, 200))
    gx = x1 + int(288 * s)
    cv2.putText(frame, "CONGESTION", (gx, col_y), cv2.FONT_HERSHEY_SIMPLEX, 0.36 * s, (145, 160, 180), 1, cv2.LINE_AA)
    cv2.putText(frame, f"{row['congestion_index']:04.1f}", (gx, col_y + int(32 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.78 * s, level_color, max(1, int(round(2 * s))), cv2.LINE_AA)
    cv2.putText(frame, level.upper(), (gx + int(82 * s), col_y + int(31 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.42 * s, level_color, 1, cv2.LINE_AA)
    bar_x1, bar_x2, bar_y = gx, x2 - pad, col_y + int(44 * s)
    _alpha_rect(frame, bar_x1, bar_y - int(4 * s), bar_x2, bar_y + int(4 * s), (35, 48, 68), 0.95)
    fill_w = int((bar_x2 - bar_x1) * min(1.0, max(0.0, row["congestion_index"] / 100.0)))
    if fill_w > 0:
        cv2.rectangle(frame, (bar_x1, bar_y - int(4 * s)), (bar_x1 + fill_w, bar_y + int(4 * s)), level_color, -1)

    # Progress bar along the bottom of the HUD.
    py = y2 - int(10 * s)
    _alpha_rect(frame, x1 + pad, py, x2 - pad, py + int(4 * s), (35, 48, 68), 0.95)
    prog = int((x2 - x1 - 2 * pad) * (min(1.0, time_sec / duration) if duration > 0 else 0))
    if prog > 0:
        cv2.rectangle(frame, (x1 + pad, py), (x1 + pad + prog, py + int(4 * s)), (255, 210, 85), -1)

    # Top-right model chip.
    speed_mode = "HOMOGRAPHY" if config.speed.homography_image_points else ("SCALE" if config.speed.meters_per_pixel else "SPEED OFF")
    tag = f"{model_tag} | BYTETRACK | {speed_mode}"
    (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.4 * s, 1)
    tx, ty = w - tw - int(30 * s), 36
    _alpha_rect(frame, tx - int(10 * s), ty - th - 8, w - int(8 * s), ty + 8, (8, 14, 28), 0.78)
    cv2.putText(frame, tag, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.4 * s, (190, 205, 225), 1, cv2.LINE_AA)


def annotate_frame(
    frame: np.ndarray,
    config: AppConfig,
    result: dict[str, Any],
    *,
    frame_idx: int,
    time_sec: float,
    duration: float,
    line_counts: dict[str, dict[str, int]],
    model_tag: str = "YOLO11n",
) -> np.ndarray:
    """Return an annotated copy of ``frame`` for a single processed frame."""
    canvas = frame.copy()
    draw_zones(canvas, config, result["zone_active"])
    draw_lines(canvas, config, line_counts)
    draw_boxes(canvas, result["active_boxes"])
    draw_hud(canvas, config, result, time_sec, duration, model_tag)
    return canvas