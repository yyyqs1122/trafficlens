"""Command line entry point for TrafficLens."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import ConfigError, build_auto_config
from .pipeline import run_analysis


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trafficlens",
        description="TrafficLens: multi-lane vehicle counting, speed and congestion analytics powered by YOLO11 + ByteTrack.",
    )
    parser.add_argument("--version", action="version", version=f"TrafficLens {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Analyze a traffic video and export video + dashboard + CSV/JSON")
    p_an.add_argument("--video", required=True, help="Input video path")
    p_an.add_argument("--config", help="Scenario YAML (defaults to auto two-zone preset)")
    p_an.add_argument("--output", default="outputs/run", help="Output directory")
    p_an.add_argument("--weights", help="YOLO weights path (overrides config)")
    p_an.add_argument("--conf", type=float, help="Detection confidence threshold (overrides config)")
    p_an.add_argument("--imgsz", type=int, help="Inference image size (overrides config)")
    p_an.add_argument("--device", help="Ultralytics device, e.g. cpu, cuda:0, mps")
    p_an.add_argument("--stride", type=int, help="Process every Nth frame")
    p_an.add_argument("--max-frames", type=int, help="Process at most N frames (debug)")
    p_an.add_argument("--video-name", default="annotated.mp4", help="Annotated video filename inside output dir")
    p_an.add_argument("--no-video", action="store_true", help="Skip annotated video rendering")
    p_an.add_argument("--no-dashboard", action="store_true", help="Skip HTML dashboard rendering")

    # Wrapper for convenience: `trafficlens run --video ...`
    p_run = sub.add_parser("run", help="Alias of `analyze`")
    for action in p_an._actions:
        if action.dest in ("help",):
            continue
        p_run._add_action(action)

    p_web = sub.add_parser("web", help="Launch the local Flask web interface")
    p_web.add_argument("--host", default="127.0.0.1")
    p_web.add_argument("--port", type=int, default=7860)
    p_web.add_argument("--debug", action="store_true")
    return parser


def _run_analyze(args: argparse.Namespace) -> int:
    if args.config:
        config = args.config
    else:
        if not Path(args.video).exists():
            raise FileNotFoundError(f"Video not found: {args.video}")
        import cv2

        cap = cv2.VideoCapture(str(args.video))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        config = build_auto_config(
            w or 1280,
            h or 720,
            confidence=args.conf if args.conf is not None else 0.35,
            imgsz=args.imgsz if args.imgsz is not None else 960,
            device=args.device or "cpu",
        )
    result = run_analysis(
        args.video,
        config,
        args.output,
        weights=args.weights,
        confidence=args.conf,
        imgsz=args.imgsz,
        device=args.device,
        stride=args.stride,
        video_filename=args.video_name,
        write_video=not args.no_video,
        write_dashboard=not args.no_dashboard,
        max_frames=args.max_frames,
    )
    totals = result["summary"]["totals"]
    print(f"Vehicles counted: {totals['crossed_vehicles']} | alerts: {totals['alerts']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command in ("analyze", "run"):
            return _run_analyze(args)
        if args.command == "web":
            from .web import create_app

            app = create_app()
            app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)
            return 0
    except (ConfigError, FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())