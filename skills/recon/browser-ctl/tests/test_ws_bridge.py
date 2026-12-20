# -*- coding: utf-8 -*-
"""ws_bridge 的纯逻辑测试：握手、解帧、分片、服务端往返。不触浏览器、不触网。"""
from __future__ import annotations

import asyncio
import os
import json

import pytest

import ws_bridge


def _masked(payload: bytes, opcode: int = ws_bridge.OP_TEXT, fin: bool = True) -> bytes:
    mask = b"\x11\x22\x33\x44"
    head = bytearray([(0x80 if fin else 0x00) | opcode])
    length = len(payload)
    if length < 126:
        head.append(0x80 | length)
    elif length < 0x10000:
        head.append(0x80 | 126)
        head += length.to_bytes(2, "big")
    else:
        head.append(0x80 | 127)
        head += length.to_bytes(8, "big")
    head += mask
    return bytes(head) + bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))


def test_accept_key_matches_rfc_example():
    assert ws_bridge.accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


def test_encode_frame_small_payload():
    frame = ws_bridge.encode_frame(b"hi")
    assert frame[0] == 0x81
    assert frame[1] == 2
    assert frame[2:] == b"hi"


def test_encode_frame_uses_16_bit_length():
    payload = b"x" * 200
    frame = ws_bridge.encode_frame(payload)
    assert frame[0] == 0x81
    assert frame[1] == 126
    assert int.from_bytes(frame[2:4], "big") == 200
    assert frame[4:] == payload


def test_encode_frame_uses_64_bit_length():
    payload = b"y" * 70000
    frame = ws_bridge.encode_frame(payload)
    assert frame[1] == 127
    assert int.from_bytes(frame[2:10], "big") == 70000


def test_decoder_unmasks_client_frame():
    decoder = ws_bridge.FrameDecoder()
    decoder.feed(_masked(b'{"type":"hello"}'))
    opcode, payload, fin = decoder.next_frame()
    assert (opcode, payload, fin) == (ws_bridge.OP_TEXT, b'{"type":"hello"}', True)


def test_decoder_waits_for_full_frame_across_feeds():
    decoder = ws_bridge.FrameDecoder()
    raw = _masked(b"partial")
    decoder.feed(raw[:3])
    assert decoder.next_frame() is None
    decoder.feed(raw[3:])
    assert decoder.next_frame() == (ws_bridge.OP_TEXT, b"partial", True)


def test_decoder_reads_two_frames_from_one_feed():
    decoder = ws_bridge.FrameDecoder()
    decoder.feed(_masked(b"one") + _masked(b"two"))
    assert decoder.next_frame() == (ws_bridge.OP_TEXT, b"one", True)
    assert decoder.next_frame() == (ws_bridge.OP_TEXT, b"two", True)
    assert decoder.next_frame() is None


def test_decoder_rejects_oversized_message(monkeypatch):
    monkeypatch.setattr(ws_bridge, "_MAX_MESSAGE", 16)
    decoder = ws_bridge.FrameDecoder()
    with pytest.raises(ValueError):
        decoder.feed(b"x" * 32)


def _http_upgrade(port: int, path: str = "/artex-browser-bridge/v1"):
    return (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    ).encode("ascii")


def test_server_round_trip_and_http_probe():
    async def scenario() -> dict:
        seen: list = []

        async def handler(conn: ws_bridge.WSConnection) -> None:
            message = await conn.read_message()
            seen.append(message)
            await conn.send_text(json.dumps({"type": "welcome"}))
            await conn.read_message()

        server = ws_bridge.WSServer(0, handler)
        await server.start()
        assert server.port > 0

        # 扩展启动时先 HTTP 探测端口：非升级请求回 200 JSON
        reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
        writer.write(b"GET /artex-browser-bridge/v1/ping HTTP/1.1\r\nHost: x\r\n\r\n")
        await writer.drain()
        probe = await reader.read(4096)
        writer.close()

        reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
        writer.write(_http_upgrade(server.port))
        await writer.drain()
        head = await reader.readuntil(b"\r\n\r\n")
        writer.write(_masked(b'{"type":"hello"}'))
        await writer.drain()
        raw = await reader.read(4096)
        writer.close()
        await server.stop()

        decoder = ws_bridge.FrameDecoder()
        decoder.feed(raw)
        opcode, payload, _fin = decoder.next_frame()
        return {"head": head, "probe": probe, "seen": seen,
                "reply": json.loads(payload.decode("utf-8")), "opcode": opcode}

    result = asyncio.run(scenario())
    assert b"101 Switching Protocols" in result["head"]
    assert b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in result["head"]
    assert b"artex-browser-ctl" in result["probe"]
    assert result["seen"] == ['{"type":"hello"}']
    assert result["opcode"] == ws_bridge.OP_TEXT
    assert result["reply"] == {"type": "welcome"}


def test_screen_point_accounts_for_window_chrome():
    import extension_client

    box = {"x": 100.0, "y": 50.0, "w": 300.0, "h": 65.0}
    screen = {"x": 20.0, "y": 40.0, "ow": 1300.0, "oh": 980.0,
              "iw": 1280.0, "ih": 900.0}
    result = extension_client.screen_point(box, screen)
    # 点击点：左边距 30（20% 宽被 10–30 夹住），纵向居中
    assert result["viewport"] == {"x": 130.0, "y": 82.5}
    # 屏幕坐标 = 窗口位置 + 边框(10) + 视口坐标；标题栏高 80
    assert result["screen"] == {"x": 160.0, "y": 202.5}


def test_rpc_rejects_missing_or_wrong_token():
    """本地 /rpc 必须带 token：没有 token 或 token 不对一律 403。"""
    import asyncio
    import json as _json

    import ws_bridge

    async def scenario():
        async def rpc(method, params):
            return {"result": "不该被执行"}

        server = ws_bridge.WSServer(0, lambda conn: None, token="good-token", rpc=rpc)
        await server.start()
        port = server.port

        async def post(token: str) -> tuple:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            body = _json.dumps({"method": "state"}).encode()
            head = (b"POST /artex-browser-bridge/v1/rpc HTTP/1.1\r\nHost: x\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Content-Length: " + str(len(body)).encode() + b"\r\n")
            if token:
                head += b"X-Artex-Bridge-Token: " + token.encode() + b"\r\n"
            writer.write(head + b"\r\n" + body)
            await writer.drain()
            raw = await reader.read(4096)
            writer.close()
            status = raw.split(b"\r\n", 1)[0]
            payload = raw.split(b"\r\n\r\n", 1)[1]
            return status, _json.loads(payload)

        try:
            return await post(""), await post("wrong")
        finally:
            await server.stop()

    (empty_status, empty_body), (wrong_status, wrong_body) = asyncio.run(scenario())
    assert b"403" in empty_status and b"403" in wrong_status
    assert empty_body["ok"] is False and wrong_body["ok"] is False


def test_events_since_uses_absolute_cursor():
    import extension_client as ec

    channel = ec.ExtensionChannel()
    for index in range(3):
        channel.seq += 1
        channel.events.append({"n": index})
    events, seq = channel.events_since(0)
    assert [item["n"] for item in events] == [0, 1, 2] and seq == 3
    events, seq = channel.events_since(2)
    assert [item["n"] for item in events] == [2] and seq == 3
    assert channel.events_since(9)[0] == []


def test_bridge_file_roundtrip(tmp_path, monkeypatch):
    import extension_client as ec

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert ec.read_bridge_file() == {}
    path = ec.write_bridge_file(47821, "tok", 4321)
    assert path and ec.read_bridge_file()["port"] == 47821
    ec.remove_bridge_file(9999)          # 别人的文件不能删
    assert ec.read_bridge_file()["pid"] == 4321
    ec.remove_bridge_file(4321)
    assert ec.read_bridge_file() == {}


def test_remote_channel_reuses_owner_bridge(tmp_path, monkeypatch):
    """第二个 mcp_server 进程经 /rpc 复用持桥进程：请求、状态、事件增量都要通。"""
    import asyncio

    import extension_client as ec
    import ws_bridge

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    calls = []

    async def rpc(method, params):
        calls.append((method, params))
        if method == "state":
            return {"state": {"connected": True, "hello": {"extensionVersion": "9.9.9"},
                              "port": 1, "pid": 4242, "tabs": 1}}
        if method == "request":
            return {"result": {"echo": params["params"].get("tabId")}}
        if method == "events":
            since = int(params["since"])
            return {"events": [{"n": n} for n in range(since, 3)], "cursor": 3}
        raise ValueError(method)

    async def scenario():
        server = ws_bridge.WSServer(0, lambda conn: None, token="tok", rpc=rpc)
        await server.start()
        try:
            ec.write_bridge_file(server.port, "tok", os.getpid())
            channel = ec.attach_remote()
            assert channel is not None and channel.pid == os.getpid()
            assert await channel.wait_connected(5.0) is True
            assert channel.hello["extensionVersion"] == "9.9.9"
            assert await channel.request("tabs.list") == {"echo": None}
            assert await channel.request("send", {"tabId": 7}) == {"echo": 7}
            assert channel.remote is True
            assert await channel.pump_events() == 3
            assert channel.events_since(2)[0][0]["n"] == 2
            assert await channel.pump_events() == 0   # 游标推进后不重复
        finally:
            await server.stop()

    asyncio.run(scenario())
    assert ("request", {"method": "send", "params": {"tabId": 7}, "timeout": 20.0}) in calls


def test_attach_remote_drops_stale_bridge_file(tmp_path, monkeypatch):
    """持桥进程已经死了的公告文件不能拖住新进程：直接清掉并自己绑端口。"""
    import extension_client as ec

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    ec.write_bridge_file(47821, "tok", 999999)      # 这个 pid 不可能还活着
    assert ec.attach_remote() is None
    assert not ec.bridge_file().is_file()
    assert ec.pid_alive(os.getpid()) is True
    assert ec.pid_alive(999999) is False
