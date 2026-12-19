#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 ARTEX 攻击型武装的 1:1 图标与架构逻辑图（SVG + PNG）。

用法：
    python scripts/gen_brand_assets.py

产物：
    assets/artex-offensive-armament-icon.svg
    assets/artex-offensive-armament-icon.png
    assets/artex-offensive-armament-architecture.svg
    assets/artex-offensive-armament-architecture.png
"""
from __future__ import annotations

import html
import pathlib
import shutil
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
FONT = "'Microsoft YaHei', 'Noto Sans SC', 'PingFang SC', Arial, sans-serif"
MONO = "'Cascadia Mono', 'Consolas', 'SFMono-Regular', monospace"

RED = "#FF3B30"
ORANGE = "#FF7A1A"
AMBER = "#FFC857"
CYAN = "#38D6FF"
TEXT = "#F5F7FF"
MUTED = "#9AA9BC"
DIM = "#6B7A8E"
BG = "#06090F"
PANEL = "#0C131D"
PANEL_2 = "#101A27"


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def icon_svg() -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024" role="img" aria-labelledby="title desc">
  <title id="title">ARTEX 攻击型武装</title>
  <desc id="desc">ARTEX Offensive Armament — red team attack and penetration testing</desc>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#05070B"/>
      <stop offset=".55" stop-color="#0B1220"/>
      <stop offset="1" stop-color="#160A0A"/>
    </linearGradient>
    <radialGradient id="glow" cx=".5" cy=".44" r=".58">
      <stop offset="0" stop-color="{RED}" stop-opacity=".62"/>
      <stop offset=".55" stop-color="{RED}" stop-opacity=".14"/>
      <stop offset="1" stop-color="{RED}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="blade" x1=".18" y1="1" x2=".82" y2="0">
      <stop offset="0" stop-color="#FF2418"/>
      <stop offset=".48" stop-color="{ORANGE}"/>
      <stop offset="1" stop-color="{AMBER}"/>
    </linearGradient>
    <linearGradient id="beam" x1="0" y1="1" x2="1" y2="0">
      <stop offset="0" stop-color="{AMBER}" stop-opacity=".25"/>
      <stop offset=".5" stop-color="#FFFFFF"/>
      <stop offset="1" stop-color="{AMBER}"/>
    </linearGradient>
    <filter id="soft" x="-35%" y="-35%" width="170%" height="170%">
      <feGaussianBlur stdDeviation="18"/>
    </filter>
    <pattern id="grid" width="64" height="64" patternUnits="userSpaceOnUse">
      <path d="M64 0H0V64" fill="none" stroke="#8DA0B8" stroke-width="1" opacity=".28"/>
    </pattern>
  </defs>

  <rect width="1024" height="1024" rx="190" fill="url(#bg)"/>
  <rect x="2" y="2" width="1020" height="1020" rx="188" fill="none" stroke="{RED}" stroke-opacity=".55" stroke-width="4"/>
  <rect x="18" y="18" width="988" height="988" rx="172" fill="url(#grid)" opacity=".55"/>
  <circle cx="512" cy="500" r="430" fill="url(#glow)"/>

  <g opacity=".75" stroke="{RED}" fill="none">
    <circle cx="512" cy="500" r="346" stroke-width="4" stroke-dasharray="26 18"/>
    <circle cx="512" cy="500" r="394" stroke-width="2" stroke-dasharray="2 14"/>
    <path d="M512 82v76 M512 842v76 M94 500h76 M854 500h76" stroke-width="7"/>
    <path d="M512 402v196 M414 500h196" stroke-width="3" opacity=".62"/>
  </g>

  <g opacity=".9">
    <path d="M174 866 L792 246" stroke="#05070B" stroke-width="38" stroke-linecap="round"/>
    <path d="M174 866 L792 246" stroke="url(#beam)" stroke-width="22" stroke-linecap="round"/>
    <path d="M754 206 L878 196 L850 318 Z" fill="{AMBER}" stroke="#05070B" stroke-width="8" stroke-linejoin="round"/>
    <path d="M174 866 l-28 28" stroke="{AMBER}" stroke-width="18" stroke-linecap="round"/>
  </g>

  <g filter="url(#soft)" opacity=".55">
    <path d="M512 178 L748 792 L612 792 L512 520 L412 792 L276 792 Z" fill="{RED}"/>
  </g>
  <path d="M512 178 L748 792 L612 792 L512 520 L412 792 L276 792 Z" fill="url(#blade)"/>
  <path d="M512 178 L748 792 L612 792 L512 520 L412 792 L276 792 Z" fill="none" stroke="#FFE7B8" stroke-width="3" opacity=".85"/>
  <path d="M512 392 L574 558 L450 558 Z" fill="#080C12"/>

  <text x="86" y="72" fill="{MUTED}" font-family="{FONT}" font-size="18" font-weight="700" letter-spacing="5">RED TEAM</text>
  <text x="938" y="72" fill="{MUTED}" font-family="{FONT}" font-size="18" font-weight="700" letter-spacing="5" text-anchor="end">PENTEST</text>

  <rect x="252" y="848" width="520" height="126" rx="24" fill="#05070B" opacity=".88"/>
  <text x="512" y="906" fill="{TEXT}" font-family="{FONT}" font-size="60" font-weight="800" letter-spacing="12" text-anchor="middle">ARTEX</text>
  <text x="512" y="950" fill="{ORANGE}" font-family="{MONO}" font-size="21" font-weight="700" letter-spacing="7" text-anchor="middle">OFFENSIVE ARMAMENT</text>
</svg>
'''


def svg_text(x: int, y: int, value: str, size: int = 20, fill: str = TEXT,
             weight: int = 400, anchor: str = "start", family: str = FONT,
             opacity: float = 1.0, letter_spacing: int | None = None) -> str:
    extra = f' letter-spacing="{letter_spacing}"' if letter_spacing else ""
    return (f'<text x="{x}" y="{y}" fill="{fill}" font-family="{family}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}" opacity="{opacity}"{extra}>{esc(value)}</text>')


def svg_lines(x: int, y: int, lines: list[str], size: int = 17, fill: str = MUTED,
              line_height: int = 28, anchor: str = "start") -> str:
    rows = []
    for index, line in enumerate(lines):
        dy = 0 if index == 0 else line_height
        rows.append(f'<tspan x="{x}" dy="{dy}">{esc(line)}</tspan>')
    return (f'<text x="{x}" y="{y}" fill="{fill}" font-family="{FONT}" font-size="{size}" '
            f'text-anchor="{anchor}">{"".join(rows)}</text>')


def glyph(kind: str, x: int, y: int, color: str = ORANGE, scale: float = 1.0) -> str:
    """28x28 line glyphs, drawn from simple primitives."""
    common = f'fill="none" stroke="{color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"'
    if kind == "target":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<circle cx="14" cy="14" r="10"/><circle cx="14" cy="14" r="4"/>'
                f'<path d="M14 0v6M14 22v6M0 14h6M22 14h6"/></g>')
    if kind == "scope":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<path d="M3 10V3h7M18 3h7v7M25 18v7h-7M10 25H3v-7"/>'
                f'<circle cx="14" cy="14" r="4"/></g>')
    if kind == "graph":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<circle cx="5" cy="6" r="3"/><circle cx="23" cy="6" r="3"/><circle cx="14" cy="23" r="3"/>'
                f'<path d="M8 7l12 0M7 9l5 11M21 9l-5 11"/></g>')
    if kind == "route":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<path d="M4 24V14h8V6h8V2"/><circle cx="4" cy="24" r="2"/><circle cx="20" cy="2" r="2"/>'
                f'<path d="M17 5l3-3 3 3"/></g>')
    if kind == "clock":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<circle cx="14" cy="14" r="11"/><path d="M14 7v7l5 3"/></g>')
    if kind == "chip":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<rect x="6" y="6" width="16" height="16" rx="2"/><rect x="10" y="10" width="8" height="8" rx="1"/>'
                f'<path d="M10 2v4M14 2v4M18 2v4M10 22v4M14 22v4M18 22v4M2 10h4M2 14h4M2 18h4M22 10h4M22 14h4M22 18h4"/></g>')
    if kind == "workers":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<circle cx="14" cy="6" r="3"/><circle cx="6" cy="21" r="3"/><circle cx="22" cy="21" r="3"/>'
                f'<path d="M14 9v5M9 19l3-3M19 19l-3-3"/></g>')
    if kind == "browser":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<rect x="3" y="5" width="22" height="18" rx="2"/><path d="M3 10h22M7 7.5h.1M10 7.5h.1"/></g>')
    if kind == "protocol":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<path d="M3 8h18M17 4l4 4-4 4M25 20H7M11 16l-4 4 4 4"/></g>')
    if kind == "shell":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<rect x="2" y="5" width="24" height="18" rx="2"/><path d="M7 11l4 3-4 3M14 17h6"/></g>')
    if kind == "traffic":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<path d="M2 14h4l2-8 3 16 3-12 3 8 2-4h3"/></g>')
    if kind == "evidence":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<ellipse cx="14" cy="6" rx="9" ry="3"/><path d="M5 6v8c0 2 4 3 9 3s9-1 9-3V6"/>'
                f'<path d="M5 14v8c0 2 4 3 9 3s9-1 9-3v-8"/></g>')
    if kind == "bug":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<rect x="8" y="8" width="12" height="14" rx="6"/><path d="M10 8l-2-3M18 8l2-3M8 13H3M25 13h-5M8 18H4M24 18h-4M12 22l-2 4M16 22l2 4"/></g>')
    if kind == "chain":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<path d="M10 18l8-8M7 15l-2 2a5 5 0 007 7l3-3M21 13l2-2a5 5 0 00-7-7l-3 3"/></g>')
    if kind == "report":
        return (f'<g transform="translate({x} {y}) scale({scale})" {common}>'
                f'<path d="M6 3h12l4 4v18H6z"/><path d="M18 3v5h5M10 13h8M10 17h8M10 21h5"/></g>')
    return ""


def panel(x: int, y: int, w: int, h: int, title: str, body: list[str],
          accent: str = ORANGE, kind: str = "target", title_size: int = 22,
          body_size: int = 17) -> str:
    parts = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{PANEL}" stroke="{accent}" stroke-opacity=".38" stroke-width="1.5"/>',
        f'<path d="M{x + 18} {y + 1} H{x + w - 18}" stroke="{accent}" stroke-width="3" opacity=".9"/>',
        glyph(kind, x + 20, y + 20, accent, 0.9),
        svg_text(x + 60, y + 40, title, title_size, TEXT, 700),
    ]
    if body:
        parts.append(svg_lines(x + 20, y + 76, body, body_size, MUTED, 27))
    return "".join(parts)


def band(x: int, y: int, w: int, h: int, number: str, title: str, accent: str) -> str:
    return "".join([
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="20" fill="{PANEL_2}" fill-opacity=".55" stroke="{accent}" stroke-opacity=".22" stroke-width="1.5"/>',
        svg_text(x + 24, y + 38, number, 18, accent, 800, family=MONO, letter_spacing=2),
        svg_text(x + 76, y + 39, title, 26, TEXT, 800),
    ])


def arrow(x1: int, y1: int, x2: int, y2: int, color: str = ORANGE,
          dashed: bool = False, width: int = 3, marker: str = "arrow") -> str:
    dash = ' stroke-dasharray="10 10"' if dashed else ""
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}" '
            f'stroke-opacity=".85"{dash} marker-end="url(#{marker})"/>')


def architecture_svg() -> str:
    w = h = 1600
    parts: list[str] = [
        f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="title desc">
  <title id="title">ARTEX 攻击型武装架构逻辑图</title>
  <desc id="desc">红队攻击、渗透测试与攻击链合成的内核架构</desc>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#05070B"/><stop offset=".5" stop-color="#08101A"/><stop offset="1" stop-color="#12090A"/>
    </linearGradient>
    <radialGradient id="glow" cx=".5" cy=".1" r=".75">
      <stop offset="0" stop-color="{RED}" stop-opacity=".25"/><stop offset=".55" stop-color="{RED}" stop-opacity=".05"/><stop offset="1" stop-color="{RED}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
      <path d="M40 0H0V40" fill="none" stroke="#8DA0B8" stroke-width="1" opacity=".16"/>
    </pattern>
    <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 L10 5 L0 10 z" fill="{ORANGE}"/>
    </marker>
    <marker id="arrowCyan" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 L10 5 L0 10 z" fill="{CYAN}"/>
    </marker>
  </defs>
  <rect width="{w}" height="{h}" rx="36" fill="url(#bg)"/>
  <rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="34" fill="none" stroke="{RED}" stroke-opacity=".4" stroke-width="3"/>
  <rect x="18" y="18" width="{w - 36}" height="{h - 36}" rx="26" fill="url(#grid)" opacity=".45"/>
  <circle cx="800" cy="150" r="620" fill="url(#glow)"/>

  <text x="80" y="86" fill="{TEXT}" font-family="{FONT}" font-size="52" font-weight="800" letter-spacing="2">ARTEX 攻击型武装</text>
  <text x="82" y="126" fill="{ORANGE}" font-family="{MONO}" font-size="21" font-weight="700" letter-spacing="4">OFFENSIVE ARMAMENT · RED TEAM / PENTEST / ATTACK CHAIN</text>
  <text x="1520" y="88" fill="{MUTED}" font-family="{MONO}" font-size="15" text-anchor="end" letter-spacing="2">KERNEL MAP / 1:1</text>
  <text x="1520" y="116" fill="{DIM}" font-family="{MONO}" font-size="14" text-anchor="end">ARTEX 0.3.x · V2</text>
  <path d="M80 154 H1520" stroke="{RED}" stroke-opacity=".45" stroke-width="2"/>
''']
    bx, bw = 80, 1440

    # 01 scope / ROE
    y1, h1 = 210, 190
    parts.append(band(bx, y1, bw, h1, "01", "目标与交战线 / SCOPE & ROE", AMBER))
    sw, gap = 320, 20
    sx = 110
    scope_cards = [
        ("授权范围", ["根域 / 子域 / 关联资产", "company_scope · task_scope"], "scope"),
        ("约束与规则", ["allow / deny 约束", "只读优先 · 限量退避"], "target"),
        ("攻击面资产", ["域名 · IP · 服务 · 端点", "资产图谱与来源追踪"], "graph"),
        ("OPSEC", ["不碰未授权资产", "证据脱敏 · 可回滚"], "scope"),
    ]
    for i, (title, body, kind) in enumerate(scope_cards):
        parts.append(panel(sx + i * (sw + gap), y1 + 58, sw, 108, title, body, AMBER, kind, 20, 16))

    # 02 offensive kernel
    y2, h2 = 440, 300
    parts.append(band(bx, y2, bw, h2, "02", "攻击内核 / OFFENSIVE KERNEL", RED))
    kw = [270, 260, 260, 260, 260]
    kx = [110, 400, 680, 960, 1240]
    kernel = [
        ("攻击规划器", ["目标 → 攻击图", "意图排序 · 停止条件"], "route"),
        ("目标图谱", ["goal / intent / fact", "槽位与父链"], "graph"),
        ("调度器", ["并发 worker 派满", "running / blocked / done"], "clock"),
        ("LLM 路由", ["多模型与回退", "成本 / 时延 / 能力"], "chip"),
        ("Worker 集群", ["并行利用 · 独立脚本", "证据回传 · 交接段"], "workers"),
    ]
    for x, (title, body, kind), width in zip(kx, kernel, kw):
        parts.append(panel(x, y2 + 58, width, 150, title, body, RED, kind, 20, 16))

    # 03 skill matrix
    y3, h3 = 780, 290
    parts.append(band(bx, y3, bw, h3, "03", "攻击技能矩阵 / ATTACK SKILLS", CYAN))
    groups = [
        ("侦察 / RECON", ["browser-ctl", "api-recon", "hidden-surface"], "browser", CYAN),
        ("利用 / EXPLOIT", ["idor-hunt", "auth-bypass", "business-logic", "cred-hunt"], "bug", ORANGE),
        ("链合成 / CHAIN", ["chain-synth", "weaponize", "槽位 / 交接 / 父链"], "chain", AMBER),
        ("裁决 / DISCIPLINE", ["scope-check", "proof-first", "finding-gate"], "report", "#7EE787"),
    ]
    gw = 330
    for i, (title, body, kind, accent) in enumerate(groups):
        parts.append(panel(110 + i * (gw + 20), y3 + 58, gw, 205, title, body, accent, kind, 20, 18))

    # 04 execution & evidence
    y4, h4 = 1110, 210
    parts.append(band(bx, y4, bw, h4, "04", "执行与证据 / EXECUTION & EVIDENCE", CYAN))
    ew = 260
    execs = [
        ("浏览器 / CDP", ["Chrome · DrissionPage", "真实渲染 / 过盾"], "browser"),
        ("协议 / HTTP", ["curl_cffi 指纹链", "storage_state 复用"], "protocol"),
        ("PowerShell", ["Windows 原生执行", "复杂命令落 .ps1 / .py"], "shell"),
        ("流量捕获", ["XHR / WS / 请求响应", "baseline / proof"], "traffic"),
        ("证据仓", ["流量 · 截图 · 脚本", "可重放 · 可审计"], "evidence"),
    ]
    for i, (title, body, kind) in enumerate(execs):
        parts.append(panel(110 + i * (ew + 20), y4 + 58, ew, 132, title, body, CYAN, kind, 18, 15))

    # 05 outcome
    y5, h5 = 1360, 170
    parts.append(band(bx, y5, bw, h5, "05", "战果与交付 / FINDINGS & DELIVERY", ORANGE))
    ow = 440
    outcomes = [
        ("漏洞发现", ["可复现 · 可定量", "severity / impact / evidence"], "bug"),
        ("攻击链", ["跨身份 · 跨面 · 跨资产", "ACD ≥ 1 · parent_ids"], "chain"),
        ("交付包", ["重放脚本 + 影响 + 修复", "报告 / 复测 / 回归"], "report"),
    ]
    for i, (title, body, kind) in enumerate(outcomes):
        parts.append(panel(110 + i * (ow + 30), y5 + 58, ow, 92, title, body, ORANGE, kind, 20, 15))

    # vertical attack path
    parts.extend([
        arrow(800, y1 + h1 + 4, 800, y2 - 4, ORANGE),
        arrow(800, y2 + h2 + 4, 800, y3 - 4, ORANGE),
        arrow(800, y3 + h3 + 4, 800, y4 - 4, ORANGE),
        arrow(800, y4 + h4 + 4, 800, y5 - 4, ORANGE),
        svg_text(816, 430, "ATTACK PATH", 14, ORANGE, 700, family=MONO, letter_spacing=2),
        svg_text(816, 770, "EXPLOIT", 14, ORANGE, 700, family=MONO, letter_spacing=2),
        svg_text(816, 1100, "PROVE", 14, ORANGE, 700, family=MONO, letter_spacing=2),
        svg_text(816, 1350, "CHAIN", 14, ORANGE, 700, family=MONO, letter_spacing=2),
    ])

    # evidence feedback loop
    parts.extend([
        f'<path d="M1520 1176 H1560 V420 H1200 V440" fill="none" stroke="{CYAN}" stroke-width="3" stroke-opacity=".75" stroke-dasharray="12 10" marker-end="url(#arrowCyan)"/>',
        svg_text(1360, 410, "EVIDENCE FEEDBACK · 证据回流 / 重规划", 14, CYAN, 700, anchor="end", family=MONO, letter_spacing=1),
    ])

    # attack loop note
    parts.append(svg_text(110, 710, "攻击循环：规划 → 并发利用 → 证据回流 → 重规划", 16, DIM, 400, letter_spacing=1))

    # footer
    parts.extend([
        f'<path d="M80 1556 H1520" stroke="{RED}" stroke-opacity=".35" stroke-width="1.5"/>',
        svg_text(80, 1576, "红队攻击 · 渗透测试 · 攻击链合成 · RED TEAM / PENTEST / ATTACK CHAIN", 15, MUTED, 700, letter_spacing=1),
        svg_text(1520, 1576, "AUTHORIZED TARGETS ONLY", 14, AMBER, 700, anchor="end", family=MONO, letter_spacing=2),
        '</svg>\n',
    ])
    return "".join(parts)


def write_svg(path: pathlib.Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


def render_png(svg_path: pathlib.Path, png_path: pathlib.Path, size: int) -> bool:
    chrome = shutil.which("chrome") or shutil.which("chrome.exe")
    if not chrome:
        candidates = [
            pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            pathlib.Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            pathlib.Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        ]
        chrome = next((str(p) for p in candidates if p.exists()), None)
    if not chrome:
        print(f"skip png (chrome not found): {png_path.name}")
        return False

    svg = svg_path.read_text(encoding="utf-8")
    body = (
        "<!doctype html><meta charset='utf-8'>"
        "<style>html,body{margin:0;padding:0;width:%dpx;height:%dpx;overflow:hidden;background:#06090F}"
        "svg{display:block;width:%dpx;height:%dpx}</style>%s" % (size, size, size, size, svg)
    )
    with tempfile.TemporaryDirectory() as tmp:
        page = pathlib.Path(tmp) / "page.html"
        page.write_text(body, encoding="utf-8")
        target = pathlib.Path(tmp) / "shot.png"
        cmd = [
            chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
            "--force-device-scale-factor=1", f"--window-size={size},{size}",
            f"--screenshot={target}", page.as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if result.returncode != 0 or not target.exists():
            print(f"png render failed: {png_path.name}: {result.stderr[-300:]}")
            return False
        png_path.write_bytes(target.read_bytes())
    return True


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    svg_icon = ASSETS / "artex-offensive-armament-icon.svg"
    svg_arch = ASSETS / "artex-offensive-armament-architecture.svg"
    png_icon = ASSETS / "artex-offensive-armament-icon.png"
    png_arch = ASSETS / "artex-offensive-armament-architecture.png"
    write_svg(svg_icon, icon_svg())
    write_svg(svg_arch, architecture_svg())
    render_png(svg_icon, png_icon, 1024)
    render_png(svg_arch, png_arch, 1600)
    for path in (svg_icon, png_icon, svg_arch, png_arch):
        if path.exists():
            print(f"{path.relative_to(ROOT)}  {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
