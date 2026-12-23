"""Build timestamped contact sheets with counting lines for manual verification."""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

from trafficlens.config import load_config


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video", type=Path)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--times", type=str, required=True, help="Comma-separated timestamps in seconds")
    ap.add_argument("--cols", type=int, default=2)
    ap.add_argument("--cell-w", type=int, default=640)
    args = ap.parse_args()
    cfg = load_config(args.config)
    cap = cv2.VideoCapture(str(args.video))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    sx, sy = 1280.0 / w, 720.0 / h
    times = [float(t) for t in args.times.split(",") if t.strip()]
    thumbs = []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        frame = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)
        for line in cfg.lines:
            p1 = (int(line.p1[0]), int(line.p1[1]))
            p2 = (int(line.p2[0]), int(line.p2[1]))
            cv2.line(frame, p1, p2, (0, 0, 0), 7, cv2.LINE_AA)
            cv2.line(frame, p1, p2, (0, 230, 255), 3, cv2.LINE_AA)
            cv2.putText(frame, line.id, (p1[0] + 8, p1[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 5, cv2.LINE_AA)
            cv2.putText(frame, line.id, (p1[0] + 8, p1[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 230, 255), 2, cv2.LINE_AA)
        cv2.rectangle(frame, (0, 0), (160, 42), (0, 0, 0), -1)
        cv2.putText(frame, f"t = {t:05.2f}s", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2, cv2.LINE_AA)
        frame = cv2.resize(frame, (args.cell_w, int(args.cell_w * 720 / 1280)))
        thumbs.append(frame)
    cap.release()
    cols = args.cols
    rows = int(np.ceil(len(thumbs) / cols))
    ch, cw = thumbs[0].shape[:2]
    sheet = np.zeros((rows * ch, cols * cw, 3), dtype=np.uint8)
    for i, img in enumerate(thumbs):
        r, c = divmod(i, cols)
        sheet[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw] = img
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out = args.out_dir / f"review_{times[0]:.0f}_{times[-1]:.0f}.jpg"
    cv2.imwrite(str(out), sheet, [cv2.IMWRITE_JPEG_QUALITY, 90])
    print(out)


if __name__ == "__main__":
    main()