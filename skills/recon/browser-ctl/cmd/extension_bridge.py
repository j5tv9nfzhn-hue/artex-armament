# -*- coding: utf-8 -*-
"""扩展桥 CLI：让本机日常 Chrome 直接给 ARTEX 用，不占调试端口。

两种模式：

    # 1) 你已经把 extension/ 手动装进日常 Chrome（推荐；品牌版 Chrome 只能这样）
    python cmd/extension_bridge.py serve

    # 2) 临时起一个 Chrome for Testing / Chromium 带扩展（品牌版 Chrome 137+ 已禁用该开关）
    python cmd/extension_bridge.py serve --launch --chrome "C:\\path\\to\\chrome.exe"

冒烟：

    python cmd/extension_bridge.py smoke --url https://demo.turnstile.workers.dev/

依赖：只用标准库。旧版用的 aiohttp 已移除。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import subprocess
import sys
import time
from typing import Optional

APP_DIR = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_DIR))

import extension_client as ec  # noqa: E402

EXT_DIR = APP_DIR / "extension"


def _chrome_path(explicit: str = "") -> str:
    from connectivity import DEFAULT_CHROME

    for path in [explicit, os.environ.get("ARTEX_BROWSER_CHROME_PATH", ""), *DEFAULT_CHROME]:
        if path and os.path.isfile(path):
            return path
    raise SystemExit("找不到 chrome.exe；用 --chrome 指定路径")


def _print(payload) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=1), flush=True)


async def _pick_tab(channel: ec.ExtensionChannel, url_hint: str = "") -> dict:
    tabs = await channel.tabs()
    if not tabs:
        raise SystemExit("扩展没有可见标签页：先打开一个窗口")
    if url_hint:
        host = url_hint.split("//")[-1].split("/")[0]
        for tab in tabs:
            if host and host in str(tab.get("url") or ""):
                return tab
    for tab in tabs:
        if tab.get("active"):
            return tab
    return tabs[0]


async def _navigate(channel: ec.ExtensionChannel, url: str) -> dict:
    """用扩展开新标签页（不经过 CDP），再激活它。"""
    created = await channel.request("tabs.create", {"url": url, "active": True})
    tab_id = int(created.get("id") or created.get("tabId") or 0)
    if not tab_id:
        tab = await _pick_tab(channel, url)
        tab_id = int(tab["tabId"])
        await channel.activate(tab_id)
        await channel.send_cdp(tab_id, "Page.navigate", {"url": url})
    await channel.activate(tab_id)
    return {"tabId": tab_id, "url": url}


async def _wait_probe(channel: ec.ExtensionChannel, tab_id: int,
                      timeout_s: float, ready) -> dict:
    deadline = time.monotonic() + max(0.0, timeout_s)
    last: dict = {}
    while True:
        try:
            last = await channel.probe(tab_id)
        except Exception:  # noqa: BLE001
            last = {}
        if ready(last):
            return last
        if time.monotonic() >= deadline:
            return last
        await asyncio.sleep(0.8)


def _rpc_for(channel: ec.ExtensionChannel, port_box: dict):
    """常驻桥对外的本地 RPC：mcp_server 子进程据此复用这条扩展连接。"""

    async def _rpc(method: str, params: dict) -> dict:
        verb = str(method or "").strip().lower()
        if verb == "state":
            connected = bool(channel.connected.is_set())
            return {"state": {"connected": connected, "hello": channel.hello,
                              "port": int(port_box.get("port") or 0), "pid": os.getpid(),
                              "tabs": len(await channel.tabs()) if connected else 0}}
        if verb == "request":
            return {"result": await channel.request(
                str(params.get("method") or ""), params.get("params") or {},
                timeout=float(params.get("timeout") or 60))}
        if verb == "events":
            events, seq = channel.events_since(int(params.get("since") or 0))
            return {"events": events, "cursor": seq}
        raise ValueError(f"未知 RPC 方法 {method}")

    return _rpc


async def cmd_serve(args: argparse.Namespace) -> int:
    proc: Optional[subprocess.Popen] = None
    import secrets

    port_box: dict = {}
    token = secrets.token_urlsafe(24)
    channel, server, port = await ec.open_bridge(
        ports=tuple(args.port or ec.DEFAULT_PORTS),
        log=lambda message: print(message, file=sys.stderr, flush=True),
        token=token, rpc=None)
    # 桥起好才知道实际端口，所以先起服务、再挂 RPC（同一端口，换 handler 不影响监听）。
    server.set_rpc(_rpc_for(channel, port_box))
    port_box["port"] = port
    bridge_file = ec.write_bridge_file(port, token, os.getpid())
    print(json.dumps({"bridge_port": port, "extension": str(EXT_DIR), "bridge_file": bridge_file,
                      "mode": "launch" if args.launch else "attach"}, ensure_ascii=False),
          flush=True)
    if args.launch:
        chrome = _chrome_path(args.chrome)
        profile = args.profile or os.path.join(
            os.environ.get("TEMP", "."), "artex-ext-profile")
        proc = subprocess.Popen([
            chrome,
            f"--user-data-dir={profile}",
            f"--load-extension={EXT_DIR}",
            "--disable-features=DisableLoadExtensionCommandLineSwitch",
            "--no-first-run", "--no-default-browser-check",
            "--window-size=1280,900", "--window-position=60,40",
            "about:blank",
        ], close_fds=True)
    try:
        status = await ec.ensure_browser(channel, url="about:blank", wait_s=args.wait,
                                         chrome=args.chrome)
        if not status.get("connected"):
            _print({"error": "扩展未连接",
                    "launched": status.get("launched"),
                    "hint": "chrome://extensions → 开发者模式 → 加载已解压的扩展程序 → 选 extension/ 目录"})
            return 2
        tabs = await channel.tabs()
        _print({"hello": channel.hello, "tabs": [
            {k: tab.get(k) for k in ("tabId", "title", "url", "active")} for tab in tabs]})
        if args.seconds:
            await asyncio.sleep(args.seconds)
        else:
            print("serve: Ctrl+C 结束", flush=True)
            while channel.connected.is_set():
                await asyncio.sleep(1.0)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        ec.remove_bridge_file(os.getpid())
        await channel.close()
        await server.stop()
        if proc is not None:
            try:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               capture_output=True)
            except Exception:  # noqa: BLE001
                proc.terminate()


async def cmd_smoke(args: argparse.Namespace) -> int:
    channel, server, port = await ec.open_bridge(
        ports=tuple(args.port or ec.DEFAULT_PORTS),
        log=lambda message: print(message, file=sys.stderr, flush=True))
    try:
        if not await channel.wait_connected(args.wait):
            _print({"error": "扩展未连接", "bridge_port": port})
            return 2
        opened = await _navigate(channel, args.url)
        tab_id = opened["tabId"]
        page = await _wait_probe(channel, tab_id, args.timeout,
                                 lambda state: bool(str(state.get("text") or "").strip()))
        frames = await channel.find_turnstile(tab_id)
        result = {
            "bridge_port": port,
            "tab": tab_id,
            "url": page.get("url"),
            "title": page.get("title"),
            "visibility": page.get("visibility"),
            "token_len": len(str(page.get("token") or "")),
            "text_head": str(page.get("text") or "")[:160],
            "cf_frames": len(frames),
            "cf_visible": any(frame.get("visible") for frame in frames),
        }
        if args.screenshot:
            result["screenshot"] = await channel.screenshot(tab_id, args.screenshot)
        _print(result)
        return 0
    finally:
        await channel.close()
        await server.stop()


def main() -> int:
    ap = argparse.ArgumentParser(description="ARTEX 扩展桥（无调试端口、零依赖）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", help="起桥并等待扩展连接")
    serve.add_argument("--port", type=int, action="append", help="可重复，按顺序试")
    serve.add_argument("--wait", type=float, default=120.0, help="等扩展连接的秒数")
    serve.add_argument("--seconds", type=float, default=0.0, help="连接后保持多少秒（0=一直）")
    serve.add_argument("--launch", action="store_true", help="顺便起一个带扩展的 Chrome（仅 CfT/Chromium）")
    serve.add_argument("--chrome", default="")
    serve.add_argument("--profile", default="")
    serve.set_defaults(func=cmd_serve)

    smoke = sub.add_parser("smoke", help="导航一页并回报状态")
    smoke.add_argument("--url", required=True)
    smoke.add_argument("--port", type=int, action="append")
    smoke.add_argument("--wait", type=float, default=90.0)
    smoke.add_argument("--timeout", type=float, default=20.0)
    smoke.add_argument("--screenshot", default="")
    smoke.set_defaults(func=cmd_smoke)

    args = ap.parse_args()
    return asyncio.run(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
