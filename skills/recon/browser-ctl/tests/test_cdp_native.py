# -*- coding: utf-8 -*-
"""零依赖 CDP 驱动的自检：帧编解码 + 事件缓冲，不碰真浏览器。"""
from __future__ import annotations

import importlib.util
import json
import os

import pytest

_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "cmd", "cdp_native.py")


def _load():
    spec = importlib.util.spec_from_file_location("cdp_native", _PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("size", [0, 5, 125, 126, 65535, 65536, 200000])
def test_frame_roundtrip_masks_and_lengths(size):
    m = _load()
    payload = b"x" * size
    opcode, body = m.unframe(m.frame(payload))
    assert opcode == 0x1
    assert body == payload


def test_frame_sets_mask_bit():
    m = _load()
    data = m.frame(b"hello")
    assert data[0] == 0x81          # FIN + text
    assert data[1] & 0x80           # 客户端必须掩码


def test_cdp_call_routes_by_id_and_buffers_events():
    m = _load()

    class FakeWS:
        def __init__(self):
            self.sent = []
            self.replies = [
                {"method": "Page.loadEventFired", "params": {}},          # 先来一个事件
                {"id": 1, "result": {"ok": True}},
            ]

        def send(self, text):
            self.sent.append(json.loads(text))

        def recv(self):
            return json.dumps(self.replies.pop(0))

    ws = FakeWS()
    cdp = m.CDP(ws)
    assert cdp.call("Page.enable") == {"ok": True}
    assert ws.sent[0]["method"] == "Page.enable"
    assert cdp.events and cdp.events[0]["method"] == "Page.loadEventFired"


def test_cdp_call_raises_on_protocol_error():
    m = _load()

    class FakeWS:
        def send(self, text):
            pass

        def recv(self):
            return json.dumps({"id": 1, "error": {"message": "boom"}})

    with pytest.raises(RuntimeError, match="boom"):
        m.CDP(FakeWS()).call("Runtime.evaluate")


def test_find_chrome_prefers_existing_path(monkeypatch):
    m = _load()
    monkeypatch.setenv("CHROME_PATH", os.path.abspath(__file__))
    assert m.find_chrome() == os.path.abspath(__file__)
