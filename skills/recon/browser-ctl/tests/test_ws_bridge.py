# -*- coding: utf-8 -*-
"""ws_bridge 的纯逻辑测试：握手、解帧、分片、服务端往返。不触浏览器、不触网。"""
from __future__ import annotations

import asyncio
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
