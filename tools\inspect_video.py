"""Inspect a video: print metadata and export a contact sheet for scene analysis."""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("--out", type=Path, default=Path("assets/contact_sheet.jpg"))
    parser.add_argument("--cols", type=int, default=3)
    args = parser.parse_args()

    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        raise SystemExit(f"Cannot open video: {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"file={args.video} w={w} h={h} fps={fps:.2f} frames={n} duration={n / max(fps, 1e-6):.2f}s")

    sample_count = 6
    indices = np.linspace(0, max(n - 1, 0), sample_count, dtype=int)
    thumbs = []
    for idx in indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, frame = cap.read()
        if not ok:
            continue
        frame = cv2.resize(frame, (480, int(480 * h / w)))
        cv2.rectangle(frame, (0, 0), (120, 30), (0, 0, 0), -1)
        cv2.putText(frame, f"f={idx}  {idx / max(fps, 1):.1f}s", (8, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        thumbs.append(frame)
    cap.release()
    if not thumbs:
        raise SystemExit("No frames decoded")
    cols = min(args.cols, len(thumbs))
    rows = int(np.ceil(len(thumbs) / cols))
    th, tw = thumbs[0].shape[:2]
    sheet = np.zeros((rows * th, cols * tw, 3), dtype=np.uint8)
    for i, img in enumerate(thumbs):
        r, c = divmod(i, cols)
        sheet[r * th : (r + 1) * th, c * tw : (c + 1) * tw] = img
    args.out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(args.out), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(f"contact sheet: {args.out}")


if __name__ == "__main__":
    main()