import pytest

from trafficlens.cli import build_parser, main
from trafficlens import __version__


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert __version__ in out and "TrafficLens" in out


def test_analyze_command_parses_all_options():
    args = build_parser().parse_args(
        [
            "analyze",
            "--video",
            "in.mp4",
            "--config",
            "cfg.yaml",
            "--output",
            "out",
            "--weights",
            "w.pt",
            "--conf",
            "0.4",
            "--imgsz",
            "640",
            "--device",
            "cpu",
            "--stride",
            "2",
            "--max-frames",
            "50",
            "--video-name",
            "demo.mp4",
            "--no-video",
            "--no-dashboard",
        ]
    )
    assert args.command == "analyze"
    assert args.video == "in.mp4" and args.config == "cfg.yaml" and args.output == "out"
    assert args.conf == 0.4 and args.imgsz == 640 and args.stride == 2 and args.max_frames == 50
    assert args.video_name == "demo.mp4" and args.no_video and args.no_dashboard


def test_run_alias_matches_analyze_options():
    parser = build_parser()
    a = parser.parse_args(["analyze", "--video", "in.mp4", "--conf", "0.25", "--no-video"])
    b = parser.parse_args(["run", "--video", "in.mp4", "--conf", "0.25", "--no-video"])
    assert a.command == "analyze" and b.command == "run"
    assert b.video == a.video and b.conf == a.conf and b.no_video == a.no_video
    assert b.output == "outputs/run" and b.video_name == "annotated.mp4"


def test_web_command_parses_host_port():
    args = build_parser().parse_args(["web", "--host", "0.0.0.0", "--port", "9000", "--debug"])
    assert args.command == "web" and args.host == "0.0.0.0" and args.port == 9000 and args.debug is True


def test_missing_video_returns_error_code(tmp_path, capsys):
    code = main(["analyze", "--video", str(tmp_path / "missing.mp4"), "--no-video", "--no-dashboard"])
    assert code == 2
    err = capsys.readouterr().err
    assert "Video not found" in err


def test_bad_config_returns_error_code(tmp_path, capsys):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    bad = tmp_path / "bad.yaml"
    bad.write_text("zones: []\n", encoding="utf-8")
    code = main(["analyze", "--video", str(video), "--config", str(bad), "--no-video"])
    assert code == 2
    assert "Error:" in capsys.readouterr().err