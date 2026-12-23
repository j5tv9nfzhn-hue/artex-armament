#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 ARTEX 红队攻击武装的品牌架构逻辑图（SVG + PNG）。

品牌视觉沿用 ARTEX 原版（artex-redteam）：深底 #0B0C0F / 深灰面板 / 银 #7C828B /
白 #E6E8EC / 红 #F0332F · #D62828 · #A81714。图标与字标直接使用 artex-redteam
原版资产（原样存放在 assets/），本脚本不再生成图标，只生成架构逻辑图。

用法：
    python scripts/gen_brand_assets.py

产物：
    assets/artex-redteam-architecture.svg
    assets/artex-redteam-architecture.png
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

BG = "#0B0C0F"
PANEL = "#111318"
PANEL_2 = "#15181E"
BORDER = "#23272F"
SILVER = "#7C828B"
WHITE = "#E6E8EC"
DIM = "#5B616B"
RED = "#F0332F"
RED_MID = "#D62828"
RED_DEEP = "#A81714"
RED_DARK = "#B8231F"

W = H = 1600
MARGIN = 64
INNER = W - MARGIN * 2


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def svg_text(x: int, y: int, value: str, size: int = 16, fill: str = WHITE,
             weight: int = 400, anchor: str = "start", family: str = FONT,
             opacity: float = 1.0, letter_spacing: float | None = None) -> str:
    extra = f' letter-spacing="{letter_spacing}"' if letter_spacing else ""
    return (f'<text x="{x}" y="{y}" fill="{fill}" font-family="{family}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}" opacity="{opacity}"{extra}>{esc(value)}</text>')


def svg_lines(x: int, y: int, lines: list[str], size: int = 15, fill: str = SILVER,
              line_height: int = 24, weight: int = 400, family: str = FONT) -> str:
    rows = []
    for index, line in enumerate(lines):
        dy = 0 if index == 0 else line_height
        rows.append(f'<tspan x="{x}" dy="{dy}">{esc(line)}</tspan>')
    return (f'<text x="{x}" y="{y}" fill="{fill}" font-family="{family}" font-size="{size}" '
            f'font-weight="{weight}">{"".join(rows)}</text>')


def skill_lines(x: int, y: int, rows: list[tuple[str, str]], size: int = 14,
                line_height: int = 21) -> str:
    out = []
    for index, (name, desc) in enumerate(rows):
        top = y + index * line_height
        out.append(
            f'<text x="{x}" y="{top}" font-family="{FONT}" font-size="{size}">'
            f'<tspan font-family="{MONO}" font-weight="700" fill="{WHITE}">{esc(name)}</tspan>'
            f'<tspan fill="{SILVER}">  {esc(desc)}</tspan></text>'
        )
    return "".join(out)


def band(number: str, title: str, note: str, y: int) -> str:
    parts = [
        f'<rect x="{MARGIN}" y="{y - 20}" width="34" height="28" rx="6" fill="{RED}"/>',
        svg_text(MARGIN + 17, y, number, 15, BG, 800, anchor="middle", family=MONO),
        svg_text(MARGIN + 48, y + 1, title, 23, WHITE, 800),
    ]
    if note:
        parts.append(svg_text(W - MARGIN, y, note, 14, SILVER, 400, anchor="end"))
    return "".join(parts)


def panel(x: int, y: int, w: int, h: int, accent: str = RED, fill: str = PANEL,
          top_bar: bool = True, stroke_opacity: float = 0.42) -> str:
    parts = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" '
        f'stroke="{accent}" stroke-opacity="{stroke_opacity}" stroke-width="1.4"/>'
    ]
    if top_bar:
        parts.append(
            f'<path d="M{x + 16} {y + 1} H{x + w - 16}" stroke="{accent}" stroke-width="3" '
            f'stroke-linecap="round" opacity=".95"/>'
        )
    return "".join(parts)


def pill(x: int, y: int, w: int, h: int, label: str, accent: str, fill: str = PANEL_2,
         size: int = 14, mono: bool = False, text_fill: str = WHITE) -> str:
    family = MONO if mono else FONT
    return "".join([
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h // 2}" fill="{fill}" '
        f'stroke="{accent}" stroke-opacity=".55" stroke-width="1.2"/>',
        svg_text(x + w // 2, y + h // 2 + (5 if size >= 14 else 4), label, size, text_fill, 600,
                 anchor="middle", family=family),
    ])


def arrow(x1: int, y1: int, x2: int, y2: int, color: str = RED, width: int = 2.4) -> str:
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}" '
            f'stroke-opacity=".9" marker-end="url(#arrowRed)"/>')


def architecture_svg() -> str:
    parts: list[str] = [
        f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">
  <title id="title">ARTEX 红队攻击武装 · 架构逻辑图</title>
  <desc id="desc">ARTEX RedTeam：三层结构（SKILLS / MCP / 提示词）、外网 11 / 内网 5 / 通用化 7 技能、5 套任务模板、信号即加载与 patchright-cli 全局直连</desc>
  <defs>
    <radialGradient id="glow" cx=".5" cy="0" r=".9">
      <stop offset="0" stop-color="{RED}" stop-opacity=".16"/>
      <stop offset=".55" stop-color="{RED}" stop-opacity=".04"/>
      <stop offset="1" stop-color="{RED}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
      <path d="M40 0H0V40" fill="none" stroke="{SILVER}" stroke-width="1" opacity=".08"/>
    </pattern>
    <marker id="arrowRed" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 L10 5 L0 10 z" fill="{RED}"/>
    </marker>
  </defs>
  <rect width="{W}" height="{H}" rx="28" fill="{BG}"/>
  <rect x="14" y="14" width="{W - 28}" height="{H - 28}" rx="20" fill="url(#grid)"/>
  <rect x="2" y="2" width="{W - 4}" height="{H - 4}" rx="26" fill="none" stroke="{RED_DEEP}" stroke-opacity=".55" stroke-width="2.5"/>
  <circle cx="{W // 2}" cy="40" r="620" fill="url(#glow)"/>
''',
    ]

    # ---------- Header ----------
    parts.extend([
        f'<rect x="{MARGIN}" y="42" width="8" height="78" rx="4" fill="{RED}"/>',
        svg_text(MARGIN + 28, 84, "ARTEX 红队攻击武装", 44, WHITE, 800),
        svg_text(MARGIN + 30, 118, "ARTEX REDTEAM · OFFENSIVE ARMAMENT · ARCHITECTURE", 16, RED, 700,
                 family=MONO, letter_spacing=2.5),
        svg_text(W - MARGIN, 76, "23 SKILLS · 5 TEMPLATES · 3 LAYERS", 18, WHITE, 700,
                 anchor="end", family=MONO, letter_spacing=1),
        svg_text(W - MARGIN, 106, "外网 11 · 内网 5 · 通用化 7 ｜ AGPL-3.0", 15, SILVER, 400, anchor="end"),
        f'<line x1="{MARGIN}" y1="146" x2="{W - MARGIN}" y2="146" stroke="{RED}" stroke-opacity=".6" stroke-width="2"/>',
    ])

    # ---------- 01 Three layers ----------
    parts.append(band("01", "三层结构 / THREE LAYERS", "缺任何一层，另外两层都会空转", 184))
    ty, th, tw, gap = 206, 206, 477, 20
    layers = [
        ("SKILLS / 攻击技能", RED, [
            "23 武装技能 + 官方 3 技能（26 条可见性）",
            "外网 11 · 内网 5 · 通用化 7",
            "description + 激活条件 = 激活信号",
            "按面加载 · 命中即 Skill() · 不等点名",
        ]),
        ("MCP / 攻击执行", RED_MID, [
            "patchright-cli（ARTEX 自带）",
            "db/apply.sql 注册 stdio MCP 并直接绑定",
            "全局工具 · 无需解锁 · 117 个工具",
            "真实 Chrome + Patchright 反检测",
        ]),
        ("提示词 / 攻击编排", RED_DARK, [
            "覆盖 7 个 agent",
            "planner 完整重写 · worker v1 + 追加段",
            "auto / pentest / mainagent / reporter / retester",
            "共享 PowerShell + 技能/MCP 契约段",
        ]),
    ]
    for i, (title, accent, lines) in enumerate(layers):
        x = MARGIN + i * (tw + gap)
        parts.append(panel(x, ty, tw, th, accent))
        parts.append(f'<rect x="{x + 20}" y="{ty + 24}" width="26" height="26" rx="6" fill="{accent}" fill-opacity=".18" stroke="{accent}" stroke-opacity=".7"/>')
        parts.append(f'<circle cx="{x + 33}" cy="{ty + 37}" r="6" fill="{accent}"/>')
        parts.append(svg_text(x + 58, ty + 44, title, 20, WHITE, 800))
        parts.append(svg_lines(x + 22, ty + 86, lines, 15, SILVER, 27))

    # ---------- 02 Skill zones ----------
    parts.append(band("02", "覆盖分区 / SKILL ZONES", "外网 → 内网 → 通用化渗透", 462))
    zy, zh, zw, zgap = 484, 342, 477, 20
    zones = [
        ("外网", "11", "WEB / API / 协议 / 暴露面", RED, [
            ("idor-hunt", "越权枚举 · 引用点矩阵"),
            ("hidden-surface", "隐藏接口验证 · 四象限"),
            ("auth-bypass", "401/403 绕过 · JWT/会话"),
            ("business-logic", "价格 / 状态机 / 并发双花"),
            ("cred-hunt", "服务端密钥与凭证泄露"),
            ("inject-hunt", "SQLi / NoSQLi / XXE / CRLF"),
            ("rce-hunt", "命令注入 / SSTI / 反序列化"),
            ("ssrf-hunt", "SSRF 与云元数据"),
            ("upload-hunt", "上传 / 路径穿越 / 文件包含"),
            ("external-surface", "子域 / 端口 / 接管 / 泄露"),
            ("web-protocol", "走私 / 缓存 / OAuth / WS"),
        ]),
        ("内网", "5", "侦察 / AD / 提权 / 隧道 / 内网服务", RED_MID, [
            ("internal-recon", "主机发现 · 服务枚举 · 横向"),
            ("ad-attack", "Kerberos · NTLM · ADCS · DCSync"),
            ("privesc", "Linux / Windows / 容器 / 云 IAM"),
            ("tunnel-pivot", "SSH / socat / chisel / frp / SOCKS"),
            ("internal-service", "Redis / DB / Docker / K8s / Jenkins"),
        ]),
        ("通用化", "7", "社会心理与社工 2 · 纪律 3 · 合成 2", RED_DARK, [
            ("social-recon", "公开面侦察 · 维护方画像"),
            ("social-eng", "钓鱼冒充（人工授权批准后）"),
            ("finding-gate", "三问裁决 · C/W 证据分级"),
            ("proof-first", "成功条件 · 终态断言"),
            ("win-exec", "PowerShell 执行层"),
            ("chain-synth", "槽位 · 交接段 · 攻击链"),
            ("weaponize", "重放 + 对照 + 影响 + 修复"),
        ]),
    ]
    for i, (name, count, sub, accent, rows) in enumerate(zones):
        x = MARGIN + i * (zw + zgap)
        parts.append(panel(x, zy, zw, zh, accent))
        parts.append(svg_text(x + 22, zy + 48, name, 24, WHITE, 800))
        parts.append(svg_text(x + 142, zy + 50, count, 34, accent, 800, family=MONO))
        parts.append(svg_text(x + 196, zy + 48, "SKILLS", 13, DIM, 700, family=MONO, letter_spacing=2))
        parts.append(svg_text(x + 22, zy + 74, sub, 13, SILVER, 400))
        parts.append(f'<line x1="{x + 22}" y1="{zy + 88}" x2="{x + zw - 22}" y2="{zy + 88}" stroke="{BORDER}" stroke-width="1.4"/>')
        parts.append(skill_lines(x + 22, zy + 114, rows, 14, 22))
        if len(rows) < 9:
            note_y = zy + 114 + len(rows) * 22 + 16
            notes = {
                "内网": ["适用：拿到内网可达点 / [槽位:network] 之后", "升级阶梯：入口 → 身份 → 执行/控制 → 凭据/数据"],
                "通用化": ["纪律：证据闭环 + 派单纪律", "合成：槽位模型 + 武器化交付"],
            }.get(name, [])
            if notes:
                parts.append(f'<line x1="{x + 22}" y1="{note_y - 14}" x2="{x + zw - 22}" y2="{note_y - 14}" stroke="{BORDER}" stroke-width="1.2"/>')
                parts.append(svg_lines(x + 22, note_y + 4, notes, 13, DIM, 22))

    # ---------- 03 Trigger / load / execute chain ----------
    parts.append(band("03", "触发 · 加载 · 分配 / TRIGGER → LOAD → EXECUTE",
                      "信号即加载 · Skill() 契约 · patchright-cli 全局直连", 866))
    cy, ch, cw, cgap = 888, 172, 272, 28
    chain = [
        ("01", "信号命中", RED, [
            "description 即激活信号",
            "正文顶部「激活条件」",
            "黑盒信号 → 立即加载",
        ]),
        ("02", "Skill() 加载", RED_MID, [
            "Skill({\"name\":\"<目录名>\"})",
            "按面加载 · 不等点名",
            "同一技能同会话一次",
        ]),
        ("03", "可见性分配", RED_MID, [
            "agent_skill_visibility",
            "worker 26 项 · planner 3 项",
            "listing 3,334 / 8,000（41%）",
        ]),
        ("04", "MCP 直连执行", RED_DARK, [
            "patchright-cli 全局直连",
            "直接绑定 · 无需解锁",
            "MCP 失败 → CLI 降级",
        ]),
        ("05", "兜底与主动性", SILVER, [
            "Available 重试",
            "Read SKILL.md 兜底",
            "未加载 ≠ 结论",
        ]),
    ]
    for i, (num, title, accent, lines) in enumerate(chain):
        x = MARGIN + i * (cw + cgap)
        parts.append(panel(x, cy, cw, ch, accent))
        parts.append(svg_text(x + 18, cy + 34, num, 15, accent, 800, family=MONO))
        parts.append(svg_text(x + 52, cy + 35, title, 18, WHITE, 800))
        parts.append(svg_lines(x + 18, cy + 72, lines, 13, SILVER, 25, family=FONT))
        if i < len(chain) - 1:
            parts.append(arrow(x + cw + 4, cy + ch // 2, x + cw + cgap - 4, cy + ch // 2))

    # ---------- 04 Mission templates ----------
    parts.append(band("04", "任务模板 / MISSION TEMPLATES", "选中即填 描述 / 目标 / 分类 · 改完占位符再提交", 1126))
    my, mh, mw, mgap = 1148, 130, 280, 18
    templates = [
        ("T1", "AI 多模型对话 / 云构建", ["满血标准", "最怕：上游模型凭证 · 数据密钥"]),
        ("T2", "VPN / 代理", ["满血标准", "最怕：节点被接管 · 订阅/面板密钥"]),
        ("T3", "手机号 / 邮箱接码", ["满血标准", "最怕：他人验证码 · 号池被白嫖"]),
        ("T4", "卡网 / 号池", ["满血标准", "最怕：卡密订单被查 · 0 元拿卡"]),
        ("T5", "网络安全渗透通用", ["满血标准", "最怕：数据泄露 · 系统被控制"]),
    ]
    for i, (num, title, lines) in enumerate(templates):
        x = MARGIN + i * (mw + mgap)
        accent = RED if i < 4 else SILVER
        parts.append(panel(x, my, mw, mh, accent))
        parts.append(pill(x + 16, my + 16, 46, 24, num, accent, size=13, mono=True, text_fill=accent))
        parts.append(svg_text(x + 72, my + 34, title, 16 if len(title) <= 10 else 14.5, WHITE, 800))
        parts.append(svg_lines(x + 18, my + 72, lines, 13.5, SILVER if i < 4 else DIM, 24))
    # placeholder strip
    py, ph = my + mh + 14, 44
    parts.append(f'<rect x="{MARGIN}" y="{py}" width="{INNER}" height="{ph}" rx="10" fill="{PANEL_2}" stroke="{SILVER}" stroke-opacity=".35" stroke-width="1.2"/>')
    parts.append(svg_text(MARGIN + 18, py + 28, "占位符：", 15, SILVER, 700))
    chips = [
        ("{{目标URL}}", 112),
        ("{{资产范围}}", 126),
        ("{{站点类型}}", 126),
        ("{{已知线索与凭据}}", 178),
    ]
    cx = MARGIN + 92
    for label, w in chips:
        parts.append(pill(cx, py + 8, w, 28, label, RED, size=13, mono=True, text_fill=WHITE))
        cx += w + 10
    parts.append(svg_text(W - MARGIN - 18, py + 28, "选模板 → 改占位符 → 附件 → 提交", 15, RED, 700, anchor="end"))

    # ---------- 05 Attack loop ----------
    parts.append(band("05", "攻击循环与证据闭环 / ATTACK LOOP", "攻击性 = 打网站维护方最怕失去的东西", 1386))
    ly, lh, lw, lgap = 1408, 104, 232, 16
    loop = [
        ("测绘", ["暴露面 · 公开面", "内网可达"]),
        ("进入", ["按面加载", "协议优先取证"]),
        ("验证控制权", ["TTW-C", "baseline + proof"]),
        ("串链", ["ACD 槽位", "跨身份 / 跨面 / 跨资产"]),
        ("裁决", ["finding-gate", "proof-first"]),
        ("交付", ["weaponize 五件套", "可重放证明"]),
    ]
    for i, (title, lines) in enumerate(loop):
        x = MARGIN + i * (lw + lgap)
        accent = RED if i in (0, 2, 5) else RED_MID
        parts.append(panel(x, ly, lw, lh, accent, fill=PANEL_2))
        parts.append(svg_text(x + 16, ly + 32, title, 18, WHITE, 800))
        parts.append(svg_lines(x + 16, ly + 60, lines, 13, SILVER, 22))
        if i < len(loop) - 1:
            parts.append(arrow(x + lw + 1, ly + lh // 2, x + lw + lgap - 1, ly + lh // 2))
    parts.append(svg_text(MARGIN, 1534,
                          "升级阶梯：入口 → 身份 → 执行/控制 → 凭据/数据   ｜   槽位：credential · identity · endpoint · data · write · network · exec",
                          13.5, SILVER, 400))
    parts.append(svg_text(W - MARGIN, 1534, "证据回流 → 重规划", 13.5, RED, 700, anchor="end"))

    # ---------- Footer ----------
    parts.extend([
        f'<line x1="{MARGIN}" y1="1552" x2="{W - MARGIN}" y2="1552" stroke="{RED}" stroke-opacity=".4" stroke-width="1.5"/>',
        svg_text(MARGIN, 1578, "ARTEX 红队攻击武装 · 外网 / 内网 / 通用化 · 23 技能 · 5 套模板 · 3 层架构", 13.5, SILVER, 600),
        svg_text(W - MARGIN, 1578, "BRAND: ARTEX ORIGINAL · #0B0C0F / #7C828B / #E6E8EC / #F0332F", 12, DIM, 600,
                 anchor="end", family=MONO),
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
            pathlib.Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ]
        chrome = next((str(p) for p in candidates if p.exists()), None)
    if not chrome:
        print(f"skip png (chrome not found): {png_path.name}")
        return False

    svg = svg_path.read_text(encoding="utf-8")
    body = (
        "<!doctype html><meta charset='utf-8'>"
        "<style>html,body{margin:0;padding:0;width:%dpx;height:%dpx;overflow:hidden;background:%s}"
        "svg{display:block;width:%dpx;height:%dpx}</style>%s" % (size, size, BG, size, size, svg)
    )
    with tempfile.TemporaryDirectory() as tmp:
        page = pathlib.Path(tmp) / "page.html"
        page.write_text(body, encoding="utf-8")
        target = pathlib.Path(tmp) / "shot.png"
        cmd = [
            chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
            "--force-device-scale-factor=1", "--disable-extensions", "--no-first-run",
            f"--window-size={size},{size}", f"--screenshot={target}", page.as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if result.returncode != 0 or not target.exists():
            print(f"png render failed: {png_path.name}: {result.stderr[-300:]}")
            return False
        png_path.write_bytes(target.read_bytes())
    return True


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    svg_arch = ASSETS / "artex-redteam-architecture.svg"
    png_arch = ASSETS / "artex-redteam-architecture.png"
    write_svg(svg_arch, architecture_svg())
    render_png(svg_arch, png_arch, W)
    for path in (svg_arch, png_arch):
        if path.exists():
            print(f"{path.relative_to(ROOT)}  {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
