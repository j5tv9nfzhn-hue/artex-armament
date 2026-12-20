# -*- coding: utf-8 -*-
"""扩展引擎的纯逻辑测试：不连浏览器、不开桥。

覆盖：引擎注册、JS 表达式拼装、点击点、网络事件归并、console 事件解析。
"""
from __future__ import annotations

import json
from collections import deque

import pytest

import engines
from engines import extension as ext


class _StubChannel:
    def __init__(self, events=None):
        self.events = deque(events or [], maxlen=5000)


def test_engine_registered_and_aliased():
    assert "extension" in engines.names()
    assert engines.get_engine("extension") is ext
    for alias in ("ext", "bridge", "real"):
        assert engines.resolve(alias) == "extension"
    assert engines.resolve("chrome") == "chrome"


def test_expression_wraps_script_and_args():
    expr = ext._expression("return __args[0] + __args[1];", [1, 2], False)
    assert expr.startswith("(function(){const __args=")
    assert "[1, 2]" in expr
    assert "return __args[0] + __args[1];" in expr


def test_expression_passthrough_for_as_expr():
    assert ext._expression("(() => 1)()", [], True) == "(() => 1)()"


def test_expression_rejects_empty_script():
    with pytest.raises(ValueError):
        ext._expression("   ", [], False)


def test_click_point_is_center():
    point = ext._click_point({"x": 10.0, "y": 20.0, "w": 100.0, "h": 40.0})
    assert point == {"x": 60.0, "y": 40.0}


def test_selector_prefers_snapshot_refs(monkeypatch):
    import page_snapshot as ps

    monkeypatch.setattr(ps, "locator_for", lambda tab_id, ref: "css:#login > button")
    assert ext._selector("7", "3") == "css:#login > button"


def test_status_is_non_blocking_before_first_call():
    ext._STATE.update(loop=None, channel=None)
    info = ext.status()
    assert info["engine"] == "extension"
    assert info["connected"] is None
    assert "note" in info


def test_drain_network_builds_rows(monkeypatch):
    events = [
        {"type": "event", "tabId": 991, "method": "Network.requestWillBeSent",
         "params": {"requestId": "r1", "type": "Fetch",
                    "request": {"method": "POST", "url": "https://api.example.test/v1/login",
                                "headers": {"Authorization": "Bearer secret-token"},
                                "postData": '{"user":"a"}'}}},
        {"type": "event", "tabId": 991, "method": "Network.responseReceived",
         "params": {"requestId": "r1", "type": "Fetch",
                    "response": {"status": 401, "headers": {"Set-Cookie": "sid=abc"}}}},
        {"type": "event", "tabId": 992, "method": "Network.requestWillBeSent",
         "params": {"requestId": "other", "request": {"method": "GET",
                                                      "url": "https://ignored.test/"}}},
    ]
    stub = _StubChannel(events)
    monkeypatch.setattr(ext, "_channel", lambda: stub)
    ext._STATE["network"].pop("991", None)
    ext._drain_network("991")

    store = ext._STATE["network"]["991"]
    assert len(store["rows"]) == 1
    row = store["rows"][0]
    assert row["method"] == "POST"
    assert row["host"] == "api.example.test"
    assert row["status"] == 401
    assert row["post_len"] == len('{"user":"a"}')
    # 原文只留在内存（复放要用），默认输出必须脱敏；reveal=true 才给原文
    assert row["req_headers"]["Authorization"] == "Bearer secret-token"
    safe = ext._redact_row(row, reveal=False)
    assert safe["req_headers"]["Authorization"] != "Bearer secret-token"
    assert safe["resp_headers"]["Set-Cookie"] != "sid=abc"
    assert ext._redact_row(row, reveal=True)["req_headers"]["Authorization"] == "Bearer secret-token"
    # 别的标签页的事件不该进这张表，也不该被消费掉
    assert list(stub.events) and stub.events[0]["tabId"] == 992


def test_drain_network_marks_failures(monkeypatch):
    events = [
        {"type": "event", "tabId": 993, "method": "Network.requestWillBeSent",
         "params": {"requestId": "x", "request": {"method": "GET", "url": "https://a.test/"}}},
        {"type": "event", "tabId": 993, "method": "Network.loadingFailed",
         "params": {"requestId": "x", "errorText": "net::ERR_BLOCKED_BY_CLIENT"}},
    ]
    stub = _StubChannel(events)
    monkeypatch.setattr(ext, "_channel", lambda: stub)
    ext._STATE["network"].pop("993", None)
    ext._drain_network("993")
    row = ext._STATE["network"]["993"]["rows"][0]
    assert row["failed"] is True
    assert "ERR_BLOCKED" in row["fail_info"]


def test_console_messages_parses_events(monkeypatch):
    class _Tab:
        tab_id = "994"

    events = [
        {"type": "event", "tabId": 994, "method": "Runtime.consoleAPICalled",
         "params": {"type": "log", "args": [{"value": "hello"}, {"value": "world"}]}},
        {"type": "event", "tabId": 994, "method": "Log.entryAdded",
         "params": {"entry": {"level": "error", "text": "boom", "url": "https://a.test/x.js"}}},
        {"type": "event", "tabId": 994, "method": "Runtime.exceptionThrown",
         "params": {"exceptionDetails": {"text": "Uncaught TypeError"}}},
    ]
    stub = _StubChannel(events)
    monkeypatch.setattr(ext, "_channel", lambda: stub)
    monkeypatch.setattr(ext, "_tab", lambda tab_id=None: _Tab())
    out = ext.console_messages(all=True)
    assert out["count"] == 3
    texts = [row["text"] for row in out["messages"]]
    assert "hello world" in texts
    assert "boom" in texts
    assert "Uncaught TypeError" in texts


def test_unsupported_tools_raise_clear_errors():
    for func, kwargs in ((ext.set_headers, {"headers": {"X": "1"}}),
                         (ext.add_init_js, {"script": "1"}),
                         (ext.drop_on, {"target": "#a"}),
                         (ext.dialog, {})):
        with pytest.raises(RuntimeError) as info:
            func(**kwargs)
        assert "扩展模式" in str(info.value)


def test_live_view_tools_registered():
    import mcp_server

    names = {tool["name"] for tool in mcp_server.TOOLS}
    assert "browser_live_view" in names
    assert "browser_click_at" in names
    assert len(mcp_server.TOOLS) == 47


def test_live_view_status_before_start():
    out = ext.live_view("status")
    assert out["live"]["running"] is False
    assert out["live"]["frames"] == 0


def test_live_view_ignores_other_tabs_and_stores_frames():
    import base64

    view = ext.LiveView()
    view.tab_id = "555"
    view.on_event({"tabId": 999, "method": "Page.screencastFrame",
                   "params": {"data": base64.b64encode(b"nope").decode(), "sessionId": 1}})
    assert view.frames == 0
    payload = base64.b64encode(b"jpeg-bytes").decode()
    view.on_event({"tabId": 555, "method": "Page.screencastFrame",
                   "params": {"data": payload}})
    assert view.frames == 1
    assert view.frame == b"jpeg-bytes"


def test_chrome_engine_exposes_same_surface():
    from engines import chrome

    for name in ("live_view", "click_at", "open_browser", "dialog", "resize",
                 "emulate_media", "console_messages"):
        assert hasattr(chrome, name), name
    with pytest.raises(RuntimeError):
        chrome.live_view("start")


def test_listen_ports_always_include_extension_defaults(monkeypatch):
    """RC-1 回归：扩展只探测硬编码的 47821-47824，config 写成别的端口也必须照样监听。"""
    import extension_client as ec

    monkeypatch.setattr(ext, "_cfg", lambda: {"extension_ports": [9377, 9378, 9379, 9380]})
    ports = ext._listen_ports()
    for port in ec.DEFAULT_PORTS:
        assert port in ports
    assert tuple(ports[:len(ec.DEFAULT_PORTS)]) == tuple(ec.DEFAULT_PORTS)
    assert 9377 in ports

    monkeypatch.setattr(ext, "_cfg", lambda: {"extension_ports": "坏值"})
    assert ext._listen_ports() == tuple(ec.DEFAULT_PORTS)


def test_auto_launch_is_off_by_default():
    """RC-4：桥不通时不许悄悄另起浏览器。"""
    from config import DEFAULTS

    assert DEFAULTS["extension_auto_launch"] is False


def test_busy_hint_names_the_other_process(monkeypatch):
    monkeypatch.setattr(ext, "_ping", lambda port, timeout=0.5: {"app": "artex-browser-ctl"})
    hint = ext._busy_hint((47821, 47822))
    assert "另一个 mcp_server 进程" in hint and "47821" in hint

    monkeypatch.setattr(ext, "_ping", lambda port, timeout=0.5: {})
    assert "都不是 browser-ctl 扩展桥" in ext._busy_hint((47821,))


def test_status_reports_ports_and_hint_when_disconnected(monkeypatch):
    monkeypatch.setattr(ext, "_STATE", {"loop": object(), "channel": None, "port": 47821,
                                        "ports": [47821, 47822]})

    def boom(*args, **kwargs):
        raise RuntimeError("扩展未连接")

    monkeypatch.setattr(ext, "_ensure", boom)
    info = ext.status(probe=True)
    assert info["connected"] is False
    assert info["ports"] == [47821, 47822]
    assert info["extension_ports"] == list(__import__("extension_client").DEFAULT_PORTS)
    assert "chome://extensions".replace("chome", "chrome") in info["hint"]


def test_emulate_focus_is_per_tab_and_idempotent(monkeypatch):
    """后台标签页用焦点仿真 + 保活 screencast 代替激活：仿真每个 tab 只发一次。"""
    import engines.extension as ext_mod

    calls = []

    class FakeChannel:
        sinks = []

        async def send_cdp(self, tab_id, method, params=None, timeout=20.0):
            calls.append((tab_id, method))
            return {}

    class FakeKeep:
        def __init__(self):
            self.started = []

        def start(self, tab_id):
            self.started.append(str(tab_id))

        def stop(self):
            pass

    keep = FakeKeep()

    def fake_call(coro, timeout=60.0):
        import asyncio

        return asyncio.new_event_loop().run_until_complete(coro)

    monkeypatch.setattr(ext_mod, "_channel", lambda: FakeChannel())
    monkeypatch.setattr(ext_mod, "_call", fake_call)
    monkeypatch.setattr(ext_mod, "_KEEP", keep)
    monkeypatch.setattr(ext_mod, "_cfg", lambda: {"focus_emulation": True})
    monkeypatch.setitem(ext_mod._STATE, "emulated", set())

    ext_mod._emulate_focus("42")
    ext_mod._emulate_focus("42")
    assert [m for _tid, m in calls] == ["Emulation.setFocusEmulationEnabled",
                                        "Page.setWebLifecycleState"]
    assert keep.started == ["42", "42"]

    monkeypatch.setattr(ext_mod, "_cfg", lambda: {"focus_emulation": False})
    ext_mod._emulate_focus("99")
    assert len(calls) == 2


def test_wait_element_polls_until_it_appears(monkeypatch):
    """异步挂载的表单：先没有、几轮后出现也要能等到（RC：找不到 #password-field）。"""
    import engines.extension as ext_mod

    calls = {"n": 0}

    def fake_box(tab, selector):
        calls["n"] += 1
        return {"x": 1, "y": 2, "w": 3, "h": 4} if calls["n"] >= 3 else None

    monkeypatch.setattr(ext_mod, "_element_box", fake_box)
    monkeypatch.setattr(ext_mod, "time", type("T", (), {"time": staticmethod(lambda: 0.0),
                                                         "sleep": staticmethod(lambda s: None)}))
    tab = ext_mod.Tab({"tabId": 1, "url": "https://x.test/", "title": "x"})
    assert ext_mod._wait_element(tab, "#password-field", timeout=5)["w"] == 3
    assert calls["n"] == 3


def test_read_value_len_reports_written_length(monkeypatch):
    import engines.extension as ext_mod

    class FakeTab:
        tab_id = "7"

        def run_js(self, script, *args, as_expr=False):
            return 20

    assert ext_mod._read_value_len(FakeTab(), "#password-field") == 20


def test_cookies_mask_by_default_and_reveal_on_demand(monkeypatch):
    """cookie 值默认必须打码（redact("value") 是空操作，得按 cookie 打）；reveal=true 给原文。"""
    import asyncio
    from collections import deque

    import engines.extension as ext_mod

    class Stub:
        events = deque()

        async def cookies(self, tab_id, url):
            return [{"name": "sid", "value": "supersecrettoken12345", "domain": ".x.test"}]

        async def probe(self, tab_id):
            return {"url": "https://x.test/", "title": "x"}

        async def tabs(self):
            return [{"tabId": 1, "url": "https://x.test/", "title": "x", "active": True}]

    monkeypatch.setattr(ext_mod, "_channel", lambda: Stub())
    monkeypatch.setattr(ext_mod, "_call",
                        lambda coro, timeout=60.0: asyncio.new_event_loop().run_until_complete(coro))
    masked = ext_mod.cookies(tab_id="1")["cookies"][0]["value"]
    plain = ext_mod.cookies(tab_id="1", reveal=True)["cookies"][0]["value"]
    assert masked != "supersecrettoken12345" and "已脱敏" in masked
    assert plain == "supersecrettoken12345"
