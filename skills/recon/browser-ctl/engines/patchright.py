# -*- coding: utf-8 -*-
"""patchright 引擎：用 Patchright（打过补丁的 Playwright）驱动本机 Chrome。

为什么换掉手搓 CDP：
- Patchright 在协议层修掉了 `Runtime.enable` 序列化泄漏、`navigator.webdriver`、
  `UtilityScript` sourceURL 等自动化痕迹，这些是 Turnstile 判定机器的主要依据；
- 一个 pip 包（38.8MB，自带 node.exe），`channel="chrome"` 直接用系统 Chrome，
  不下载浏览器内核；
- `launch_persistent_context` 一个 profile 一个实例，天然支持多实例。

挑战处理复用 `challenge.py`：用一个 Tab 适配器把 `run_cdp` / `run_js` 接到
Patchright 的 CDP session 与 `page.evaluate` 上。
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
from engines.common import clip, evidence_name, normalize_url, write_json

NAME = "patchright"

_LOCK = threading.RLock()
_STATE: Dict[str, Any] = {
    "pw": None, "ctx": None, "profile": "", "pages": {}, "current": "",
    "cdp": {}, "launched_at": 0.0,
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
    path = str(cfg.get("patchright_profile_dir") or cfg.get("profile_dir") or "").strip()
    if not path:
        path = os.path.join(tempfile.gettempdir(), "artex-patchright-profile")
    os.makedirs(path, exist_ok=True)
    return path


class Tab:
    """challenge.py 需要的 tab 接口：run_cdp / run_js / url / title / tab_id。"""

    def __init__(self, page):
        self.page = page
        self.tab_id = str(id(page))

    def _session(self):
        cached = _STATE["cdp"].get(self.tab_id)
        if cached is None:
            cached = self.page.context.new_cdp_session(self.page)
            _STATE["cdp"][self.tab_id] = cached
        return cached

    def run_cdp(self, method: str, **kwargs) -> Dict[str, Any]:
        return self._session().send(method, kwargs or {})

    def run_js(self, script: str, as_expr: bool = False) -> Any:
        expr = script if as_expr else f"() => {{ {script} }}"
        return self.page.evaluate(expr)

    @property
    def url(self) -> str:
        try:
            return self.page.url
        except Exception:  # noqa: BLE001
            return ""

    @property
    def title(self) -> str:
        try:
            return self.page.title()
        except Exception:  # noqa: BLE001
            return ""

    def refresh(self) -> None:
        pass


def _ensure():
    with _LOCK:
        ctx = _STATE.get("ctx")
        if ctx is not None:
            try:
                _ = ctx.pages
                return ctx
            except Exception:  # noqa: BLE001
                _STATE.update({"ctx": None, "pages": {}, "cdp": {}})
        from patchright.sync_api import sync_playwright

        cfg = _cfg()
        pw = _STATE.get("pw") or sync_playwright().start()
        profile = _profile()
        proxy = str(cfg.get("patchright_proxy") or cfg.get("proxy") or "").strip()
        headless = bool(cfg.get("patchright_headless", False))
        channel = str(cfg.get("patchright_channel") or "chrome").strip() or "chrome"
        kwargs: Dict[str, Any] = {
            "user_data_dir": profile,
            "channel": channel,
            "headless": headless,
            "no_viewport": True,
            "args": ["--disable-blink-features=AutomationControlled",
                     "--no-first-run", "--no-default-browser-check"],
        }
        if proxy:
            kwargs["proxy"] = {"server": proxy}
        ctx = pw.chromium.launch_persistent_context(**kwargs)
        _STATE.update({"pw": pw, "ctx": ctx, "profile": profile,
                       "pages": {}, "cdp": {}, "launched_at": time.time()})
        return ctx


def _page(tab_id: str = ""):
    ctx = _ensure()
    pages = list(ctx.pages)
    if tab_id:
        for page in pages:
            if str(id(page)) == str(tab_id):
                return page
        raise ValueError(f"找不到标签页 {tab_id}")
    current = _STATE.get("current")
    for page in pages:
        if str(id(page)) == current:
            return page
    page = pages[0] if pages else ctx.new_page()
    _STATE["current"] = str(id(page))
    return page


def _tab(tab_id: str = "") -> Tab:
    return Tab(_page(tab_id))


def _snapshot_js(max_nodes: int) -> str:
    return """
() => {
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
  return {refs: lines.join('\\n'), count: vis.length, url: location.href, title: document.title};
}
""" % max(1, int(max_nodes))


def _auto_pass(tab: Tab, state: Dict[str, Any]) -> Dict[str, Any]:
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


# ---------------------------------------------------------------- 引擎接口

def status(probe: bool = False) -> Dict[str, Any]:
    cfg = _cfg()
    out: Dict[str, Any] = {
        "engine": "patchright",
        "connected": _STATE.get("ctx") is not None,
        "profile": _STATE.get("profile", ""),
        "profile_dir": _profile(),
        "channel": str(cfg.get("patchright_channel") or "chrome"),
        "headless": bool(cfg.get("patchright_headless", False)),
        "tabs": [],
        "note": "Patchright：协议层补丁，不发 Runtime.enable 泄漏",
    }
    if _STATE.get("ctx") is not None:
        try:
            out["tabs"] = [{"id": str(id(p)), "url": p.url, "title": p.title()}
                           for p in _STATE["ctx"].pages]
        except Exception as exc:  # noqa: BLE001
            out["connected"] = False
            out["error"] = str(exc)[:200]
    return out


def open_browser(url: str = "", snapshot: bool = True) -> Dict[str, Any]:
    _ensure()
    page = _page()
    if url:
        return navigate(url=url, tab_id=str(id(page)), snapshot=snapshot)
    return {"ok": True, **status(), "tab_id": str(id(page))}


def close() -> Dict[str, Any]:
    with _LOCK:
        ctx = _STATE.get("ctx")
        if ctx is not None:
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass
        pw = _STATE.get("pw")
        if pw is not None:
            try:
                pw.stop()
            except Exception:  # noqa: BLE001
                pass
        _STATE.update({"pw": None, "ctx": None, "pages": {}, "cdp": {}, "current": ""})
    return {"ok": True, "closed": True}


def restart() -> Dict[str, Any]:
    close()
    return open_browser()


def navigate(url: str, tab_id: str = "", snapshot: bool = True, capture: bool = True,
             wait_idle: bool = True) -> Dict[str, Any]:
    page = _page(tab_id)
    _STATE["current"] = str(id(page))
    target = normalize_url(url)
    page.goto(target, wait_until="domcontentloaded",
              timeout=float(_cfg().get("timeout_page_load", 30) or 30) * 1000)
    try:  # SPA 在 domcontentloaded 之后才挂组件，等一拍再快照，否则 refs=0
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(600)
    tab = Tab(page)
    state = ch.settle(tab, timeout_s=float(_cfg().get("challenge_settle_s", 8) or 8))
    if state.get("detected"):
        state = _auto_pass(tab, state)
    out: Dict[str, Any] = {"url": page.url, "title": page.title(), "tab_id": str(id(page)),
                           "challenge": state, "render": ch.render_health(tab)}
    if snapshot:
        out["snapshot"] = snapshot_text(tab_id=str(id(page)))
    return out


def refresh(tab_id: str = "", snapshot: bool = True) -> Dict[str, Any]:
    page = _page(tab_id)
    page.reload(wait_until="domcontentloaded")
    out = {"url": page.url, "title": page.title(), "tab_id": str(id(page))}
    if snapshot:
        out["snapshot"] = snapshot_text(tab_id=str(id(page)))
    return out


def back(tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    page.go_back(wait_until="domcontentloaded")
    return {"url": page.url, "title": page.title(), "tab_id": str(id(page))}


def snapshot_text(tab_id: str = "", max_nodes: int = 0, include_hidden: bool = False) -> Dict[str, Any]:
    page = _page(tab_id)
    limit = int(max_nodes) if max_nodes else int(_cfg().get("snapshot_max_nodes", 400) or 400)
    data = page.evaluate(_snapshot_js(limit)) or {}
    return {"text": data.get("refs", ""), "count": data.get("count", 0),
            "url": data.get("url", page.url), "title": data.get("title", ""),
            "tab_id": str(id(page))}


def snapshot(tab_id: str = "", max_nodes: int = 0, include_hidden: bool = False) -> Dict[str, Any]:
    return snapshot_text(tab_id=tab_id, max_nodes=max_nodes, include_hidden=include_hidden)


def page_text(tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    text = page.inner_text("body") if page.query_selector("body") else ""
    limit = int(_cfg().get("capture_body_limit", 1000000) or 1000000)
    body, truncated = clip(text, limit)
    return {"url": page.url, "title": page.title(), "chars": len(text), "text": body,
            "truncated": truncated}


def html(tab_id: str = "", selector: str = "", as_text: bool = False) -> Dict[str, Any]:
    page = _page(tab_id)
    value = page.inner_html(selector) if selector else page.content()
    limit = int(_cfg().get("capture_body_limit", 1000000) or 1000000)
    body, truncated = clip(value, limit)
    return {"url": page.url, "chars": len(value), "html": body, "truncated": truncated}


def evaluate(function: str = "", tab_id: str = "", args: Optional[List[Any]] = None,
             as_expr: bool = False) -> Dict[str, Any]:
    page = _page(tab_id)
    body = function or ""
    if args:
        body = f"() => {{ const args = {json.dumps(args, ensure_ascii=False)}; return (function(){{{body}}})(); }}"
    elif not as_expr:
        body = f"() => {{ {body} }}"
    return {"url": page.url, "result": page.evaluate(body)}


def click(ref: str, tab_id: str = "", by_js: bool = False, double: bool = False,
          button: str = "left", snapshot_after: bool = True) -> Dict[str, Any]:
    page = _page(tab_id)
    selector = f'[data-artex-ref="{ref}"]'
    if not page.query_selector(selector):
        raise ValueError(f"找不到 ref={ref}（先 browser_snapshot 取 ref）")
    if by_js:
        page.eval_on_selector(selector, "el => el.click()")
    else:
        page.click(selector, button=button, click_count=2 if double else 1, timeout=15000)
    time.sleep(0.3)
    out = {"clicked": ref, "url": page.url, "title": page.title(), "tab_id": str(id(page))}
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab_id=str(id(page)))
    return out


def click_at(x: float, y: float, button: str = "left", double: bool = False,
             tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    page.mouse.click(float(x), float(y), button=button, click_count=2 if double else 1)
    time.sleep(0.3)
    return {"clicked_at": [x, y], "url": page.url, "title": page.title(), "tab_id": str(id(page))}


def fill(ref: str, text: str = "", tab_id: str = "", clear: bool = True, submit: bool = False,
         slowly: bool = False, snapshot_after: bool = True) -> Dict[str, Any]:
    page = _page(tab_id)
    selector = f'[data-artex-ref="{ref}"]'
    if not page.query_selector(selector):
        raise ValueError(f"找不到 ref={ref}（先 browser_snapshot 取 ref）")
    if slowly:
        page.click(selector)
        page.fill(selector, "")
        page.type(selector, str(text), delay=30)
    else:
        page.fill(selector, str(text))
    if submit:
        page.press(selector, "Enter")
    value = page.input_value(selector) if page.query_selector(selector) else ""
    out = {"filled": ref, "value_len": len(value), "verified": value == str(text),
           "url": page.url, "tab_id": str(id(page))}
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab_id=str(id(page)))
    return out


def press(key: str, ref: str = "", tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    if ref:
        page.press(f'[data-artex-ref="{ref}"]', key)
    else:
        page.keyboard.press(key)
    return {"pressed": key, "url": page.url, "tab_id": str(id(page))}


def hover(ref: str, tab_id: str = "", snapshot_after: bool = True) -> Dict[str, Any]:
    page = _page(tab_id)
    page.hover(f'[data-artex-ref="{ref}"]')
    out = {"hovered": ref, "url": page.url, "tab_id": str(id(page))}
    if snapshot_after:
        out["snapshot"] = snapshot_text(tab_id=str(id(page)))
    return out


def select_option(ref: str, values: Optional[List[Any]] = None, tab_id: str = "",
                  by: str = "value") -> Dict[str, Any]:
    page = _page(tab_id)
    selector = f'[data-artex-ref="{ref}"]'
    chosen = page.select_option(selector, label=values if by == "label" else None,
                                value=values if by != "label" else None)
    return {"ref": ref, "selected": chosen, "url": page.url, "tab_id": str(id(page))}


def set_checked(ref: str, on: bool = True, tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    selector = f'[data-artex-ref="{ref}"]'
    page.set_checked(selector, bool(on))
    return {"ref": ref, "checked": page.is_checked(selector), "url": page.url,
            "tab_id": str(id(page))}


def find(text: str = "", regex: str = "", tab_id: str = "", flags: str = "i") -> Dict[str, Any]:
    page = _page(tab_id)
    body = page.inner_text("body") if page.query_selector("body") else ""
    hits: List[str] = []
    if regex:
        import re
        pattern = re.compile(regex, re.I if "i" in flags else 0)
        hits = [line.strip()[:120] for line in body.splitlines() if pattern.search(line)][:20]
    else:
        hits = [line.strip()[:120] for line in body.splitlines() if text and text in line][:20]
    return {"hits": hits, "url": page.url, "tab_id": str(id(page))}


def wait_for(kind: str = "load", value: str = "", timeout: float = 10, tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    try:
        if kind == "sleep":
            time.sleep(float(timeout))
            return {"ok": True, "slept": timeout}
        if kind == "selector":
            page.wait_for_selector(value, timeout=float(timeout) * 1000)
        elif kind == "text":
            page.wait_for_function(
                "t => document.body && document.body.innerText.includes(t)",
                arg=value, timeout=float(timeout) * 1000)
        else:
            page.wait_for_load_state("load", timeout=float(timeout) * 1000)
        return {"ok": True, "kind": kind, "value": value}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "kind": kind, "value": value, "error": str(exc)[:160]}


def tabs(action: str = "list", tab_id: str = "", url: str = "", index: Optional[int] = None,
         activate: bool = False) -> Dict[str, Any]:
    ctx = _ensure()
    act = str(action or "list").lower()
    if act == "list":
        pages = list(ctx.pages)
        return {"count": len(pages),
                "tabs": [{"id": str(id(p)), "url": p.url, "title": p.title()} for p in pages]}
    if act == "new":
        page = ctx.new_page()
        if url:
            page.goto(url, wait_until="domcontentloaded")
        _STATE["current"] = str(id(page))
        return {"created": str(id(page)), "url": page.url, "activated": bool(activate)}
    pages = list(ctx.pages)
    target = None
    if tab_id:
        target = next((p for p in pages if str(id(p)) == str(tab_id)), None)
    elif index is not None and 0 <= int(index) < len(pages):
        target = pages[int(index)]
    if target is None:
        raise ValueError("close/switch 需要 tab_id 或 index")
    if act == "close":
        target.close()
        return {"closed": str(id(target))}
    target.bring_to_front()
    _STATE["current"] = str(id(target))
    return {"activated": str(id(target))}


def cookies(tab_id: str = "", reveal: bool = False, action: str = "list",
            items: Optional[List[Dict]] = None) -> Dict[str, Any]:
    ctx = _ensure()
    if str(action or "list").lower() in ("set", "import", "apply"):
        clean = []
        for item in items or []:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            row = {k: item[k] for k in ("name", "value", "domain", "path", "secure",
                                        "httpOnly", "sameSite", "expires") if item.get(k) is not None}
            if "expires" not in row and item.get("expirationDate") is not None:
                row["expires"] = float(item["expirationDate"])
            same = str(row.get("sameSite") or "").lower()
            if same in ("no_restriction", "none"):
                row["sameSite"] = "None"
            elif same in ("lax", "strict"):
                row["sameSite"] = same.capitalize()
            clean.append(row)
        ctx.add_cookies(clean)
        return {"set": len(clean), "failed": [], "url": _page(tab_id).url}
    rows = ctx.cookies()
    if not reveal:
        rows = [{k: (v[:8] + "…" + v[-6:] if k == "value" and isinstance(v, str) and len(v) > 24 else v)
                 for k, v in row.items()} for row in rows]
    return {"url": _page(tab_id).url, "count": len(rows), "cookies": rows[:80]}


def screenshot(name: str = "", ref: str = "", full_page: bool = False, as_base64: bool = False,
               tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    if as_base64:
        import base64
        data = page.screenshot(full_page=full_page)
        return {"base64": base64.b64encode(data).decode(), "bytes": len(data)}
    path = os.path.join(_dirs()["screenshots"], evidence_name(name or "patchright", ".png"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    page.screenshot(path=path, full_page=full_page)
    return {"path": path, "bytes": os.path.getsize(path), "url": page.url}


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
            time.sleep(4)
            state = ch.settle(tab, timeout_s=float(_cfg().get("challenge_settle_s", 8) or 8))
        clicked: Dict[str, Any] = {}
        for _ in range(4):
            clicked = (ch.native_click_turnstile(tab) if act in ("click_native", "native")
                       else ch.click_turnstile(tab))
            if clicked.get("ok"):
                break
            time.sleep(2.5)
        if wait_s > 0:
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
    page = _page(tab_id)
    page.bring_to_front()
    return {"ok": True, "tab_id": str(id(page))}


def resize(width: int, height: int, tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    page.set_viewport_size({"width": int(width), "height": int(height)})
    return {"width": width, "height": height, "tab_id": str(id(page))}


def emulate_media(media: str = "screen", features: Optional[List[str]] = None,
                  colorScheme: str = "", reducedMotion: str = "", tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    page.emulate_media(media=media, color_scheme=colorScheme or None,
                       reduced_motion=reducedMotion or None)
    return {"media": media, "tab_id": str(id(page))}


def add_init_js(script: str = "", tab_id: str = "", remove: bool = False) -> Dict[str, Any]:
    if not str(script or "").strip() and not remove:
        raise ValueError("script 不能为空（remove=true 时除外）")
    page = _page(tab_id)
    page.add_init_script(script)
    return {"added": True, "tab_id": str(id(page))}


def set_headers(headers: Dict[str, str], tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    clean = {str(k): str(v) for k, v in (headers or {}).items()}
    page.set_extra_http_headers(clean)
    return {"set": sorted(clean), "url": page.url}


def storage_export(name: str = "", tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    data = page.evaluate("""() => {
      const out = {local: {}, session: {}};
      try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); out.local[k] = localStorage.getItem(k); } } catch (e) {}
      try { for (let i = 0; i < sessionStorage.length; i++) { const k = sessionStorage.key(i); out.session[k] = sessionStorage.getItem(k); } } catch (e) {}
      return out;
    }""")
    state = {"schema": "artex-browser-storage-state/1", "url": page.url,
             "cookies": _ensure().cookies(), "localStorage": data.get("local", {}),
             "sessionStorage": data.get("session", {})}
    path = os.path.join(_dirs()["states"], evidence_name(name or "patchright", ".storage_state.json"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(os.path.dirname(path), os.path.basename(path), state)
    return {"path": path, "cookies": len(state["cookies"]),
            "localStorage": len(state["localStorage"]), "origin": page.url}


def storage_apply(path: str = "", name: str = "", tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    target = path
    if not target:
        states = _dirs()["states"]
        candidates = sorted((os.path.join(states, f) for f in os.listdir(states)
                             if f.endswith(".storage_state.json")), reverse=True) if os.path.isdir(states) else []
        target = candidates[0] if candidates else ""
    if not target or not os.path.isfile(target):
        raise RuntimeError(f"找不到 storage_state 文件：{target or '(按 name 未匹配到)'}")
    state = json.loads(open(target, encoding="utf-8").read())
    applied = cookies(tab_id=str(id(page)), action="set", items=state.get("cookies") or [])
    local = state.get("localStorage") or {}
    if local:
        page.evaluate("data => { Object.entries(data).forEach(([k, v]) => localStorage.setItem(k, v)); }", local)
    return {"path": target, "cookies_set": applied.get("set", 0),
            "localStorage": len(local), "url": page.url}


def requests_list(limit: int = 0, host: str = "", keyword: str = "", status: int = 0,
                  types: Optional[List[str]] = None, static: bool = False, filename: str = "",
                  tab_id: str = "", reveal: bool = False) -> Dict[str, Any]:
    return {"count": 0, "requests": [],
            "note": "patchright 引擎未开请求采集；抓包用 engine=extension 或 browser_http_request"}


def request_detail(index: int = 1, filename: str = "", tab_id: str = "", reveal: bool = False) -> Dict[str, Any]:
    return {"error": "patchright 引擎不支持 request_detail", "hint": "用 engine=extension 或 browser_http_request"}


def capture_start(targets: str = "", res_type: str = "", method: str = "", clear: bool = False,
                  tab_id: str = "") -> Dict[str, Any]:
    return {"ok": False, "error": "patchright 引擎不支持抓包", "hint": "用 engine=extension"}


def capture_clear(tab_id: str = "") -> Dict[str, Any]:
    return {"ok": False, "error": "patchright 引擎不支持抓包", "hint": "用 engine=extension"}


def console_messages(level: str = "", all: bool = False, clear: bool = False,
                     filename: str = "", tab_id: str = "") -> Dict[str, Any]:
    return {"error": "patchright 引擎不读 console", "hint": "用 engine=extension，或 browser_evaluate 读错误收集器"}


def dialog(action: str = "accept", prompt_text: str = "", timeout: float = 0, tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    page.once("dialog", lambda d: d.accept(prompt_text) if action != "dismiss" else d.dismiss())
    return {"armed": action, "tab_id": str(id(page))}


def live_view(action: str = "start", quality: int = 60, max_width: int = 1280,
              tab_id: str = "") -> Dict[str, Any]:
    return {"error": "patchright 引擎不支持 live_view", "hint": "live_view 只在 engine=extension 下可用"}


def upload(paths: Optional[List[str]] = None, ref: str = "", tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    page.set_input_files(f'[data-artex-ref="{ref}"]', paths or [])
    return {"uploaded": paths, "tab_id": str(id(page))}


def drag(ref: str = "", to_ref: str = "", tab_id: str = "") -> Dict[str, Any]:
    page = _page(tab_id)
    page.drag_and_drop(f'[data-artex-ref="{ref}"]', f'[data-artex-ref="{to_ref}"]')
    return {"dragged": ref, "to": to_ref, "tab_id": str(id(page))}


def drop_on(ref: str = "", paths: Optional[List[str]] = None, tab_id: str = "") -> Dict[str, Any]:
    return upload(paths=paths, ref=ref, tab_id=tab_id)


def update(**kwargs: Any) -> Dict[str, Any]:
    return {"ok": True, "engine": "patchright"}


def get(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    return status()


def __getattr__(name: str):
    def _missing(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        return {"error": f"patchright 引擎不支持 {name}", "hint": "用 engine=extension 或 engine=chrome"}
    return _missing
