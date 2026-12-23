# TrafficLens

**基于 Ultralytics YOLO11 + ByteTrack 的多车道车流量与拥堵分析系统**

TrafficLens 不是把开源检测示例重新跑一遍，而是在 [ultralytics/ultralytics](https://github.com/ultralytics/ultralytics) 之上补齐“从检测框到交通指标”的完整分析层：把检测与跟踪结果映射到可配置的车道多边形，按虚拟断面做双向去重计数，用地面单应矩阵估计车速，并计算可解释的拥堵指数与规则告警，最终同时输出标注视频、交互式 HTML 看板、CSV/JSON 数据和可上传视频的 Web 工作台。

- 技术方向：计算机视觉 / 目标检测与多目标跟踪（**Ultralytics YOLO11n + ByteTrack**）
- 原开源项目：<https://github.com/ultralytics/ultralytics>（MIT License）
- 扩展应用：交通流量统计、车道级速度估计、拥堵评估与异常告警
- 运行环境：Python 3.13.16 · CPU（Intel i5-12500）· Windows 11

![系统架构与数据流](docs/images/architecture.svg)

## 演示与报告

- 标注演示视频：[docs/media/demo/annotated.mp4](docs/media/demo/annotated.mp4)
- 离线交互看板：[docs/media/demo/dashboard.html](docs/media/demo/dashboard.html)（与同目录视频一起下载后浏览器打开）
- 演示封面帧：[docs/media/demo/poster.jpg](docs/media/demo/poster.jpg)
- Word 实验报告：[docs/report/experiment_report.docx](docs/report/experiment_report.docx)

## 1. 在原项目基础上做了什么

原 Ultralytics 已经提供 YOLO11 检测、ByteTrack 跟踪和绘制好的视频流；本项目把 `model.track(..., persist=True)` 的输出作为输入，新增独立的 `trafficlens` 分析层：

| 能力 | Ultralytics 原项目 | TrafficLens 扩展 |
| --- | --- | --- |
| 车辆检测与跟踪 | YOLO11 / ByteTrack / 绘制 | 直接复用，不修改上游源码 |
| 车道归属 | 无 | 底边中点作为接地点，射线法判定 6 个车道多边形 |
| 断面计数 | 仅示例 `solutions` 的简单过线 | 多车道多边形 + 双虚拟断面（LA/RB）+ 双向计数 + `(track_id, line_id)` 去重 + 恰好落线边界处理 |
| 车速估计 | 无 | 4 点单应矩阵映射到地面，时间窗位移 / 时间差，EMA 平滑与异常值剔除 |
| 拥堵分析 | 无 | 密度与速度亏损加权指数（0–100），Free / Slow / Congested 分级与时长统计 |
| 告警 | 无 | 分车道限速的超速告警（连续帧 + 近端过滤）与逆行规则告警 |
| 结果交付 | 视频 / 图片 | H.264 标注视频、自包含深色交互 HTML 看板、`events.csv`、`frames.csv`、`summary.json` |
| 交互应用 | 示例脚本 | Flask Web 工作台：场景示例一键运行、上传视频后台任务、进度轮询、结果查看 |

## 2. 演示结果速览

输入为 Roboflow Supervision 公开六车道双向高速片段 `vehicles.mp4`（3840×2160、25 fps、538 帧、21.52 s），配置为 `configs/highway_1280.yaml`，imgsz=960、conf=0.35、CPU 推理、逐帧处理（stride=1）。

| 指标 | 结果 |
| --- | --- |
| 过线总量 | **9 辆**（car 7 / truck 2） |
| 方向 | Toward 7 / Away 2 |
| 断面 | LA 7 / RB 2 |
| 折合小时流量 | 1505.6 vph（按 21.52 s 片段折算，仅演示口径） |
| 人工复核 | 总数 9/9、车型 7/2、方向 7/2，断面 7/2 全部一致（见 `experiments/ground_truth.json`） |
| 车速 | 全程平均 61.8 km/h、最高 83.4 km/h、P95 78.7 km/h；过线时刻均值 83.1 km/h |
| 拥堵指数 | 平均 25.7、峰值 43.1（6.12 s，Slow / 缓行）；Free 14.84 s、Slow 6.68 s、Congested 0 s |
| 告警 | speeding 1（R3 车辆 109.4 km/h > 85+10，15.80 s）、wrong_way 0 |
| 运行性能 | 538 帧 53.7 s，处理 10.0 FPS，纯推理 20.5 FPS，平均推理 48.9 ms/帧，叠加渲染 11.3 ms/帧 |
| 单元测试 | **60 项全部通过**（`pytest`） |

分车道结果：

| 车道 | 方向 | 限速 km/h | 过线 | 车型 | 平均车速 km/h | 在区峰值 |
| --- | --- | --- | --- | --- | --- | --- |
| L1 左侧外侧 | Toward | 85 | 2 | truck 1 / car 1 | 56.7 | 1 |
| L2 左侧中间 | Toward | 95 | 3 | car 2 / truck 1 | 55.0 | 3 |
| L3 左侧内侧 | Toward | 100 | 2 | car 2 | 68.8 | 3 |
| R1 右侧内侧 | Away | 100 | 0 | — | — | 0 |
| R2 右侧中间 | Away | 95 | 0 | — | — | 0 |
| R3 右侧外侧 | Away | 85 | 2 | car 2 | 70.9 | 2 |

9 次过线事件（与 `docs/results/demo_events.csv` 一致）：

| 时刻 s | 类型 | 车道 | 断面 / 方向 | 车型 | 车速 km/h |
| --- | --- | --- | --- | --- | --- |
| 1.32 | 过线 | L3 | LA / Toward | car | 94.1 |
| 1.52 | 过线 | L1 | LA / Toward | truck | 61.8 |
| 1.68 | 过线 | L3 | LA / Toward | car | 92.3 |
| 2.32 | 过线 | R3 | RB / Away | car | 92.8 |
| 9.44 | 过线 | L2 | LA / Toward | car | 85.2 |
| 14.96 | 过线 | L1 | LA / Toward | car | 80.6 |
| 15.80 | 超速告警 | R3 | — | car | 109.4 |
| 16.08 | 过线 | R3 | RB / Away | car | 109.1 |
| 18.00 | 过线 | L2 | LA / Toward | truck | 61.4 |
| 20.52 | 过线 | L2 | LA / Toward | car | 70.3 |

说明：速度绝对值依赖 `highway_1280.yaml` 中 10.8 m × 90 m 的假设标定，不是法定测速；18.00 s 白色货车骑 L1/L2 边线，接地点落入 L2，人工按车身主体记为 L1，不影响总数与方向。详见第 6 节局限。

## 3. 环境配置

本项目在 Windows 11、Python 3.13.16、无独立 GPU 的机器上验证。系统全局环境安装 PyTorch 时长路径报错，因此创建了独立虚拟环境 `D:\tlvenv` 后安装成功。推荐按以下步骤复现：

```bash
git clone https://github.com/yyyqs1122/trafficlens.git
cd trafficlens

# 建议使用独立虚拟环境（Python >= 3.10）
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

# 无 NVIDIA GPU 时建议先装 CPU 版 PyTorch，CPU 索引仅影响 torch/torchvision
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu

pip install -r requirements.txt
pip install -e . --no-deps
python tools/download_assets.py
```

`tools/download_assets.py` 会下载约 5.6 MB 的 `assets/yolo11n.pt` 与约 35 MB 的 `assets/vehicles.mp4`（不提交进仓库）。本机实测关键依赖版本：

```text
torch 2.16.0+cpu            torchvision 0.29.2+cpu      ultralytics 8.4.254
opencv-python 5.1.0.95      numpy 2.5.5                 PyYAML 6.0.5
Flask 3.1.3                 lap 0.5.14                  imageio-ffmpeg 0.8.2
pytest 9.2.0                python-docx 1.2.0
```

说明：`imageio-ffmpeg` 自带 FFmpeg，用来把 OpenCV 的 `mp4v` 中间文件转为 H.264 + `faststart`；系统无需单独安装 FFmpeg。

## 4. 运行方式

### 4.1 命令行分析（完整六车道场景）

```bash
trafficlens analyze \
  --video assets/vehicles.mp4 \
  --config configs/highway_1280.yaml \
  --weights assets/yolo11n.pt \
  --output outputs/demo \
  --imgsz 960 --conf 0.35 --device cpu
```

等价命令：`python -m trafficlens analyze ...`（未执行 `pip install -e .` 时需先设置 `PYTHONPATH=src`）。输出：

```text
outputs/demo/
├── annotated.mp4     # H.264 标注视频（1280×720，25 fps，含车道、断面、ID、速度、HUD）
├── poster.jpg        # 来自标注视频的封面帧
├── dashboard.html    # 自包含离线交互看板（无外链/CDN）
├── events.csv        # 过线 / 超速 / 逆行事件流水
├── frames.csv        # 逐帧统计（在区车辆、速度、拥堵分）
└── summary.json      # 汇总指标、分车道统计、时间线、事件与完整配置
```

常用参数：`--stride N` 跳帧加速，`--max-frames N` 调试，`--no-video` 只算不渲染，`--conf` / `--imgsz` / `--device` 覆盖配置。不传 `--config` 时使用自动双区预设（单水平计数线、关闭测速），适合任意固定机位视频快速计数。

### 4.2 Web 工作台

```bash
trafficlens web --host 127.0.0.1 --port 7860
```

浏览器打开 `http://127.0.0.1:7860`：

- **示例场景**：展示预置六车道演示结果（9 辆、61.8 km/h、峰值拥堵 43.1），可打开看板与标注视频（运行完整示例后生成于 `outputs/demo`）。
- **上传视频**：支持 MP4/MOV/AVI/MKV/WEBM，≤300 MB；可调置信度（默认 0.35）、计数线高度（默认 58%）、区域容量（默认 12）。上传任务使用通用双区预设（Down/Up 双向、关闭测速），后台线程执行并轮询进度，完成后展示计数、方向、拥堵与报告/视频/CSV/JSON 下载入口。
- 接口：`GET /healthz`、`GET /api/demo`、`POST /api/analyze`（multipart：`video` 或 `mode=sample`）、`GET /api/jobs/<id>`、`GET /results/<job_id>/<filename>`。

### 4.3 测试与实验复现

```bash
pytest                                      # 60 项测试，约几秒
python experiments/run_experiments.py all   # 参数扫描 + 合成测速实验（支持缓存断点续跑）
python experiments/make_report_charts.py    # 由 CSV 重绘 docs/images 下的 SVG 图表
```

## 5. 系统设计要点

### 5.1 场景配置

`configs/highway_1280.yaml` 把场景全部参数化：处理分辨率 1280×720、车道多边形（6 个）、断面（LA：x 160→602，y=560；RB：x 689→1158，y=520）、正方向定义（Toward 过 LA 为正、Away 过 RB 为负）、单应矩阵（图像 4 点 → 世界 10.8 m × 90 m）、分析参数（分车型/方向/车道统计、TTL、过线间隔、拥堵权重与阈值、超速容差、最小连续帧）。替换 YAML 即可迁移到其他固定机位场景。

### 5.2 扩展模块

- `geometry.py`：接地点 anchor（包围盒底边中点）、射线法点在多边形、线段侧向判定、`crossing_at_point`、`GroundPlaneMapper`（单应 / 米每像素）。
- `analytics.py`：`FlowAnalyzer` 维护每个 `track_id` 的状态、最近有效线侧、过线去重、车道归属、速度 EMA、超速/逆行告警，并输出统一结果对象（active boxes、逐帧行、事件、summary）。
- `overlay.py`：半透明车道区域、虚线断面、检测框/ID/速度、HUD（过线数、在区数、均速、拥堵分与等级）、进度条。
- `report.py`：生成单文件离线 HTML 看板：KPI、内嵌视频、SVG 时序图、分车道表、车型环图、可筛选事件表（点击事件跳转到视频对应时刻）、参数快照；无视频时显示占位提示。
- `pipeline.py`：串联读取、缩放、推理跟踪、分析、渲染、ffmpeg 转码与落盘，并记录推理/叠加耗时。
- `web.py` + `web_assets/index.html`：Flask 应用与深色响应式前端，无外部 CDN。

### 5.3 关键口径

- **过线计数**：只统计 anchor 越过虚拟断面的 `(track_id, line_id)` 一次；总数 `total_crossed` 为各断面过线之和。若 anchor 恰好落在计数线上，则用历史最近非零侧判别，停线后原路退回不重复计数。
- **速度**：在 0.8 s 时间窗内取 anchor 的地面映射位移除以时间差，最小更新间隔 0.25 s，EMA 系数 0.45；超过 1.5×max 的跳变剔除并截断到 160 km/h。
- **拥堵指数**：
  `index = 100 × (0.55 × min(1, 在区车辆 / 总容量) + 0.45 × (1 − min(1, 区域均速 / free_flow)))`
  无速度样本时退化为密度项。阈值 0.30 / 0.60 对应 Free / Slow / Congested；`free_flow=80 km/h`，总容量 12（每车道 2）。
- **超速**：仅当 anchor 满足 `y ≥ 0.5 × 画高` 才开始累计，超过“分车道限速 + 10 km/h”连续 4 帧才告警，每个 track 只报一次，避免远景区透视抖动误报。
- **逆行**：过线方向不在车道 `allowed_directions` 中即告警。

## 6. 实验与误差分析

实验数据、参数扫描与合成轨迹测速详见 [`docs/RESULTS.md`](docs/RESULTS.md)，原始结果在 `docs/results/`。

![合成轨迹测速误差](docs/images/speed_validation.svg)

![输入尺寸与置信度参数扫描](docs/images/param_sweep.svg)

结论摘要：

1. **计数与人工真值一致**：最终配置计得 9 辆，总数、车型、方向、断面均与逐段抽帧复核一致；参数扫描的 6 组配置全部计得 9 辆且车型/方向完全一致。
2. **测速算法实现正确但对像素噪声和标定敏感**：零噪声合成轨迹 MAE=0、MAPE=0；1.5 px 噪声平均 MAPE 2.19%，3.0 px 噪声平均 MAPE 4.60%。真实视频上不同分辨率/置信度的平均车速在 61.8–69.4 km/h 间波动，峰值拥堵均为缓行。
3. **误报与边界案例**：640 输入、conf≤0.35 时早段 0.96 s 处出现一次 143.7 km/h 的超速误报（远景区框抖动），960 输入下消失；480 与 640、960 的 track ID 会随检测结果变化。18.0 s 骑线货车存在相邻车道归属差异，但计数总数与方向不受影响。

### 已知局限

- 单目视频 + 平面假设，仅标定 10.8 m × 90 m 的局部路面；绝对车速依赖假设标定，不能作为法定测速或真实测速精度结论。
- 真实片段没有独立测速真值，合成轨迹实验只验证算法实现与像素噪声灵敏度，未模拟遮挡、换道和 ID 切换。
- 评测片段只有 21.5 s、9 辆过线车，统计代表性有限；车型直接来自 COCO 预训练模型，未针对交通监控场景微调。
- 远处目标透视误差大，`y ≥ 0.5H` 与连续帧过滤属于启发式，阈值降低或输入变小时仍可能出现早段超速误报。
- Web 上传预设仅双区单水平线且关闭测速，不具备六车道标定能力；任务队列为内存态 + 磁盘结果重载，不支持任务取消，大视频在 CPU 上耗时较长。
- 仅在 CPU 上测试，未验证 CUDA / GPU 路径。

## 7. 项目结构

```text
trafficlens/
├── README.md
├── LICENSE
├── pyproject.toml
├── requirements.txt
├── configs/
│   └── highway_1280.yaml          # 六车道演示场景配置
├── src/trafficlens/
│   ├── cli.py                     # analyze / run / web 命令
│   ├── config.py                  # YAML 配置解析、校验、自动双区预设
│   ├── geometry.py                # 多边形、过线、单应映射
│   ├── analytics.py               # 计数、速度、拥堵、告警
│   ├── overlay.py                 # OpenCV 标注渲染
│   ├── report.py                  # 离线 HTML 看板
│   ├── pipeline.py                # 分析流水线、H.264 转码、落盘
│   ├── web.py                     # Flask 应用与后台任务
│   └── web_assets/index.html      # Web 工作台前端
├── tests/                         # 60 项 pytest 测试
├── experiments/
│   ├── ground_truth.json          # 人工复核真值
│   ├── run_experiments.py         # 参数扫描 / 合成测速实验
│   └── make_report_charts.py      # 生成 SVG 图表
├── tools/
│   ├── download_assets.py         # 下载模型与示例视频
│   ├── inspect_video.py           # 视频元信息
│   └── make_review_sheet.py       # 抽帧核查图
├── docs/
│   ├── RESULTS.md                 # 实验说明与数据表
│   ├── images/                    # 架构图与实验图表（SVG）
│   └── results/                   # 最终演示/实验 CSV 与 JSON
└── assets/README.md               # 二进制素材下载说明
```

## 8. 许可与致谢

本项目代码以 MIT License 发布。上游 [Ultralytics](https://github.com/ultralytics/ultralytics) 采用 AGPL-3.0 / 商业双许可，使用、分发或商用请遵守其许可条款。示例视频来自 [Roboflow Supervision](https://github.com/roboflow/supervision) 公开示例素材，仅用于课程实践与演示。