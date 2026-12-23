"""Self-contained interactive HTML dashboard generator for TrafficLens runs."""
from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

LEVEL_ZH = {"Free": "畅通", "Slow": "缓行", "Congested": "拥堵"}
EVENT_ZH = {"crossing": "过线计数", "speeding": "超速告警", "wrong_way": "逆行告警"}
CLASS_ZH = {"car": "小汽车", "truck": "货车", "bus": "客车", "motorcycle": "摩托车"}
CLASS_COLORS = {"car": "#4ade80", "truck": "#ff9f43", "bus": "#ec6bff", "motorcycle": "#48dbfb"}
ZONE_COLORS = ["#38bdf8", "#a78bfa", "#fb7185", "#34d399", "#fbbf24", "#22d3ee"]


def _fmt_num(value: Any, digits: int = 1, dash: str = "—") -> str:
    if value is None:
        return dash
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return dash


def _fmt_time(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = float(seconds)
    m, s = divmod(seconds, 60)
    return f"{int(m):02d}:{s:05.2f}"


def _kpi_card(label: str, value: str, unit: str, sub: str, accent: str = "cyan", badge: str | None = None) -> str:
    badge_html = f'<span class="badge badge-{accent}">{html.escape(badge)}</span>' if badge else ""
    unit_html = f'<span class="kpi-unit">{html.escape(unit)}</span>' if unit else ""
    return f"""
    <div class="kpi-card accent-{accent}">
      <div class="kpi-top"><span class="kpi-label">{html.escape(label)}</span>{badge_html}</div>
      <div class="kpi-value">{html.escape(value)}{unit_html}</div>
      <div class="kpi-sub">{sub}</div>
    </div>"""


def _timeline_svg(timeline: list[dict[str, Any]], thresholds: tuple[float, float], free_flow: float) -> str:
    w, h = 680, 280
    ml, mr, mt, mb = 46, 46, 22, 38
    pw, ph = w - ml - mr, h - mt - mb

    def x_at(i: int, n: int) -> float:
        return ml + (pw * i / (n - 1) if n > 1 else pw / 2)

    def y_index(v: float) -> float:
        return mt + ph * (1.0 - min(100.0, max(0.0, v)) / 100.0)

    def y_speed(v: float) -> float:
        return mt + ph * (1.0 - min(1.0, max(0.0, v / speed_max)))

    if not timeline:
        return f'<svg viewBox="0 0 {w} {h}" class="timeline-svg"><rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="none" stroke="#243247"/><text x="{w/2}" y="{h/2}" text-anchor="middle" fill="#7c8ca3" font-size="14">无时序数据</text></svg>'

    n = len(timeline)
    speed_vals = [p["speed"] for p in timeline if p.get("speed") is not None]
    speed_max = max(100.0, free_flow * 1.2, (max(speed_vals) * 1.1) if speed_vals else 0.0)

    parts = [f'<svg viewBox="0 0 {w} {h}" class="timeline-svg" role="img" aria-label="交通态势时间线">']
    defs = f"""
    <defs>
      <linearGradient id="areaFill" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.42"/>
        <stop offset="100%" stop-color="#38bdf8" stop-opacity="0.02"/>
      </linearGradient>
    </defs>"""
    parts.append(defs)

    # Grid + left axis labels.
    for v in (0, 25, 50, 75, 100):
        y = y_index(v)
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml + pw}" y2="{y:.1f}" stroke="#1d2b40" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 10}" y="{y + 4:.1f}" text-anchor="end" fill="#7387a1" font-size="11">{v}</text>')
    # Threshold bands (dashed).
    for frac, color, label in ((thresholds[0], "#f59e0b", "缓行线"), (thresholds[1], "#ef4444", "拥堵线")):
        y = y_index(frac * 100)
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml + pw}" y2="{y:.1f}" stroke="{color}" stroke-width="1" stroke-dasharray="4 5" opacity="0.75"/>')
        parts.append(f'<text x="{ml + pw - 4}" y="{y - 5:.1f}" text-anchor="end" fill="{color}" font-size="10">{label}</text>')

    # X labels.
    tick_count = 6
    for k in range(tick_count):
        idx = round((n - 1) * k / (tick_count - 1)) if n > 1 else 0
        x = x_at(idx, n)
        t = timeline[idx]["t"]
        parts.append(f'<line x1="{x:.1f}" y1="{mt + ph}" x2="{x:.1f}" y2="{mt + ph + 5}" stroke="#455a78"/>')
        parts.append(f'<text x="{x:.1f}" y="{mt + ph + 21}" text-anchor="middle" fill="#7387a1" font-size="11">{t:.1f}s</text>')

    # Congestion area + line.
    pts = [(x_at(i, n), y_index(p["index"])) for i, p in enumerate(timeline)]
    path_line = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
    area_path = f"{path_line} L{pts[-1][0]:.1f},{mt + ph:.1f} L{pts[0][0]:.1f},{mt + ph:.1f} Z"
    parts.append(f'<path d="{area_path}" fill="url(#areaFill)"/>')
    parts.append(f'<path d="{path_line}" fill="none" stroke="#38bdf8" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')

    # Speed line on the right axis.
    speed_pts = [(x_at(i, n), y_speed(p["speed"])) for i, p in enumerate(timeline) if p.get("speed") is not None]
    if len(speed_pts) >= 2:
        spath = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(speed_pts))
        parts.append(f'<path d="{spath}" fill="none" stroke="#fbbf24" stroke-width="1.8" stroke-dasharray="6 4" stroke-linejoin="round" opacity="0.95"/>')
    # Right axis ticks.
    for frac in (0.0, 0.5, 1.0):
        y = mt + ph * (1 - frac)
        parts.append(f'<text x="{ml + pw + 9}" y="{y + 4:.1f}" text-anchor="start" fill="#b79752" font-size="10">{speed_max * frac:.0f}</text>')
    parts.append(f'<text x="{ml + pw + 9}" y="{mt - 6}" fill="#b79752" font-size="10">km/h</text>')

    # Interactive sample dots (native SVG tooltips).
    step = max(1, n // 24)
    for i in range(0, n, step):
        p = timeline[i]
        x, y = pts[i]
        tip = f'{p["t"]:.1f}s · 拥堵指数 {p["index"]:.1f}（{LEVEL_ZH.get(p["level"], p["level"])}）· 在区 {p["active"]} 辆'
        if p.get("speed") is not None:
            tip += f' · 均速 {p["speed"]:.1f} km/h'
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="transparent"><title>{html.escape(tip)}</title></circle>')
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.2" fill="#0f1a2b" stroke="#38bdf8" stroke-width="1.4" pointer-events="none"/>')
    parts.append("</svg>")
    return "".join(parts)


def _zone_rows(zones: list[dict[str, Any]], duration: float) -> str:
    if not zones:
        return '<tr><td colspan="7" class="empty">未配置车道分区</td></tr>'
    max_total = max((z["total"] for z in zones), default=1) or 1
    rows = []
    for i, z in enumerate(zones):
        color = ZONE_COLORS[i % len(ZONE_COLORS)]
        dirs = "、".join(z.get("allowed_directions") or []) or "不限"
        by_class = z.get("by_class") or {}
        class_txt = " · ".join(f"{CLASS_ZH.get(k, k)} {v}" for k, v in by_class.items() if v) or "—"
        share = int(round(100 * z["total"] / max_total))
        rows.append(
            f"""<tr>
              <td><span class="zone-dot" style="background:{color}"></span><strong>{html.escape(z['id'])}</strong><div class="cell-sub">{html.escape(z['name'])}</div></td>
              <td><span class="pill pill-muted">{html.escape(dirs)}</span></td>
              <td><div class="inline-bar"><span class="num">{z['total']}</span><span class="bar-track"><i style="width:{share}%;background:{color}"></i></span></div><div class="cell-sub">{html.escape(class_txt)}</div></td>
              <td class="num">{_fmt_num(z.get('flow_vph'), 0)}</td>
              <td class="num">{_fmt_num(z.get('avg_speed_kmh'), 1)} <span class="muted">km/h</span></td>
              <td class="num">{z.get('active_max', 0)} / {z.get('capacity', 0)}</td>
              <td class="num">{_fmt_num(z.get('speed_limit_kmh'), 0)} <span class="muted">km/h</span></td>
            </tr>"""
        )
    return "\n".join(rows)


def _events_rows(events: list[dict[str, Any]]) -> str:
    if not events:
        return '<tr><td colspan="8" class="empty">本段视频未检测到过线或告警事件</td></tr>'
    rows = []
    for e in events:
        etype = e["type"]
        cls = {"crossing": "ev-cross", "speeding": "ev-speed", "wrong_way": "ev-wrong"}.get(etype, "ev-cross")
        label = EVENT_ZH.get(etype, etype)
        t = float(e.get("time_sec", 0))
        speed = e.get("speed_kmh")
        speed_txt = f"{speed:.1f}" if isinstance(speed, (int, float)) else "—"
        direction = e.get("direction") or "—"
        detail = e.get("detail") or ""
        if etype == "crossing" and e.get("line_id"):
            detail = f"断面 {e['line_id']}" + (f" · {detail}" if detail else "")
        rows.append(
            f"""<tr data-type="{html.escape(etype)}" onclick="seekVideo({t:.3f})" title="点击定位到视频对应时刻">
              <td class="num">{t:.2f}s</td>
              <td><span class="ev-badge {cls}">{label}</span></td>
              <td class="num">#{int(e.get('track_id', 0))}</td>
              <td>{html.escape(CLASS_ZH.get(e.get('class_name', ''), e.get('class_name', '—')))}</td>
              <td>{html.escape(str(e.get('zone_id') or '—'))}</td>
              <td>{html.escape(str(direction))}</td>
              <td class="num">{speed_txt}</td>
              <td class="cell-sub">{html.escape(str(detail))}</td>
            </tr>"""
        )
    return "\n".join(rows)


def _class_donut(by_class: dict[str, int], total: int) -> tuple[str, str]:
    order = ["car", "truck", "bus", "motorcycle"]
    keys = [k for k in order if by_class.get(k)] + [k for k in by_class if k not in order and by_class.get(k)]
    if total <= 0 or not keys:
        gradient = "conic-gradient(#26364d 0 100%)"
        legend = '<div class="legend-row"><span class="dot" style="background:#26364d"></span>暂无过线车辆</div>'
        return gradient, legend
    stops = []
    start = 0.0
    legend_items = []
    for k in keys:
        pct = by_class[k] / total * 100.0
        end = start + pct
        color = CLASS_COLORS.get(k, "#94a3b8")
        stops.append(f"{color} {start:.2f}% {end:.2f}%")
        legend_items.append(
            f'<div class="legend-row"><span class="dot" style="background:{color}"></span><span>{CLASS_ZH.get(k, k)}</span><strong>{by_class[k]}</strong><em>{pct:.0f}%</em></div>'
        )
        start = end
    return f"conic-gradient({', '.join(stops)})", "".join(legend_items)


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TrafficLens · __SCENARIO__</title>
<style>
  :root {
    --bg: #08111f; --bg-2: #0c1729; --card: rgba(15, 28, 48, 0.86); --card-solid: #0f1c30;
    --line: rgba(125, 155, 195, 0.16); --line-strong: rgba(125, 155, 195, 0.28);
    --text: #e9f1fb; --muted: #8499b5; --soft: #b4c4d9;
    --cyan: #38bdf8; --green: #4ade80; --amber: #fbbf24; --red: #fb7185; --violet: #a78bfa;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0; color: var(--text); font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Segoe UI", system-ui, sans-serif;
    background:
      radial-gradient(1100px 600px at 8% -8%, rgba(56,189,248,.17), transparent 60%),
      radial-gradient(900px 540px at 96% 2%, rgba(167,139,250,.13), transparent 62%),
      linear-gradient(180deg, #08111f 0%, #0a1424 55%, #08111f 100%);
    min-height: 100vh; font-size: 14px; line-height: 1.55;
  }
  .wrap { max-width: 1320px; margin: 0 auto; padding: 26px 28px 54px; }
  .topbar { display:flex; align-items:center; justify-content:space-between; gap:16px; margin-bottom: 30px; }
  .brand { display:flex; align-items:center; gap:11px; font-weight:700; letter-spacing:.02em; font-size:18px; }
  .brand-mark { width: 34px; height: 34px; border-radius: 10px; background: linear-gradient(140deg, #38bdf8, #2563eb 55%, #7c3aed); display:grid; place-items:center; box-shadow: 0 8px 26px rgba(56,189,248,.32); }
  .brand-mark svg { width: 21px; height: 21px; }
  .brand small { font-weight:500; color:var(--muted); font-size:12px; margin-left:5px; letter-spacing:.06em; }
  .top-meta { display:flex; align-items:center; gap:10px; flex-wrap:wrap; justify-content:flex-end; }
  .chip { display:inline-flex; align-items:center; gap:7px; padding:6px 11px; border:1px solid var(--line); border-radius:99px; background:rgba(15,28,48,.62); color:var(--soft); font-size:12px; white-space:nowrap; }
  .chip .live-dot { width:7px; height:7px; border-radius:50%; background:var(--green); box-shadow:0 0 0 4px rgba(74,222,128,.10); }
  .hero { display:flex; align-items:flex-end; justify-content:space-between; gap:24px; margin-bottom: 22px; }
  .eyebrow { color:var(--cyan); font-size:12px; letter-spacing:.16em; font-weight:700; margin-bottom:8px; }
  h1 { margin:0 0 8px; font-size:30px; line-height:1.25; letter-spacing:-.01em; }
  .hero p { margin:0; color:var(--muted); max-width:820px; }
  .hero-actions { display:flex; gap:10px; flex-wrap:wrap; }
  .btn { display:inline-flex; align-items:center; gap:7px; padding:9px 14px; border-radius:10px; text-decoration:none; font-size:12.5px; font-weight:600; border:1px solid var(--line-strong); color:var(--text); background:rgba(15,28,48,.7); transition:.18s ease; white-space:nowrap; }
  .btn:hover { border-color:rgba(56,189,248,.6); transform:translateY(-1px); background:rgba(22,40,66,.9); }
  .btn.primary { background:linear-gradient(135deg, #0ea5e9, #2563eb); border-color:transparent; box-shadow:0 8px 24px rgba(14,165,233,.25); }
  .kpis { display:grid; grid-template-columns: repeat(5, minmax(0,1fr)); gap:14px; margin-bottom: 18px; }
  .kpi-card { position:relative; overflow:hidden; background:var(--card); border:1px solid var(--line); border-radius:16px; padding:17px 17px 15px; box-shadow: 0 14px 40px rgba(0,0,0,.18); }
  .kpi-card::before { content:""; position:absolute; left:0; top:0; right:0; height:3px; background:var(--accent, var(--cyan)); opacity:.9; }
  .accent-cyan { --accent: var(--cyan); } .accent-green { --accent: var(--green); } .accent-amber { --accent: var(--amber); } .accent-red { --accent: var(--red); } .accent-violet { --accent: var(--violet); }
  .kpi-top { display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:10px; }
  .kpi-label { color:var(--muted); font-size:12px; letter-spacing:.04em; }
  .kpi-value { font-size:33px; font-weight:750; line-height:1.08; letter-spacing:-.02em; font-variant-numeric: tabular-nums; }
  .kpi-unit { font-size:13px; font-weight:500; color:var(--muted); margin-left:6px; letter-spacing:0; }
  .kpi-sub { margin-top:9px; color:var(--soft); font-size:11.5px; line-height:1.5; min-height: 17px; }
  .badge { font-size:10.5px; padding:3px 8px; border-radius:99px; font-weight:700; background:rgba(255,255,255,.08); color:var(--accent); border:1px solid color-mix(in srgb, var(--accent) 38%, transparent); }
  .badge-green { color:var(--green); background:rgba(74,222,128,.12); border-color:rgba(74,222,128,.3); }
  .badge-amber { color:var(--amber); background:rgba(251,191,36,.12); border-color:rgba(251,191,36,.3); }
  .badge-red { color:var(--red); background:rgba(251,113,133,.12); border-color:rgba(251,113,133,.3); }
  .badge-cyan { color:var(--cyan); background:rgba(56,189,248,.12); border-color:rgba(56,189,248,.3); }
  .badge-violet { color:var(--violet); background:rgba(167,139,250,.12); border-color:rgba(167,139,250,.3); }
  .grid-main { display:grid; grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr); gap:16px; margin-bottom:16px; }
  .grid-two { display:grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap:16px; margin-bottom:16px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:16px; padding:18px 18px 16px; box-shadow:0 14px 40px rgba(0,0,0,.16); }
  .card-head { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; margin-bottom:14px; }
  .card-title { font-size:15px; font-weight:700; margin:0; letter-spacing:.01em; }
  .card-sub { color:var(--muted); font-size:11.5px; margin-top:3px; }
  .video-shell { border-radius:12px; overflow:hidden; background:#030812; border:1px solid var(--line); position:relative; }
  .video-shell video { display:block; width:100%; aspect-ratio:16/9; object-fit:contain; background:#030812; }
  .video-empty { display:flex; align-items:center; justify-content:center; text-align:center; padding:28px 24px; aspect-ratio:16/9; border-radius:12px; background:#071120; border:1px dashed var(--line-strong); color:var(--muted); font-size:12.5px; line-height:1.7; }
  .video-meta { display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin-top:12px; }
  .meta-box { border:1px solid var(--line); background:rgba(8,17,31,.55); border-radius:10px; padding:9px 10px; }
  .meta-box span { display:block; color:var(--muted); font-size:10.5px; margin-bottom:3px; }
  .meta-box strong { font-size:14px; font-weight:650; font-variant-numeric: tabular-nums; }
  .chart-legend { display:flex; gap:14px; flex-wrap:wrap; margin: 2px 0 8px; color:var(--soft); font-size:11.5px; }
  .chart-legend i { display:inline-block; width:18px; height:3px; border-radius:2px; vertical-align:middle; margin-right:5px; }
  .timeline-svg { width:100%; height:auto; display:block; overflow:visible; }
  .level-strip { display:grid; grid-template-columns:repeat(3,1fr); gap:8px; margin-top:10px; }
  .level-box { border:1px solid var(--line); border-radius:10px; padding:9px 10px; background:rgba(8,17,31,.5); }
  .level-box span { display:block; color:var(--muted); font-size:10.5px; }
  .level-box strong { font-size:14px; font-variant-numeric:tabular-nums; }
  .level-box.free strong { color:var(--green); } .level-box.slow strong { color:var(--amber); } .level-box.cong strong { color:var(--red); }
  table { width:100%; border-collapse:collapse; }
  th { text-align:left; font-size:11px; color:var(--muted); font-weight:600; letter-spacing:.03em; padding:8px 8px; border-bottom:1px solid var(--line-strong); white-space:nowrap; }
  td { padding:10px 8px; border-bottom:1px solid var(--line); vertical-align:middle; font-size:12.5px; }
  tr:last-child td { border-bottom:none; }
  td.num, th.num { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
  tbody tr[data-type] { cursor:pointer; transition:background .15s ease; }
  tbody tr[data-type]:hover { background:rgba(56,189,248,.07); }
  .cell-sub { color:var(--muted); font-size:11px; margin-top:2px; font-weight:400; }
  .muted { color:var(--muted); font-size:11px; font-weight:400; }
  .zone-dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:7px; vertical-align:1px; box-shadow:0 0 0 3px rgba(255,255,255,.05); }
  .pill { display:inline-block; padding:2px 8px; border-radius:99px; font-size:10.5px; }
  .pill-muted { background:rgba(148,163,184,.12); color:var(--soft); border:1px solid rgba(148,163,184,.18); }
  .inline-bar { display:flex; align-items:center; gap:8px; }
  .bar-track { display:inline-block; height:5px; flex:1; min-width:50px; max-width:110px; background:rgba(148,163,184,.14); border-radius:99px; overflow:hidden; }
  .bar-track i { display:block; height:100%; border-radius:99px; }
  .donut-wrap { display:flex; align-items:center; gap:20px; padding:5px 2px 4px; }
  .donut { width:136px; height:136px; border-radius:50%; flex:0 0 auto; position:relative; display:grid; place-items:center; }
  .donut::after { content:""; position:absolute; inset:17px; background:#0f1c30; border-radius:50%; box-shadow: inset 0 0 0 1px var(--line); }
  .donut-center { position:relative; z-index:1; text-align:center; }
  .donut-center strong { display:block; font-size:25px; line-height:1.05; font-variant-numeric:tabular-nums; }
  .donut-center span { color:var(--muted); font-size:10.5px; }
  .legend { flex:1; min-width:0; }
  .legend-row { display:flex; align-items:center; gap:8px; padding:5px 0; color:var(--soft); font-size:12px; }
  .legend-row .dot { width:8px; height:8px; border-radius:50%; flex:0 0 auto; }
  .legend-row strong { margin-left:auto; color:var(--text); font-variant-numeric:tabular-nums; }
  .legend-row em { width:36px; text-align:right; font-style:normal; color:var(--muted); font-size:11px; }
  .alert-grid { display:grid; grid-template-columns:repeat(3,1fr); gap:9px; margin-top:14px; }
  .alert-box { border:1px solid var(--line); background:rgba(8,17,31,.5); border-radius:10px; padding:10px 11px; }
  .alert-box span { display:block; color:var(--muted); font-size:10.5px; }
  .alert-box strong { font-size:17px; }
  .alert-box.warn strong { color:var(--amber); } .alert-box.danger strong { color:var(--red); } .alert-box.ok strong { color:var(--green); }
  .filter-row { display:flex; gap:8px; flex-wrap:wrap; }
  .filter-btn { border:1px solid var(--line); background:rgba(8,17,31,.55); color:var(--soft); border-radius:99px; padding:5px 11px; font-size:11.5px; cursor:pointer; transition:.15s ease; font-family:inherit; }
  .filter-btn:hover { border-color:rgba(56,189,248,.45); color:var(--text); }
  .filter-btn.active { background:rgba(56,189,248,.16); border-color:rgba(56,189,248,.5); color:#c9efff; font-weight:600; }
  .table-scroll { max-height: 360px; overflow:auto; margin-top: 7px; padding-right:3px; }
  .table-scroll::-webkit-scrollbar { width:7px; height:7px; }
  .table-scroll::-webkit-scrollbar-thumb { background:#23364f; border-radius:99px; }
  .ev-badge { display:inline-block; padding:2px 8px; border-radius:6px; font-size:11px; font-weight:600; white-space:nowrap; }
  .ev-cross { background:rgba(56,189,248,.13); color:#7dd3fc; }
  .ev-speed { background:rgba(251,191,36,.14); color:#fcd34d; }
  .ev-wrong { background:rgba(251,113,133,.15); color:#fda4af; }
  .empty { text-align:center; color:var(--muted); padding:26px 10px !important; }
  .config-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; }
  .config-item { border:1px solid var(--line); background:rgba(8,17,31,.5); border-radius:10px; padding:10px 12px; }
  .config-item span { display:block; color:var(--muted); font-size:10.5px; margin-bottom:3px; }
  .config-item strong { font-size:12.5px; font-weight:600; word-break:break-word; }
  .footnote { margin: 16px 2px 0; color:#6f839f; font-size:11.5px; line-height:1.7; }
  .footnote code { background:rgba(148,163,184,.12); padding:1px 5px; border-radius:4px; color:#b9c9dd; font-family:Consolas, "Courier New", monospace; }
  .toast { position:fixed; left:50%; bottom:26px; transform:translateX(-50%) translateY(12px); padding:9px 16px; border-radius:99px; background:#0f233b; border:1px solid rgba(56,189,248,.4); color:#d7f1ff; font-size:12.5px; opacity:0; transition:.22s ease; pointer-events:none; z-index:50; box-shadow:0 14px 40px rgba(0,0,0,.4); }
  .toast.show { opacity:1; transform:translateX(-50%) translateY(0); }
  @media (max-width: 1100px) {
    .kpis { grid-template-columns: repeat(3, minmax(0,1fr)); }
    .grid-main, .grid-two { grid-template-columns: 1fr; }
    .config-grid { grid-template-columns: repeat(2,1fr); }
  }
  @media (max-width: 720px) {
    .wrap { padding:18px 14px 40px; }
    .hero { flex-direction:column; align-items:flex-start; }
    .kpis { grid-template-columns: 1fr 1fr; }
    .kpi-card:last-child { grid-column: span 2; }
    h1 { font-size: 24px; }
    .video-meta { grid-template-columns: 1fr 1fr; }
    .topbar { align-items:flex-start; flex-direction:column; }
    .config-grid { grid-template-columns: 1fr; }
  }
  @media print {
    body { background:#fff; color:#111; } .card, .kpi-card { background:#fff; border-color:#ddd; box-shadow:none; } .top-meta, .hero-actions, .filter-row { display:none; }
  }
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div class="brand">
      <span class="brand-mark">
        <svg viewBox="0 0 24 24" fill="none"><path d="M4 17V7.5L12 4l8 3.5V17" stroke="white" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M8 17v-4.5M12 17V9.5M16 17v-4.5" stroke="white" stroke-width="1.8" stroke-linecap="round"/><circle cx="12" cy="6.7" r="1" fill="white"/></svg>
      </span>
      TrafficLens <small>YOLO11 · MULTI-LANE TRAFFIC ANALYTICS</small>
    </div>
    <div class="top-meta">
      <span class="chip"><span class="live-dot"></span>离线分析完成</span>
      <span class="chip">__MODEL_CHIP__</span>
      <span class="chip">__GENERATED_AT__</span>
    </div>
  </header>

  <section class="hero">
    <div>
      <div class="eyebrow">TRAFFIC ANALYTICS REPORT</div>
      <h1>多车道交通流量与拥堵分析报告</h1>
      <p>__SCENARIO__ · 源视频 __VIDEO_NAME__ · __VIDEO_META__</p>
    </div>
    <div class="hero-actions">
      <a class="btn" href="events.csv" download>↓ 事件明细 CSV</a>
      <a class="btn" href="summary.json" download>↓ 结构化 JSON</a>
      <a class="btn primary" href="#events">查看事件流水</a>
    </div>
  </section>

  <section class="kpis">
    __KPI_CARDS__
  </section>

  <section class="grid-main">
    <div class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">运行演示</h2>
          <div class="card-sub">检测框、跟踪 ID、实时速度、虚拟断面与车道状态叠加</div>
        </div>
        <span class="pill pill-muted">__VIDEO_SIZE__</span>
      </div>
      __VIDEO_PLAYER__
      <div class="video-meta">
        <div class="meta-box"><span>处理帧数 / 原始帧数</span><strong>__FRAMES__</strong></div>
        <div class="meta-box"><span>处理帧率</span><strong>__PROC_FPS__ FPS</strong></div>
        <div class="meta-box"><span>平均单帧耗时</span><strong>__MS_FRAME__ ms</strong></div>
        <div class="meta-box"><span>总处理耗时</span><strong>__ELAPSED__ s</strong></div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">交通态势时间线</h2>
          <div class="card-sub">拥堵指数（面积）与在区车辆均速（虚线）随视频时间变化</div>
        </div>
      </div>
      <div class="chart-legend">
        <span><i style="background:#38bdf8"></i>拥堵指数 0–100</span>
        <span><i style="background:#fbbf24"></i>平均速度 km/h</span>
        <span><i style="background:#f59e0b; height:2px"></i>缓行 / 拥堵阈值</span>
      </div>
      __TIMELINE_SVG__
      <div class="level-strip">
        <div class="level-box free"><span>畅通时长</span><strong>__DUR_FREE__</strong></div>
        <div class="level-box slow"><span>缓行时长</span><strong>__DUR_SLOW__</strong></div>
        <div class="level-box cong"><span>拥堵时长</span><strong>__DUR_CONG__</strong></div>
      </div>
    </div>
  </section>

  <section class="grid-two">
    <div class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">分车道统计</h2>
          <div class="card-sub">基于车辆接地点（包围盒底边中点）进行车道归属，过线事件按交点归属车道</div>
        </div>
        <span class="pill pill-muted">共 __ZONE_COUNT__ 条车道</span>
      </div>
      <div style="overflow-x:auto;">
        <table>
          <thead><tr><th>车道</th><th>允许方向</th><th>过车数 / 车型</th><th class="num">流量 veh/h</th><th class="num">均速</th><th class="num">峰值在区</th><th class="num">限速</th></tr></thead>
          <tbody>__ZONE_ROWS__</tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h2 class="card-title">车型构成与异常告警</h2>
          <div class="card-sub">按过线车辆统计；超速与逆行规则由场景配置驱动</div>
        </div>
      </div>
      <div class="donut-wrap">
        <div class="donut" style="background:__DONUT_BG__"><div class="donut-center"><strong>__DONUT_TOTAL__</strong><span>过线车辆</span></div></div>
        <div class="legend">__DONUT_LEGEND__</div>
      </div>
      <div class="alert-grid">
        <div class="alert-box ok"><span>超速告警</span><strong>__ALERT_SPEED__</strong></div>
        <div class="alert-box danger"><span>逆行告警</span><strong>__ALERT_WRONG__</strong></div>
        <div class="alert-box warn"><span>峰值拥堵指数</span><strong>__PEAK_INDEX__</strong></div>
      </div>
    </div>
  </section>

  <section class="card" id="events" style="margin-bottom:16px;">
    <div class="card-head" style="align-items:center; flex-wrap:wrap;">
      <div>
        <h2 class="card-title">事件流水</h2>
        <div class="card-sub">共 __EVENT_COUNT__ 条记录 · 点击任意行可跳转到演示视频对应时刻</div>
      </div>
      <div class="filter-row" id="eventFilters">
        <button class="filter-btn active" data-filter="all">全部</button>
        <button class="filter-btn" data-filter="crossing">过线计数</button>
        <button class="filter-btn" data-filter="speeding">超速告警</button>
        <button class="filter-btn" data-filter="wrong_way">逆行告警</button>
      </div>
    </div>
    <div class="table-scroll">
      <table>
        <thead><tr><th>时间</th><th>事件类型</th><th class="num">跟踪 ID</th><th>车型</th><th>车道</th><th>方向</th><th class="num">速度 km/h</th><th>说明</th></tr></thead>
        <tbody id="eventBody">__EVENT_ROWS__</tbody>
      </table>
    </div>
  </section>

  <section class="card">
    <div class="card-head">
      <div>
        <h2 class="card-title">场景配置与实验参数</h2>
        <div class="card-sub">所有参数均来自本次运行的场景 YAML，可由命令行或 Web 界面覆盖</div>
      </div>
    </div>
    <div class="config-grid">
      __CONFIG_ITEMS__
    </div>
    <p class="footnote">
      指标口径：过线车辆数按「跟踪 ID × 断面」去重；流量 = 过线数 ÷ 视频时长 × 3600；拥堵指数 = 100 × [w<sub>d</sub>·min(1, 在区车辆/容量) + w<sub>s</sub>·(1 − min(1, 均速/自由流速度))]，速度不可用时退化为密度项。
      速度由地面单应矩阵把接地点映射到米制平面后按时间窗位移计算，并做指数平滑；其绝对值依赖标定精度，适合做相对趋势与超速初筛，不等同于法定测速。
    </p>
  </section>

  <p class="footnote" style="text-align:center;">Generated by TrafficLens · Ultralytics YOLO11n + ByteTrack · 本页面完全离线可用，无外部 CDN 依赖。</p>
</div>
<div class="toast" id="toast">已定位到事件时刻</div>
<script>
  (function () {
    var video = document.getElementById('demoVideo');
    var toast = document.getElementById('toast');
    var toastTimer = null;
    window.seekVideo = function (t) {
      if (!video) return;
      video.currentTime = Math.max(0, t);
      try { video.scrollIntoView({ behavior: 'smooth', block: 'center' }); } catch (e) { video.scrollIntoView(); }
      var p = video.play();
      if (p && p.catch) p.catch(function () {});
      toast.textContent = '已定位到 ' + Number(t).toFixed(2) + 's';
      toast.classList.add('show');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(function () { toast.classList.remove('show'); }, 1800);
    };
    var buttons = document.querySelectorAll('.filter-btn');
    var rows = document.querySelectorAll('#eventBody tr[data-type]');
    buttons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        buttons.forEach(function (b) { b.classList.remove('active'); });
        btn.classList.add('active');
        var f = btn.getAttribute('data-filter');
        rows.forEach(function (row) {
          row.style.display = (f === 'all' || row.getAttribute('data-type') === f) ? '' : 'none';
        });
      });
    });
  })();
</script>
</body>
</html>
"""


def build_dashboard(
    summary: dict[str, Any],
    config: dict[str, Any],
    output_path: str | Path,
    *,
    video_filename: str = "annotated.mp4",
    poster_filename: str | None = "poster.jpg",
) -> Path:
    """Render a self-contained dashboard HTML using only local assets."""
    output_path = Path(output_path)
    totals = summary["totals"]
    speed = summary["speed"]
    congestion = summary["congestion"]
    runtime = summary.get("runtime", {})
    video = summary.get("video", {})
    zones = summary.get("zones", [])
    events = summary.get("events", [])
    timeline = summary.get("timeline", [])
    by_class = totals.get("by_class", {})
    total = int(totals.get("crossed_vehicles", 0))
    peak_level = congestion.get("peak_level", "Free")
    level_zh = LEVEL_ZH.get(peak_level, peak_level)

    class_bits = " · ".join(f"{CLASS_ZH.get(k, k)} {v}" for k, v in by_class.items() if v) or "暂无过线车辆"
    alerts = totals.get("alerts", {})
    avg_speed = speed.get("avg_kmh")
    speed_sub = f"峰值 {_fmt_num(speed.get('max_kmh'))} · P95 {_fmt_num(speed.get('p95_kmh'))} km/h" if speed.get("enabled") else "未启用速度标定（几何位移/标定缺失）"

    kpis = "".join(
        [
            _kpi_card("过线车辆数", f"{total}", "辆", html.escape(class_bits), "cyan"),
            _kpi_card("小时流量（折算）", _fmt_num(totals.get("flow_rate_vph"), 0), "veh/h", f"在区均值 {_fmt_num(totals.get('in_zone_avg'), 1)} 辆 · 峰值 {totals.get('in_zone_peak', 0)} 辆", "green"),
            _kpi_card("平均车速", _fmt_num(avg_speed, 1), "km/h", speed_sub, "amber"),
            _kpi_card("峰值拥堵指数", _fmt_num(congestion.get("peak_index"), 1), "/ 100", f"出现在 {_fmt_num(congestion.get('peak_time_sec'), 1)} s · 均值 {_fmt_num(congestion.get('avg_index'), 1)}", "red" if peak_level == "Congested" else ("amber" if peak_level == "Slow" else "green"), badge=level_zh),
            _kpi_card("异常告警", f"{int(alerts.get('speeding', 0)) + int(alerts.get('wrong_way', 0))}", "起", f"超速 {int(alerts.get('speeding', 0))} · 逆行 {int(alerts.get('wrong_way', 0))}", "violet"),
        ]
    )

    dur = congestion.get("level_duration_sec", {})
    donut_bg, donut_legend = _class_donut(by_class, total)

    model = summary.get("model", {})
    model_chip = f"YOLO11n · conf {model.get('confidence', '—')} · imgsz {model.get('imgsz', '—')}"
    video_meta = f"{video.get('width', '—')}×{video.get('height', '—')} · {_fmt_num(video.get('fps'), 2)} fps · {_fmt_num(video.get('duration_sec'), 1)} s"
    frames_meta = f"{runtime.get('processed_frames', video.get('processed_frames', '—'))} / {video.get('total_frames', '—')}"
    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    threshold = congestion.get("thresholds", [0.35, 0.65])
    svg = _timeline_svg(timeline, (float(threshold[0]), float(threshold[1])), float(congestion.get("free_flow_kmh", 85.0)))

    speed_cfg = config.get("speed", {})
    hom_cfg = speed_cfg.get("homography") or {}
    has_homography = bool(hom_cfg.get("image_points") or speed_cfg.get("homography_image_points"))
    calibration = "单应矩阵 (4 点)" if has_homography else ("像素尺度" if speed_cfg.get("meters_per_pixel") else "关闭")
    cfg_items = [
        ("检测模型", f"{Path(str(model.get('weights', 'yolo11n.pt'))).name} · {str(model.get('device', 'cpu')).upper()}"),
        ("置信度 / IoU / 输入", f"{model.get('confidence', '—')} / {model.get('iou', '—')} / {model.get('imgsz', '—')}"),
        ("跟踪器", str(model.get("tracker", "—"))),
        ("速度标定", calibration),
        ("自由流速度", f"{congestion.get('free_flow_kmh', '—')} km/h"),
        ("拥堵权重 (密度/速度)", " / ".join(str(x) for x in congestion.get("weights", []))),
        ("拥堵阈值", f"{threshold[0]} / {threshold[1]}"),
        ("车道数 / 断面数", f"{len(zones)} 条 / {len(config.get('lines', []))} 条"),
    ]
    cfg_html = "".join(
        f'<div class="config-item"><span>{html.escape(k)}</span><strong>{html.escape(str(v))}</strong></div>' for k, v in cfg_items
    )

    if video_filename:
        video_player = (
            '<div class="video-shell">\n'
            f'        <video id="demoVideo" controls preload="metadata" poster="{html.escape(poster_filename or "")}">\n'
            f'          <source src="{html.escape(video_filename)}" type="video/mp4">\n'
            f'          您的浏览器不支持 HTML5 视频，请直接打开 {html.escape(video_filename)}。\n'
            "        </video>\n"
            "      </div>"
        )
    else:
        video_player = (
            '<div class="video-empty">本次运行未渲染标注视频（使用了 --no-video 或视频转码失败），'
            "下方数据与事件表仍完整可用。</div>"
        )

    replacements = {
        "__VIDEO_PLAYER__": video_player,
        "__SCENARIO__": html.escape(str(summary.get("scenario", "TrafficLens"))),
        "__MODEL_CHIP__": html.escape(model_chip),
        "__GENERATED_AT__": html.escape(gen_at),
        "__VIDEO_NAME__": html.escape(str(video.get("filename", "video"))),
        "__VIDEO_META__": html.escape(video_meta),
        "__VIDEO_SIZE__": html.escape(f"{video.get('width', '—')}×{video.get('height', '—')}"),
        "__KPI_CARDS__": kpis,
        "__POSTER__": html.escape(poster_filename or ""),
        "__VIDEO__": html.escape(video_filename),
        "__FRAMES__": html.escape(frames_meta),
        "__PROC_FPS__": _fmt_num(runtime.get("processing_fps"), 2),
        "__MS_FRAME__": _fmt_num(runtime.get("avg_frame_ms"), 1),
        "__ELAPSED__": _fmt_num(runtime.get("elapsed_sec"), 1),
        "__TIMELINE_SVG__": svg,
        "__DUR_FREE__": f"{_fmt_num(dur.get('Free'), 1)} s",
        "__DUR_SLOW__": f"{_fmt_num(dur.get('Slow'), 1)} s",
        "__DUR_CONG__": f"{_fmt_num(dur.get('Congested'), 1)} s",
        "__ZONE_COUNT__": str(len(zones)),
        "__ZONE_ROWS__": _zone_rows(zones, float(video.get("duration_sec") or 0.0)),
        "__DONUT_BG__": donut_bg,
        "__DONUT_TOTAL__": str(total),
        "__DONUT_LEGEND__": donut_legend,
        "__ALERT_SPEED__": str(int(alerts.get("speeding", 0))),
        "__ALERT_WRONG__": str(int(alerts.get("wrong_way", 0))),
        "__PEAK_INDEX__": _fmt_num(congestion.get("peak_index"), 1),
        "__EVENT_COUNT__": str(len(events)),
        "__EVENT_ROWS__": _events_rows(events),
        "__CONFIG_ITEMS__": cfg_html,
    }
    page = HTML_TEMPLATE
    for key, val in replacements.items():
        page = page.replace(key, val)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(page, encoding="utf-8")
    return output_path