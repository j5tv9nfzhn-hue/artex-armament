# -*- coding: utf-8 -*-
"""Cloudflare 挑战实测：三类场景 × 两种点击方式，只跑挑战本身。

口径（重要）：
- **pass 只认结果**：Turnstile 场景 = `input[name=cf-turnstile-response]` 出现非空 token；
  整页挑战场景 = 页面不再出现挑战文案且拿到 `cf_clearance`。不是"页面有挑战"。
- **不提交表单、不创建账号**：本脚本只负责"看到盾 → 点盾 → 等放行"。
- **默认不打扰用户**：点击走 CDP（不移动鼠标、不抢前台）；只有显式 `--mode os` 或
  `--os-fallback` 才用操作系统点击，且点完把光标与前台窗口还原。
- 官方测试 key（https://developers.cloudflare.com/turnstile/troubleshooting/testing/）：
  `1x00000000000000000000AA` 可见且永远通过、`1x00000000000000000000BB` 不可见且通过、
  `3x00000000000000000000FF` **强制交互**（必须点盾）。测试 key 在 127.0.0.1 上同样有效。

用法：

    # 三个 Turnstile 场景（本地页 + 官方测试 key），默认 CDP 点击
    python cmd/cf_bench.py --scenario interactive --attempts 3
    python cmd/cf_bench.py --scenario visible     --attempts 3
    python cmd/cf_bench.py --scenario invisible   --attempts 3

    # 整页挑战：给一个真的会出整页挑战的地址（CF 官方没有公开 demo，见 docs/browser-bridge.md）
    python cmd/cf_bench.py --scenario fullpage --url https://example.test/ --attempts 3

    # 需要在真实光标上点（例如 CDP 点击过不去）：点完自动还原光标与前台窗口
    python cmd/cf_bench.py --scenario interactive --mode os
    python cmd/cf_bench.py --scenario interactive --os-fallback

前置：Chrome 已装 `extension/`（chrome://extensions → 开发者模式 → 加载已解压的扩展程序）。
浏览器没开也没关系：连不上时会自动用默认 profile 拉起一个。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional

APP_DIR = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR))

import extension_client as ec  # noqa: E402

SITEKEYS = {
    "interactive": "3x00000000000000000000FF",
    "visible": "1x00000000000000000000AA",
    "invisible": "1x00000000000000000000BB",
}

BLOCKED_MARKERS = (
    "just a moment", "attention required", "checking your browser",
    "verify you are human", "正在进行安全验证", "正在验证", "人机验证",
)

PAGE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<title>ARTEX Turnstile bench</title>
<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>
<style>body{{font:14px/1.6 system-ui;margin:40px}} #echo{{color:#0a7}}</style>
</head><body>
<h1>ARTEX Turnstile bench</h1>
<p>sitekey <code>{sitekey}</code> · scenario <code>{scenario}</code></p>
<form id="bench-form">
  <div class="cf-turnstile" data-sitekey="{sitekey}" data-callback="artexToken"></div>
</form>
<p id="echo">token: (waiting)</p>
<script>
function artexToken(token) {{
  document.getElementById('echo').textContent = 'token: ' + token.slice(0, 24) + '…';
  window.__artexToken = token;
}}
</script>
</body></html>
"""


class _PageHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        scenario = self.path.strip("/").split("?")[0] or "interactive"
        sitekey = SITEKEYS.get(scenario)
        if sitekey is None:
            self.send_error(404)
            return
        body = PAGE.format(sitekey=sitekey, scenario=scenario).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # 静音
        return


def start_local_site() -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _PageHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _blocked(page: Dict[str, Any]) -> bool:
    text = str(page.get("text") or "").lower()
    title = str(page.get("title") or "").lower()
    return any(marker in text or marker in title for marker in BLOCKED_MARKERS)


async def _probe(channel: ec.ExtensionChannel, tab_id: int) -> Dict[str, Any]:
    try:
        return await channel.probe(tab_id)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}


async def _wait(channel: ec.ExtensionChannel, tab_id: int, timeout_s: float,
                ready) -> Dict[str, Any]:
    deadline = time.monotonic() + max(0.0, timeout_s)
    last: Dict[str, Any] = {}
    while True:
        last = await _probe(channel, tab_id)
        if ready(last):
            return last
        if time.monotonic() >= deadline:
            return last
        await asyncio.sleep(0.7)


async def _close_tab(channel: ec.ExtensionChannel, tab_id: int, keep: bool) -> None:
    if keep or not tab_id:
        return
    try:
        await channel.request("tabs.close", {"tabId": int(tab_id)})
    except Exception:  # noqa: BLE001
        pass


async def _open_tab(channel: ec.ExtensionChannel, url: str, focus_window: bool,
                     new_tab: bool = False, tab_id: str = "") -> int:
    """默认复用当前标签页，不新建、不切换——和 agent 的挑战路径保持同一套约束。

    需要隔离环境时显式给 --new-tab（会新增并激活一个标签页）。
    """
    if new_tab:
        created = await channel.request("tabs.create", {"url": url, "active": True})
        target = int(created.get("id") or created.get("tabId") or 0)
    else:
        rows = await channel.tabs()
        target = 0
        if tab_id:
            match = next((row for row in rows if str(row.get("tabId")) == str(tab_id)), None)
            target = int(match["tabId"]) if match else 0
        if not target:
            active = next((row for row in rows if row.get("active")), None) or (rows[0] if rows else None)
            target = int(active["tabId"]) if active else 0
        if not target:
            raise RuntimeError("没有可用的标签页：先手动打开一个页面，或加 --new-tab")
        await channel.send_cdp(target, "Page.navigate", {"url": url})
    if focus_window:
        await channel.activate(target)
    return target


async def _click_frame(channel: ec.ExtensionChannel, tab_id: int, frame: Dict[str, Any],
                       page: Dict[str, Any], mode: str) -> Dict[str, Any]:
    point = ec.screen_point(frame["box"], page.get("screen") or {})
    if mode == "os":
        result = ec.os_click_viewport(point["viewport"], page.get("screen") or {})
    else:
        result = await channel.click_cdp(tab_id, point["viewport"]["x"], point["viewport"]["y"])
    return {**result, "point": point, "frame_box": frame.get("box")}


def _click_detail(click: Dict[str, Any]) -> Dict[str, Any]:
    return {key: click.get(key) for key in
            ("mode", "hwnd", "focused", "screen", "window", "restored", "reason")}


async def run_turnstile(channel: ec.ExtensionChannel, url: str, mode: str,
                        timeout_s: float, settle_s: float,
                        os_fallback: bool = False, focus_window: bool = False,
                        new_tab: bool = False, tab_id: str = "") -> Dict[str, Any]:
    started = time.monotonic()
    tab_id = await _open_tab(channel, url, focus_window, new_tab, tab_id)
    page = await _wait(channel, tab_id, settle_s,
                       lambda state: bool(str(state.get("text") or "").strip()))
    # 文字出现不代表 widget 已挂载：Clerk/Turnstile 会晚几秒插 iframe，这里按帧等。
    frames: List[Dict[str, Any]] = []
    deadline = time.monotonic() + max(1.0, settle_s)
    while time.monotonic() < deadline:
        frames = await channel.find_turnstile(tab_id)
        # 刚挂载时 iframe 可能还是 0×0 或带 opacity:0，等它变成可见帧再算数。
        if str(page.get("token") or "") or any(f.get("visible") for f in frames):
            break
        await asyncio.sleep(0.8)
        page = await _probe(channel, tab_id)
    visible = next((frame for frame in frames if frame.get("visible")), None)
    row: Dict[str, Any] = {
        "scenario": "turnstile",
        "url": url,
        "mode": mode,
        "tab": tab_id,
        "title": page.get("title"),
        "cf_frames": len(frames),
        "cf_visible": bool(visible),
        "token_before": len(str(page.get("token") or "")),
        "clicked": False,
        "click_reason": None,
    }
    if not str(page.get("token") or "") and visible:
        click = await _click_frame(channel, tab_id, visible, page, mode)
        row["clicked"] = bool(click.get("ok"))
        row["click_reason"] = click.get("reason")
        row["click_point"] = click.get("point")
        row["click_detail"] = _click_detail(click)
        page = await _wait(channel, tab_id, timeout_s,
                           lambda state: bool(str(state.get("token") or "")))
        if not str(page.get("token") or "") and os_fallback and mode != "os":
            # CDP 点击过不去时才补一次真实鼠标，并且点完立刻还原光标与前台窗口。
            fallback = await _click_frame(channel, tab_id, visible, page, "os")
            row["os_fallback"] = {"clicked": bool(fallback.get("ok")),
                                  "detail": _click_detail(fallback)}
            page = await _wait(channel, tab_id, timeout_s,
                               lambda state: bool(str(state.get("token") or "")))
    token = str(page.get("token") or "")
    if not token and not visible:
        page = await _wait(channel, tab_id, timeout_s,
                           lambda state: bool(str(state.get("token") or "")))
        token = str(page.get("token") or "")
    row.update({
        "token_len": len(token),
        "token_head": token[:24],
        "blocked": _blocked(page),
        "elapsed_s": round(time.monotonic() - started, 2),
        "pass": bool(token),
    })
    return row


async def run_fullpage(channel: ec.ExtensionChannel, url: str, mode: str,
                       timeout_s: float, settle_s: float,
                       os_fallback: bool = False, focus_window: bool = False,
                       new_tab: bool = False, tab_id: str = "") -> Dict[str, Any]:
    started = time.monotonic()
    tab_id = await _open_tab(channel, url, focus_window, new_tab, tab_id)
    page = await _wait(channel, tab_id, settle_s,
                       lambda state: bool(str(state.get("text") or "").strip()))
    row: Dict[str, Any] = {
        "scenario": "fullpage",
        "url": url,
        "mode": mode,
        "tab": tab_id,
        "blocked_at_start": _blocked(page),
        "title_at_start": page.get("title"),
        "clicked": False,
    }
    clicked = False
    deadline = time.monotonic() + max(1.0, timeout_s)
    while time.monotonic() < deadline:
        page = await _probe(channel, tab_id)
        if not _blocked(page):
            break
        frames = await channel.find_turnstile(tab_id)
        visible = next((frame for frame in frames if frame.get("visible")), None)
        if visible and not clicked:
            click = await _click_frame(channel, tab_id, visible, page, mode)
            row["clicked"] = bool(click.get("ok"))
            row["click_reason"] = click.get("reason")
            row["click_point"] = click.get("point")
            row["click_detail"] = _click_detail(click)
            clicked = True
            if os_fallback and mode != "os":
                await asyncio.sleep(3.0)
                page = await _probe(channel, tab_id)
                if _blocked(page):
                    fallback = await _click_frame(channel, tab_id, visible, page, "os")
                    row["os_fallback"] = {"clicked": bool(fallback.get("ok")),
                                          "detail": _click_detail(fallback)}
        await asyncio.sleep(1.0)
    page = await _probe(channel, tab_id)
    try:
        names = [cookie.get("name") for cookie in await channel.cookies(tab_id, url)]
    except Exception:  # noqa: BLE001
        names = []
    row.update({
        "title": page.get("title"),
        "blocked_at_end": _blocked(page),
        "cf_clearance": "cf_clearance" in names,
        "cookies": names[:12],
        "elapsed_s": round(time.monotonic() - started, 2),
        "pass": (not _blocked(page)) and ("cf_clearance" in names),
    })
    return row


async def _run(args: argparse.Namespace) -> int:
    channel, server, port = await ec.open_bridge(
        ports=tuple(args.port or ec.DEFAULT_PORTS),
        log=lambda message: print(message, file=sys.stderr, flush=True))
    site: Optional[ThreadingHTTPServer] = None
    rows: List[Dict[str, Any]] = []
    try:
        status = await ec.ensure_browser(
            channel, url=args.url or "about:blank",
            wait_s=args.wait, chrome=args.chrome,
            log=lambda message: print(message, file=sys.stderr, flush=True)) \
            if not args.no_auto_launch else {"connected": await channel.wait_connected(args.wait)}
        if not status.get("connected"):
            print(json.dumps({"error": "扩展未连接", "bridge_port": port,
                              "launched": status.get("launched"),
                              "hint": "chrome://extensions → 开发者模式 → 加载已解压的扩展程序 → extension/"},
                             ensure_ascii=False), flush=True)
            return 2
        if args.scenario in SITEKEYS:
            site, base = start_local_site()
            url = f"{base}/{args.scenario}"
        else:
            site = None
            url = args.url
            if not url:
                print(json.dumps({"error": "fullpage 场景需要 --url"}, ensure_ascii=False))
                return 2
        for index in range(1, max(1, args.attempts) + 1):
            try:
                if args.scenario in SITEKEYS:
                    row = await run_turnstile(channel, url, args.mode, args.timeout, args.settle,
                                              args.os_fallback, args.focus_window,
                                              args.new_tab, args.tab)
                else:
                    row = await run_fullpage(channel, url, args.mode, args.timeout, args.settle,
                                             args.os_fallback, args.focus_window,
                                             args.new_tab, args.tab)
            except Exception as exc:  # noqa: BLE001
                row = {"scenario": args.scenario, "url": url, "mode": args.mode,
                       "error": f"{type(exc).__name__}: {exc}"}
            row["attempt"] = index
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
            if args.new_tab and not args.keep_tabs and row.get("tab"):
                await _close_tab(channel, int(row["tab"]), False)
            if index < args.attempts:
                await asyncio.sleep(args.interval)
        passed = sum(1 for row in rows if row.get("pass"))
        clicked = sum(1 for row in rows if row.get("clicked"))
        summary = {
            "scenario": args.scenario,
            "mode": args.mode,
            "url": url,
            "attempts": len(rows),
            "pass": passed,
            "pass_rate": round(passed / len(rows), 3) if rows else 0,
            "clicked": clicked,
            "bridge_port": port,
            "launched_browser": status.get("launched", False),
        }
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return 0 if passed == len(rows) else 1
    finally:
        if site is not None:
            site.shutdown()
        await channel.close()
        await server.stop()


def main() -> int:
    ap = argparse.ArgumentParser(description="Cloudflare 挑战实测（Turnstile / 整页）")
    ap.add_argument("--scenario", required=True,
                    choices=["interactive", "visible", "invisible", "fullpage"])
    ap.add_argument("--url", default="", help="fullpage 场景的目标地址")
    ap.add_argument("--attempts", type=int, default=3)
    ap.add_argument("--mode", choices=["cdp", "os"], default="cdp",
                    help="cdp=CDP 派发（默认，不动鼠标）；os=Windows 原生点击（点完还原光标/前台）")
    ap.add_argument("--os-fallback", action="store_true",
                    help="CDP 点击拿不到 token 时，再补一次原生点击")
    ap.add_argument("--focus-window", action="store_true",
                    help="把 Chrome 窗口提到前台（默认不抢焦点，用户可继续用别的程序）")
    ap.add_argument("--no-auto-launch", action="store_true",
                    help="不自动拉起浏览器（默认连不上就用默认 profile 开一个）")
    ap.add_argument("--chrome", default="")
    ap.add_argument("--timeout", type=float, default=25.0, help="点完之后等放行的秒数")
    ap.add_argument("--settle", type=float, default=12.0, help="导航后等组件挂载的秒数")
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--wait", type=float, default=30.0, help="等扩展连接的秒数")
    ap.add_argument("--port", type=int, action="append")
    ap.add_argument("--keep-tabs", action="store_true", help="跑完不关测试标签页（排查用）")
    ap.add_argument("--new-tab", action="store_true",
                    help="新建并激活一个标签页跑（默认复用当前页，不切 tab）")
    ap.add_argument("--tab", default="", help="指定已存在的标签页 id（默认当前活动页）")
    return asyncio.run(_run(ap.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
