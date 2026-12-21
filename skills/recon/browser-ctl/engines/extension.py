# -*- coding: utf-8 -*-
"""扩展引擎：把 `browser_*` 工具面接到「用户日常 Chrome + 扩展桥」上。

与 `chrome` 引擎的区别：

- 不用 DrissionPage，不启动独立浏览器，**不开调试端口**；
- 浏览器就是用户自己的那个，cookie / 登录态 / `cf_clearance` 都是真的；
- 读页面走 `chrome.scripting`（MAIN world 固定函数），只有穿透 closed shadow DOM、
  截图、点击才 attach debugger；
- 元素定位复用 `page_snapshot` 的 ref 表（ref → CSS 选择器），点击走 CDP 派发，
  不移动系统光标。

线程模型：MCP 服务器是同步的，扩展通道是 asyncio 的，所以这里起一个后台事件循环线程，
同步函数用 `run_coroutine_threadsafe` 把协程丢进去等结果。
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import threading
import time
from typing import Any, Dict, List, Optional

import challenge as ch
import extension_client as ec
import page_snapshot as ps
from config import load_config, resolve_dir
from engines.common import clip, evidence_name, host_of, redact, write_json

_LOCK = threading.Lock()
_STATE: Dict[str, Any] = {
    "loop": None, "channel": None, "server": None, "port": 0,
    "tab": None, "launch": {}, "network": {}, "enabled": set(), "emulated": set(),
}


def _log(message: str) -> None:
    import sys

    sys.stderr.write(f"[artex-browser-ext] {message}\n")
    sys.stderr.flush()


def _cfg() -> Dict[str, Any]:
    try:
        import browser_session as bs

        return bs.cfg() or load_config()
    except Exception:  # noqa: BLE001
        return load_config()


def _dirs() -> Dict[str, str]:
    cfg = _cfg()
    return {
        "evidence": resolve_dir(cfg, "evidence_dir", "evidence"),
        "screenshots": resolve_dir(cfg, "screenshot_dir", "screenshots"),
        "states": resolve_dir(cfg, "storage_state_dir", "storage_state"),
    }


def _limit(key: str, fallback: int) -> int:
    try:
        return int(_cfg().get(key, fallback) or fallback)
    except (TypeError, ValueError):
        return fallback


# ---------------------------------------------------------------- 事件循环

class _Loop:
    """后台 asyncio 循环：扩展通道的所有协程都在这里跑。"""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, name="artex-ext-loop", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def call(self, coro, timeout: float = 60.0):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)


async def _boot_channel(ports, token: str = "", rpc=None):
    return await ec.open_bridge(ports=ports, log=_log, token=token, rpc=rpc)


def _listen_ports() -> tuple:
    """桥的监听端口集合。

    扩展侧的探测端口硬编码在 `extension/service-worker.js`（`BRIDGE_PORTS`），扩展读不到
    本机 config，所以**默认端口必须永远一起监听**；`extension_ports` 只能当成追加端口，
    否则把 config 写成别的值就等于把扩展和桥拆开（RC-1：端口错位，扩展永远连不上）。
    """
    cfg = _cfg()
    extra: List[int] = []
    for raw in (cfg.get("extension_ports") or []):
        try:
            port = int(raw)
        except (TypeError, ValueError):
            continue
        if 0 < port < 65536 and port not in extra:
            extra.append(port)
    ports = [port for port in ec.DEFAULT_PORTS]
    ports.extend(port for port in extra if port not in ports)
    return tuple(ports)


def _ping(port: int, timeout: float = 0.5) -> Dict[str, Any]:
    """探一下这个端口上是不是已经有一个 browser-ctl 扩展桥在跑。"""
    import urllib.error
    import urllib.request

    url = f"http://127.0.0.1:{int(port)}/artex-browser-bridge/v1/ping"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace")) or {}
    except (urllib.error.URLError, OSError, ValueError):
        return {}


def _busy_hint(ports) -> str:
    """端口全被占时，说清楚是谁占的——不要只丢一句「端口都被占用」。"""
    for port in ports:
        info = _ping(port)
        if info.get("app") == "artex-browser-ctl":
            return (f"扩展桥已被另一个 mcp_server 进程占用（端口 {port}，ping 正常）。"
                    "扩展只保持一条连接，本进程无法共用这条桥："
                    "确认只有一份 browser-ctl 在跑，或把 engine 设回 chrome。")
    return (f"端口 {list(ports)} 全被占用，但都不是 browser-ctl 扩展桥；"
            "用 netstat -ano | Select-String '<端口>' 查占用进程。")


def _events_payload(cursor: int) -> Dict[str, Any]:
    channel = _STATE.get("channel")
    if channel is None:
        return {"events": [], "cursor": int(cursor)}
    events, seq = channel.events_since(int(cursor))
    return {"events": events, "cursor": seq}


async def _rpc(method: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """持桥进程对外的本地 RPC（被其它 mcp_server 子进程调用）。

    只做三件事：报扩展连接状态、转发一条扩展请求、按游标吐增量事件。
    鉴权在 WSServer 那层（token 文件），这里不再重复。
    """
    channel = _STATE.get("channel")
    if channel is None:
        raise RuntimeError("扩展桥还没起")
    verb = str(method or "").strip().lower()
    if verb == "state":
        connected = bool(channel.connected.is_set())
        return {"state": {"connected": connected, "hello": channel.hello,
                          "port": int(_STATE.get("port") or 0), "pid": os.getpid(),
                          "tabs": len(await channel.tabs()) if connected else 0,
                          "started_at": _STATE.get("started_at", "")}}
    if verb == "request":
        result = await channel.request(str(params.get("method") or ""),
                                       params.get("params") or {},
                                       timeout=float(params.get("timeout") or 60))
        return {"result": result}
    if verb == "events":
        return _events_payload(int(params.get("since") or 0))
    raise ValueError(f"未知 RPC 方法 {method}")


def _boot() -> Dict[str, Any]:
    """起桥（只监听端口，不等扩展、不拉浏览器）。

    端口都被占用时先看公告文件：如果另一个 mcp_server 进程已经在持桥，就经它的本地
    RPC 复用那条扩展连接（扩展只维持一条 WebSocket，不能真的开两条）。
    """
    with _LOCK:
        if _STATE.get("loop") is not None:
            return _STATE
        ports = _listen_ports()
        loop = _Loop()
        # 先看有没有别的进程在持桥：端口是「第一个空闲就绑」，不先查就会各自绑一个
        # 端口、谁也等不到扩展（扩展只连最先应答的那个）。
        shared = ec.attach_remote(log=_log)
        if shared is not None and loop.call(shared.wait_connected(1.5), 12):
            _STATE.update({"loop": loop, "channel": shared, "server": None,
                           "port": shared.port, "ports": list(ports), "token": "",
                           "owner": False, "bridge_file": str(ec.bridge_file()),
                           "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
            _log(f"[bridge] 复用持桥进程 pid {shared.pid or '?'} 的扩展通道（端口 {shared.port}）")
            return _STATE
        token = secrets.token_urlsafe(24)
        try:
            channel, server, port = loop.call(
                _boot_channel(ports, token=token, rpc=_rpc), 30)
            state = {"loop": loop, "channel": channel, "server": server, "port": port,
                     "ports": list(ports), "token": token, "owner": True,
                     "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            state["bridge_file"] = ec.write_bridge_file(port, token, os.getpid())
        except RuntimeError as exc:
            remote = ec.attach_remote(log=_log)
            if remote is None or not loop.call(remote.wait_connected(2.0), 15):
                raise RuntimeError(f"{exc}；{_busy_hint(ports)}") from exc
            state = {"loop": loop, "channel": remote, "server": None, "port": remote.port,
                     "ports": list(ports), "token": "", "owner": False,
                     "bridge_file": str(ec.bridge_file()),
                     "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            _log(f"[bridge] 端口被占用 → 复用持桥进程 pid {remote.pid or '?'} 的扩展通道")
        _STATE.update(state)
        return _STATE


def _not_connected_hint() -> str:
    cfg = _cfg()
    ports = _STATE.get("ports") or list(_listen_ports())
    bridge = _STATE.get("port") or 0
    parts = [
        f"桥在监听 {ports}（已绑定 {bridge or '无'}），扩展侧探测 {list(ec.DEFAULT_PORTS)}",
        "① 日常 Chrome 是否开着（扩展只存在于你自己的 Chrome 里，本引擎不会另起浏览器）",
        "② chrome://extensions 是否已加载 skills/recon/browser-ctl/extension 且为启用状态",
        "③ 端口是否被别的进程占着（占着时本进程会自动改用持桥进程的 RPC，见到 shared 说明已复用）",
    ]
    if not cfg.get("extension_auto_launch", False):
        parts.append("extension_auto_launch=false：不会自动拉起 Chrome；需要时把它设成 true")
    return "；".join(parts)


def _ensure(launch: bool = True, wait_s: Optional[float] = None) -> Dict[str, Any]:
    """确保扩展连上：已连直接返回；没连就（可选，默认不做）用默认 profile 拉起 Chrome 再等。"""
    state = _boot()
    channel = state["channel"]
    if channel.connected.is_set():
        return state
    cfg = _cfg()
    wait = float(wait_s if wait_s is not None else (cfg.get("extension_wait_s", 30) or 30))
    if launch and bool(cfg.get("extension_auto_launch", False)):
        status = state["loop"].call(ec.ensure_browser(
            channel, url="about:blank", wait_s=wait,
            chrome=str(cfg.get("chrome_path") or ""), log=_log), wait + 90)
        # 自动拉起会新开浏览器：必须显式回传，别让「桥不通」静默变成「AI 自己起浏览器」。
        status = dict(status, auto_launched=bool(status.get("launched")))
    else:
        status = {"connected": state["loop"].call(channel.wait_connected(wait), wait + 10),
                  "launched": False}
    state["launch"] = status
    if not status.get("connected"):
        raise RuntimeError(f"扩展未连接（等了 {wait:.0f}s）：{_not_connected_hint()}")
    return state


def _channel() -> ec.ExtensionChannel:
    return _ensure()["channel"]


def _call(coro, timeout: float = 60.0):
    return _ensure()["loop"].call(coro, timeout)


# ---------------------------------------------------------------- 标签页

def _list_tabs() -> List[Dict[str, Any]]:
    return list(_call(_channel().tabs(), 20) or [])


def _pick_tab(tab_id: Optional[str] = None) -> Dict[str, Any]:
    tabs = _list_tabs()
    if tab_id not in (None, ""):
        for tab in tabs:
            if str(tab.get("tabId")) == str(tab_id):
                _STATE["tab"] = tab
                return tab
        raise ValueError(f"找不到标签页 {tab_id}（用 browser_tabs list 看现有页）")
    last = _STATE.get("tab") or {}
    for tab in tabs:
        if last and str(tab.get("tabId")) == str(last.get("tabId")):
            return tab
    for tab in tabs:
        if tab.get("active"):
            _STATE["tab"] = tab
            return tab
    if not tabs:
        raise RuntimeError("没有可用的标签页：请先在控制台里打开一个页面（本引擎不新建、不切换标签页）")
    _STATE["tab"] = tabs[0]
    return tabs[0]


class KeepAwake:
    """后台标签页保持真帧流：开一个极小尺寸的 screencast，让渲染器持续出帧。

    Chrome 对隐藏/被遮挡的标签页会把 requestAnimationFrame 压到 ~1 Hz，光靠
    `Emulation.setFocusEmulationEnabled` 只能改 visibility/hasFocus，帧还是要靠渲染器
    产生。screencast 每帧显式 ack，渲染器就一直画——实测 rAF 从 5 帧/3 秒恢复到
    184 帧/3 秒，而标签页始终在后台，不抢用户前台。
    """

    def __init__(self) -> None:
        self.tab_id = ""
        self._started = False
        self._sink = None

    def start(self, tab_id) -> None:
        tab = str(tab_id)
        if not bool(_cfg().get("keep_awake", True)):
            return
        if self._started and self.tab_id == tab:
            return
        self.stop()
        self.tab_id = tab
        self._sink = self._on_event
        try:
            _call(_channel().send_cdp(int(tab), "Page.startScreencast",
                                      {"format": "jpeg", "quality": 1, "maxWidth": 16,
                                       "maxHeight": 16, "everyNthFrame": 30}), 10)
            _channel().sinks.append(self._sink)
        except Exception:  # noqa: BLE001
            self.tab_id = ""
            self._sink = None
            return
        self._started = True

    def _on_event(self, event: Dict[str, Any]) -> None:
        if str(event.get("method")) != "Page.screencastFrame":
            return
        if self.tab_id and str(event.get("tabId")) not in ("", self.tab_id):
            return
        session = (event.get("params") or {}).get("sessionId")
        if session is None:
            return
        try:
            _call(_channel().send_cdp(int(self.tab_id), "Page.screencastFrameAck",
                                      {"sessionId": session}), 5)
        except Exception:  # noqa: BLE001
            pass

    def stop(self) -> None:
        if not self._started:
            return
        try:
            _channel().sinks.remove(self._sink)
        except Exception:  # noqa: BLE001
            pass
        try:
            _call(_channel().send_cdp(int(self.tab_id), "Page.stopScreencast"), 5)
        except Exception:  # noqa: BLE001
            pass
        self._started = False
        self.tab_id = ""
        self._sink = None


_KEEP = KeepAwake()


def _emulate_focus(tab_id) -> None:
    """让后台标签页按「可见且聚焦」运行，但不激活标签、不抢窗口焦点。

    Chrome 对隐藏标签页会做三件事：rAF 直接停到 0 Hz、定时器压到约 1 次/秒、
    输入确认被压住。Cloudflare / Clerk 这类挑战要等 rAF 驱动渲染才会自己放行，
    所以不激活就只能干等。`Emulation.setFocusEmulationEnabled` 把这三层都解开，
    同时不会把标签页顶到前台（实测 visibility=visible、hasFocus=true，用户前台不变）。
    """
    tab_key = str(tab_id)
    if tab_key in _STATE["emulated"]:
        _KEEP.start(tab_key)
        return
    if not bool(_cfg().get("focus_emulation", True)):
        return
    _STATE["emulated"].add(tab_key)
    channel = _channel()
    for method, params in (("Emulation.setFocusEmulationEnabled", {"enabled": True}),
                           ("Page.setWebLifecycleState", {"state": "active"})):
        try:
            _call(channel.send_cdp(int(tab_key), method, params), 10)
        except Exception:  # noqa: BLE001
            continue
    _KEEP.start(tab_key)


class Tab:
    """给 `page_snapshot` / `challenge` 用的 DrissionPage 兼容壳。"""

    def __init__(self, info: Dict[str, Any]) -> None:
        self.info = info
        self.tab_id = str(info.get("tabId") or "")
        self.url = str(info.get("url") or "")
        self.title = str(info.get("title") or "")

    def refresh(self) -> "Tab":
        try:
            page = _call(_channel().probe(int(self.tab_id)), 20) or {}
            self.url = str(page.get("url") or self.url)
            self.title = str(page.get("title") or self.title)
            self.info = {**self.info, "url": self.url, "title": self.title}
            _STATE["tab"] = self.info
        except Exception:  # noqa: BLE001
            pass
        return self

    def run_js(self, script: str, *args, as_expr: bool = False) -> Any:
        _emulate_focus(self.tab_id)
        expression = _expression(script, args, as_expr)
        return _call(_channel().evaluate(int(self.tab_id), expression), 60)

    def run_cdp(self, method: str, **params) -> Dict[str, Any]:
        _emulate_focus(self.tab_id)
        return _call(_channel().send_cdp(int(self.tab_id), method, params), 30)


def _tab(tab_id: Optional[str] = None) -> Tab:
    return Tab(_pick_tab(tab_id))


def _expression(script: str, args, as_expr: bool) -> str:
    text = str(script or "").strip()
    if not text:
        raise ValueError("script 不能为空")
    if as_expr:
        return text
    payload = json.dumps(list(args), ensure_ascii=False)
    return ("(function(){const __args=" + payload +
            ";return (function(){" + text + "}).apply(null,__args);})()")


def _selector(tab_id: str, ref) -> str:
    locator = ps.locator_for(tab_id, ref)
    return str(locator or "")


_FIND_JS = """
const __sel = %s;
let el = null;
try {
  if (__sel.indexOf('xpath:') === 0) {
    const res = document.evaluate(__sel.slice(6), document, null, 9, null);
    el = res.singleNodeValue;
  } else if (__sel.indexOf('css:') === 0) {
    el = document.querySelector(__sel.slice(4));
  } else {
    el = document.querySelector(__sel);
  }
} catch (e) { el = null; }
"""


def _wait_element(tab: Tab, selector: str, timeout: Optional[float] = None) -> Optional[Dict[str, float]]:
    """等元素出现再动手。

    Clerk / SPA 的表单是异步挂载的：打开页面立刻 `browser_type` 会命中「找不到元素」，
    AI 于是重试甚至放弃。这里按 `element_wait_s`（默认 8 秒）轮询，拿到就返回。
    """
    limit = timeout if timeout is not None else float(_limit("element_wait_s", 8) or 8)
    deadline = time.time() + max(0.0, limit)
    while True:
        box = _element_box(tab, selector)
        if box:
            return box
        if time.time() >= deadline:
            return None
        time.sleep(0.25)


def _read_value_len(tab: Tab, selector: str) -> int:
    value = tab.run_js("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return -1;
  return String(el.value == null ? '' : el.value).length;
})()""", as_expr=True)
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def _element_box(tab: Tab, selector: str) -> Optional[Dict[str, Any]]:
    js = ("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return null;
  try { el.scrollIntoView({block: 'center', inline: 'center'}); } catch (e) {}
  const r = el.getBoundingClientRect();
  const st = getComputedStyle(el);
  return {x: r.x, y: r.y, w: r.width, h: r.height, tag: el.tagName.toLowerCase(),
          text: (el.innerText || el.value || '').slice(0, 60),
          visible: st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0};
})()""")
    return tab.run_js(js, as_expr=True)


def _click_point(box: Dict[str, Any]) -> Dict[str, float]:
    return {"x": round(float(box["x"]) + float(box["w"]) / 2, 1),
            "y": round(float(box["y"]) + float(box["h"]) / 2, 1)}


def _mouse_click(tab: Tab, point: Dict[str, float], button: str = "left",
                 count: int = 1) -> None:
    tab.run_cdp("Input.dispatchMouseEvent", type="mouseMoved",
                x=point["x"], y=point["y"], buttons=0)
    for index in range(max(1, count)):
        tab.run_cdp("Input.dispatchMouseEvent", type="mousePressed", x=point["x"], y=point["y"],
                    button=button, buttons=1, clickCount=index + 1)
        tab.run_cdp("Input.dispatchMouseEvent", type="mouseReleased", x=point["x"], y=point["y"],
                    button=button, buttons=0, clickCount=index + 1)


def _js_click(tab: Tab, selector: str) -> bool:
    js = ("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return false;
  el.click();
  return true;
})()""")
    return bool(tab.run_js(js, as_expr=True))


_KEY_NAMES = {
    "enter": ("Enter", "Enter", 13), "tab": ("Tab", "Tab", 9),
    "escape": ("Escape", "Escape", 27), "esc": ("Escape", "Escape", 27),
    "backspace": ("Backspace", "Backspace", 8), "delete": ("Delete", "Delete", 46),
    "arrowup": ("ArrowUp", "ArrowUp", 38), "arrowdown": ("ArrowDown", "ArrowDown", 40),
    "arrowleft": ("ArrowLeft", "ArrowLeft", 37), "arrowright": ("ArrowRight", "ArrowRight", 39),
    "space": (" ", "Space", 32), "pagedown": ("PageDown", "PageDown", 34),
    "pageup": ("PageUp", "PageUp", 33), "home": ("Home", "Home", 36), "end": ("End", "End", 35),
}


def _press_key(tab: Tab, key: str) -> Dict[str, Any]:
    name = str(key or "").strip()
    lower = name.lower()
    if lower in _KEY_NAMES:
        text, code, vk = _KEY_NAMES[lower]
    elif len(name) == 1:
        text, code, vk = name, "", ord(name.upper())
    else:
        raise ValueError(f"不支持的按键 {key}（可用：{', '.join(sorted(_KEY_NAMES))} 或单字符）")
    tab.run_cdp("Input.dispatchKeyEvent", type="keyDown", key=text, code=code,
                windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk, text=text if len(text) == 1 else "")
    tab.run_cdp("Input.dispatchKeyEvent", type="keyUp", key=text, code=code,
                windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)
    return {"key": name, "code": code}


# ---------------------------------------------------------------- 工具面

def status(probe: bool = False) -> Dict[str, Any]:
    info: Dict[str, Any] = {"engine": "extension", "bridge_port": _STATE.get("port", 0),
                            "mode": "owner" if _STATE.get("owner") else
                                    ("shared" if _STATE.get("channel") is not None else "idle"),
                            "bridge_file": _STATE.get("bridge_file", str(ec.bridge_file())),
                            "ports": _STATE.get("ports") or list(_listen_ports()),
                            "extension_ports": list(ec.DEFAULT_PORTS),
                            "auto_launch": bool(_cfg().get("extension_auto_launch", False)),
                            "wait_s": _cfg().get("extension_wait_s", 30),
                            "dirs": _dirs()}
    if _STATE.get("loop") is None and not probe:
        info.update({"connected": None, "note": "扩展桥未启动（首次调用 browser_* 时才会起）"})
        return info
    try:
        _ensure(launch=False, wait_s=3.0)
        info.update({
            "connected": True,
            "mode": "owner" if _STATE.get("owner") else "shared",
            "bridge_port": _STATE.get("port", 0),
            "bridge_file": _STATE.get("bridge_file", info.get("bridge_file", "")),
            "extension": _STATE["channel"].hello,
            "launch": _STATE.get("launch"),
            "tabs": len(_list_tabs()),
            "current_tab": _STATE.get("tab"),
        })
    except Exception as exc:  # noqa: BLE001
        info.update({"connected": False, "error": f"{type(exc).__name__}: {exc}",
                     "hint": _not_connected_hint()})
    return info


def open_browser(url: str = "", snapshot: bool = True) -> Dict[str, Any]:
    info = status()
    if url:
        info["navigate"] = navigate(url, snapshot=snapshot)
    return info


def navigate(url: str, tab_id: str = "", snapshot: bool = True, capture: bool = True,
             wait_idle: bool = True) -> Dict[str, Any]:
    url = str(url or "").strip()
    if not url:
        raise ValueError("url 不能为空")
    tab = _tab(tab_id or None)
    _emulate_focus(tab.tab_id)
    _call(_channel().send_cdp(int(tab.tab_id), "Page.navigate", {"url": url}), 30)
    timeout = float(_limit("timeout_page_load", 30) or 30)
    deadline = time.time() + timeout
    page: Dict[str, Any] = {}
    while time.time() < deadline:
        time.sleep(0.4)
        try:
            page = _call(_channel().probe(int(tab.tab_id)), 20) or {}
        except Exception:  # noqa: BLE001
            page = {}
        text = str(page.get("text") or "").strip()
        if text or str(page.get("url") or "") not in ("", "about:blank"):
            if text:
                break
    tab.refresh()
    out: Dict[str, Any] = {"url": tab.url, "title": tab.title, "tab_id": tab.tab_id}
    state = ch.settle(tab, timeout_s=float(_limit("challenge_settle_s", 8) or 8))
    out["challenge"] = state
    out["render"] = ch.render_health(tab)
    if state.get("detected"):
        wait_s = int(_limit("challenge_wait_s", 20) or 0)
        clear = ch.wait_clear(tab, timeout_s=wait_s) if wait_s > 0 else state
        out["challenge"] = clear
        out["hint"] = _hint(clear)
    if snapshot and not (out.get("challenge") or {}).get("detected"):
        out["snapshot"] = snapshot_text(tab.tab_id, max_nodes=0)["text"]
    return out


def _hint(state: Dict[str, Any]) -> str:
    try:
        from engines.chrome import _challenge_hint
    except Exception:  # noqa: BLE001
        return "挑战未通过：先 browser_turnstile detect，可见帧再 click"
    return _challenge_hint(state)


def challenge_state(wait_s: int = 0, show: bool = False, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    out: Dict[str, Any] = {"url": tab.url, "title": tab.title, "tab_id": tab.tab_id}
    state = ch.settle(tab, timeout_s=float(_limit("challenge_settle_s", 8) or 8))
    out["challenge"] = state
    out["render"] = ch.render_health(tab)
    if show or state.get("kind") in ("slider_captcha", "interactive_captcha"):
        out["window"] = show_window(tab.tab_id)
    if state.get("detected"):
        out["hint"] = _hint(state)
    if wait_s > 0 and state.get("detected"):
        out["challenge"] = ch.wait_clear(tab, timeout_s=int(wait_s))
        out["hint"] = _hint(out["challenge"])
    return out


def turnstile(action: str = "detect", wait_s: int = 0, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    act = str(action or "detect").strip().lower()
    out: Dict[str, Any] = {"action": act, "url": tab.url, "title": tab.title, "tab_id": tab.tab_id}
    if act in ("detect", "probe", "state"):
        state = ch.settle(tab, timeout_s=float(_limit("challenge_settle_s", 8) or 8))
        out["challenge"] = state
        out["grade"] = state.get("grade")
        out["cf"] = {"count": state.get("cf_count", 0), "visible": state.get("cf_visible"),
                     "frames": state.get("cf_frames") or []}
        out["hint"] = _hint(state)
        out["render"] = ch.render_health(tab)
        return out
    if act in ("click", "tap", "click_native", "native"):
        state = ch.settle(tab, timeout_s=float(_limit("challenge_settle_s", 8) or 8))
        if state.get("needs_trigger"):
            # Clerk 占位：表单刚提交，widget 还在挂载，等一拍再判。
            time.sleep(4)
            state = ch.settle(tab, timeout_s=float(_limit("challenge_settle_s", 8) or 8))
        # 不切标签页、不抢焦点：后台 tab 上 CDP 点击同样有效（实测 visibility=hidden 也能出 token）。
        clicked: Dict[str, Any] = {}
        for attempt in range(4):
            # widget 从 soft 变 interactive 有延迟（实测 8–12s）：等它可见再点，别让 agent 自己重试。
            clicked = (ch.native_click_turnstile(tab) if act in ("click_native", "native")
                       else ch.click_turnstile(tab))
            if clicked.get("ok"):
                break
            time.sleep(2.5)
        if not clicked.get("ok"):
            # 不可见模式（invisible）没有可点的帧：显式 execute 一次，再交给 wait。
            try:
                tab.run_js("try { window.turnstile && turnstile.execute && turnstile.execute(); } catch (e) {}",
                           as_expr=True)
            except Exception:  # noqa: BLE001
                pass
        if wait_s > 0:
            # 不可见 widget（invisible/non-interactive）没有可点的帧，但会自己出 token：
            # 点不到也要等，别直接返回 soft。
            state = ch.wait_clear(tab, timeout_s=min(int(wait_s), 60),
                                  after_click=bool(clicked.get("ok")))
            state["clicked"] = bool(clicked.get("ok"))
        else:
            state = ch.detect(tab)
        out.update({"click": clicked, "challenge": state, "grade": state.get("grade"),
                    "cf": {"count": state.get("cf_count", 0), "visible": state.get("cf_visible"),
                           "frames": state.get("cf_frames") or []}})
        out["hint"] = _hint(state)
        return out
    if act in ("wait", "solve"):
        timeout = int(wait_s or (_limit("challenge_wait_s", 20) or 20))
        clear = ch.wait_clear(tab, timeout_s=timeout)
        out["challenge"] = clear
        if clear.get("detected"):
            out["hint"] = _hint(clear)
        return out
    raise ValueError("action 只能是 detect / click / click_native / wait")


def show_window(tab_id: str = "") -> Dict[str, Any]:
    """把窗口提到前台并激活该标签页——**会切 tab**，只在人工介入时用。"""
    tab = _tab(tab_id or None)
    result = _call(_channel().request("tabs.activate", {"tabId": int(tab.tab_id)}), 20)
    return {"ok": True, "tab_id": tab.tab_id, "window": result}


def snapshot_text(tab_id: str = "", max_nodes: int = 0, include_hidden: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    limit = int(max_nodes) if max_nodes else _limit("snapshot_max_nodes", 400)
    snap = ps.take_snapshot(tab, max_nodes=limit, include_hidden=include_hidden)
    tab.refresh()
    return {"text": snap["text"], "count": snap["count"], "url": tab.url, "title": tab.title}


def snapshot(tab_id: str = "", max_nodes: int = 0, include_hidden: bool = False) -> Dict[str, Any]:
    return snapshot_text(tab_id=tab_id, max_nodes=max_nodes, include_hidden=include_hidden)


def click(ref: str, tab_id: str = "", by_js: bool = False, double: bool = False,
          button: str = "left", snapshot_after: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    selector = _selector(tab.tab_id, ref)
    box = _wait_element(tab, selector)
    if not box:
        raise ValueError(f"等了 {_limit('element_wait_s', 8)}s 仍找不到元素 {ref}（选择器 {selector}）；"
                         "先 browser_snapshot 取 ref 或 browser_wait_for kind=ele")
    if by_js:
        ok = _js_click(tab, selector)
    else:
        try:
            _mouse_click(tab, _click_point(box), button=button, count=2 if double else 1)
            ok = True
        except Exception:  # noqa: BLE001
            ok = _js_click(tab, selector)
    out: Dict[str, Any] = {"clicked": ref, "ok": bool(ok), "tag": box.get("tag"),
                           "text": box.get("text")}
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab.tab_id)["text"]
    return out


def fill(ref: str, value: str = "", tab_id: str = "", clear: bool = True, submit: bool = False,
         slowly: bool = False, snapshot_after: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    selector = _selector(tab.tab_id, ref)
    box = _wait_element(tab, selector)
    if not box:
        raise ValueError(f"等了 {_limit('element_wait_s', 8)}s 仍找不到元素 {ref}（选择器 {selector}）；"
                         "页面可能还没渲染完，先 browser_wait_for kind=ele 或 browser_snapshot 再试")
    text = str(value if value is not None else "")
    focus_js = ("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return false;
  el.focus();
  if (typeof el.select === 'function') { try { el.select(); } catch (e) {} }
  return true;
})()""")
    if not tab.run_js(focus_js, as_expr=True):
        raise ValueError(f"元素不可聚焦：{ref}")
    if clear and not slowly:
        tab.run_js("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return false;
  const setter = Object.getOwnPropertyDescriptor(el.constructor.prototype, 'value');
  if (setter && setter.set) { setter.set.call(el, ''); } else { el.value = ''; }
  el.dispatchEvent(new Event('input', {bubbles: true}));
  return true;
})()""", as_expr=True)
    if slowly:
        for char in text:
            tab.run_cdp("Input.insertText", text=char)
            time.sleep(0.02)
    elif text:
        tab.run_cdp("Input.insertText", text=text)
    tab.run_js("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return false;
  el.dispatchEvent(new Event('input', {bubbles: true}));
  el.dispatchEvent(new Event('change', {bubbles: true}));
  return true;
})()""", as_expr=True)
    written = _read_value_len(tab, selector)
    if text and written <= 0:
        # React / Clerk 这类受控输入偶尔吃掉 Input.insertText：原生 setter 直接写再补事件。
        tab.run_js("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return false;
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value');
  if (setter && setter.set) { setter.set.call(el, __V__); } else { el.value = __V__; }
  el.dispatchEvent(new Event('input', {bubbles: true}));
  el.dispatchEvent(new Event('change', {bubbles: true}));
  return true;
})()""".replace("__V__", json.dumps(text)), as_expr=True)
        written = _read_value_len(tab, selector)
    out: Dict[str, Any] = {"filled": ref, "length": len(text), "value_len": written,
                           "verified": bool(written == len(text))}
    if submit:
        out["submit"] = _press_key(tab, "Enter")
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab.tab_id)["text"]
    return out


def press(key: str, ref: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    if ref:
        selector = _selector(tab.tab_id, ref)
        tab.run_js("(() => {" + (_FIND_JS % json.dumps(selector)) +
                   "  if (el) el.focus(); return !!el;\n})()", as_expr=True)
    return _press_key(tab, key)


def select_option(ref: str, values: List[str], tab_id: str = "", by: str = "value") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    selector = _selector(tab.tab_id, ref)
    wanted = json.dumps([str(v) for v in (values or [])], ensure_ascii=False)
    mode = "label" if str(by).lower() in ("label", "text") else "value"
    js = ("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el || el.tagName.toLowerCase() !== 'select') return {ok: false, reason: 'not a select'};
  const wanted = %s;
  const mode = %s;
  const chosen = [];
  Array.from(el.options).forEach(function (opt) {
    const hit = wanted.indexOf(mode === 'label' ? opt.textContent.trim() : opt.value) >= 0;
    if (hit) { opt.selected = true; chosen.push(opt.value); }
  });
  el.dispatchEvent(new Event('input', {bubbles: true}));
  el.dispatchEvent(new Event('change', {bubbles: true}));
  return {ok: true, chosen: chosen};
})()""" % (wanted, json.dumps(mode)))
    return tab.run_js(js, as_expr=True) or {"ok": False}


def hover(ref: str, tab_id: str = "", snapshot_after: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    selector = _selector(tab.tab_id, ref)
    box = _element_box(tab, selector)
    if not box:
        raise ValueError(f"找不到元素 {ref}")
    point = _click_point(box)
    tab.run_cdp("Input.dispatchMouseEvent", type="mouseMoved", x=point["x"], y=point["y"],
                buttons=0)
    out: Dict[str, Any] = {"hovered": ref, "point": point}
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab.tab_id)["text"]
    return out


def set_checked(ref: str, on: bool = True, tab_id: str = "", by_js: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    selector = _selector(tab.tab_id, ref)
    js = ("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return {ok: false, reason: 'not found'};
  const want = %s;
  if (!!el.checked === want) return {ok: true, changed: false, checked: want};
  el.click();
  return {ok: true, changed: true, checked: !!el.checked};
})()""" % ("true" if on else "false"))
    return tab.run_js(js, as_expr=True) or {"ok": False}


def evaluate(script: str, tab_id: str = "", args: Optional[List] = None,
             as_expr: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    value = tab.run_js(script, *(args or []), as_expr=bool(as_expr))
    limit = _limit("body_limit", 20000)
    preview, truncated = clip(value, limit)
    out: Dict[str, Any] = {"type": type(value).__name__, "value": preview, "truncated": truncated}
    if truncated:
        out["evidence_file"] = write_json(_dirs()["evidence"], evidence_name("js", tab.url),
                                          {"url": tab.url, "script": script, "value": value})
    return out


def find(text: str = "", regex: str = "", tab_id: str = "", flags: str = "i") -> Dict[str, Any]:
    import re

    tab = _tab(tab_id or None)
    snap = snapshot_text(tab.tab_id, max_nodes=_limit("snapshot_max_nodes", 400))
    lines = snap["text"].splitlines()
    if regex:
        pattern = re.compile(regex, re.IGNORECASE if "i" in str(flags).lower() else 0)
        hits = [line for line in lines if pattern.search(line)]
    elif text:
        needle = str(text).lower()
        hits = [line for line in lines if needle in line.lower()]
    else:
        raise ValueError("text 与 regex 至少给一个")
    return {"matched": len(hits), "lines": hits[:60], "total_refs": snap["count"]}


def wait_for(kind: str, value: str = "", timeout: float = 10, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    kind = str(kind or "load").lower()
    try:
        to = float(timeout)
    except (TypeError, ValueError):
        to = 10.0
    deadline = time.time() + max(0.1, to)
    if kind in ("sleep", "time"):
        time.sleep(min(to, 60))
    elif kind in ("load", "doc", "loaded"):
        while time.time() < deadline:
            state = tab.run_js("return document.readyState;", as_expr=False)
            if str(state) == "complete":
                break
            time.sleep(0.3)
    elif kind in ("url", "title"):
        needle = str(value or "")
        while time.time() < deadline:
            tab.refresh()
            current = tab.url if kind == "url" else tab.title
            if needle and needle in current:
                break
            time.sleep(0.3)
    elif kind in ("ele", "element", "appear", "hidden", "disappear"):
        selector = _selector(tab.tab_id, value)
        want_present = kind in ("ele", "element", "appear")
        while time.time() < deadline:
            box = _element_box(tab, selector)
            present = bool(box and box.get("visible"))
            if present == want_present:
                break
            time.sleep(0.3)
    else:
        raise ValueError(f"未知 kind={kind}（load/url/title/ele/hidden/sleep）")
    tab.refresh()
    return {"waited": kind, "value": value, "url": tab.url, "title": tab.title}


def screenshot(name: str = "", ref: str = "", full_page: bool = False,
               as_base64: bool = False, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    params: Dict[str, Any] = {"format": "png"}
    if full_page:
        params["captureBeyondViewport"] = True
    if ref:
        box = _element_box(tab, _selector(tab.tab_id, ref))
        if not box:
            raise ValueError(f"找不到元素 {ref}")
        params["clip"] = {"x": box["x"], "y": box["y"], "width": box["w"], "height": box["h"],
                          "scale": 1}
    _emulate_focus(tab.tab_id)
    shot = _call(_channel().send_cdp(int(tab.tab_id), "Page.captureScreenshot", params, timeout=30), 60)
    import base64 as _b64

    data = _b64.b64decode(shot.get("data") or "")
    stem = os.path.splitext(str(name or ""))[0] or time.strftime("shot_%Y%m%d-%H%M%S")
    filename = stem + ".png"
    target = os.path.join(_dirs()["screenshots"], filename)
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    with open(target, "wb") as handle:
        handle.write(data)
    out: Dict[str, Any] = {"screenshot": target, "exists": os.path.isfile(target), "bytes": len(data)}
    if as_base64:
        out["base64"] = _b64.b64encode(data).decode("ascii")
    return out


def tabs(action: str = "list", tab_id: str = "", url: str = "",
         index: Optional[int] = None, activate: bool = False) -> Dict[str, Any]:
    act = str(action or "list").lower()
    channel = _channel()
    if act == "list":
        return {"action": act, "tabs": _list_tabs()}
    if act in ("new", "create"):
        # 默认后台建页：不抢用户前台（active=False）。需要它到前台就显式 activate=true。
        created = _call(channel.request("tabs.create", {"url": url or "about:blank",
                                                       "active": bool(activate)}), 20)
        new_id = int(created.get("id") or 0)
        if new_id:
            _STATE["tab"] = {"tabId": new_id, "url": url, "title": ""}
        return {"action": act, "tab_id": new_id, "active": bool(activate),
                "note": ("已在后台打开，用户当前标签页保持不变" if not activate
                         else "已切到前台"),
                "tabs": _list_tabs()}
    if act in ("switch", "activate", "select"):
        target = tab_id
        if not target and index is not None:
            rows = _list_tabs()
            if 0 <= int(index) < len(rows):
                target = rows[int(index)]["tabId"]
        if not target:
            raise ValueError("switch 需要 tab_id 或 index")
        _call(channel.activate(int(target)), 20)
        _STATE["tab"] = {"tabId": int(target), "url": "", "title": ""}
        return {"action": act, "tab_id": int(target), "tabs": _list_tabs()}
    if act in ("close", "delete"):
        target = tab_id or (_STATE.get("tab") or {}).get("tabId")
        if not target:
            raise ValueError("close 需要 tab_id")
        _call(channel.request("tabs.close", {"tabId": int(target)}), 20)
        if str((_STATE.get("tab") or {}).get("tabId")) == str(target):
            _STATE["tab"] = None
        return {"action": act, "closed": int(target), "tabs": _list_tabs()}
    raise ValueError(f"未知 action={action}（list/new/switch/close）")


def back(tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    tab.run_js("history.back(); return true;", as_expr=False)
    time.sleep(0.8)
    tab.refresh()
    return {"url": tab.url, "title": tab.title}


def refresh(tab_id: str = "", snapshot: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    tab.run_cdp("Page.reload", ignoreCache=False)
    time.sleep(1.0)
    tab.refresh()
    out: Dict[str, Any] = {"url": tab.url, "title": tab.title}
    if snapshot:
        out["snapshot"] = snapshot_text(tab.tab_id)["text"]
    return out


def html(tab_id: str = "", selector: str = "", as_text: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    if selector:
        js = ("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return null;
  return %s;
})()""" % ("el.innerText" if as_text else "el.outerHTML"))
        value = tab.run_js(js, as_expr=True)
    else:
        value = tab.run_js("return %s;" % ("document.body ? document.body.innerText : ''"
                                          if as_text else "document.documentElement.outerHTML"))
    text = str(value or "")
    limit = _limit("body_limit", 20000)
    preview, truncated = clip(text, limit)
    out: Dict[str, Any] = {"length": len(text), "truncated": truncated,
                           ("text" if as_text else "html"): preview}
    if truncated:
        out["evidence_file"] = write_json(_dirs()["evidence"], evidence_name("html", tab.url),
                                          {"url": tab.url, "content": text})
    return out


def page_text(tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    page = _call(_channel().probe(int(tab.tab_id)), 30) or {}
    text = str(page.get("text") or "")
    limit = _limit("body_limit", 20000)
    preview, truncated = clip(text, limit)
    out: Dict[str, Any] = {"url": page.get("url") or tab.url,
                           "title": page.get("title") or tab.title,
                           "length": len(text), "text": preview, "truncated": truncated}
    if truncated:
        out["evidence_file"] = write_json(_dirs()["evidence"], evidence_name("text", tab.url),
                                          {"url": tab.url, "text": text})
    return out


def cookies(tab_id: str = "", reveal: bool = False, action: str = "list",
            items: Optional[List[Dict]] = None) -> Dict[str, Any]:
    if str(action or "list").strip().lower() in ("set", "import", "apply"):
        return {"ok": False, "set": 0,
                "error": "扩展引擎不写 cookie（manifest 没有 cookies 权限，加权限要重装扩展）",
                "hint": "用 engine=chrome 的实例写入：browser_cookies action=set cookies=[...]"}
    tab = _tab(tab_id or None)
    tab.refresh()
    rows = _call(_channel().cookies(int(tab.tab_id), tab.url), 30)
    if reveal:
        safe = [dict(row) for row in rows]
    else:
        # 注意：redact() 只认 SENSITIVE_HEADERS 里的名字，"value" 不在其中，
        # 直接 redact("value", v) 是空操作——必须按 cookie 走才真正打码。
        safe = [{k: (redact("cookie", v) if k == "value" else v) for k, v in row.items()}
                for row in rows]
    return {"url": tab.url, "count": len(rows), "cookies": safe}


def storage_export(name: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    state = tab.run_js("""
const out = {url: location.href, cookies: [], local: {}, session: {}};
try {
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i); out.local[k] = localStorage.getItem(k);
  }
} catch (e) {}
try {
  for (let i = 0; i < sessionStorage.length; i++) {
    const k = sessionStorage.key(i); out.session[k] = sessionStorage.getItem(k);
  }
} catch (e) {}
return out;
""")
    rows = _call(_channel().cookies(int(tab.tab_id), tab.url), 30)
    state["cookies"] = rows
    filename = str(name or "") or evidence_name("state", tab.url)
    if not filename.endswith(".json"):
        filename += ".json"
    path = write_json(_dirs()["states"], filename, state)
    return {"state_file": path, "cookies": len(rows),
            "local": len(state.get("local") or {}), "session": len(state.get("session") or {})}


def storage_apply(path: str = "", name: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    target = path or os.path.join(_dirs()["states"], str(name or ""))
    if not target or not os.path.isfile(target):
        raise ValueError(f"找不到 state 文件：{target}")
    with open(target, "r", encoding="utf-8") as handle:
        state = json.load(handle)
    applied = tab.run_js("""
const data = __args[0] || {};
let n = 0;
try { Object.keys(data.local || {}).forEach(function (k) {
  localStorage.setItem(k, data.local[k]); n++; }); } catch (e) {}
try { Object.keys(data.session || {}).forEach(function (k) {
  sessionStorage.setItem(k, data.session[k]); n++; }); } catch (e) {}
return n;
""", state)
    for cookie in state.get("cookies") or []:
        params = {k: cookie.get(k) for k in ("name", "value", "domain", "path", "secure",
                                             "httpOnly", "sameSite", "expires") if cookie.get(k) is not None}
        if not params.get("url") and not params.get("domain"):
            params["url"] = tab.url
        try:
            tab.run_cdp("Network.setCookie", **params)
        except Exception:  # noqa: BLE001
            continue
    return {"applied": applied, "cookies": len(state.get("cookies") or []), "url": tab.url}


# ---------------------------------------------------------------- 流量

def _take_events(tab_id: str) -> List[Dict[str, Any]]:
    """取走本标签页的事件，别的标签页的原样放回（不能把别人的流量吃掉）。"""
    channel = _channel()
    if getattr(channel, "remote", False):
        try:
            _call(channel.pump_events(), 20)
        except Exception:  # noqa: BLE001
            pass
    matched: List[Dict[str, Any]] = []
    others: List[Dict[str, Any]] = []
    while channel.events:
        try:
            event = channel.events.popleft()
        except IndexError:
            break
        if str(event.get("tabId")) == str(tab_id):
            matched.append(event)
        else:
            others.append(event)
    for event in others:
        channel.events.append(event)
    return matched


def _drain_network(tab_id: str) -> None:
    """把通道里缓存的 Network 事件收进本模块的请求表。"""
    store = _STATE["network"].setdefault(str(tab_id), {"rows": [], "index": {}, "seq": 0})
    for event in _take_events(tab_id):
        method = str(event.get("method") or "")
        params = event.get("params") or {}
        if method == "Network.requestWillBeSent":
            store["seq"] += 1
            request = params.get("request") or {}
            row = {
                "n": store["seq"],
                "ts": time.strftime("%H:%M:%S"),
                "method": str(request.get("method") or ""),
                "url": str(request.get("url") or ""),
                "host": host_of(str(request.get("url") or "")),
                "type": str(params.get("type") or ""),
                "status": 0,
                "failed": False,
                "fail_info": "",
                "req_headers": dict(request.get("headers") or {}),
                "post_len": len(str(request.get("postData") or "")),
                "post_preview": str(request.get("postData") or "")[:400],
                "post_full": str(request.get("postData") or ""),
                "post_truncated": False,
                "resp_headers": {},
                "body_len": 0,
                "body_preview": "",
                "body_full": "",
                "body_truncated": False,
                "_request_id": params.get("requestId"),
            }
            store["index"][str(params.get("requestId"))] = row
            store["rows"].append(row)
        elif method == "Network.responseReceived":
            row = store["index"].get(str(params.get("requestId")))
            if row is not None:
                response = params.get("response") or {}
                row["status"] = int(response.get("status") or 0)
                row["type"] = row["type"] or str(params.get("type") or "")
                row["resp_headers_raw"] = dict(response.get("headers") or {})
                row["resp_headers"] = {k: redact(k, v)
                                       for k, v in (response.get("headers") or {}).items()}
        elif method == "Network.loadingFailed":
            row = store["index"].get(str(params.get("requestId")))
            if row is not None:
                row["failed"] = True
                row["fail_info"] = str(params.get("errorText") or "")[:160]
    if len(store["rows"]) > 2000:
        store["rows"] = store["rows"][-2000:]


def capture_start(targets: str = "", res_type: str = "", method: str = "",
                  clear: bool = False, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    if clear:
        _STATE["network"][str(tab.tab_id)] = {"rows": [], "index": {}, "seq": 0}
    try:
        tab.run_cdp("Network.enable")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Network.enable 失败：{exc}") from exc
    _STATE["enabled"].add(str(tab.tab_id))
    return {"capturing": True, "tab_id": tab.tab_id, "note": "已开 Network 事件；用 browser_network_requests 读"}


def capture_clear(tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    _STATE["network"][str(tab.tab_id)] = {"rows": [], "index": {}, "seq": 0}
    return {"cleared": True, "tab_id": tab.tab_id}


def _redact_row(row: Dict[str, Any], reveal: bool) -> Dict[str, Any]:
    """默认把 Authorization/Cookie 等敏感头打码；`reveal=true` 才给原文。

    抓到的原文一直留在内存/留痕文件里（复放要用），只是默认不进模型上下文——
    审计口径的脱敏保留，攻击需要的"直接拿 token 复放"给一个显式开关。
    """
    if reveal:
        return dict(row)
    out = dict(row)
    for key in ("req_headers", "resp_headers", "resp_headers_raw"):
        if isinstance(out.get(key), dict):
            out[key] = {k: redact(k, v) for k, v in out[key].items()}
    return out


def requests_list(limit: int = 0, host: str = "", keyword: str = "", status: int = 0,
                  types: Optional[List[str]] = None, static: bool = False,
                  filename: str = "", tab_id: str = "", reveal: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    if str(tab.tab_id) not in _STATE["enabled"]:
        try:
            tab.run_cdp("Network.enable")
            _STATE["enabled"].add(str(tab.tab_id))
        except Exception:  # noqa: BLE001
            pass
    _drain_network(tab.tab_id)
    rows = list((_STATE["network"].get(str(tab.tab_id)) or {}).get("rows") or [])
    if host:
        rows = [row for row in rows if str(host).lower() in row["host"].lower()]
    if keyword:
        needle = str(keyword).lower()
        rows = [row for row in rows if needle in row["url"].lower()]
    if status:
        rows = [row for row in rows if int(row["status"] or 0) == int(status)]
    if types:
        wanted = {str(t).lower() for t in types}
        rows = [row for row in rows if str(row["type"]).lower() in wanted]
    if not static:
        rows = [row for row in rows if str(row["type"]).lower() not in ("image", "font", "stylesheet")]
    total = len(rows)
    if limit and total > limit:
        rows = rows[-limit:]
    out_rows = [_redact_row({k: v for k, v in row.items() if not k.startswith("_")}, reveal)
                for row in rows]
    out: Dict[str, Any] = {"total": total, "returned": len(out_rows), "requests": out_rows}
    if filename:
        out["evidence_file"] = write_json(_dirs()["evidence"], filename,
                                          {"url": tab.url, "requests": out_rows})
    return out


def request_detail(index: int = 1, filename: str = "", tab_id: str = "",
                   reveal: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    _drain_network(tab.tab_id)
    rows = list((_STATE["network"].get(str(tab.tab_id)) or {}).get("rows") or [])
    if not rows:
        raise ValueError("还没有抓到请求：先 browser_capture_start，再导航/操作")
    position = int(index or 1)
    if position < 0:
        position = len(rows) + position + 1
    if position < 1 or position > len(rows):
        raise ValueError(f"index 越界（1..{len(rows)}）")
    row = _redact_row(dict(rows[position - 1]), reveal)
    request_id = row.pop("_request_id", None)
    body = ""
    if request_id:
        try:
            got = tab.run_cdp("Network.getResponseBody", requestId=request_id)
            body = str((got or {}).get("body") or "")
        except Exception:  # noqa: BLE001
            body = ""
    row["body_len"] = len(body)
    row["body_preview"] = body[:400]
    row["body_full"] = body
    row["body_truncated"] = False
    if filename:
        row["evidence_file"] = write_json(_dirs()["evidence"], filename, row)
    return row


# ---------------------------------------------------------------- 生命周期

def close() -> Dict[str, Any]:
    """只停桥，**不关用户浏览器**：这是用户自己的 Chrome。"""
    state = _STATE
    if state.get("channel") is not None and state.get("loop") is not None:
        try:
            state["loop"].call(state["channel"].close(), 10)
        except Exception:  # noqa: BLE001
            pass
        try:
            state["loop"].call(state["server"].stop(), 10)
        except Exception:  # noqa: BLE001
            pass
    if state.get("owner") and state.get("token"):
        try:
            ec.remove_bridge_file(os.getpid())
        except Exception:  # noqa: BLE001
            pass
    _KEEP.stop()
    _STATE.update(loop=None, channel=None, server=None, tab=None, network={}, enabled=set(),
                  emulated=set(), owner=False, token="", bridge_file="")
    return {"stopped": True, "note": "扩展桥已停；浏览器保持原样"}


def restart() -> Dict[str, Any]:
    close()
    return open_browser()


def add_init_js(script: str = "", tab_id: str = "", remove: bool = False) -> Dict[str, Any]:
    raise RuntimeError("扩展模式不支持 init_js（页面脚本注入需要 Page.addScriptToEvaluateOnNewDocument，"
                       "会改变用户浏览器的行为）；需要时改用 browser_evaluate")


def set_headers(headers: Dict, tab_id: str = "") -> Dict[str, Any]:
    raise RuntimeError("扩展模式不支持改请求头（会影响用户日常流量）；需要伪造头请用 browser_http_request")


def upload(paths: List[str], ref: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    selector = _selector(tab.tab_id, ref) if ref else "input[type=file]"
    if not paths:
        raise ValueError("paths 不能为空")
    js = ("(() => {" + (_FIND_JS % json.dumps(selector)) + """
  if (!el) return {ok: false};
  return {ok: true, accept: el.accept || '', multiple: !!el.multiple};
})()""")
    info = tab.run_js(js, as_expr=True) or {}
    if not info.get("ok"):
        raise ValueError(f"找不到文件输入框：{ref or 'input[type=file]'}")
    raise RuntimeError("扩展模式暂不支持 file_upload（需要 DOM.setFileInputFiles 的 backendNodeId，"
                       "而扩展只拿到 tab 级 CDP）；可让用户手动选文件，或用 browser_http_request 直接上传")


def drag(source: str, target: str, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    src = _element_box(tab, _selector(tab.tab_id, source))
    dst = _element_box(tab, _selector(tab.tab_id, target))
    if not src or not dst:
        raise ValueError("拖拽源或目标找不到")
    a, b = _click_point(src), _click_point(dst)
    tab.run_cdp("Input.dispatchMouseEvent", type="mouseMoved", x=a["x"], y=a["y"], buttons=0)
    tab.run_cdp("Input.dispatchMouseEvent", type="mousePressed", x=a["x"], y=a["y"],
                button="left", buttons=1, clickCount=1)
    steps = 8
    for step in range(1, steps + 1):
        tab.run_cdp("Input.dispatchMouseEvent", type="mouseMoved",
                    x=a["x"] + (b["x"] - a["x"]) * step / steps,
                    y=a["y"] + (b["y"] - a["y"]) * step / steps, button="left", buttons=1)
        time.sleep(0.02)
    tab.run_cdp("Input.dispatchMouseEvent", type="mouseReleased", x=b["x"], y=b["y"],
                button="left", buttons=0, clickCount=1)
    return {"dragged": [source, target]}


def drop_on(target: str, paths=None, text: str = "", tab_id: str = "") -> Dict[str, Any]:
    raise RuntimeError("扩展模式暂不支持文件拖放（同 file_upload）")


def dialog(action: str = "accept", prompt_text: str = "", timeout: float = 5,
           tab_id: str = "") -> Dict[str, Any]:
    raise RuntimeError("扩展模式暂不支持对话框处理（Page.handleJavaScriptDialog 需在弹窗出现时调用）；"
                       "可先用 browser_evaluate 设置 window.confirm = () => true")


def resize(width: int = 1280, height: int = 900, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    tab.run_cdp("Emulation.setDeviceMetricsOverride", width=int(width), height=int(height),
                deviceScaleFactor=0, mobile=False)
    return {"resized": [int(width), int(height)], "url": tab.url}


def emulate_media(media: str = "no-preference", features=None, color_scheme: str = "",
                  reduced_motion: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    items = []
    for item in features or []:
        if isinstance(item, dict):
            items.append({str(k): str(v) for k, v in item.items()})
    for name, value in (("prefers-color-scheme", color_scheme),
                        ("prefers-reduced-motion", reduced_motion)):
        if value:
            items.append({"name": name, "value": value})
    params: Dict[str, Any] = {"media": media or "no-preference"}
    if items:
        params["features"] = items
    tab.run_cdp("Emulation.setEmulatedMedia", **params)
    return {"media": params["media"], "features": items}


def console_messages(level: str = "", limit: int = 50, all: bool = False,
                     clear: bool = False, filename: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id or None)
    rows = []
    for event in _take_events(tab.tab_id):
        method = str(event.get("method") or "")
        if method not in ("Runtime.consoleAPICalled", "Log.entryAdded", "Runtime.exceptionThrown"):
            continue
        params = event.get("params") or {}
        if method == "Runtime.consoleAPICalled":
            args = params.get("args") or []
            text = " ".join(str((item or {}).get("value") or (item or {}).get("description") or "")
                            for item in args)
            rows.append({"level": str(params.get("type") or ""), "text": text[:200]})
        elif method == "Log.entryAdded":
            entry = params.get("entry") or {}
            rows.append({"level": str(entry.get("level") or ""),
                         "text": str(entry.get("text") or "")[:200],
                         "url": str(entry.get("url") or "")[:120]})
        else:
            details = params.get("exceptionDetails") or {}
            rows.append({"level": "error", "text": str(details.get("text") or "")[:200]})
    if level and not all:
        rows = [row for row in rows if str(row.get("level", "")).lower() == str(level).lower()]
    out: Dict[str, Any] = {"count": len(rows), "messages": rows if all else rows[-max(1, int(limit)):]}
    if filename:
        out["evidence_file"] = write_json(_dirs()["evidence"], filename, out)
    return out


# ---------------------------------------------------------------- 直播（无 CDP）

class LiveView:
    """把扩展收到的 screencast 帧转成 MJPEG：控制台用 <img> 就能实时看见，不需要任何 CDP 会话。

    这是「实时可见」与「过盾」不再互斥的关键：观察面走 HTTP 帧，控制面走 MCP 工具，
    浏览器上始终只有一个调试器（扩展自己）。
    """

    def __init__(self) -> None:
        self.tab_id = ""
        self.frame = b""
        self.seq = 0
        self.frames = 0
        self.started = 0.0
        self.url = ""
        self._lock = threading.Lock()
        self._server = None
        self._thread = None
        self._stop = threading.Event()

    def on_event(self, event: Dict[str, Any]) -> None:
        if str(event.get("method")) != "Page.screencastFrame":
            return
        if str(event.get("tabId")) != str(self.tab_id):
            return
        params = event.get("params") or {}
        import base64

        try:
            data = base64.b64decode(params.get("data") or "")
        except Exception:  # noqa: BLE001
            return
        with self._lock:
            self.frame = data
            self.frames += 1
            self.seq += 1
        session = params.get("sessionId")
        if session is not None:
            try:
                _call(_channel().send_cdp(int(self.tab_id), "Page.screencastFrameAck",
                                          {"sessionId": session}), 5)
            except Exception:  # noqa: BLE001
                pass

    def _serve(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        view = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path.startswith("/state"):
                    body = json.dumps({"tab_id": view.tab_id, "url": view.url,
                                       "frames": view.frames, "bytes": len(view.frame),
                                       "seq": view.seq}, ensure_ascii=False).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path.startswith("/frame.jpg"):
                    with view._lock:
                        data = view.frame
                    if not data:
                        self.send_error(503, "no frame yet")
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                last = -1
                try:
                    while not view._stop.is_set():
                        with view._lock:
                            seq, data = view.seq, view.frame
                        if data and seq != last:
                            last = seq
                            head = ("--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                    + str(len(data)) + "\r\n\r\n").encode("ascii")
                            self.wfile.write(head + data + b"\r\n")
                            self.wfile.flush()
                        time.sleep(0.05)
                except (BrokenPipeError, ConnectionResetError):
                    return

            def log_message(self, *args) -> None:  # 静音
                return

        port = int(_cfg().get("live_view_port", 0) or 0)
        self._server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def start(self, tab_id: str, quality: int = 60, max_width: int = 1280) -> Dict[str, Any]:
        if self._server is not None:
            self.stop()
        _KEEP.stop()
        self.tab_id = str(tab_id)
        self._stop.clear()
        tab = _tab(tab_id)
        self.url = tab.url
        channel = _channel()
        channel.sinks.append(self.on_event)
        tab.run_cdp("Page.enable")
        tab.run_cdp("Page.startScreencast", format="jpeg", quality=int(quality),
                    maxWidth=int(max_width), maxHeight=int(max_width * 9 // 16),
                    everyNthFrame=1)
        self._serve()
        self.started = time.time()
        port = self._server.server_address[1]
        return {"stream": f"http://127.0.0.1:{port}/live.mjpg",
                "frame": f"http://127.0.0.1:{port}/frame.jpg",
                "state": f"http://127.0.0.1:{port}/state",
                "tab_id": self.tab_id, "url": self.url}

    def stop(self) -> Dict[str, Any]:
        self._stop.set()
        try:
            if self.tab_id:
                _call(_channel().send_cdp(int(self.tab_id), "Page.stopScreencast"), 5)
        except Exception:  # noqa: BLE001
            pass
        channel = _STATE.get("channel")
        if channel is not None and self.on_event in channel.sinks:
            channel.sinks.remove(self.on_event)
        if self._server is not None:
            try:
                self._server.shutdown()
            except Exception:  # noqa: BLE001
                pass
            self._server = None
        return {"stopped": True, "frames": self.frames}


_LIVE = LiveView()


def live_view(action: str = "start", quality: int = 60, max_width: int = 1280,
              tab_id: str = "") -> Dict[str, Any]:
    """实时可见，但不给控制台任何 CDP 会话。"""
    act = str(action or "start").lower()
    if act in ("start", "on"):
        if getattr(_STATE.get("channel"), "remote", False):
            raise RuntimeError("直播只在持桥进程里可用：当前进程是经 RPC 复用的扩展通道，"
                               "MJPEG 需要本地订阅扩展事件。改用截图工具，或在持桥进程里开直播。")
        tab = _tab(tab_id or None)
        return {"live": _LIVE.start(tab.tab_id, quality=quality, max_width=max_width)}
    if act in ("stop", "off"):
        return {"live": _LIVE.stop()}
    if act in ("status", "state"):
        return {"live": {"running": _LIVE._server is not None, "tab_id": _LIVE.tab_id,
                         "url": _LIVE.url, "frames": _LIVE.frames,
                         "bytes": len(_LIVE.frame)}}
    raise ValueError("action 只能是 start / stop / status")


def click_at(x: float, y: float, button: str = "left", double: bool = False,
             tab_id: str = "") -> Dict[str, Any]:
    """按视口坐标点击：给直播画面上的点击用（控制台只发坐标，不建 CDP 会话）。"""
    tab = _tab(tab_id or None)
    point = {"x": float(x), "y": float(y)}
    _mouse_click(tab, point, button=button, count=2 if double else 1)
    return {"clicked_at": point, "url": tab.url}
