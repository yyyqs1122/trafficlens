"""End-to-end video analysis pipeline and artifact writers."""
from __future__ import annotations

import csv
import json
import math
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from .analytics import FlowAnalyzer
from .config import AppConfig, config_to_dict, load_config
from .overlay import annotate_frame
from .report import build_dashboard

ProgressCallback = Callable[[int, int, str], None]

EVENT_FIELDS = [
    "event_id",
    "type",
    "frame",
    "time_sec",
    "track_id",
    "class_name",
    "line_id",
    "zone_id",
    "direction",
    "speed_kmh",
    "x",
    "y",
    "detail",
]


def transcode_h264(src: Path, dst: Path, fps: float | None = None) -> bool:
    """Transcode the OpenCV mp4v intermediate to browser-friendly H.264.

    Returns True when a valid destination file was produced. Falls back to
    copying the intermediate file when imageio-ffmpeg is unavailable or fails.
    """
    try:
        from imageio_ffmpeg import get_ffmpeg_exe

        exe = get_ffmpeg_exe()
        cmd = [
            exe,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "22",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-an",
            str(dst),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if proc.returncode == 0 and dst.exists() and dst.stat().st_size > 1024:
            src.unlink(missing_ok=True)
            return True
        # Retry once without +faststart (some builds behave differently on Windows).
        cmd.remove("+faststart")
        cmd.remove("-movflags")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if proc.returncode == 0 and dst.exists() and dst.stat().st_size > 1024:
            src.unlink(missing_ok=True)
            return True
    except Exception:  # pragma: no cover - defensive fallback for unusual encoders
        pass
    try:
        if src.exists():
            shutil.copyfile(src, dst)
            src.unlink(missing_ok=True)
        return dst.exists() and dst.stat().st_size > 0
    except OSError:
        return False


def write_events_csv(events: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=EVENT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for e in events:
            writer.writerow({k: ("" if e.get(k) is None else e.get(k)) for k in EVENT_FIELDS})


def write_frames_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8-sig")
        return
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in fieldnames})


def _detections_from_result(result: Any, model: Any) -> list[dict[str, Any]]:
    boxes = getattr(result, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return []
    xyxy = boxes.xyxy.detach().cpu().numpy()
    confs = boxes.conf.detach().cpu().numpy()
    clss = boxes.cls.detach().cpu().numpy().astype(int)
    ids_tensor = getattr(boxes, "id", None)
    if ids_tensor is not None and len(ids_tensor) == len(xyxy):
        ids = ids_tensor.detach().cpu().numpy().astype(int)
    else:  # pragma: no cover - tracker is expected to provide IDs
        ids = np.arange(1, len(xyxy) + 1, dtype=int) * -1
    names = model.names
    detections: list[dict[str, Any]] = []
    for box, conf, cls_id, tid in zip(xyxy, confs, clss, ids):
        cls_name = names[int(cls_id)] if isinstance(names, dict) else names[int(cls_id)]
        detections.append(
            {
                "track_id": int(tid),
                "class_id": int(cls_id),
                "class_name": str(cls_name),
                "confidence": float(conf),
                "xyxy": tuple(float(v) for v in box),
            }
        )
    return detections


def run_analysis(
    video_path: str | Path,
    config: str | Path | AppConfig,
    output_dir: str | Path,
    *,
    weights: str | None = None,
    confidence: float | None = None,
    imgsz: int | None = None,
    device: str | None = None,
    stride: int | None = None,
    video_filename: str = "annotated.mp4",
    write_video: bool = True,
    write_dashboard: bool = True,
    write_outputs: bool = True,
    max_frames: int | None = None,
    progress_cb: ProgressCallback | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    """Run detection, tracking and traffic analytics over a video.

    Args:
        video_path: Input video path.
        config: Path to a YAML scenario or an AppConfig instance.
        output_dir: Directory for the generated artifacts.
        weights / confidence / imgsz / device / stride: Optional overrides.
        write_video: If True, render the annotated H.264 video.
        write_dashboard: If True, render dashboard.html.
        write_outputs: If False, skip all file artifacts except the returned summary
            (useful for parameter sweeps).
        max_frames: Optional cap on processed frames (debug / quick previews).
        progress_cb: Callback ``(processed_frames, total_frames, stage)``.
    """
    from ultralytics import YOLO

    video_path = Path(video_path)
    output_dir = Path(output_dir)
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")
    if isinstance(config, AppConfig):
        cfg = config
    else:
        cfg = load_config(config)
    cfg = cfg.with_overrides(
        weights=weights,
        confidence=confidence,
        imgsz=imgsz,
        device=device,
        tracker=None,
    )

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")
    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total_frames <= 0:
        # Some containers do not report frame counts; decode once to count.
        total_frames = 0
        while cap.grab():
            total_frames += 1
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
    if orig_w <= 0 or orig_h <= 0:
        cap.release()
        raise RuntimeError("Video reports invalid dimensions")

    use_stride = max(1, int(stride if stride is not None else cfg.frame_stride))
    proc_w, proc_h = orig_w, orig_h
    if cfg.process_width and orig_w > cfg.process_width:
        proc_w = int(cfg.process_width)
        proc_h = int(round(orig_h * proc_w / orig_w / 2.0) * 2)
    sx, sy = proc_w / cfg.coordinate_space[0], proc_h / cfg.coordinate_space[1]
    cfg_scaled = cfg.scale(sx, sy)

    progress_total = min(total_frames, max_frames) if max_frames else total_frames
    progress_total = int(math.ceil(progress_total / use_stride))

    if verbose:
        print(
            f"[TrafficLens] source={video_path.name} {orig_w}x{orig_h}@{fps:.2f}fps frames={total_frames} "
            f"-> process={proc_w}x{proc_h} stride={use_stride}",
            flush=True,
        )
    if write_dashboard and progress_cb:
        progress_cb(0, progress_total, "loading_model")

    model = YOLO(cfg_scaled.model.weights)
    analyzer = FlowAnalyzer(cfg_scaled)

    output_dir.mkdir(parents=True, exist_ok=True)
    raw_video_path = output_dir / "_annotated_raw.mp4"
    final_video_path = output_dir / video_filename
    writer: cv2.VideoWriter | None = None
    if write_video:
        out_fps = fps / use_stride
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(raw_video_path), fourcc, out_fps, (proc_w, proc_h))
        if not writer.isOpened():
            cap.release()
            raise RuntimeError("Failed to initialize OpenCV VideoWriter")

    class_names = {int(k): str(v) for k, v in model.names.items()} if isinstance(model.names, dict) else {}
    model_tag = Path(str(cfg_scaled.model.weights)).stem
    if "yolo" in model_tag.lower():
        # e.g. yolo11n -> YOLO11n
        model_tag = model_tag.replace("yolo", "YOLO")

    duration = total_frames / fps if fps > 0 else 0.0
    processed = 0
    frame_idx = -1
    best_poster: np.ndarray | None = None
    best_poster_score = -1
    infer_times: list[float] = []
    annotate_times: list[float] = []
    frame_times: list[float] = []
    elapsed_t0 = time.perf_counter()

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame_idx += 1
            if frame_idx % use_stride != 0:
                continue
            if max_frames is not None and processed >= max_frames:
                break
            frame_t0 = time.perf_counter()
            if (proc_w, proc_h) != (orig_w, orig_h):
                frame = cv2.resize(frame, (proc_w, proc_h), interpolation=cv2.INTER_AREA)
            time_sec = frame_idx / fps

            inf0 = time.perf_counter()
            results = model.track(
                frame,
                persist=True,
                conf=cfg_scaled.model.confidence,
                iou=cfg_scaled.model.iou,
                imgsz=cfg_scaled.model.imgsz,
                classes=list(cfg_scaled.model.classes),
                tracker=cfg_scaled.model.tracker,
                device=cfg_scaled.model.device,
                verbose=False,
            )
            infer_times.append(time.perf_counter() - inf0)
            detections = _detections_from_result(results[0], model) if results else []
            result = analyzer.update(frame_idx, time_sec, detections)

            if write_video and writer is not None:
                a0 = time.perf_counter()
                annotated = annotate_frame(
                    frame,
                    cfg_scaled,
                    result,
                    frame_idx=frame_idx,
                    time_sec=time_sec,
                    duration=duration,
                    line_counts={k: dict(v) for k, v in analyzer.counted_by_line.items()},
                    model_tag=model_tag,
                )
                annotate_times.append(time.perf_counter() - a0)
                writer.write(annotated)
                # Keep the busiest frame as poster (tie-break towards later frames).
                poster_score = result["row"]["in_zone_vehicles"] * 1000 + result["row"]["counted_total"]
                if poster_score >= best_poster_score:
                    best_poster_score = poster_score
                    best_poster = annotated
            else:
                poster_score = result["row"]["in_zone_vehicles"] * 1000 + result["row"]["counted_total"]
                if poster_score >= best_poster_score:
                    best_poster_score = poster_score
                    best_poster = frame.copy() if (proc_w, proc_h) == (orig_w, orig_h) else frame.copy()

            frame_times.append(time.perf_counter() - frame_t0)
            processed += 1
            if progress_cb:
                progress_cb(processed, progress_total, "processing")
            if verbose and (processed == 1 or processed % 50 == 0 or processed == progress_total):
                print(
                    f"[TrafficLens] frame {processed}/{progress_total} | counted={analyzer.total_count} "
                    f"| active={result['row']['in_zone_vehicles']} | fps={1.0 / max(np.mean(frame_times[-20:]), 1e-6):.1f}",
                    flush=True,
                )
    finally:
        cap.release()
        if writer is not None:
            writer.release()

    elapsed = time.perf_counter() - elapsed_t0
    if processed == 0:
        raise RuntimeError("No frames were processed")

    # Video post-processing.
    video_ok = False
    poster_name: str | None = None
    if write_video:
        video_ok = transcode_h264(raw_video_path, final_video_path)
        if best_poster is not None:
            poster_name = "poster.jpg"
            cv2.imwrite(str(output_dir / poster_name), best_poster, [cv2.IMWRITE_JPEG_QUALITY, 90])

    processed_duration = processed * use_stride / fps if fps > 0 else 0.0
    processed_duration = min(processed_duration, duration) if duration > 0 else processed_duration
    avg_infer = float(np.mean(infer_times)) if infer_times else 0.0
    avg_frame = float(np.mean(frame_times)) if frame_times else 0.0
    meta = {
        "video": {
            "filename": video_path.name,
            "width": proc_w,
            "height": proc_h,
            "source_width": orig_w,
            "source_height": orig_h,
            "fps": round(fps, 3),
            "output_fps": round(fps / use_stride, 3),
            "total_frames": total_frames,
            "processed_frames": processed,
            "frame_stride": use_stride,
            "duration_sec": round(duration, 3),
            "processed_duration_sec": round(processed_duration, 3),
        },
        "model": {
            "weights": str(cfg_scaled.model.weights),
            "confidence": cfg_scaled.model.confidence,
            "iou": cfg_scaled.model.iou,
            "imgsz": cfg_scaled.model.imgsz,
            "tracker": cfg_scaled.model.tracker,
            "device": cfg_scaled.model.device,
            "classes": list(cfg_scaled.model.classes),
        },
        "runtime": {
            "elapsed_sec": round(elapsed, 3),
            "processing_fps": round(processed / elapsed, 3) if elapsed > 0 else 0.0,
            "inference_fps": round(1.0 / avg_infer, 3) if avg_infer > 0 else 0.0,
            "avg_frame_ms": round(avg_frame * 1000.0, 2),
            "avg_inference_ms": round(avg_infer * 1000.0, 2),
            "avg_annotate_ms": round(float(np.mean(annotate_times)) * 1000.0, 2) if annotate_times else 0.0,
            "speed_calibration": analyzer.mapper.mode,
            "video_rendered": bool(video_ok),
        },
        "frame_interval_sec": use_stride / fps if fps > 0 else 0.0,
    }
    summary = analyzer.summary(meta)
    summary["config"] = config_to_dict(cfg_scaled)
    summary["artifacts"] = {
        "video": video_filename if video_ok else None,
        "poster": poster_name,
        "dashboard": "dashboard.html" if write_dashboard else None,
        "frames_csv": "frames.csv" if write_outputs else None,
        "events_csv": "events.csv" if write_outputs else None,
        "summary_json": "summary.json" if write_outputs else None,
    }

    if write_outputs:
        write_events_csv(analyzer.events, output_dir / "events.csv")
        write_frames_csv(analyzer.frame_rows, output_dir / "frames.csv")
        (output_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
    if write_dashboard:
        build_dashboard(
            summary,
            summary["config"],
            output_dir / "dashboard.html",
            video_filename=video_filename if video_ok else "",
            poster_filename=poster_name,
        )
        if progress_cb:
            progress_cb(processed, progress_total, "completed")
    if verbose:
        t = summary["totals"]
        print(
            f"[TrafficLens] done in {elapsed:.1f}s | frames={processed} | speed={processed / elapsed:.2f} FPS "
            f"| counted={t['crossed_vehicles']} | alerts={t['alerts']}",
            flush=True,
        )
        if write_dashboard and (output_dir / "dashboard.html").exists():
            print(f"[TrafficLens] dashboard: {output_dir / 'dashboard.html'}", flush=True)
        if video_ok:
            print(f"[TrafficLens] video: {final_video_path}", flush=True)
    return {
        "summary": summary,
        "output_dir": str(output_dir),
        "paths": {
            "dashboard": str(output_dir / "dashboard.html") if write_dashboard else None,
            "video": str(final_video_path) if video_ok else None,
            "poster": str(output_dir / poster_name) if poster_name else None,
            "summary_json": str(output_dir / "summary.json") if write_outputs else None,
            "events_csv": str(output_dir / "events.csv") if write_outputs else None,
            "frames_csv": str(output_dir / "frames.csv") if write_outputs else None,
        },
    }