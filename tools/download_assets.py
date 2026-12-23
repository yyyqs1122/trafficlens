"""Download the public model weights and sample traffic video used by TrafficLens.

Usage:
    python tools/download_assets.py
    python tools/download_assets.py --output-dir assets --force
"""
from __future__ import annotations

import argparse
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ASSETS = {
    "yolo11n.pt": {
        "urls": [
            "https://hf-mirror.com/Ultralytics/YOLO11/resolve/main/yolo11n.pt",
            "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt",
        ],
        "min_bytes": 5_000_000,
        "desc": "Ultralytics YOLO11n pretrained weights (COCO, 80 classes)",
    },
    "vehicles.mp4": {
        "urls": [
            "https://media.roboflow.com/supervision/video-examples/vehicles.mp4",
        ],
        "min_bytes": 1_000_000,
        "desc": "Roboflow Supervision public sample video (6-lane highway, 3840x2160, 25 fps, 21.5 s)",
    },
}


def download(url: str, dest: Path, min_bytes: int) -> bool:
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "TrafficLens/1.0 asset downloader"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp, tmp.open("wb") as fh:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            last_print = 0.0
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                now = time.time()
                if now - last_print > 2:
                    last_print = now
                    pct = f" ({done / total * 100:.0f}%)" if total else ""
                    print(f"  {done / 1024 / 1024:.1f} MB{pct}", flush=True)
        if tmp.stat().st_size < min_bytes:
            raise RuntimeError(f"downloaded file too small: {tmp.stat().st_size} bytes")
        tmp.replace(dest)
        return True
    except Exception as exc:  # try the next mirror
        print(f"  failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        tmp.unlink(missing_ok=True)
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", default=str(ROOT / "assets"))
    ap.add_argument("--force", action="store_true", help="re-download even if the file already exists")
    args = ap.parse_args()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ok = True
    for name, spec in ASSETS.items():
        dest = out_dir / name
        if dest.exists() and dest.stat().st_size >= spec["min_bytes"] and not args.force:
            print(f"[skip] {dest} already exists ({dest.stat().st_size / 1024 / 1024:.1f} MB)")
            continue
        print(f"[download] {name}: {spec['desc']}")
        success = False
        for url in spec["urls"]:
            print(f"  source: {url}", flush=True)
            if download(url, dest, spec["min_bytes"]):
                success = True
                break
        if success:
            print(f"[ok] {dest} ({dest.stat().st_size / 1024 / 1024:.1f} MB)")
        else:
            print(f"[error] could not download {name}; download it manually and place it at {dest}", file=sys.stderr)
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())