"""Generate SVG charts used by the README and the Word experiment report.

Reads the completed experiment CSV files and writes self-contained SVG figures
into docs/images. Run with the project virtual environment:

    python experiments/make_report_charts.py
"""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "outputs" / "experiments"
OUT = ROOT / "docs" / "images"
FONT = "'Microsoft YaHei','PingFang SC','Segoe UI',sans-serif"


def esc(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def read_csv(name: str) -> list[dict]:
    with (EXP / name).open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def svg_open(w: int, h: int) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="{w}" height="{h}" font-family="{FONT}">'
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>'
    )


def speed_chart(rows: list[dict]) -> str:
    w, h = 920, 460
    x0, x1, y0, y1 = 86, 884, 92, 366
    ymax = 4.5
    speeds = [40, 60, 80, 100, 120]
    by = {(int(float(r["true_kmh"])), float(r["noise_px"])): r for r in rows}

    def ypix(v: float) -> float:
        return y1 - v / ymax * (y1 - y0)

    s = [svg_open(w, h)]
    s.append(f'<text x="36" y="42" font-size="23" font-weight="700" fill="#0f172a">合成轨迹测速误差（MAE，单位 km/h）</text>')
    s.append(f'<text x="36" y="66" font-size="13.5" fill="#64748b">同一单应矩阵生成 25 fps 合成轨迹；0 px 噪声时全部 15 组 MAE 为 0，下图展示像素噪声影响</text>')
    # legend
    s.append('<rect x="640" y="34" width="14" height="14" rx="3" fill="#0ea5e9"/><text x="660" y="46" font-size="13" fill="#334155">1.5 px 像素噪声</text>')
    s.append('<rect x="770" y="34" width="14" height="14" rx="3" fill="#f97316"/><text x="790" y="46" font-size="13" fill="#334155">3.0 px 像素噪声</text>')
    # grid
    for tick in range(0, 5):
        yy = ypix(tick)
        s.append(f'<line x1="{x0}" y1="{yy:.1f}" x2="{x1}" y2="{yy:.1f}" stroke="#e2e8f0"/>')
        s.append(f'<text x="{x0 - 12}" y="{yy + 5:.1f}" text-anchor="end" font-size="12.5" fill="#64748b">{tick}</text>')
    s.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="#94a3b8" stroke-width="1.3"/>')
    s.append(f'<text x="26" y="{(y0 + y1) / 2:.0f}" transform="rotate(-90 26 {(y0 + y1) / 2:.0f})" text-anchor="middle" font-size="13" fill="#475569">平均绝对误差 MAE (km/h)</text>')

    group_w = (x1 - x0) / len(speeds)
    bar_w, gap = 44, 8
    for i, speed in enumerate(speeds):
        cx = x0 + group_w * (i + 0.5)
        s.append(f'<text x="{cx:.1f}" y="{y1 + 28}" text-anchor="middle" font-size="13.5" font-weight="600" fill="#334155">{speed} km/h</text>')
        for j, (noise, color) in enumerate([(1.5, "#0ea5e9"), (3.0, "#f97316")]):
            row = by[(speed, noise)]
            val = float(row["mae_kmh"])
            bx = cx - bar_w - gap / 2 if j == 0 else cx + gap / 2
            bh = (y1 - ypix(val))
            s.append(f'<rect x="{bx:.1f}" y="{ypix(val):.1f}" width="{bar_w}" height="{bh:.1f}" rx="5" fill="{color}"/>')
            s.append(f'<text x="{bx + bar_w / 2:.1f}" y="{ypix(val) - 8:.1f}" text-anchor="middle" font-size="12" font-weight="600" fill="{color}">{val:.2f}</text>')

    mape15 = sum(float(r["mean_abs_rel_error_pct"]) for r in rows if float(r["noise_px"]) == 1.5) / 5
    mape30 = sum(float(r["mean_abs_rel_error_pct"]) for r in rows if float(r["noise_px"]) == 3.0) / 5
    s.append(f'<text x="36" y="424" font-size="12.5" fill="#64748b">平均 MAPE：1.5 px 噪声 {mape15:.2f}%（单组 1.12%–3.81%），3.0 px 噪声 {mape30:.2f}%（单组 3.14%–7.03%）；全部 15 组均为 1 次过线且归属 L2。</text>')
    s.append("</svg>")
    return "".join(s)


def sweep_chart(rows: list[dict]) -> str:
    w, h = 980, 540
    s = [svg_open(w, h)]
    s.append('<text x="36" y="42" font-size="23" font-weight="700" fill="#0f172a">输入尺寸与置信度阈值参数扫描</text>')
    s.append('<text x="36" y="66" font-size="13.5" fill="#64748b">六组配置均计得 9 辆（car 7 / truck 2，Toward 7 / Away 2）；扫描关闭视频渲染，仅统计分析链路</text>')

    # Panel A
    ax0, ax1, ay0, ay1 = 86, 468, 144, 404
    amax = 60.0
    left = [r for r in rows if abs(float(r["conf"]) - 0.35) < 1e-6]
    left.sort(key=lambda r: int(float(r["imgsz"])))

    def ayp(v: float) -> float:
        return ay1 - v / amax * (ay1 - ay0)

    s.append('<text x="52" y="104" font-size="14.5" font-weight="700" fill="#0f172a">(a) 输入尺寸与速度（conf=0.35）</text>')
    s.append('<rect x="300" y="118" width="11" height="11" rx="2" fill="#2563eb"/><text x="316" y="128" font-size="11.5" fill="#475569">处理 FPS</text>')
    s.append('<rect x="382" y="118" width="11" height="11" rx="2" fill="#93c5fd"/><text x="398" y="128" font-size="11.5" fill="#475569">推理 FPS</text>')
    for tick in range(0, 61, 15):
        yy = ayp(tick)
        s.append(f'<line x1="{ax0}" y1="{yy:.1f}" x2="{ax1}" y2="{yy:.1f}" stroke="#e2e8f0"/>')
        s.append(f'<text x="{ax0 - 10}" y="{yy + 4:.1f}" text-anchor="end" font-size="12" fill="#64748b">{tick}</text>')
    s.append(f'<line x1="{ax0}" y1="{ay1}" x2="{ax1}" y2="{ay1}" stroke="#94a3b8" stroke-width="1.2"/>')
    gw = (ax1 - ax0) / 3
    bw, gp = 34, 7
    for i, r in enumerate(left):
        cx = ax0 + gw * (i + 0.5)
        s.append(f'<text x="{cx:.1f}" y="{ay1 + 24}" text-anchor="middle" font-size="12.5" font-weight="600" fill="#334155">imgsz {int(float(r["imgsz"]))}</text>')
        s.append(f'<text x="{cx:.1f}" y="{ay1 + 42}" text-anchor="middle" font-size="11" fill="#64748b">计数 {r["counted"]}/9</text>')
        for j, (key, color) in enumerate([("processing_fps", "#2563eb"), ("inference_fps", "#93c5fd")]):
            val = float(r[key])
            bx = cx - bw - gp / 2 if j == 0 else cx + gp / 2
            s.append(f'<rect x="{bx:.1f}" y="{ayp(val):.1f}" width="{bw}" height="{ay1 - ayp(val):.1f}" rx="4" fill="{color}"/>')
            s.append(f'<text x="{bx + bw / 2:.1f}" y="{ayp(val) - 6:.1f}" text-anchor="middle" font-size="11.5" font-weight="600" fill="{color}">{val:.1f}</text>')

    # Panel B
    bx0, bx1, by0, by1 = 576, 944, 144, 404
    conf_rows = [r for r in rows if int(float(r["imgsz"])) == 640]
    conf_rows.sort(key=lambda r: float(r["conf"]))
    confs = [float(r["conf"]) for r in conf_rows]
    smin, smax = 40.0, 80.0
    cmin, cmax = 0.0, 100.0

    def bys(v: float) -> float:
        return by1 - (v - smin) / (smax - smin) * (by1 - by0)

    def byc(v: float) -> float:
        return by1 - (v - cmin) / (cmax - cmin) * (by1 - by0)

    s.append('<text x="548" y="104" font-size="14.5" font-weight="700" fill="#0f172a">(b) 640 输入下置信度阈值的影响</text>')
    s.append('<rect x="576" y="118" width="18" height="4" fill="#0d9488"/><text x="600" y="128" font-size="11.5" fill="#475569">平均车速 (km/h)</text>')
    s.append('<rect x="710" y="118" width="18" height="4" fill="#e11d48"/><text x="734" y="128" font-size="11.5" fill="#475569">峰值拥堵指数 (0–100)</text>')
    for tick in range(40, 81, 10):
        yy = bys(tick)
        s.append(f'<line x1="{bx0}" y1="{yy:.1f}" x2="{bx1}" y2="{yy:.1f}" stroke="#e2e8f0"/>')
        s.append(f'<text x="{bx0 - 9}" y="{yy + 4:.1f}" text-anchor="end" font-size="11.5" fill="#0d9488">{tick}</text>')
    for tick in range(0, 101, 20):
        yy = byc(tick)
        s.append(f'<text x="{bx1 + 9}" y="{yy + 4:.1f}" font-size="11.5" fill="#e11d48">{tick}</text>')
    s.append(f'<line x1="{bx0}" y1="{by1}" x2="{bx1}" y2="{by1}" stroke="#94a3b8" stroke-width="1.2"/>')
    xs = [bx0 + (bx1 - bx0) * (i + 0.5) / len(conf_rows) for i in range(len(conf_rows))]
    for x, cf in zip(xs, confs):
        s.append(f'<text x="{x:.1f}" y="{by1 + 24}" text-anchor="middle" font-size="12.5" font-weight="600" fill="#334155">conf {cf:.2f}</text>')
    pts_s = " ".join(f"{x:.1f},{bys(float(r['avg_speed_kmh'])):.1f}" for x, r in zip(xs, conf_rows))
    pts_c = " ".join(f"{x:.1f},{byc(float(r['peak_congestion'])):.1f}" for x, r in zip(xs, conf_rows))
    s.append(f'<polyline points="{pts_s}" fill="none" stroke="#0d9488" stroke-width="2.6"/>')
    s.append(f'<polyline points="{pts_c}" fill="none" stroke="#e11d48" stroke-width="2.6" stroke-dasharray="6 4"/>')
    for x, r in zip(xs, conf_rows):
        sv, cv = float(r["avg_speed_kmh"]), float(r["peak_congestion"])
        s.append(f'<circle cx="{x:.1f}" cy="{bys(sv):.1f}" r="4" fill="#0d9488"/>')
        s.append(f'<text x="{x:.1f}" y="{bys(sv) - 9:.1f}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#0d9488">{sv:.1f}</text>')
        s.append(f'<circle cx="{x:.1f}" cy="{byc(cv):.1f}" r="4" fill="#e11d48"/>')
        s.append(f'<text x="{x:.1f}" y="{byc(cv) - 9:.1f}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#e11d48">{cv:.1f}</text>')

    s.append('<text x="36" y="478" font-size="12.5" fill="#64748b">现象：输入越小处理越快，但 480 与 640（conf≤0.35）出现 1 次早段超速误报（约 1.0 s 处 143 km/h）；conf=0.50 与 960 输入仅保留 1 次 R3 车辆告警。</text>')
    s.append('<text x="36" y="500" font-size="12.5" fill="#64748b">车速随分辨率/阈值有 61.8–69.4 km/h 的波动，说明单目速度对检测框抖动敏感；峰值拥堵均为 Slow（缓行），无 Congested。</text>')
    s.append("</svg>")
    return "".join(s)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    synth = read_csv("synthetic_speed.csv")
    sweep = read_csv("sweep_results.csv")
    (OUT / "speed_validation.svg").write_text(speed_chart(synth), encoding="utf-8")
    (OUT / "param_sweep.svg").write_text(sweep_chart(sweep), encoding="utf-8")
    print("written:", OUT / "speed_validation.svg")
    print("written:", OUT / "param_sweep.svg")


if __name__ == "__main__":
    main()