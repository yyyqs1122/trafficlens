# Assets

Large binary assets are not committed to this repository. Run:

```bash
python tools/download_assets.py
```

This downloads:

| File | Source | Size | Purpose |
| --- | --- | --- | --- |
| `yolo11n.pt` | Ultralytics YOLO11 official weights (mirrored via hf-mirror.com) | ~5.6 MB | COCO-pretrained YOLO11n detector |
| `vehicles.mp4` | Roboflow Supervision public sample assets (`media.roboflow.com/supervision/video-examples/vehicles.mp4`) | ~35 MB | 3840×2160, 25 fps, 21.52 s six-lane highway clip |

Expected layout after download:

```text
assets/
├── README.md
├── vehicles.mp4
└── yolo11n.pt
```

`outputs/` (annotated videos, dashboards, CSV/JSON results, screenshots) is also generated locally by the CLI or web app and ignored by git.