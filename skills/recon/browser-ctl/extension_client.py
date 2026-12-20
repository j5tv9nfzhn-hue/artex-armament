# -*- coding: utf-8 -*-
"""扩展通道：把「浏览器扩展 ↔ 本地 WebSocket」这条线封装成可复用的客户端。

设计要点（与 docs/browser-bridge.md 对应）：

1. **不占调试端口**：扩展用 `chrome.debugger` 自己发 CDP，本地只开一个
   127.0.0.1 的 WebSocket，浏览器不需要 `--remote-debugging-port`。
2. **用真实 profile**：扩展装在用户日常 Chrome 里，cookie / 登录态 /
   `cf_clearance` 天然就是真的，不需要导出、迁移或落库。
3. **少碰 CDP**：读页面走 `chrome.scripting`（MAIN world，固定函数，无 eval），
   只有截图、穿透 DOM 与 CDP 点击才 attach debugger——attach 越少越不显眼。
4. **点击优先走操作系统**：CDP 派发的鼠标事件 `screenX/screenY` 曾是 Turnstile
   的识别点，所以真正的点击交给 Windows `SendInput`，CDP 只作对照。

依赖：只用标准库（asyncio + ws_bridge）。
"""
from __future__ import annotations

import asyncio
import base64
from collections import deque
import json
import os
import pathlib
import time
from typing import Any, Dict, List, Optional, Tuple

import ws_bridge

DEFAULT_PORTS = (47821, 47822, 47823, 47824)
BRIDGE_PATH = "/artex-browser-bridge/v1"
RPC_PATH = f"{BRIDGE_PATH}/rpc"


def bridge_file() -> pathlib.Path:
    """持桥进程把端口与 token 写在这里，其它 mcp_server 子进程据此复用同一条桥。

    Windows 用 %LOCALAPPDATA%，其它平台退回 ~/.artex-browser-ctl。文件只含本机环路
    端口与一次性 token，不带任何站点凭据。
    """
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return pathlib.Path(base) / "artex-browser-ctl" / "bridge.json"


def write_bridge_file(port: int, token: str, pid: int = 0) -> str:
    path = bridge_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"app": "artex-browser-ctl", "protocolVersion": 1, "port": int(port),
                   "token": token, "pid": int(pid or os.getpid()),
                   "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return str(path)
    except OSError:
        return ""


def read_bridge_file() -> Dict[str, Any]:
    path = bridge_file()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict) or not payload.get("port") or not payload.get("token"):
        return {}
    return payload


def remove_bridge_file(pid: int = 0) -> None:
    """只删自己写的那个文件（pid 对得上才删），别把别人的桥公告删了。"""
    path = bridge_file()
    payload = read_bridge_file()
    if payload and pid and int(payload.get("pid") or 0) not in (0, int(pid)):
        return
    try:
        path.unlink()
    except OSError:
        pass

_PROBE_JS = """
(() => {
  const q = (s) => { try { return document.querySelector(s); } catch (e) { return null; } };
  const token = (q('input[name="cf-turnstile-response"]')
              || q('textarea[name="cf-turnstile-response"]') || {}).value || "";
  return {
    url: location.href,
    title: document.title,
    text: (document.body ? document.body.innerText : "").slice(0, 4000),
    token: token,
    visibility: document.visibilityState,
    focused: (typeof document.hasFocus === "function") ? document.hasFocus() : false,
    screen: {x: window.screenX || 0, y: window.screenY || 0,
             ow: window.outerWidth || 0, oh: window.outerHeight || 0,
             iw: window.innerWidth || 0, ih: window.innerHeight || 0},
    turnstile_hint: !!q('script[src*="challenges.cloudflare.com"], #clerk-captcha, .cf-turnstile, [data-sitekey]')
  };
})()
"""


def _flatten(node: Dict) -> List[Dict]:
    out: List[Dict] = []
    stack = [node]
    while stack:
        cur = stack.pop()
        if not isinstance(cur, dict):
            continue
        out.append(cur)
        for key in ("children", "shadowRoots", "contentDocument", "templateContent"):
            value = cur.get(key)
            if isinstance(value, dict):
                stack.append(value)
            elif isinstance(value, list):
                stack.extend(item for item in value if isinstance(item, dict))
    return out


def _attrs(node: Dict) -> Dict[str, str]:
    raw = list(node.get("attributes") or [])
    return {str(raw[i]): str(raw[i + 1]) for i in range(0, len(raw) - 1, 2)}


class ExtensionChannel:
    """一条扩展控制通道。服务端侧被 WSServer 调用，客户端侧调用 request()。"""

    def __init__(self, log=None) -> None:
        self.conn: Optional[ws_bridge.WSConnection] = None
        self.connected = asyncio.Event()
        self.hello: Dict[str, Any] = {}
        self.events: deque = deque(maxlen=5000)
        # 旁路订阅：直播等消费者不该和 network/console 抢同一个队列
        self.sinks: List[Any] = []
        self._pending: Dict[int, asyncio.Future] = {}
        self._attached: set = set()
        self._seq = 0
        self._log = log or (lambda message: None)
        self.seq = 0  # 已收到的扩展事件总数（RemoteChannel 按这个游标增量取事件）

    def events_since(self, cursor: int) -> Tuple[List[Dict[str, Any]], int]:
        """取绝对序号 > cursor 的事件（deque 会自动丢弃最旧的，这里按丢弃量折算下标）。"""
        first = self.seq - len(self.events) + 1
        start = max(0, int(cursor) - first + 1) if int(cursor) >= first else 0
        return list(self.events)[start:], self.seq

    # ---- 服务端回调 ----
    async def handle(self, conn: ws_bridge.WSConnection) -> None:
        if self.conn is not None and not self.conn.closed:
            # MV3 service worker 会被 Chrome 重启，旧连接可能还在半开状态，先踢掉。
            await conn.close()
            return
        self.conn = conn
        try:
            while True:
                raw = await conn.read_message()
                if raw is None:
                    break
                try:
                    message = json.loads(raw)
                except Exception:  # noqa: BLE001
                    continue
                kind = message.get("type")
                if kind == "hello":
                    self.hello = message
                    await conn.send_json({"type": "welcome", "app": "artex-browser-ctl",
                                          "protocolVersion": 1})
                    self.connected.set()
                    self._log(f"[bridge] 扩展已连接 v{message.get('extensionVersion', '?')}")
                elif kind == "response" and isinstance(message.get("id"), int):
                    future = self._pending.pop(message["id"], None)
                    if future and not future.done():
                        error = message.get("error")
                        if error:
                            future.set_exception(RuntimeError(
                                str((error or {}).get("message", "bridge error"))))
                        else:
                            future.set_result(message.get("result") or {})
                elif kind == "event":
                    self.seq += 1
                    self.events.append(message)
                    for sink in list(self.sinks):
                        try:
                            sink(message)
                        except Exception:  # noqa: BLE001
                            continue
        finally:
            if self.conn is conn:
                self.conn = None
                self.connected.clear()

    # ---- 客户端 ----
    async def wait_connected(self, timeout: float = 60.0) -> bool:
        try:
            await asyncio.wait_for(self.connected.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def request(self, method: str, params: Optional[Dict] = None,
                      timeout: float = 20.0) -> Any:
        if self.conn is None:
            if not await self.wait_connected(min(timeout, 30.0)):
                raise RuntimeError("扩展未连接：确认已加载 extension/ 并允许访问 127.0.0.1")
        self._seq += 1
        rid = self._seq
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[rid] = future
        await self.conn.send_json({"type": "request", "id": rid,
                                   "method": method, "params": params or {}})
        return await asyncio.wait_for(future, timeout=timeout)

    async def tabs(self) -> List[Dict[str, Any]]:
        return list(await self.request("tabs.list") or [])

    async def activate(self, tab_id: int) -> Dict[str, Any]:
        return await self.request("tabs.activate", {"tabId": int(tab_id)})

    async def attach(self, tab_id: int) -> None:
        await self.request("attach", {"tabId": int(tab_id)})
        self._attached.add(int(tab_id))

    async def ensure_attached(self, tab_id: int) -> None:
        """同一标签页只 attach 一次：attach 会弹调试条，也增加被识别的面。"""
        if int(tab_id) not in self._attached:
            await self.attach(tab_id)

    async def detach(self, tab_id: int) -> None:
        await self.request("detach", {"tabId": int(tab_id)})
        self._attached.discard(int(tab_id))

    async def send_cdp(self, tab_id: int, method: str,
                       params: Optional[Dict] = None, timeout: float = 20.0) -> Dict[str, Any]:
        await self.ensure_attached(tab_id)
        return await self.request("send", {"tabId": int(tab_id), "method": method,
                                           "params": params or {}}, timeout=timeout)

    async def probe(self, tab_id: int) -> Dict[str, Any]:
        """读页面状态：走 chrome.scripting（MAIN world），不 attach debugger。"""
        result = await self.request("probe", {"tabId": int(tab_id)})
        return result if isinstance(result, dict) else {}

    async def evaluate(self, tab_id: int, expression: str) -> Any:
        """任意 JS：走 debugger 的 Runtime.evaluate（页面 CSP 不影响）。"""
        await self.ensure_attached(tab_id)
        result = await self.request("eval", {"tabId": int(tab_id),
                                             "expression": expression})
        return (result or {}).get("value")

    async def screenshot(self, tab_id: int, path: str) -> Dict[str, Any]:
        await self.ensure_attached(tab_id)
        result = await self.request("screenshot", {"tabId": int(tab_id)}, timeout=30)
        data = base64.b64decode((result or {}).get("data") or "")
        target = pathlib.Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return {"path": str(target), "bytes": len(data)}

    async def cookies(self, tab_id: int, url: str) -> List[Dict[str, Any]]:
        result = await self.send_cdp(tab_id, "Network.getCookies", {"urls": [url]})
        return list(result.get("cookies") or [])

    async def find_turnstile(self, tab_id: int) -> List[Dict[str, Any]]:
        """穿透 closed shadow DOM 找 Turnstile iframe，并给出是否可见。"""
        document = await self.send_cdp(tab_id, "DOM.getDocument",
                                       {"depth": -1, "pierce": True})
        frames: List[Dict[str, Any]] = []
        for node in _flatten(document.get("root") or {}):
            if str(node.get("nodeName") or "").upper() != "IFRAME":
                continue
            attrs = _attrs(node)
            src = attrs.get("src", "")
            if "challenges.cloudflare.com" not in src and "turnstile" not in src.lower():
                continue
            backend = node.get("backendNodeId")
            box = None
            if backend:
                try:
                    model = await self.send_cdp(tab_id, "DOM.getBoxModel",
                                                {"backendNodeId": int(backend)})
                    content = [float(v) for v in (model.get("model") or {}).get("content") or []]
                    xs, ys = content[0::2], content[1::2]
                    if xs and ys:
                        x, y = min(xs), min(ys)
                        box = {"x": round(x, 1), "y": round(y, 1),
                               "w": round(max(xs) - x, 1), "h": round(max(ys) - y, 1)}
                except Exception:  # noqa: BLE001
                    box = None
            style = attrs.get("style", "")
            norm = "".join(style.lower().split())
            hidden = any(marker in norm for marker in (
                "pointer-events:none", "opacity:0", "visibility:hidden", "display:none"))
            frames.append({
                "src": src,
                "backend_node_id": backend,
                "box": box,
                "style": style[:300],
                "visible": bool(box and box["w"] >= 20 and box["h"] >= 20 and not hidden),
            })
        return frames

    async def click_cdp(self, tab_id: int, x: float, y: float) -> Dict[str, Any]:
        """CDP 点击：坐标相对视口。仅作对照，主路径用 OS 级点击。"""
        for kind, extra in (("mouseMoved", {"buttons": 0}),
                            ("mousePressed", {"button": "left", "buttons": 1, "clickCount": 1}),
                            ("mouseReleased", {"button": "left", "buttons": 0, "clickCount": 1})):
            await self.send_cdp(tab_id, "Input.dispatchMouseEvent",
                                {"type": kind, "x": x, "y": y, **extra})
        return {"ok": True, "x": x, "y": y, "mode": "cdp"}

    async def close(self) -> None:
        if self.conn is not None:
            await self.conn.close()
            self.conn = None
        self.connected.clear()


class RemoteChannel(ExtensionChannel):
    """复用持桥进程的扩展通道（本地 /rpc，token 保护）。

    ARTEX 会同时跑多个 `mcp_server.py`，而扩展只维持一条 WebSocket。第一个拿到端口的
    进程当"持桥者"，其余进程走这条 HTTP 通道调同一个扩展——能力面与 `ExtensionChannel`
    完全一致，因为是同一个 request 协议转发过去的。
    """

    remote = True

    def __init__(self, port: int, token: str, pid: int = 0, log=None) -> None:
        super().__init__(log=log)
        self.port = int(port)
        self.token = str(token)
        self.pid = int(pid or 0)
        self._cursor = 0

    async def _post(self, method: str, params: Optional[Dict] = None,
                    timeout: float = 60.0) -> Dict[str, Any]:
        import urllib.request

        payload = json.dumps({"method": method, "params": params or {}},
                             ensure_ascii=False).encode("utf-8")
        url = f"http://127.0.0.1:{self.port}{RPC_PATH}"

        def _do() -> Dict[str, Any]:
            request = urllib.request.Request(
                url, data=payload, method="POST",
                headers={"Content-Type": "application/json",
                         "X-Artex-Bridge-Token": self.token})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8", "replace"))

        reply = await asyncio.to_thread(_do)
        if not isinstance(reply, dict) or not reply.get("ok"):
            raise RuntimeError(str((reply or {}).get("error") or "持桥进程 RPC 失败"))
        return reply

    async def refresh_state(self) -> Dict[str, Any]:
        state = (await self._post("state", timeout=10)).get("state") or {}
        self.hello = state.get("hello") or {}
        if state.get("connected"):
            self.connected.set()
        else:
            self.connected.clear()
        return state

    async def wait_connected(self, timeout: float = 60.0) -> bool:
        deadline = time.time() + max(0.1, timeout)
        while time.time() < deadline:
            try:
                if (await self.refresh_state()).get("connected"):
                    self._log(f"[bridge] 复用持桥进程（pid {self.pid or '?'}，端口 {self.port}）")
                    return True
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(0.4)
        return False

    async def request(self, method: str, params: Optional[Dict] = None,
                      timeout: float = 20.0) -> Any:
        try:
            reply = await self._post("request",
                                     {"method": method, "params": params or {},
                                      "timeout": float(timeout)},
                                     timeout=float(timeout) + 20)
        except RuntimeError:
            self.connected.clear()
            raise
        return reply.get("result")

    async def pump_events(self) -> int:
        """拉增量事件（network / console 采集靠它），并按游标推进，不重复消费。"""
        try:
            reply = await self._post("events", {"since": self._cursor}, timeout=20)
        except Exception:  # noqa: BLE001
            return 0
        fresh = reply.get("events") or []
        for event in fresh:
            self.seq += 1
            self.events.append(event)
            for sink in list(self.sinks):
                try:
                    sink(event)
                except Exception:  # noqa: BLE001
                    continue
        self._cursor = max(self._cursor, int(reply.get("cursor") or 0))
        return len(fresh)

    async def close(self) -> None:
        self.connected.clear()


def pid_alive(pid: int) -> bool:
    """进程是否还活着（公告文件过期时靠它判断，别对着死进程等 1.5 秒）。

    Windows 上不能用 os.kill(pid, 0)：那会走 TerminateProcess 直接把进程杀掉。
    """
    pid = int(pid or 0)
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes

    synchronize = 0x00100000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(synchronize, False, pid)
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT = 还在跑
    finally:
        kernel32.CloseHandle(handle)


def attach_remote(log=None) -> Optional[RemoteChannel]:
    """按公告文件接入已经存在的桥；文件过期/端口不对就当作没有。"""
    payload = read_bridge_file()
    if not payload:
        return None
    if payload.get("pid") and not pid_alive(int(payload["pid"])):
        remove_bridge_file()
        return None
    return RemoteChannel(int(payload["port"]), str(payload["token"]),
                         int(payload.get("pid") or 0), log=log)


async def open_bridge(ports=DEFAULT_PORTS, log=None, token: str = "",
                      rpc=None) -> Tuple[ExtensionChannel, ws_bridge.WSServer, int]:
    """在第一个空闲端口起桥，返回 (通道, 服务, 端口)。"""
    channel = ExtensionChannel(log=log)
    last_error: Optional[Exception] = None
    for port in ports:
        server = ws_bridge.WSServer(int(port), channel.handle, token=token, rpc=rpc)
        try:
            await server.start()
        except OSError as exc:
            last_error = exc
            continue
        return channel, server, server.port
    raise RuntimeError(f"端口都被占用：{ports}（{last_error}）")


def screen_point(box: Dict[str, float], screen: Dict[str, float]) -> Dict[str, float]:
    """iframe 的页面坐标 → 屏幕坐标。窗口边框与标题栏按 outer/inner 差值折算。"""
    x = float(box["x"]) + max(10.0, min(30.0, float(box["w"]) * 0.2))
    y = float(box["y"]) + float(box["h"]) / 2
    border_x = max(0.0, (float(screen.get("ow") or 0) - float(screen.get("iw") or 0)) / 2)
    chrome_y = max(0.0, float(screen.get("oh") or 0) - float(screen.get("ih") or 0))
    return {
        "viewport": {"x": round(x, 1), "y": round(y, 1)},
        "screen": {"x": round(float(screen.get("x") or 0) + border_x + x, 1),
                   "y": round(float(screen.get("y") or 0) + chrome_y + y, 1)},
    }


def find_chrome(explicit: str = "") -> str:
    """按配置 → 环境变量 → 默认路径找 chrome.exe。"""
    import os

    from connectivity import DEFAULT_CHROME

    for path in [explicit, os.environ.get("ARTEX_BROWSER_CHROME_PATH", ""), *DEFAULT_CHROME]:
        if path and os.path.isfile(path):
            return path
    raise RuntimeError("找不到 chrome.exe，可用 ARTEX_BROWSER_CHROME_PATH 指定")


def launch_default_chrome(url: str = "about:blank", chrome: str = "") -> Dict[str, Any]:
    """用**默认 profile** 打开 Chrome：扩展就装在那里，cookie 与登录态也是真的。

    已经是打开状态时，这次调用只是在现有窗口里开一个新标签页——顺带把 MV3 worker 唤醒。
    """
    import subprocess

    path = find_chrome(chrome)
    try:
        subprocess.Popen([path, "--no-first-run", "--no-default-browser-check", url],
                         close_fds=True)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "chrome": path, "reason": f"{type(exc).__name__}: {exc}"}
    return {"ok": True, "chrome": path, "url": url}


async def ensure_browser(channel: "ExtensionChannel", url: str = "about:blank",
                         wait_s: float = 30.0, chrome: str = "", log=None) -> Dict[str, Any]:
    """确保扩展连上：已经连上就直接返回，否则把默认 profile 的 Chrome 拉起来再等。"""
    if await channel.wait_connected(3.0):
        return {"connected": True, "launched": False}
    launched = launch_default_chrome(url, chrome)
    if log:
        log(f"[bridge] 扩展未连上，已尝试拉起 Chrome：{launched}")
    if await channel.wait_connected(wait_s):
        return {"connected": True, "launched": bool(launched.get("ok")), **launched}
    return {"connected": False, "launched": bool(launched.get("ok")), **launched}


def _win32():
    """惰性加载 Win32：非 Windows 上 import 本模块不能炸。"""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                    ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(POINT)]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                ctypes.POINTER(wintypes.DWORD)]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                    wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    return ctypes, wintypes, user32, kernel32, RECT, POINT


def _process_exe(hwnd: int) -> str:
    """窗口属于哪个进程（只要文件名），用来确认不是点到别的应用。"""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if not pid.value:
        return ""
    handle = kernel32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value.rsplit("\\", 1)[-1].lower()
    finally:
        kernel32.CloseHandle(handle)
    return ""


def find_chrome_window(screen: Dict[str, float]) -> Dict[str, Any]:
    """按页面报的窗口位置与尺寸找到那个 Chrome 窗口（同尺寸同位置的窗口极少）。"""
    import os
    if os.name != "nt":
        return {"ok": False, "reason": "仅支持 Windows"}
    ctypes, wintypes, user32, _kernel32, RECT, _POINT = _win32()
    want = {"left": int(round(float(screen.get("x") or 0))),
            "top": int(round(float(screen.get("y") or 0))),
            "w": int(round(float(screen.get("ow") or 0))),
            "h": int(round(float(screen.get("oh") or 0)))}
    matches: List[Dict[str, Any]] = []
    proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        rect = RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        same = (abs(rect.left - want["left"]) <= 2 and abs(rect.top - want["top"]) <= 2
                and abs(width - want["w"]) <= 2 and abs(height - want["h"]) <= 2)
        if same and _process_exe(hwnd) in ("chrome.exe", "msedge.exe"):
            matches.append({"hwnd": int(hwnd), "rect": [rect.left, rect.top, width, height]})
        return True

    user32.EnumWindows(proc_type(callback), 0)
    if not matches:
        return {"ok": False, "reason": "没找到与页面几何一致的 Chrome 窗口", "want": want}
    return {"ok": True, **matches[0], "want": want}


def focus_window(hwnd: int, rounds: int = 3) -> bool:
    """把窗口提到前台。Windows 有前台锁，提不上就点一下标题栏再试。"""
    ctypes, _wintypes, user32, _kernel32, RECT, _POINT = _win32()
    for attempt in range(max(1, rounds)):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.2)
        if user32.GetForegroundWindow() == hwnd:
            return True
        if attempt == 0:
            rect = RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            user32.SetCursorPos(rect.left + 40, rect.top + 12)
            time.sleep(0.05)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            time.sleep(0.05)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.3)
    return user32.GetForegroundWindow() == hwnd


def os_click_viewport(viewport: Dict[str, float], screen: Dict[str, float],
                      restore: bool = True) -> Dict[str, Any]:
    """视口坐标 → 物理屏幕坐标，再发一次真实鼠标点击。

    坑：Chrome 自绘标题栏，`ClientToScreen` 拿到的是「客户区」原点，而标签栏和地址栏
    都画在客户区里面，所以视口还要再往下 `outerHeight - innerHeight`。边框用
    `(outerWidth - innerWidth) / 2` 补；两者都是 CSS px，DPR=1 时等于物理像素。
    """
    import os
    if os.name != "nt":
        return {"ok": False, "reason": "仅支持 Windows"}
    found = find_chrome_window(screen)
    if not found.get("ok"):
        return found
    hwnd = found["hwnd"]
    focused = focus_window(hwnd)
    if not focused:
        # 窗口提不到前台时绝不盲点：那一下会落到用户正在用的程序上。
        return {"ok": False, "hwnd": hwnd,
                "reason": "Chrome 窗口不在前台，放弃原生点击（避免点到别的程序）",
                "window": found.get("rect")}
    ctypes, _wintypes, user32, _kernel32, RECT, POINT = _win32()
    origin = POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return {"ok": False, "reason": "ClientToScreen 失败", "hwnd": hwnd}
    # 客户区原点已经含边框，只有标签栏/地址栏的高度要补。
    ui_height = max(0.0, float(screen.get("oh") or 0) - float(screen.get("ih") or 0))
    x = origin.x + float(viewport["x"])
    y = origin.y + ui_height + float(viewport["y"])
    rect = found.get("rect") or [0, 0, 0, 0]
    inside = (rect[0] <= x <= rect[0] + rect[2]) and (rect[1] <= y <= rect[1] + rect[3])
    if not inside:
        return {"ok": False, "reason": "换算后的点落在窗口外", "hwnd": hwnd,
                "screen": {"x": round(x, 1), "y": round(y, 1)}, "window": rect}
    previous = POINT()
    user32.GetCursorPos(ctypes.byref(previous))
    previous_window = user32.GetForegroundWindow()
    user32.SetCursorPos(int(round(x)), int(round(y)))
    time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.08)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    restored = {"cursor": False, "window": False}
    if restore:
        # 点完立刻把光标和前台窗口还回去，别影响用户正在做的事。
        time.sleep(0.05)
        restored["cursor"] = bool(user32.SetCursorPos(previous.x, previous.y))
        if previous_window and previous_window != hwnd:
            restored["window"] = bool(user32.SetForegroundWindow(previous_window))
    return {"ok": True, "mode": "os", "hwnd": hwnd, "focused": focused,
            "screen": {"x": round(x, 1), "y": round(y, 1)},
            "client_origin": {"x": origin.x, "y": origin.y},
            "window": rect, "restored": restored}
