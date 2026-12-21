# -*- coding: utf-8 -*-
"""cdp 引擎自检：用假 CDP 会话验证参数映射，不启动真 Chrome。"""
from __future__ import annotations

import json

import pytest

from engines import cdp


class FakeProc:
    def poll(self):
        return None

    def terminate(self):
        pass


class FakeCDP:
    def __init__(self):
        self.calls = []
        self.events = []
        self.url = "https://example.com/"

    def call(self, method, params=None, session=None, timeout=30.0):
        self.calls.append((method, params or {}, session))
        if method == "Target.getTargets":
            return {"targetInfos": [{"type": "page", "targetId": "t1",
                                     "url": self.url, "title": "Example"}]}
        if method == "Target.attachToTarget":
            return {"sessionId": "s1"}
        if method == "Target.createTarget":
            return {"targetId": "t2"}
        if method == "Network.getCookies":
            return {"cookies": [{"name": "sid", "value": "0123456789abcdef0123456789",
                                 "domain": ".example.com", "path": "/"}]}
        if method == "Network.setCookie":
            return {"success": params.get("name") != "broken"}
        if method == "Page.captureScreenshot":
            return {"data": "aGVsbG8="}
        return {}

    def eval(self, expression, session, timeout=20.0):
        if "readyState" in expression:
            return "complete"
        if "document.title" in expression:
            return "Example"
        if "location.href" in expression:
            return self.url
        if "visibilityState" in expression or "cf_frames" in expression:
            return {"title": "Example", "text": "hello world", "hits": [],
                    "visibility": "visible", "text_len": 11, "cf_frames": [],
                    "token": "", "href": self.url, "viewport": [900, 700],
                    "focused": True, "ready": "complete"}
        if "data-artex-ref" in expression and "getBoundingClientRect" in expression:
            return {"x": 10, "y": 20, "w": 30, "h": 10}
        if "data-artex-ref" in expression and "el.value" in expression:
            return 5
        if "querySelectorAll" in expression:
            return {"refs": "[r0] <button> Go", "count": 1, "text": "hello",
                    "url": self.url, "title": "Example"}
        return None


@pytest.fixture()
def fake(monkeypatch):
    cdp._STATE.update({"cdp": FakeCDP(), "proc": FakeProc(), "port": 9333,
                       "profile": "C:/tmp/cdp", "sessions": {}, "urls": {}, "titles": {}})
    monkeypatch.setattr(cdp, "_cfg", lambda: {"challenge_settle_s": 0, "timeout_page_load": 1,
                                              "snapshot_max_nodes": 50, "capture_body_limit": 1000})
    yield cdp._STATE["cdp"]
    cdp._STATE.update({"cdp": None, "proc": None, "sessions": {}})


def test_status_reports_tabs(fake):
    out = cdp.status()
    assert out["engine"] == "cdp" and out["connected"] is True
    assert out["tabs"][0]["id"] == "t1"


def test_navigate_uses_page_navigate_and_settles(fake):
    out = cdp.navigate("https://example.com/", snapshot=False)
    methods = [c[0] for c in fake.calls]
    assert "Page.navigate" in methods
    assert out["url"] == "https://example.com/"
    assert out["challenge"]["grade"] == "none"


def test_click_dispatches_real_mouse_events(fake):
    out = cdp.click("r0", snapshot_after=False)
    methods = [c[0] for c in fake.calls]
    assert methods.count("Input.dispatchMouseEvent") >= 3
    assert out["clicked"] == "r0"


def test_fill_inserts_text_and_reads_back(fake):
    out = cdp.fill("r0", "hello", snapshot_after=False)
    methods = [c[0] for c in fake.calls]
    assert "Input.insertText" in methods
    assert out["value_len"] == 5 and out["verified"] is True


def test_cookies_set_maps_extension_jar(fake):
    out = cdp.cookies(action="set", items=[
        {"name": "cf_clearance", "value": "abc", "domain": ".example.com", "path": "/",
         "secure": True, "httpOnly": True, "sameSite": "no_restriction",
         "expirationDate": 1893456000.5},
        {"name": "broken", "value": "x", "domain": ".example.com", "path": "/"},
        {"value": "no-name"},
    ])
    assert out["set"] == 1
    assert [row["name"] for row in out["failed"]] == ["broken", ""]
    params = [c[1] for c in fake.calls if c[0] == "Network.setCookie"][0]
    assert params["expires"] == 1893456000.5 and params["sameSite"] == "None"


def test_cookies_list_redacts_unless_reveal(fake):
    hidden = cdp.cookies()["cookies"][0]["value"]
    shown = cdp.cookies(reveal=True)["cookies"][0]["value"]
    assert hidden != shown and "…" in hidden
    assert shown == "0123456789abcdef0123456789"


def test_tabs_new_and_list(fake):
    assert cdp.tabs("list")["count"] == 1
    out = cdp.tabs("new", url="https://example.com/x")
    assert out["created"] and out["activated"] is False


def test_unsupported_method_returns_error_not_attributeerror():
    out = cdp.live_view("start")
    assert "error" in out and "live_view" in out["error"]
    assert "error" in cdp.upload(["a.txt"])
