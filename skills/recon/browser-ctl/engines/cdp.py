# -*- coding: utf-8 -*-
"""cdp 引擎：零依赖（标准库）CDP 驱动真实 Chrome，不装扩展、不装 Playwright。

与另外两个浏览器引擎的分工：
- `extension`：用户日常 Chrome + 扩展桥，画像最真，但要在浏览器里装扩展；
- `chrome`：DrissionPage 自启（第三方依赖），空 profile；
- `cdp`（本文件）：标准库手写 WebSocket + CDP，自启真实 Chrome（专用 profile），
  只发 `Runtime.evaluate`、从不 `Runtime.enable`，避开 console 序列化泄漏。

挑战处理直接复用 `challenge.py`：它只依赖 `tab.run_cdp` / `tab.run_js`，
本文件用一个轻量 Tab 适配器把这两个方法接到 CDP 会话上。
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional

import challenge as ch
from config import load_config, resolve_dir
from engines import cdp_client as C
from engines.common import clip, evidence_name, normalize_url, write_json

NAME = "cdp"

_LOCK = threading.RLock()
_STATE: Dict[str, Any] = {
    "proc": None, "ws": None, "cdp": None, "port": 0, "profile": "",
    "sessions": {}, "urls": {}, "titles": {}, "launched_at": 0.0,
}


def _cfg() -> Dict[str, Any]:
    return load_config()


def _dirs() -> Dict[str, str]:
    cfg = _cfg()
    return {
        "evidence": resolve_dir(cfg, "evidence_dir", "evidence"),
        "screenshots": resolve_dir(cfg, "screenshot_dir", "screenshots"),
        "states": resolve_dir(cfg, "storage_state_dir", "storage_state"),
    }


def _profile() -> str:
    cfg = _cfg()
    path = str(cfg.get("cdp_profile_dir") or cfg.get("profile_dir") or "").strip()
    if not path:
        path = os.path.join(tempfile.gettempdir(), "artex-cdp-profile")
    os.makedirs(path, exist_ok=True)
    return path


class Tab:
    """把 challenge.py / 本引擎需要的 tab 接口接到一条 CDP 会话上。"""

    def __init__(self, target_id: str, session: str):
        self.target_id = target_id
        self.session = session
        self.tab_id = target_id

    # challenge.py 只用这两个
    def run_cdp(self, method: str, **kwargs) -> Dict[str, Any]:
        return _cdp().call(method, kwargs, session=self.session)

    def run_js(self, script: str, as_expr: bool = False) -> Any:
        expr = script if as_expr else f"(function(){{{script}}})()"
        return _cdp().eval(expr, self.session)

    @property
    def url(self) -> str:
        return _STATE["urls"].get(self.target_id, "")

    @property
    def title(self) -> str:
        return _STATE["titles"].get(self.target_id, "")

    def refresh(self) -> None:
        try:
            _STATE["urls"][self.target_id] = _cdp().eval("location.href", self.session) or self.url
            _STATE["titles"][self.target_id] = _cdp().eval("document.title", self.session) or self.title
        except Exception:  # noqa: BLE001
            pass


def _cdp() -> C.CDP:
    cdp = _STATE.get("cdp")
    if cdp is None:
        raise RuntimeError("cdp 引擎未启动：先调 browser_open_browser 或 browser_navigate")
    return cdp


def _ensure() -> C.CDP:
    with _LOCK:
        if _STATE.get("cdp") is not None and _STATE.get("proc") and _STATE["proc"].poll() is None:
            return _STATE["cdp"]
        cfg = _cfg()
        chrome = str(cfg.get("chrome_path") or "").strip() or C.find_chrome()
        profile = _profile()
        proxy = str(cfg.get("cdp_proxy") or cfg.get("proxy") or "").strip()
        headless = bool(cfg.get("cdp_headless", False))
        proc, port, path = C.launch_chrome(chrome, profile, proxy=proxy, headless=headless)
        ws = C.WS("127.0.0.1", port, path)
        cdp = C.CDP(ws)
        _STATE.update({"proc": proc, "ws": ws, "cdp": cdp, "port": port,
                       "profile": profile, "launched_at": time.time(),
                       "sessions": {}, "urls": {}, "titles": {}})
        return cdp


def _targets() -> List[Dict[str, Any]]:
    try:
        infos = _cdp().call("Target.getTargets").get("targetInfos") or []
    except Exception:  # noqa: BLE001
        return []
    return [t for t in infos if t.get("type") == "page"]


def _attach(target_id: str) -> str:
    sessions = _STATE["sessions"]
    if target_id in sessions:
        return sessions[target_id]
    session = _cdp().call("Target.attachToTarget",
                          {"targetId": target_id, "flatten": True})["sessionId"]
    _cdp().call("Page.enable", session=session)
    # 新建的 target 默认在后台（visibility=hidden，rAF 被节流）：拉到前台并开焦点仿真。
    # 这是自己的专用 Chrome 窗口，不会打扰用户的日常浏览器。
    try:
        _cdp().call("Page.bringToFront", session=session)
        _cdp().call("Emulation.setFocusEmulationEnabled", {"enabled": True}, session=session)
        _cdp().call("Page.setWebLifecycleState", {"state": "active"}, session=session)
    except Exception:  # noqa: BLE001
        pass
    sessions[target_id] = session
    return session


def _tab(tab_id: str = "") -> Tab:
    _ensure()
    pages = _targets()
    if tab_id:
        for page in pages:
            if page.get("targetId") == tab_id:
                return Tab(tab_id, _attach(tab_id))
        raise ValueError(f"找不到标签页 {tab_id}")
    if not pages:
        for _ in range(20):  # 等 Chrome 把初始 tab 报上来，别急着新建
            time.sleep(0.15)
            pages = _targets()
            if pages:
                break
    if not pages:
        created = _cdp().call("Target.createTarget", {"url": "about:blank"})
        target_id = created["targetId"]
        _STATE["current"] = target_id
        return Tab(target_id, _attach(target_id))
    # 没有显式 tab_id 时沿用上一次操作的标签页：Target.getTargets 的顺序不保证稳定，
    # 直接取 pages[0] 会在多标签时把 click 打到 about:blank 上（ref 找不到）。
    current = _STATE.get("current")
    for page in pages:
        if page.get("targetId") == current:
            return Tab(current, _attach(current))
    page = pages[0]
    _STATE["current"] = page["targetId"]
    return Tab(page["targetId"], _attach(page["targetId"]))


def _snapshot_js(max_nodes: int) -> str:
    return """
(() => {
  const limit = %d;
  const sel = 'a,button,input,select,textarea,[role=button],[role=link],[onclick],[contenteditable=true]';
  const all = [...document.querySelectorAll(sel)];
  const vis = all.filter((n) => {
    const r = n.getBoundingClientRect();
    const s = getComputedStyle(n);
    return r.width >= 2 && r.height >= 2 && s.visibility !== 'hidden' && s.display !== 'none';
  }).slice(0, limit);
  vis.forEach((n, i) => n.setAttribute('data-artex-ref', 'r' + i));
  const lines = vis.map((n, i) => {
    const tag = n.tagName.toLowerCase();
    const type = n.getAttribute('type') || '';
    const name = (n.innerText || n.value || n.getAttribute('aria-label') || n.getAttribute('placeholder') || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
    return `[r${i}] <${tag}${type ? ' type=' + type : ''}> ${name}`;
  });
  const body = (document.body && document.body.innerText || '').replace(/\\n{3,}/g, '\\n\\n').slice(0, 4000);
  return {refs: lines.join('\\n'), count: vis.length, text: body, url: location.href, title: document.title};
})()
""" % max(1, int(max_nodes))


def _rect_js(ref: str) -> str:
    return """
(() => {
  const el = document.querySelector('[data-artex-ref="%s"]');
  if (!el) return null;
  el.scrollIntoView({block: 'center', inline: 'center'});
  const r = el.getBoundingClientRect();
  return {x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height};
})()
""" % ref.replace('"', "")


def _mouse(tab: Tab, x: float, y: float, button: str = "left", double: bool = False) -> None:
    tab.run_cdp("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y, button="none")
    time.sleep(0.03)
    tab.run_cdp("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y,
                button=button, buttons=1, clickCount=1)
    time.sleep(0.05)
    tab.run_cdp("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y,
                button=button, buttons=0, clickCount=1)
    if double:
        time.sleep(0.05)
        tab.run_cdp("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y,
                    button=button, buttons=1, clickCount=2)
        tab.run_cdp("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y,
                    button=button, buttons=0, clickCount=2)


# ---------------------------------------------------------------- 引擎接口

def status(probe: bool = False) -> Dict[str, Any]:
    cfg = _cfg()
    out: Dict[str, Any] = {
        "engine": "cdp",
        "connected": _STATE.get("cdp") is not None,
        "port": _STATE.get("port", 0),
        "profile": _STATE.get("profile", ""),
        "profile_dir": _profile(),
        "headless": bool(cfg.get("cdp_headless", False)),
        "chrome": str(cfg.get("chrome_path") or ""),
        "tabs": [],
        "note": "零依赖 CDP：只发 Runtime.evaluate，不发 Runtime.enable",
    }
    if _STATE.get("cdp") is not None:
        try:
            out["tabs"] = [{"id": t.get("targetId"), "url": t.get("url"), "title": t.get("title")}
                           for t in _targets()]
            out["connected"] = True
        except Exception as exc:  # noqa: BLE001
            out["connected"] = False
            out["error"] = str(exc)[:200]
    return out


def open_browser(url: str = "", snapshot: bool = True) -> Dict[str, Any]:
    _ensure()
    tab = _tab()
    if url:
        return navigate(url=url, tab_id=tab.tab_id, snapshot=snapshot)
    return {"ok": True, **status(), "tab_id": tab.tab_id}


def close() -> Dict[str, Any]:
    with _LOCK:
        proc = _STATE.get("proc")
        ws = _STATE.get("ws")
        if ws is not None:
            try:
                ws.close()
            except Exception:  # noqa: BLE001
                pass
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass
        _STATE.update({"proc": None, "ws": None, "cdp": None, "port": 0,
                       "sessions": {}, "urls": {}, "titles": {}})
    return {"ok": True, "closed": True}


def restart() -> Dict[str, Any]:
    close()
    return open_browser()


def _auto_pass(tab: Tab, state: Dict[str, Any]) -> Dict[str, Any]:
    """导航后自动处理挑战：可见就点，soft 就等 token，最多 challenge_auto_pass_s 秒。"""
    budget = float(_cfg().get("challenge_auto_pass_s", 25) or 25)
    deadline = time.time() + budget
    clicked = False
    while time.time() < deadline:
        if not state.get("detected") or state.get("token_present"):
            break
        if state.get("grade") == "interactive" or state.get("cf_visible"):
            try:
                clicked = bool(ch.click_turnstile(tab).get("ok")) or clicked
            except Exception:  # noqa: BLE001
                pass
        time.sleep(1.2)
        try:
            state = ch.detect(tab)
        except Exception:  # noqa: BLE001
            break
    state = dict(state)
    state["auto_passed"] = (not state.get("detected")) or bool(state.get("token_present"))
    state["auto_clicked"] = clicked
    return state


def navigate(url: str, tab_id: str = "", snapshot: bool = True, capture: bool = True,
             wait_idle: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id)
    _STATE["current"] = tab.target_id
    target = normalize_url(url)
    tab.run_cdp("Page.navigate", url=target)
    deadline = time.time() + float(_cfg().get("timeout_page_load", 30) or 30)
    while time.time() < deadline:
        time.sleep(0.3)
        try:
            if tab.run_js("document.readyState", as_expr=True) == "complete":
                break
        except Exception:  # noqa: BLE001
            pass
    tab.refresh()
    state = ch.settle(tab, timeout_s=float(_cfg().get("challenge_settle_s", 8) or 8))
    if state.get("detected"):
        state = _auto_pass(tab, state)   # 导航即自动过挑战，不用 agent 再手动 click
    out: Dict[str, Any] = {"url": tab.url, "title": tab.title, "tab_id": tab.tab_id,
                           "challenge": state, "render": ch.render_health(tab)}
    if snapshot:
        out["snapshot"] = snapshot_text(tab_id=tab.tab_id)
    return out


def refresh(tab_id: str = "", snapshot: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id)
    tab.run_cdp("Page.reload", ignoreCache=False)
    time.sleep(0.5)
    tab.refresh()
    out = {"url": tab.url, "title": tab.title, "tab_id": tab.tab_id}
    if snapshot:
        out["snapshot"] = snapshot_text(tab_id=tab.tab_id)
    return out


def back(tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    tab.run_js("history.back()", as_expr=True)
    time.sleep(0.6)
    tab.refresh()
    return {"url": tab.url, "title": tab.title, "tab_id": tab.tab_id}


def snapshot_text(tab_id: str = "", max_nodes: int = 0, include_hidden: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id)
    limit = int(max_nodes) if max_nodes else int(_cfg().get("snapshot_max_nodes", 400) or 400)
    data = tab.run_js(_snapshot_js(limit), as_expr=True) or {}
    return {"text": data.get("refs", ""), "count": data.get("count", 0),
            "url": data.get("url", tab.url), "title": data.get("title", tab.title),
            "tab_id": tab.tab_id}


def snapshot(tab_id: str = "", max_nodes: int = 0, include_hidden: bool = False) -> Dict[str, Any]:
    return snapshot_text(tab_id=tab_id, max_nodes=max_nodes, include_hidden=include_hidden)


def page_text(tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    text = tab.run_js("document.body ? document.body.innerText : ''", as_expr=True) or ""
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False, default=str)
    limit = int(_cfg().get("capture_body_limit", 1000000) or 1000000)
    body, truncated = clip(text, limit)
    return {"url": tab.url, "title": tab.title, "chars": len(text), "text": body,
            "truncated": truncated}


def html(tab_id: str = "", selector: str = "", as_text: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id)
    expr = (f"(document.querySelector({json.dumps(selector)}) || {{}}).outerHTML || ''"
            if selector else "document.documentElement.outerHTML")
    value = tab.run_js(expr, as_expr=True) or ""
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, default=str)
    limit = int(_cfg().get("capture_body_limit", 1000000) or 1000000)
    body, truncated = clip(value, limit)
    return {"url": tab.url, "chars": len(value), "html": body, "truncated": truncated}


def evaluate(function: str = "", tab_id: str = "", args: Optional[List[Any]] = None,
             as_expr: bool = False) -> Dict[str, Any]:
    tab = _tab(tab_id)
    body = function or ""
    if args:
        body = f"(() => {{ const args = {json.dumps(args, ensure_ascii=False)}; return (function(){{{body}}})(); }})()"
    elif not as_expr:
        body = f"(function(){{{body}}})()"
    value = tab.run_js(body, as_expr=True)
    return {"url": tab.url, "result": value}


def click(ref: str, tab_id: str = "", by_js: bool = False, double: bool = False,
          button: str = "left", snapshot_after: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id)
    rect = tab.run_js(_rect_js(ref), as_expr=True)
    if not rect:
        raise ValueError(f"找不到 ref={ref}（先 browser_snapshot 取 ref）")
    if by_js:
        tab.run_js(f"document.querySelector('[data-artex-ref=\"{ref}\"]').click()", as_expr=True)
    else:
        _mouse(tab, float(rect["x"]), float(rect["y"]), button=button, double=double)
    time.sleep(0.3)
    tab.refresh()
    out = {"clicked": ref, "url": tab.url, "title": tab.title, "tab_id": tab.tab_id}
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab_id=tab.tab_id)
    return out


def click_at(x: float, y: float, button: str = "left", double: bool = False,
             tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    _mouse(tab, float(x), float(y), button=button, double=double)
    time.sleep(0.3)
    tab.refresh()
    return {"clicked_at": [x, y], "url": tab.url, "title": tab.title, "tab_id": tab.tab_id}


def fill(ref: str, text: str = "", tab_id: str = "", clear: bool = True, submit: bool = False,
         slowly: bool = False, snapshot_after: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id)
    rect = tab.run_js(_rect_js(ref), as_expr=True)
    if not rect:
        raise ValueError(f"找不到 ref={ref}（先 browser_snapshot 取 ref）")
    _mouse(tab, float(rect["x"]), float(rect["y"]))
    if clear:
        tab.run_js(f"""(() => {{
          const el = document.querySelector('[data-artex-ref="{ref}"]');
          if (el) {{ el.focus(); el.select && el.select(); el.value = ''; }}
        }})()""", as_expr=True)
    if slowly:
        for char in str(text):
            tab.run_cdp("Input.insertText", text=char)
            time.sleep(0.02)
    else:
        tab.run_cdp("Input.insertText", text=str(text))
    if submit:
        tab.run_cdp("Input.dispatchKeyEvent", type="rawKeyDown", key="Enter", code="Enter",
                    windowsVirtualKeyCode=13, nativeVirtualKeyCode=13)
        tab.run_cdp("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter",
                    windowsVirtualKeyCode=13, nativeVirtualKeyCode=13)
    time.sleep(0.2)
    value_len = tab.run_js(
        f"""(() => {{ const el = document.querySelector('[data-artex-ref="{ref}"]'); return el ? String(el.value || '').length : -1; }})()""",
        as_expr=True)
    out = {"filled": ref, "value_len": value_len, "verified": value_len == len(str(text)),
           "url": tab.url, "tab_id": tab.tab_id}
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab_id=tab.tab_id)
    return out


def press(key: str, ref: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    if ref:
        rect = tab.run_js(_rect_js(ref), as_expr=True)
        if rect:
            _mouse(tab, float(rect["x"]), float(rect["y"]))
    tab.run_cdp("Input.dispatchKeyEvent", type="rawKeyDown", key=key)
    tab.run_cdp("Input.dispatchKeyEvent", type="keyUp", key=key)
    return {"pressed": key, "url": tab.url, "tab_id": tab.tab_id}


def hover(ref: str, tab_id: str = "", snapshot_after: bool = True) -> Dict[str, Any]:
    tab = _tab(tab_id)
    rect = tab.run_js(_rect_js(ref), as_expr=True)
    if not rect:
        raise ValueError(f"找不到 ref={ref}")
    tab.run_cdp("Input.dispatchMouseEvent", type="mouseMoved",
                x=float(rect["x"]), y=float(rect["y"]), button="none")
    out = {"hovered": ref, "url": tab.url, "tab_id": tab.tab_id}
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab_id=tab.tab_id)
    return out


def select_option(ref: str, values: Optional[List[Any]] = None, tab_id: str = "",
                  by: str = "value") -> Dict[str, Any]:
    tab = _tab(tab_id)
    wanted = [str(v) for v in (values or [])]
    expr = f"""(() => {{
      const el = document.querySelector('[data-artex-ref="{ref}"]');
      if (!el) return {{ok: false, reason: 'no element'}};
      const key = {json.dumps('label' if by == 'label' else 'value')};
      const want = {json.dumps(wanted)};
      const opts = [...el.options];
      const hit = opts.filter(o => want.includes(String(o[key])));
      hit.forEach(o => {{ o.selected = true; }});
      el.dispatchEvent(new Event('input', {{bubbles: true}}));
      el.dispatchEvent(new Event('change', {{bubbles: true}}));
      return {{ok: hit.length > 0, selected: hit.map(o => o.value)}};
    }})()"""
    result = tab.run_js(expr, as_expr=True) or {}
    return {"ref": ref, **result, "url": tab.url, "tab_id": tab.tab_id}


def set_checked(ref: str, on: bool = True, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    expr = f"""(() => {{
      const el = document.querySelector('[data-artex-ref="{ref}"]');
      if (!el) return {{ok: false, reason: 'no element'}};
      if (!!el.checked !== {str(bool(on)).lower()}) el.click();
      return {{ok: true, checked: !!el.checked}};
    }})()"""
    result = tab.run_js(expr, as_expr=True) or {}
    return {"ref": ref, **result, "url": tab.url, "tab_id": tab.tab_id}


def find(text: str = "", regex: str = "", tab_id: str = "", flags: str = "i") -> Dict[str, Any]:
    tab = _tab(tab_id)
    if regex:
        expr = f"""(() => {{
          const re = new RegExp({json.dumps(regex)}, {json.dumps(flags)});
          const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          const hits = [];
          while (walker.nextNode() && hits.length < 20) {{
            const t = walker.currentNode.nodeValue || '';
            if (re.test(t)) hits.push(t.trim().slice(0, 120));
          }}
          return hits;
        }})()"""
    else:
        expr = f"""(() => {{
          const needle = {json.dumps(text)};
          const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          const hits = [];
          while (walker.nextNode() && hits.length < 20) {{
            const t = walker.currentNode.nodeValue || '';
            if (t.includes(needle)) hits.push(t.trim().slice(0, 120));
          }}
          return hits;
        }})()"""
    return {"hits": tab.run_js(expr, as_expr=True) or [], "url": tab.url, "tab_id": tab.tab_id}


def wait_for(kind: str = "load", value: str = "", timeout: float = 10, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    deadline = time.time() + max(0.1, float(timeout))
    while time.time() < deadline:
        try:
            if kind == "sleep":
                time.sleep(min(0.5, float(timeout)))
                return {"ok": True, "slept": timeout}
            if kind == "selector":
                if tab.run_js(f"!!document.querySelector({json.dumps(value)})", as_expr=True):
                    return {"ok": True, "matched": value}
            elif kind == "text":
                body = tab.run_js("document.body ? document.body.innerText : ''", as_expr=True) or ""
                if value and value in body:
                    return {"ok": True, "matched": value}
            else:
                if tab.run_js("document.readyState", as_expr=True) == "complete":
                    return {"ok": True, "ready": "complete"}
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.3)
    return {"ok": False, "timeout": timeout, "kind": kind, "value": value}


def tabs(action: str = "list", tab_id: str = "", url: str = "", index: Optional[int] = None,
         activate: bool = False) -> Dict[str, Any]:
    _ensure()
    act = str(action or "list").lower()
    if act == "list":
        pages = _targets()
        return {"count": len(pages),
                "tabs": [{"id": p.get("targetId"), "url": p.get("url"), "title": p.get("title")}
                         for p in pages]}
    if act == "new":
        created = _cdp().call("Target.createTarget", {"url": url or "about:blank",
                                                      "background": not activate})
        target_id = created["targetId"]
        _attach(target_id)
        _STATE["current"] = target_id
        return {"created": target_id, "url": url, "activated": bool(activate)}
    if act in ("close", "switch", "activate"):
        pages = _targets()
        target = tab_id
        if not target and index is not None and 0 <= int(index) < len(pages):
            target = pages[int(index)].get("targetId")
        if not target:
            raise ValueError("close/switch 需要 tab_id 或 index")
        if act == "close":
            _cdp().call("Target.closeTarget", {"targetId": target})
            _STATE["sessions"].pop(target, None)
            return {"closed": target}
        session = _attach(target)
        _cdp().call("Page.bringToFront", session=session)
        return {"activated": target}
    raise ValueError("action 只能是 list / new / close / switch / activate")


def cookies(tab_id: str = "", reveal: bool = False, action: str = "list",
            items: Optional[List[Dict]] = None) -> Dict[str, Any]:
    tab = _tab(tab_id)
    if str(action or "list").lower() in ("set", "import", "apply"):
        done, failed = 0, []
        for item in items or []:
            if not isinstance(item, dict) or not item.get("name"):
                failed.append({"name": "", "error": "缺少 name"})
                continue
            params = {k: item[k] for k in ("name", "value", "domain", "path", "url",
                                           "secure", "httpOnly") if item.get(k) is not None}
            expires = item.get("expires", item.get("expirationDate"))
            if expires is not None:
                try:
                    params["expires"] = float(expires)
                except (TypeError, ValueError):
                    pass
            same = str(item.get("sameSite") or "").lower()
            if same in ("no_restriction", "none"):
                params["sameSite"] = "None"
            elif same in ("lax", "strict"):
                params["sameSite"] = same.capitalize()
            try:
                result = tab.run_cdp("Network.setCookie", **params) or {}
                if result.get("success") is False:
                    failed.append({"name": params.get("name", ""), "error": "success=false"})
                else:
                    done += 1
            except Exception as exc:  # noqa: BLE001
                failed.append({"name": params.get("name", ""), "error": str(exc)[:120]})
        return {"set": done, "failed": failed[:10], "url": tab.url}
    rows = (tab.run_cdp("Network.getCookies", urls=[tab.url]) or {}).get("cookies") or []
    if not reveal:
        rows = [{k: (v[:8] + "…" + v[-6:] if k == "value" and isinstance(v, str) and len(v) > 24 else v)
                 for k, v in row.items()} for row in rows]
    return {"url": tab.url, "count": len(rows), "cookies": rows[:80]}


def screenshot(name: str = "", ref: str = "", full_page: bool = False, as_base64: bool = False,
               tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    params: Dict[str, Any] = {"format": "png"}
    if full_page:
        metrics = tab.run_cdp("Page.getLayoutMetrics") or {}
        size = metrics.get("cssContentSize") or metrics.get("contentSize") or {}
        if size:
            params["clip"] = {"x": 0, "y": 0, "width": size.get("width", 800),
                              "height": size.get("height", 600), "scale": 1}
    data = (tab.run_cdp("Page.captureScreenshot", **params) or {}).get("data") or ""
    if as_base64:
        return {"base64": data, "bytes": len(data) * 3 // 4}
    raw = __import__("base64").b64decode(data) if data else b""
    path = os.path.join(_dirs()["screenshots"], evidence_name(name or "cdp", ".png"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(raw)
    return {"path": path, "bytes": len(raw), "url": tab.url}


def challenge_state(wait_s: int = 0, show: bool = False, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    out: Dict[str, Any] = {"url": tab.url, "title": tab.title, "tab_id": tab.tab_id}
    state = ch.settle(tab, timeout_s=float(_cfg().get("challenge_settle_s", 8) or 8))
    out["challenge"] = state
    out["render"] = ch.render_health(tab)
    if wait_s > 0 and state.get("detected"):
        out["challenge"] = ch.wait_clear(tab, timeout_s=int(wait_s))
    return out


def turnstile(action: str = "detect", wait_s: int = 0, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    act = str(action or "detect").lower()
    out: Dict[str, Any] = {"action": act, "url": tab.url, "title": tab.title, "tab_id": tab.tab_id}
    if act in ("detect", "probe", "state"):
        state = ch.settle(tab, timeout_s=float(_cfg().get("challenge_settle_s", 8) or 8))
        out.update({"challenge": state, "grade": state.get("grade"),
                    "cf": {"count": state.get("cf_count", 0), "visible": state.get("cf_visible"),
                           "frames": state.get("cf_frames") or []},
                    "render": ch.render_health(tab)})
        return out
    if act in ("click", "tap", "click_native", "native"):
        state = ch.settle(tab, timeout_s=float(_cfg().get("challenge_settle_s", 8) or 8))
        if state.get("needs_trigger"):
            # Clerk 占位：表单刚提交，widget 还在挂载，等一拍再判。
            time.sleep(4)
            state = ch.settle(tab, timeout_s=float(_cfg().get("challenge_settle_s", 8) or 8))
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
        out.update({"click": clicked, "challenge": state, "grade": state.get("grade")})
        return out
    if act in ("wait", "solve"):
        timeout = int(wait_s or (_cfg().get("challenge_wait_s", 20) or 20))
        out["challenge"] = ch.wait_clear(tab, timeout_s=timeout)
        return out
    raise ValueError("action 只能是 detect / click / click_native / wait")


def show_window(tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    tab.run_cdp("Page.bringToFront")
    return {"ok": True, "tab_id": tab.tab_id}


def resize(width: int, height: int, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    tab.run_cdp("Emulation.setDeviceMetricsOverride",
                width=int(width), height=int(height), deviceScaleFactor=1, mobile=False)
    return {"width": width, "height": height, "tab_id": tab.tab_id}


def emulate_media(media: str = "screen", features: Optional[List[str]] = None,
                  colorScheme: str = "", reducedMotion: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    items = []
    for feature in features or []:
        if ":" in feature:
            name, value = feature.split(":", 1)
            items.append({"name": name.strip(), "value": value.strip()})
    if colorScheme:
        items.append({"name": "prefers-color-scheme", "value": colorScheme})
    if reducedMotion:
        items.append({"name": "prefers-reduced-motion", "value": reducedMotion})
    tab.run_cdp("Emulation.setEmulatedMedia", media=media, features=items)
    return {"media": media, "features": items, "tab_id": tab.tab_id}


def add_init_js(script: str = "", tab_id: str = "", remove: bool = False) -> Dict[str, Any]:
    if not str(script or "").strip() and not remove:
        raise ValueError("script 不能为空（remove=true 时除外）")
    tab = _tab(tab_id)
    if remove:
        return {"removed": True, "note": "cdp 引擎不跟踪 scriptId，重开标签页即失效"}
    result = tab.run_cdp("Page.addScriptToEvaluateOnNewDocument", source=script or "")
    return {"script_id": result.get("identifier", ""), "tab_id": tab.tab_id}


def set_headers(headers: Dict[str, str], tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    clean = {str(k): str(v) for k, v in (headers or {}).items()}
    tab.run_cdp("Network.setExtraHTTPHeaders", headers=clean)
    return {"set": sorted(clean), "url": tab.url}


def storage_export(name: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    data = tab.run_js("""(() => {
      const out = {local: {}, session: {}};
      try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); out.local[k] = localStorage.getItem(k); } } catch (e) {}
      try { for (let i = 0; i < sessionStorage.length; i++) { const k = sessionStorage.key(i); out.session[k] = sessionStorage.getItem(k); } } catch (e) {}
      return out;
    })()""", as_expr=True) or {}
    cookies_rows = (tab.run_cdp("Network.getCookies", urls=[tab.url]) or {}).get("cookies") or []
    state = {"schema": "artex-browser-storage-state/1", "url": tab.url,
             "cookies": cookies_rows, "localStorage": data.get("local", {}),
             "sessionStorage": data.get("session", {})}
    path = os.path.join(_dirs()["states"], evidence_name(name or "cdp", ".storage_state.json"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(os.path.dirname(path), os.path.basename(path), state)
    return {"path": path, "cookies": len(cookies_rows),
            "localStorage": len(state["localStorage"]), "origin": tab.url}


def storage_apply(path: str = "", name: str = "", tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    target = path
    if not target:
        states = _dirs()["states"]
        candidates = sorted((os.path.join(states, f) for f in os.listdir(states)
                             if f.endswith(".storage_state.json")), reverse=True) if os.path.isdir(states) else []
        target = candidates[0] if candidates else ""
    if not target or not os.path.isfile(target):
        raise RuntimeError(f"找不到 storage_state 文件：{target or '(按 name 未匹配到)'}")
    state = json.loads(open(target, encoding="utf-8").read())
    applied = cookies(tab_id=tab.tab_id, action="set", items=state.get("cookies") or [])
    local = state.get("localStorage") or {}
    if local:
        tab.run_js("(() => { const data = %s; Object.entries(data).forEach(([k, v]) => localStorage.setItem(k, v)); })()"
                   % json.dumps(local, ensure_ascii=False), as_expr=True)
    return {"path": target, "cookies_set": applied.get("set", 0),
            "localStorage": len(local), "url": tab.url}


def requests_list(limit: int = 0, host: str = "", keyword: str = "", status: int = 0,
                  types: Optional[List[str]] = None, static: bool = False, filename: str = "",
                  tab_id: str = "", reveal: bool = False) -> Dict[str, Any]:
    rows = [e for e in _cdp().events if e.get("method") in ("Network.requestWillBeSent",
                                                            "Network.responseReceived")]
    return {"count": 0, "requests": [],
            "note": "cdp 引擎未开启 Network 事件采集（会引入额外 CDP 域）；需要抓包用 engine=extension 或 browser_http_request",
            "events_seen": len(rows)}


def request_detail(index: int = 1, filename: str = "", tab_id: str = "", reveal: bool = False) -> Dict[str, Any]:
    return {"error": "cdp 引擎不支持 request_detail", "hint": "用 engine=extension 或 browser_http_request"}


def capture_start(targets: str = "", res_type: str = "", method: str = "", clear: bool = False,
                  tab_id: str = "") -> Dict[str, Any]:
    return {"ok": False, "error": "cdp 引擎不支持抓包", "hint": "用 engine=extension"}


def capture_clear(tab_id: str = "") -> Dict[str, Any]:
    return {"ok": False, "error": "cdp 引擎不支持抓包", "hint": "用 engine=extension"}


def console_messages(level: str = "", all: bool = False, clear: bool = False,
                     filename: str = "", tab_id: str = "") -> Dict[str, Any]:
    return {"error": "cdp 引擎不读 console（需要 Runtime.enable，会留下可探测痕迹）",
            "hint": "用 engine=extension，或 browser_evaluate 读 window 上的错误收集器"}


def dialog(action: str = "accept", prompt_text: str = "", timeout: float = 0, tab_id: str = "") -> Dict[str, Any]:
    tab = _tab(tab_id)
    tab.run_cdp("Page.handleJavaScriptDialog", accept=(action != "dismiss"),
                promptText=prompt_text or "")
    return {"handled": action, "tab_id": tab.tab_id}


def live_view(action: str = "start", quality: int = 60, max_width: int = 1280,
              tab_id: str = "") -> Dict[str, Any]:
    return {"error": "cdp 引擎不支持 live_view", "hint": "live_view 只在 engine=extension 下可用"}


def upload(paths: Optional[List[str]] = None, ref: str = "", tab_id: str = "") -> Dict[str, Any]:
    return {"error": "cdp 引擎不支持文件上传", "hint": "用 engine=chrome 或 extension"}


def drag(ref: str = "", to_ref: str = "", tab_id: str = "") -> Dict[str, Any]:
    return {"error": "cdp 引擎不支持拖拽", "hint": "用 engine=chrome 或 extension"}


def drop_on(ref: str = "", paths: Optional[List[str]] = None, tab_id: str = "") -> Dict[str, Any]:
    return {"error": "cdp 引擎不支持拖放", "hint": "用 engine=chrome 或 extension"}


def update(**kwargs: Any) -> Dict[str, Any]:
    return {"ok": True, "engine": "cdp", "note": "cdp 引擎无持久状态需要更新"}


def get(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    return status()


def __getattr__(name: str):
    """未实现的方法给明确错误，而不是 AttributeError 把 MCP 调用打崩。"""
    def _missing(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        return {"error": f"cdp 引擎不支持 {name}", "hint": "用 engine=extension 或 engine=chrome"}
    return _missing
