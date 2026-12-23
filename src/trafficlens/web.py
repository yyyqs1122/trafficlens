"""Flask web interface for TrafficLens: upload a video, run analysis, view the report."""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import cv2
from flask import Flask, abort, jsonify, request, send_from_directory
from werkzeug.utils import secure_filename

from .config import build_auto_config
from .pipeline import run_analysis

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
STAGE_LABELS = {
    "queued": "排队中",
    "loading_model": "加载 YOLO11 模型",
    "processing": "检测、跟踪与统计中",
    "finalizing": "生成视频与报告",
    "completed": "分析完成",
    "failed": "分析失败",
}


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def create(self, job_id: str, **payload: Any) -> dict[str, Any]:
        with self._lock:
            job = {
                "id": job_id,
                "status": "queued",
                "stage": "queued",
                "stage_label": STAGE_LABELS["queued"],
                "progress": 0.0,
                "processed": 0,
                "total": 0,
                "error": None,
                "created_at": time.time(),
                "result": None,
                **payload,
            }
            self._jobs[job_id] = job
            return job

    def update(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(fields)

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            return sorted((dict(j) for j in self._jobs.values()), key=lambda j: j["created_at"], reverse=True)


def _public_job(job: dict[str, Any]) -> dict[str, Any]:
    """Return only JSON-serializable, client-safe job fields."""
    out = {
        "id": job["id"],
        "status": job["status"],
        "stage": job.get("stage", "queued"),
        "stage_label": job.get("stage_label", STAGE_LABELS.get(job.get("stage", "queued"), "")),
        "progress": round(float(job.get("progress", 0.0)), 4),
        "processed": job.get("processed", 0),
        "total": job.get("total", 0),
        "error": job.get("error"),
    }
    result = job.get("result")
    if job.get("status") == "completed" and result:
        summary = result["summary"]
        totals = summary["totals"]
        out["result"] = {
            "dashboard_url": f"/results/{job['id']}/dashboard.html",
            "video_url": f"/results/{job['id']}/{summary['artifacts'].get('video') or 'annotated.mp4'}",
            "events_url": f"/results/{job['id']}/events.csv",
            "summary_url": f"/results/{job['id']}/summary.json",
            "scenario": summary.get("scenario"),
            "crossed_vehicles": totals.get("crossed_vehicles", 0),
            "by_class": totals.get("by_class", {}),
            "by_direction": totals.get("by_direction", {}),
            "avg_speed_kmh": summary.get("speed", {}).get("avg_kmh"),
            "peak_congestion": summary.get("congestion", {}).get("peak_index"),
            "alerts": totals.get("alerts", {}),
        }
    return out


def create_app(
    root_dir: str | Path | None = None,
    demo_dir: str | Path | None = None,
    jobs_dir: str | Path | None = None,
    testing: bool = False,
) -> Flask:
    pkg_dir = Path(__file__).resolve().parent
    assets_dir = pkg_dir / "web_assets"
    root = Path(root_dir).resolve() if root_dir else pkg_dir.parents[1]
    demo_path = Path(demo_dir).resolve() if demo_dir else root / "outputs" / "demo"
    jobs_path = Path(jobs_dir).resolve() if jobs_dir else root / "outputs" / "jobs"
    sample_video = root / "assets" / "vehicles.mp4"
    sample_config = root / "configs" / "highway_1280.yaml"
    local_weights = root / "assets" / "yolo11n.pt"
    weights_arg = str(local_weights) if local_weights.exists() else None

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024
    app.config["TESTING"] = testing
    store = JobStore()
    jobs_path.mkdir(parents=True, exist_ok=True)
    app.config["JOBS_DIR"] = str(jobs_path)
    app.config["DEMO_DIR"] = str(demo_path)

    def load_completed_job(job_id: str) -> dict[str, Any] | None:
        in_memory = store.get(job_id)
        if in_memory:
            return in_memory
        base = demo_path if job_id == "demo" else jobs_path / job_id
        summary_file = base / "summary.json"
        if summary_file.exists():
            try:
                summary = json.loads(summary_file.read_text(encoding="utf-8"))
                return {
                    "id": job_id,
                    "status": "completed",
                    "stage": "completed",
                    "stage_label": STAGE_LABELS["completed"],
                    "progress": 1.0,
                    "processed": summary.get("video", {}).get("processed_frames", 0),
                    "total": summary.get("video", {}).get("processed_frames", 0),
                    "error": None,
                    "created_at": summary_file.stat().st_mtime,
                    "result": {"summary": summary, "output_dir": str(base)},
                }
            except Exception:
                return None
        return None

    def run_job(job_id: str, video_path: Path, config: Any, video_filename: str = "annotated.mp4") -> None:
        out_dir = jobs_path / job_id
        store.update(job_id, status="running", stage="loading_model", stage_label=STAGE_LABELS["loading_model"])

        def on_progress(processed: int, total: int, stage: str) -> None:
            if stage == "completed":
                store.update(job_id, stage="finalizing", stage_label=STAGE_LABELS["finalizing"], progress=0.97)
                return
            frac = min(0.95, processed / max(1, total)) if total else 0.0
            store.update(
                job_id,
                stage=stage,
                stage_label=STAGE_LABELS.get(stage, stage),
                progress=round(frac, 4),
                processed=processed,
                total=total,
            )

        try:
            result = run_analysis(
                video_path,
                config,
                out_dir,
                weights=weights_arg,
                video_filename=video_filename,
                write_video=True,
                write_dashboard=True,
                write_outputs=True,
                progress_cb=on_progress,
                verbose=False,
            )
            store.update(
                job_id,
                status="completed",
                stage="completed",
                stage_label=STAGE_LABELS["completed"],
                progress=1.0,
                result=result,
            )
        except Exception as exc:  # surface a readable message in the UI
            store.update(
                job_id,
                status="failed",
                stage="failed",
                stage_label=STAGE_LABELS["failed"],
                error=f"{type(exc).__name__}: {exc}",
            )

    # ------------------------------------------------------------------ pages
    @app.get("/")
    def index():
        return send_from_directory(assets_dir, "index.html")

    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True, "service": "trafficlens", "stage_labels": STAGE_LABELS})

    # -------------------------------------------------------------------- API
    @app.get("/api/demo")
    def api_demo():
        job = load_completed_job("demo")
        if not job:
            return jsonify({"ready": False, "sample_available": sample_video.exists(), "demo": None})
        public = _public_job(job)
        public["ready"] = True
        public["poster_url"] = f"/results/demo/{job['result']['summary'].get('artifacts', {}).get('poster') or 'poster.jpg'}"
        public["footage"] = {
            "filename": job["result"]["summary"].get("video", {}).get("filename"),
            "source": "Roboflow Supervision public sample video (vehicles.mp4)",
        }
        return jsonify(public)

    @app.post("/api/analyze")
    def api_analyze():
        mode = request.form.get("mode", "upload")
        job_id = f"job-{uuid.uuid4().hex[:8]}"
        try:
            conf = float(request.form.get("conf", 0.35))
            conf = min(0.9, max(0.05, conf))
        except ValueError:
            return jsonify({"error": "置信度参数无效"}), 400

        if mode == "sample":
            if not sample_video.exists() or not sample_config.exists():
                return jsonify({"error": "示例视频或场景配置不存在，请确认 assets/vehicles.mp4 与 configs/highway_1280.yaml"}), 400
            video_path = sample_video
            config: Any = sample_config
        else:
            if "video" not in request.files:
                return jsonify({"error": "请选择要上传的视频文件"}), 400
            upload = request.files["video"]
            if not upload or not upload.filename:
                return jsonify({"error": "未选择文件"}), 400
            ext = Path(upload.filename).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                return jsonify({"error": f"不支持的视频格式 {ext or '(无后缀)'}，请上传 MP4/MOV/AVI/MKV/WEBM"}), 400
            save_dir = jobs_path / job_id
            save_dir.mkdir(parents=True, exist_ok=True)
            safe_stem = secure_filename(Path(upload.filename).stem) or "upload"
            video_path = save_dir / f"{safe_stem[:40]}{ext}"
            upload.save(str(video_path))
            cap = cv2.VideoCapture(str(video_path))
            if not cap.isOpened():
                cap.release()
                shutil.rmtree(save_dir, ignore_errors=True)
                return jsonify({"error": "无法解码该视频，请更换为常见的 H.264 MP4 文件"}), 400
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()
            if w <= 0 or h <= 0:
                return jsonify({"error": "视频尺寸无效"}), 400
            try:
                line_y = float(request.form.get("line_y_ratio", 0.58))
                capacity = int(request.form.get("capacity", 12))
            except ValueError:
                line_y, capacity = 0.58, 12
            line_y = min(0.85, max(0.25, line_y))
            capacity = min(40, max(2, capacity))
            config = build_auto_config(
                w,
                h,
                line_y_ratio=line_y,
                capacity=capacity,
                confidence=conf,
                weights=weights_arg or "yolo11n.pt",
            )

        store.create(job_id, mode=mode)
        video_filename = "demo_annotated.mp4" if mode == "sample" else "annotated.mp4"
        thread = threading.Thread(target=run_job, args=(job_id, video_path, config, video_filename), daemon=True)
        thread.start()
        return jsonify({"job_id": job_id, "status_url": f"/api/jobs/{job_id}"}), 202

    @app.get("/api/jobs/<job_id>")
    def api_job(job_id: str):
        if not JOB_ID_RE.match(job_id):
            abort(404)
        job = load_completed_job(job_id)
        if not job:
            return jsonify({"error": "任务不存在或已过期"}), 404
        return jsonify(_public_job(job))

    @app.get("/api/jobs")
    def api_jobs():
        return jsonify({"jobs": [_public_job(j) for j in store.all()[:10]]})

    @app.get("/results/<job_id>/<path:filename>")
    def serve_result(job_id: str, filename: str):
        if not JOB_ID_RE.match(job_id):
            abort(404)
        base = demo_path if job_id == "demo" else jobs_path / job_id
        if not base.exists():
            abort(404)
        return send_from_directory(base, filename)

    @app.errorhandler(413)
    def too_large(_exc):
        return jsonify({"error": "视频文件超过 300 MB 限制，请截取更短的片段后重试"}), 413

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=7860, debug=False, threaded=True)