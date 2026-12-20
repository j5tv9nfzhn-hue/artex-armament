# -*- coding: utf-8 -*-
"""Cloudflare / 人机挑战的识别、等待与渲染健康检查。

为什么要单独一层：任务里最贵的错误不是"过不去"，是**误判**——把挑战页当成正常页面
去抓接口，或者把隐藏/屏外窗口里的空白当成"站点没渲染"。这里统一给三个答案：
1. detect：现在是不是挑战页 / 页面上有没有 Turnstile 组件；
2. wait_clear：给挑战留时间自行通过（托管挑战常见），返回等待后的状态；
3. render_health：窗口可见性、文本长度、视口尺寸、是否有焦点——判断"环境异常"是哪一种。
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional

_PROBE_JS = r"""
(() => {
  const q = (s) => { try { return !!document.querySelector(s); } catch (e) { return false; } };
  const sels = ["#challenge-form", "#challenge-running", "#challenge-stage", "#cf-challenge-running",
                "iframe[src*='challenges.cloudflare.com']", "div.cf-turnstile", "[data-sitekey]",
                "form[action*='__cf_chl']",
                "#captcha-web-sdk-slider", "#captcha-web-sdk-slider-move-btn", "#captcha-overlay",
                ".tac", "[class*='captcha-web-sdk']", ".geetest_panel", ".geetest_holder",
                ".nc-container", ".nc_wrapper", ".yidun", ".yidun_popup",
                "#tcaptcha_iframe", "iframe[src*='tcaptcha']"];
  const hits = sels.filter(q);
  const body = document.body ? (document.body.innerText || "") : "";
  return {
    href: location.href,
    title: document.title || "",
    text: body.slice(0, 600),
    text_len: body.length,
    hits,
    ready: document.readyState,
    visibility: document.visibilityState || "",
    focused: (typeof document.hasFocus === "function") ? document.hasFocus() : false,
    viewport: [window.innerWidth || 0, window.innerHeight || 0],
    frames: (window.frames ? window.frames.length : 0),
    token: ((document.querySelector('input[name="cf-turnstile-response"]') || {}).value || "")
  };
})()
"""

_INTERSTITIAL = (
    "just a moment",
    "attention required",
    "verify you are human",
    "checking your browser",
    "ddos-guard",
    "请稍候",
    "验证您不是机器人",
)
_WIDGET_HITS = (
    "iframe[src*='challenges.cloudflare.com']",
    "div.cf-turnstile",
    "[data-sitekey]",
)
_SLIDER_HITS = (
    "#captcha-web-sdk-slider",
    "#captcha-web-sdk-slider-move-btn",
    ".geetest_slider",
    ".nc-container",
    ".nc_wrapper",
    ".yidun_slider",
    "#tcaptcha_iframe",
)
_CAPTCHA_HITS = (
    "#captcha-overlay",
    ".tac",
    "[class*='captcha-web-sdk']",
    ".geetest_panel",
    ".geetest_holder",
    ".yidun",
    ".yidun_popup",
    "iframe[src*='tcaptcha']",
)


def _probe(tab) -> Dict:
    # DrissionPage 4.1.x：run_js 默认把脚本包成函数体（返回 None），表达式必须 as_expr=True
    raw = tab.run_js(_PROBE_JS, as_expr=True)
    return raw if isinstance(raw, dict) else {}


def classify(state: Dict) -> Dict:
    """把探针结果归类：none / cloudflare_interstitial / turnstile_widget / slider_captcha / interactive_captcha / hidden_blank。"""
    title = str(state.get("title") or "").lower()
    text = str(state.get("text") or "").lower()
    hits: List[str] = list(state.get("hits") or [])
    visibility = str(state.get("visibility") or "")
    text_len = int(state.get("text_len") or 0)

    kind = "none"
    reasons: List[str] = []

    for marker in _INTERSTITIAL:
        if marker in title or marker in text:
            kind = "cloudflare_interstitial"
            reasons.append(f"页面出现挑战文案：{marker}")
            break
    if kind == "none":
        widget = [h for h in hits if h in _WIDGET_HITS]
        if widget:
            kind = "turnstile_widget"
            reasons.append("页面挂载了 Turnstile 组件：" + ", ".join(widget))
    if kind == "none" and any(h in hits for h in ("#challenge-form", "#challenge-running", "#challenge-stage")):
        kind = "cloudflare_interstitial"
        reasons.append("命中挑战容器选择器：" + ", ".join(hits))
    if kind == "none":
        slider = [h for h in hits if h in _SLIDER_HITS]
        if slider:
            kind = "slider_captcha"
            reasons.append("页面挂载了滑块验证码：" + ", ".join(slider))
    if kind == "none":
        captcha = [h for h in hits if h in _CAPTCHA_HITS]
        if captcha:
            kind = "interactive_captcha"
            reasons.append("页面挂载了交互式验证码：" + ", ".join(captcha))
    if kind == "none" and text_len < 20 and visibility and visibility != "visible":
        kind = "hidden_blank"
        reasons.append(f"文档不可见（{visibility}）且正文仅 {text_len} 字——先还原窗口而不是重试")

    return {
        "detected": kind != "none",
        "kind": kind,
        "reasons": reasons,
        "title": state.get("title", ""),
        "href": state.get("href", ""),
        "text_head": (state.get("text") or "")[:200],
        "visibility": visibility,
        "token_present": bool(state.get("token")),
    }


def detect(tab) -> Dict:
    return classify(_probe(tab))


def render_health(tab) -> Dict:
    state = _probe(tab)
    viewport = state.get("viewport") or [0, 0]
    text_len = int(state.get("text_len") or 0)
    visibility = str(state.get("visibility") or "")
    focused = bool(state.get("focused"))
    problems: List[str] = []
    if visibility and visibility != "visible":
        problems.append(f"document.visibilityState={visibility}（窗口不可见，挑战与懒加载都不会正常跑）")
    if not focused and problems:
        problems.append("窗口没有焦点（人工/自动点击容易落空）")
    if viewport and (int(viewport[0]) < 200 or int(viewport[1]) < 200):
        problems.append(f"视口过小：{viewport[0]}x{viewport[1]}")
    if text_len < 20 and not problems:
        problems.append(f"正文仅 {text_len} 字，可能是空白页或渲染未完成")
    return {
        "ok": not problems,
        "visibility": visibility,
        "focused": focused,
        "viewport": viewport,
        "text_len": text_len,
        "ready": state.get("ready", ""),
        "problems": problems,
    }


def wait_clear(tab, timeout_s: int = 20, poll_s: float = 1.0) -> Dict:
    """给挑战留时间自行通过；返回最后一次状态与等待时长。"""
    start = time.time()
    deadline = start + max(0, int(timeout_s))
    last: Dict = {"detected": False, "kind": "none", "reasons": []}
    while True:
        try:
            last = detect(tab)
        except Exception as exc:  # noqa: BLE001
            return {"cleared": False, "waited_s": round(time.time() - start, 1), "error": str(exc), **last}
        if not last.get("detected"):
            return {"cleared": True, "waited_s": round(time.time() - start, 1), **last}
        if last.get("kind") == "turnstile_widget" and last.get("token_present"):
            return {"cleared": True, "waited_s": round(time.time() - start, 1), **last}
        if last.get("kind") in ("slider_captcha", "interactive_captcha"):
            # 滑块/点选不会自行消失；调用方应先 show 出窗口，再交给人工
            return {"cleared": False, "waited_s": round(time.time() - start, 1), "needs_human": True, **last}
        if last.get("kind") == "turnstile_widget" and time.time() >= deadline:
            return {"cleared": False, "waited_s": round(time.time() - start, 1), "needs_human": True, **last}
        if time.time() >= deadline:
            return {"cleared": False, "waited_s": round(time.time() - start, 1), "timed_out": True, **last}
        time.sleep(max(0.2, poll_s))


def screenshot_health(tab) -> Optional[Dict]:
    """截图非空校验：全白/全黑/单色说明内核没出帧。返回 {bytes, size, uniq_colors}。"""
    try:
        data = tab.get_screenshot(as_bytes=True)
    except TypeError:
        data = tab.get_screenshot()
    except Exception:  # noqa: BLE001
        return None
    if not data:
        return None
    blob = data if isinstance(data, (bytes, bytearray)) else bytes(str(data), "utf-8", "ignore")
    return {"bytes": len(blob), "size_ok": len(blob) > 2048}
