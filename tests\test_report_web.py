import json
from pathlib import Path

from flask import Flask

from trafficlens.pipeline import EVENT_FIELDS, write_events_csv, write_frames_csv
from trafficlens.report import build_dashboard
from trafficlens.web import create_app


def _sample_summary():
    return {
        "scenario": "测试高速场景 <script>alert(1)</script>",
        "generated_at": "2026-12-23T00:00:00Z",
        "video": {
            "filename": "clip.mp4",
            "width": 1280,
            "height": 720,
            "fps": 25.0,
            "total_frames": 100,
            "processed_frames": 100,
            "duration_sec": 4.0,
            "processed_duration_sec": 4.0,
        },
        "model": {
            "weights": "yolo11n.pt",
            "confidence": 0.35,
            "iou": 0.5,
            "imgsz": 960,
            "tracker": "bytetrack.yaml",
            "device": "cpu",
        },
        "runtime": {
            "elapsed_sec": 8.0,
            "processing_fps": 12.5,
            "inference_fps": 20.0,
            "avg_frame_ms": 80.0,
            "avg_inference_ms": 50.0,
            "avg_annotate_ms": 12.0,
            "video_rendered": True,
            "processed_frames": 100,
        },
        "totals": {
            "crossed_vehicles": 2,
            "unique_tracked_crossed": 2,
            "flow_rate_vph": 1800.0,
            "by_class": {"car": 1, "truck": 1},
            "by_direction": {"Toward": 2},
            "by_line": {"L1": {"total": 2, "positive_direction": "Toward", "negative_direction": "Away", "Toward": 2, "Away": 0}},
            "in_zone_avg": 1.5,
            "in_zone_peak": 3,
            "alerts": {"wrong_way": 0, "speeding": 1},
        },
        "zones": [
            {
                "id": "L1",
                "name": "Lane <1>",
                "capacity": 3,
                "allowed_directions": ["Toward"],
                "speed_limit_kmh": 80.0,
                "total": 2,
                "by_class": {"car": 1, "truck": 1},
                "by_direction": {"Toward": 2},
                "avg_speed_kmh": 55.2,
                "active_max": 2,
                "flow_vph": 900.0,
            }
        ],
        "speed": {
            "enabled": True,
            "calibration": "homography",
            "avg_kmh": 55.2,
            "max_kmh": 70.0,
            "p95_kmh": 65.0,
            "samples": 10,
            "crossing_samples": 2,
            "crossing_avg_kmh": 54.0,
        },
        "congestion": {
            "free_flow_kmh": 80.0,
            "thresholds": [0.3, 0.6],
            "weights": [0.55, 0.45],
            "avg_index": 22.0,
            "peak_index": 41.0,
            "peak_time_sec": 1.2,
            "peak_level": "Slow",
            "level_duration_sec": {"Free": 3.0, "Slow": 1.0, "Congested": 0.0},
            "level_labels_zh": {"Free": "畅通", "Slow": "缓行", "Congested": "拥堵"},
        },
        "timeline": [
            {"t": 0.0, "active": 1, "speed": 50.0, "index": 20.0, "level": "Free", "counted": 0},
            {"t": 1.0, "active": 2, "speed": 48.0, "index": 41.0, "level": "Slow", "counted": 1},
            {"t": 4.0, "active": 0, "speed": None, "index": 0.0, "level": "Free", "counted": 2},
        ],
        "events": [
            {
                "event_id": 1,
                "type": "crossing",
                "frame": 10,
                "time_sec": 0.4,
                "track_id": 1,
                "class_name": "car",
                "line_id": "L1",
                "zone_id": "L1",
                "direction": "Toward",
                "speed_kmh": 52.0,
                "x": 100.0,
                "y": 200.0,
                "detail": "u=0.50",
            },
            {
                "event_id": 2,
                "type": "speeding",
                "frame": 20,
                "time_sec": 0.8,
                "track_id": 1,
                "class_name": "car",
                "line_id": None,
                "zone_id": "L1",
                "direction": None,
                "speed_kmh": 95.0,
                "x": 110.0,
                "y": 210.0,
                "detail": "95.0 > 80+10 km/h",
            },
        ],
        "config": {
            "model": {"weights": "yolo11n.pt", "device": "cpu"},
            "speed": {"homography": {"image_points": [[0, 0], [1, 0], [1, 1], [0, 1]]}},
            "lines": [{"id": "L1"}, {"id": "L2"}],
        },
    }


def test_write_events_csv_orders_fields_and_handles_none(tmp_path):
    events = [
        {
            "event_id": 1,
            "type": "crossing",
            "frame": 10,
            "time_sec": 0.4,
            "track_id": 7,
            "class_name": "car",
            "line_id": "LA",
            "zone_id": "L2",
            "direction": "Toward",
            "speed_kmh": 55.4,
            "x": 400.0,
            "y": 560.0,
            "detail": "u=0.41",
            "extra_ignored": "x",
        },
        {
            "event_id": 2,
            "type": "speeding",
            "frame": 20,
            "time_sec": 0.8,
            "track_id": 7,
            "class_name": "car",
            "line_id": None,
            "zone_id": "L2",
            "direction": None,
            "speed_kmh": 99.1,
            "x": 420.0,
            "y": 570.0,
            "detail": "99.1 > 90+10 km/h",
        },
    ]
    path = tmp_path / "events.csv"
    write_events_csv(events, path)
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # Excel-friendly UTF-8 BOM
    lines = raw.decode("utf-8-sig").splitlines()
    assert lines[0] == ",".join(EVENT_FIELDS)
    assert len(lines) == 3
    assert "99.1" in lines[2]
    assert lines[2].split(",")[6] == ""  # line_id None -> empty cell
    assert lines[2].split(",")[7] == "L2"  # zone_id follows in column 8
    assert "extra_ignored" not in lines[0]


def test_write_frames_csv_unions_columns_and_empty_case(tmp_path):
    rows = [
        {"frame": 0, "time_sec": 0.0, "active_cars": 1, "avg_speed_kmh": None},
        {"frame": 1, "time_sec": 0.1, "active_cars": 2, "extra_zone": 3},
    ]
    path = tmp_path / "frames.csv"
    write_frames_csv(rows, path)
    text = path.read_text(encoding="utf-8-sig").splitlines()
    assert text[0] == "frame,time_sec,active_cars,avg_speed_kmh,extra_zone"
    assert text[1] == "0,0.0,1,,"
    assert text[2] == "1,0.1,2,,3"

    empty = tmp_path / "empty.csv"
    write_frames_csv([], empty)
    assert empty.exists() and empty.read_text(encoding="utf-8-sig") == ""


def test_build_dashboard_self_contained_and_escapes_input(tmp_path):
    summary = _sample_summary()
    out = tmp_path / "dashboard.html"
    result = build_dashboard(
        summary,
        summary["config"],
        out,
        video_filename="annotated.mp4",
        poster_filename="poster.jpg",
    )
    assert result == out and out.exists()
    html = out.read_text(encoding="utf-8")
    # Scenario text is HTML-escaped; raw script injection must not survive.
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "Lane &lt;1&gt;" in html
    # All template placeholders were filled.
    for placeholder in ("__SCENARIO__", "__KPI_CARDS__", "__EVENT_ROWS__", "__ZONE_ROWS__", "__CONFIG_ITEMS__"):
        assert placeholder not in html
    # Key dashboard contents.
    for token in ("多车道交通流量与拥堵分析报告", "annotated.mp4", "poster.jpg", "events.csv", "summary.json", "1,800", "55.2", "超速告警"):
        assert token in html
    # No external CSS/JS/font dependencies (fully offline-capable).
    for token in ("<script src=", "<link rel=\"stylesheet\"", "fonts.googleapis.com", "cdn.jsdelivr.net", "unpkg.com"):
        assert token not in html
    assert "http://" not in html and "https://" not in html


def test_build_dashboard_handles_missing_video_and_speed():
    summary = _sample_summary()
    summary["speed"].update({"enabled": False, "avg_kmh": None, "max_kmh": None, "p95_kmh": None})
    summary["runtime"]["video_rendered"] = False
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "dashboard.html"
        build_dashboard(summary, summary["config"], out, video_filename="", poster_filename=None)
        html = out.read_text(encoding="utf-8")
        assert "未启用速度标定" in html
        assert "<video" not in html


def test_web_index_health_and_unready_demo(tmp_path):
    app = create_app(root_dir=tmp_path, demo_dir=tmp_path / "demo", jobs_dir=tmp_path / "jobs", testing=True)
    assert isinstance(app, Flask)
    client = app.test_client()
    r = client.get("/")
    assert r.status_code == 200
    assert "TrafficLens" in r.get_data(as_text=True)
    assert "开始一次交通视频分析" in r.get_data(as_text=True)
    assert client.get("/healthz").get_json()["ok"] is True
    demo = client.get("/api/demo").get_json()
    assert demo["ready"] is False and demo["demo"] is None
    assert demo["sample_available"] is False
    assert client.get("/api/jobs/does-not-exist").status_code == 404


def test_web_rejects_bad_upload_requests(tmp_path):
    app = create_app(root_dir=tmp_path, demo_dir=tmp_path / "demo", jobs_dir=tmp_path / "jobs", testing=True)
    client = app.test_client()
    # Missing file.
    r = client.post("/api/analyze", data={"mode": "upload"})
    assert r.status_code == 400 and "请选择" in r.get_json()["error"]
    # Unsupported extension.
    import io

    r = client.post(
        "/api/analyze",
        data={"mode": "upload", "video": (io.BytesIO(b"hello"), "notes.txt")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 400 and "不支持的视频格式" in r.get_json()["error"]
    # Invalid video bytes: cv2 cannot decode -> 400 and no lingering job directory.
    r = client.post(
        "/api/analyze",
        data={"mode": "upload", "video": (io.BytesIO(b"not a video"), "fake.mp4")},
        content_type="multipart/form-data",
    )
    assert r.status_code == 400 and "无法解码" in r.get_json()["error"]
    # Sample mode without sample assets.
    r = client.post("/api/analyze", data={"mode": "sample"})
    assert r.status_code == 400 and "示例视频" in r.get_json()["error"]
    # Invalid confidence value.
    r = client.post("/api/analyze", data={"mode": "sample", "conf": "abc"})
    assert r.status_code == 400 and "置信度" in r.get_json()["error"]


def test_web_serves_completed_demo_and_result_artifacts(tmp_path):
    demo = tmp_path / "demo"
    demo.mkdir()
    summary = _sample_summary()
    summary["artifacts"] = {"video": "demo_annotated.mp4", "poster": "poster.jpg", "dashboard": "dashboard.html"}
    (demo / "summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    (demo / "poster.jpg").write_bytes(b"\xff\xd8fakejpeg")
    (demo / "demo_annotated.mp4").write_bytes(b"fakevideo")
    (demo / "dashboard.html").write_text("<html>demo dashboard</html>", encoding="utf-8")

    app = create_app(root_dir=tmp_path, demo_dir=demo, jobs_dir=tmp_path / "jobs", testing=True)
    client = app.test_client()
    data = client.get("/api/demo").get_json()
    assert data["ready"] is True
    assert data["poster_url"] == "/results/demo/poster.jpg"
    res = data["result"]
    assert res["crossed_vehicles"] == 2
    assert res["avg_speed_kmh"] == 55.2
    assert res["peak_congestion"] == 41.0
    assert res["alerts"] == {"wrong_way": 0, "speeding": 1}
    assert res["dashboard_url"] == "/results/demo/dashboard.html"
    assert res["video_url"] == "/results/demo/demo_annotated.mp4"

    assert client.get("/results/demo/poster.jpg").status_code == 200
    assert client.get("/results/demo/dashboard.html").status_code == 200
    assert client.get("/results/demo/demo_annotated.mp4").status_code == 200
    assert client.get("/results/demo/not-there.txt").status_code == 404
    assert client.get("/results/nope/poster.jpg").status_code == 404


def test_web_reloads_completed_job_from_disk(tmp_path):
    job_dir = tmp_path / "jobs" / "job-abc123"
    job_dir.mkdir(parents=True)
    summary = _sample_summary()
    summary["artifacts"] = {"video": "annotated.mp4", "poster": "poster.jpg", "dashboard": "dashboard.html"}
    (job_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    (job_dir / "annotated.mp4").write_bytes(b"video-bytes")

    app = create_app(root_dir=tmp_path, demo_dir=tmp_path / "demo", jobs_dir=tmp_path / "jobs", testing=True)
    client = app.test_client()
    job = client.get("/api/jobs/job-abc123").get_json()
    assert job["status"] == "completed" and job["progress"] == 1.0
    assert job["result"]["dashboard_url"] == "/results/job-abc123/dashboard.html"
    assert job["result"]["video_url"] == "/results/job-abc123/annotated.mp4"
    assert client.get("/results/job-abc123/annotated.mp4").status_code == 200
    # Path / job id validation.
    assert client.get("/api/jobs/..").status_code == 404
    assert client.get("/results/..%2Fsummary.json").status_code == 404