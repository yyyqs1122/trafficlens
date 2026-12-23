"""Reproducible experiments for TrafficLens.

Usage:
    python experiments/run_experiments.py sweep
    python experiments/run_experiments.py synthetic
    python experiments/run_experiments.py summarize

Results are cached under outputs/experiments/ so interrupted batches can resume.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import cv2
import numpy as np

from trafficlens.analytics import FlowAnalyzer
from trafficlens.config import load_config
from trafficlens.pipeline import run_analysis

VIDEO = ROOT / "assets" / "vehicles.mp4"
CONFIG = ROOT / "configs" / "highway_1280.yaml"
WEIGHTS = ROOT / "assets" / "yolo11n.pt"
EXP_DIR = ROOT / "outputs" / "experiments"
RUNS_DIR = EXP_DIR / "runs"
GT_PATH = ROOT / "experiments" / "ground_truth.json"

# One-factor-at-a-time sweep at fixed YOLO11n / ByteTrack / stride 1.
# imgsz_640_conf_035 and imgsz_960_conf_035 also serve as the baseline rows.
SWEEP = [
    {"id": "imgsz_480_conf_035", "imgsz": 480, "conf": 0.35},
    {"id": "imgsz_640_conf_015", "imgsz": 640, "conf": 0.15},
    {"id": "imgsz_640_conf_025", "imgsz": 640, "conf": 0.25},
    {"id": "imgsz_640_conf_035", "imgsz": 640, "conf": 0.35},
    {"id": "imgsz_640_conf_050", "imgsz": 640, "conf": 0.50},
    {"id": "imgsz_960_conf_035", "imgsz": 960, "conf": 0.35},
]


def load_gt():
    return json.loads(GT_PATH.read_text(encoding="utf-8"))


def run_sweep(force: bool = False) -> list[dict]:
    gt = load_gt()["totals"]
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for spec in SWEEP:
        run_id = spec["id"]
        cache = RUNS_DIR / f"{run_id}.json"
        if cache.exists() and not force:
            summary = json.loads(cache.read_text(encoding="utf-8"))
            cached = True
        else:
            cached = False
            t0 = time.time()
            print(f"[sweep] running {run_id} (imgsz={spec['imgsz']}, conf={spec['conf']}) ...", flush=True)
            result = run_analysis(
                VIDEO,
                CONFIG,
                EXP_DIR / "_unused",
                weights=str(WEIGHTS),
                confidence=spec["conf"],
                imgsz=spec["imgsz"],
                write_video=False,
                write_dashboard=False,
                write_outputs=False,
                verbose=False,
            )
            summary = result["summary"]
            summary["_wall_sec"] = round(time.time() - t0, 2)
            cache.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
            print(
                f"[sweep] {run_id}: counted={summary['totals']['crossed_vehicles']} "
                f"elapsed={summary['runtime']['elapsed_sec']}s fps={summary['runtime']['processing_fps']}",
                flush=True,
            )
        totals = summary["totals"]
        runtime = summary["runtime"]
        speed = summary["speed"]
        congestion = summary["congestion"]
        by_class = totals.get("by_class", {})
        by_dir = totals.get("by_direction", {})
        counted = totals["crossed_vehicles"]
        row = {
            "run_id": run_id,
            "imgsz": spec["imgsz"],
            "conf": spec["conf"],
            "counted": counted,
            "abs_error": abs(counted - gt["crossed_vehicles"]),
            "exact_total": counted == gt["crossed_vehicles"],
            "car": by_class.get("car", 0),
            "truck": by_class.get("truck", 0),
            "toward": by_dir.get("Toward", 0),
            "away": by_dir.get("Away", 0),
            "by_class_exact": by_class == gt["by_class"],
            "by_direction_exact": by_dir == gt["by_direction"],
            "alerts_speeding": totals["alerts"].get("speeding", 0),
            "alerts_wrong_way": totals["alerts"].get("wrong_way", 0),
            "avg_speed_kmh": speed.get("avg_kmh"),
            "max_speed_kmh": speed.get("max_kmh"),
            "peak_congestion": congestion.get("peak_index"),
            "peak_level": congestion.get("peak_level"),
            "elapsed_sec": runtime["elapsed_sec"],
            "processing_fps": runtime["processing_fps"],
            "inference_fps": runtime["inference_fps"],
            "avg_frame_ms": runtime["avg_frame_ms"],
            "avg_inference_ms": runtime["avg_inference_ms"],
            "cached": cached,
        }
        rows.append(row)
        print(
            f"  -> total={counted}/{gt['crossed_vehicles']} car={row['car']} truck={row['truck']} "
            f"toward={row['toward']} away={row['away']} fps={row['processing_fps']:.2f} "
            f"avg_speed={row['avg_speed_kmh']} peak={row['peak_congestion']}({row['peak_level']}) "
            f"alerts={row['alerts_speeding']}/{row['alerts_wrong_way']}",
            flush=True,
        )
    write_rows("sweep_results.csv", rows)
    (EXP_DIR / "sweep_results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return rows


def write_rows(name: str, rows: list[dict]) -> Path:
    path = EXP_DIR / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return path
    keys: list[str] = []
    for row in rows:
        for k in row:
            if k not in keys:
                keys.append(k)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    return path


def simulate_speed(speed_kmh: float, noise_px: float, seed: int = 42) -> dict:
    """Feed a synthetic ground-anchor trajectory with a known metric speed into FlowAnalyzer."""
    cfg = load_config(CONFIG)
    # Project world -> image with the inverse of the configured ground homography.
    img_pts = np.asarray(cfg.speed.homography_image_points, dtype=np.float32)
    world_pts = np.asarray(cfg.speed.homography_world_points, dtype=np.float32)
    h_w2i = cv2.getPerspectiveTransform(world_pts, img_pts)
    rng = np.random.default_rng(seed)
    fps = 25.0
    dt = 1.0 / fps
    v_ms = speed_kmh / 3.6
    an = FlowAnalyzer(cfg)

    world_start_y, world_end_y = 5.0, 95.0  # crosses LA (world y ~ 90 m) before the end
    world_x = 5.0  # mid-carriageway ground line
    speeds: list[float] = []
    t = 0.0
    i = 0
    while True:
        wy = world_start_y + v_ms * t
        if wy > world_end_y:
            break
        vec = h_w2i @ np.array([world_x, wy, 1.0], dtype=np.float64)
        px, py = float(vec[0] / vec[2]), float(vec[1] / vec[2])
        if noise_px > 0:
            px += float(rng.normal(0.0, noise_px))
            py += float(rng.normal(0.0, noise_px))
        det = {
            "track_id": 101,
            "class_id": 2,
            "class_name": "car",
            "confidence": 0.9,
            "xyxy": (px - 55.0, py - 75.0, px + 55.0, py),
        }
        an.update(i, round(t, 4), [det])
        tr = an.tracks.get(101)
        if tr is not None and tr.speed_kmh is not None and t >= 1.2:
            speeds.append(float(tr.speed_kmh))
        i += 1
        t = i * dt

    arr = np.asarray(speeds, dtype=float)
    crossings = [e for e in an.events if e["type"] == "crossing"]
    speeding = [e for e in an.events if e["type"] == "speeding"]
    mean_est = float(arr.mean()) if arr.size else None
    mae = float(np.mean(np.abs(arr - speed_kmh))) if arr.size else None
    rmse = float(np.sqrt(np.mean((arr - speed_kmh) ** 2))) if arr.size else None
    return {
        "true_kmh": speed_kmh,
        "noise_px": noise_px,
        "frames": i,
        "samples": int(arr.size),
        "mean_est_kmh": round(mean_est, 2) if mean_est is not None else None,
        "std_est_kmh": round(float(arr.std()), 2) if arr.size else None,
        "mae_kmh": round(mae, 2) if mae is not None else None,
        "rmse_kmh": round(rmse, 2) if rmse is not None else None,
        "mean_rel_error_pct": round((mean_est - speed_kmh) / speed_kmh * 100.0, 2) if mean_est is not None else None,
        "mean_abs_rel_error_pct": round(float(np.mean(np.abs(arr - speed_kmh) / speed_kmh * 100.0)), 2) if arr.size else None,
        "crossings": len(crossings),
        "crossing_speed_kmh": crossings[0].get("speed_kmh") if crossings else None,
        "crossing_time_sec": crossings[0].get("time_sec") if crossings else None,
        "crossing_zone": crossings[0].get("zone_id") if crossings else None,
        "speeding_alerts": len(speeding),
    }


def run_synthetic() -> list[dict]:
    rows = []
    for speed in (40, 60, 80, 100, 120):
        for noise in (0.0, 1.5, 3.0):
            row = simulate_speed(speed, noise, seed=42 + speed + int(noise * 10))
            rows.append(row)
            print(
                f"[synthetic] true={speed:3d} noise={noise:.1f}px -> mean={row['mean_est_kmh']} "
                f"MAE={row['mae_kmh']} MAPE={row['mean_abs_rel_error_pct']}% "
                f"cross={row['crossings']} z={row['crossing_zone']}@{row['crossing_time_sec']}s",
                flush=True,
            )
    write_rows("synthetic_speed.csv", rows)
    (EXP_DIR / "synthetic_speed.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    # Aggregate MAPE by noise level.
    print("\nAggregate mean absolute relative error by noise level:")
    for noise in (0.0, 1.5, 3.0):
        vals = [r["mean_abs_rel_error_pct"] for r in rows if r["noise_px"] == noise]
        print(f"  noise={noise:.1f}px: mean MAPE={np.mean(vals):.2f}% (min {min(vals):.2f}, max {max(vals):.2f})")
    return rows


def summarize() -> None:
    gt = load_gt()
    print(json.dumps(gt["totals"], ensure_ascii=False))
    for name in ("sweep_results.csv", "synthetic_speed.csv"):
        p = EXP_DIR / name
        print(f"\n== {name} ({'exists' if p.exists() else 'MISSING'}) ==")
        if p.exists():
            with p.open("r", encoding="utf-8-sig") as fh:
                for i, line in enumerate(fh):
                    if i > 12:
                        break
                    print(line.rstrip())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["sweep", "synthetic", "summarize", "all"])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if args.command in ("sweep", "all"):
        run_sweep(force=args.force)
    if args.command in ("synthetic", "all"):
        run_synthetic()
    summarize()


if __name__ == "__main__":
    main()