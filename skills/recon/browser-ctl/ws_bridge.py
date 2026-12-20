# -*- coding: utf-8 -*-
"""最小 WebSocket 服务端（RFC 6455 子集，只用标准库）。

只服务浏览器扩展桥：一个控制通道、文本帧、ping/pong、close。
不实现压缩、二进制帧与扩展协商；分片消息在这里拼回完整文本。

为什么要自己写：扩展桥的依赖必须为零——`aiohttp` / `websockets` / Node 都不装，
只有 Python 标准库。整套传输就是一个监听套接字加几十行握手与解帧。
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import struct
from typing import Any, Awaitable, Callable, Optional, Tuple

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_HEAD = 64 * 1024
_MAX_MESSAGE = 64 * 1024 * 1024

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA


def accept_key(client_key: str) -> str:
    """Sec-WebSocket-Accept：sha1(key + GUID) 再 base64。"""
    raw = hashlib.sha1((client_key + _GUID).encode("ascii")).digest()
    return base64.b64encode(raw).decode("ascii")


def encode_frame(payload: bytes, opcode: int = OP_TEXT) -> bytes:
    """服务端发出的帧不掩码；长度按 7 / 16 / 64 位编码。"""
    length = len(payload)
    head = bytearray([0x80 | opcode])
    if length < 126:
        head.append(length)
    elif length < 0x10000:
        head.append(126)
        head += struct.pack("!H", length)
    else:
        head.append(127)
        head += struct.pack("!Q", length)
    return bytes(head) + payload


class FrameDecoder:
    """增量解帧：喂字节流，取 (opcode, payload, fin)；数据不够时返回 None。"""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> None:
        self._buf += data
        if len(self._buf) > _MAX_MESSAGE:
            raise ValueError("WebSocket 消息超过上限")

    def next_frame(self) -> Optional[Tuple[int, bytes, bool]]:
        buf = self._buf
        if len(buf) < 2:
            return None
        first, second = buf[0], buf[1]
        fin = bool(first & 0x80)
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        length = second & 0x7F
        pos = 2
        if length == 126:
            if len(buf) < 4:
                return None
            length = struct.unpack("!H", bytes(buf[2:4]))[0]
            pos = 4
        elif length == 127:
            if len(buf) < 10:
                return None
            length = struct.unpack("!Q", bytes(buf[2:10]))[0]
            pos = 10
        mask = b""
        if masked:
            if len(buf) < pos + 4:
                return None
            mask = bytes(buf[pos:pos + 4])
            pos += 4
        if len(buf) < pos + length:
            return None
        payload = bytes(buf[pos:pos + length])
        if masked:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        del buf[:pos + length]
        return opcode, payload, fin


class WSConnection:
    """一条已握手的连接：读文本消息、发文本消息。"""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer
        self._decoder = FrameDecoder()
        self._frag = bytearray()
        self._frag_opcode = 0
        self.closed = False

    async def send_text(self, text: str) -> None:
        if self.closed:
            raise ConnectionError("连接已关闭")
        self._writer.write(encode_frame(text.encode("utf-8"), OP_TEXT))
        await self._writer.drain()

    async def send_json(self, payload: Any) -> None:
        await self.send_text(json.dumps(payload, ensure_ascii=False))

    async def _send_frame(self, payload: bytes, opcode: int) -> None:
        self._writer.write(encode_frame(payload, opcode))
        await self._writer.drain()

    async def read_message(self) -> Optional[str]:
        """返回完整文本消息；连接关闭时返回 None。"""
        while not self.closed:
            frame = self._decoder.next_frame()
            if frame is None:
                try:
                    data = await self._reader.read(65536)
                except (ConnectionError, asyncio.IncompleteReadError):
                    data = b""
                if not data:
                    self.closed = True
                    return None
                self._decoder.feed(data)
                continue
            opcode, payload, fin = frame
            if opcode == OP_CLOSE:
                self.closed = True
                try:
                    await self._send_frame(payload[:125], OP_CLOSE)
                except Exception:  # noqa: BLE001
                    pass
                return None
            if opcode == OP_PING:
                await self._send_frame(payload[:125], OP_PONG)
                continue
            if opcode == OP_PONG:
                continue
            if opcode in (OP_TEXT, OP_BINARY):
                self._frag_opcode = opcode
                self._frag = bytearray(payload)
            elif opcode == OP_CONT:
                self._frag += payload
            else:
                continue
            if not fin:
                continue
            raw = bytes(self._frag)
            self._frag = bytearray()
            if self._frag_opcode == OP_BINARY:
                return raw.decode("latin-1")
            return raw.decode("utf-8", "replace")
        return None

    async def close(self) -> None:
        self.closed = True
        try:
            self._writer.close()
        except Exception:  # noqa: BLE001
            pass


def _read_head(buffer: bytes) -> Optional[dict]:
    if b"\r\n\r\n" not in buffer:
        return None
    head, _, _ = buffer.partition(b"\r\n\r\n")
    lines = head.decode("latin-1", "replace").split("\r\n")
    if not lines:
        return None
    parts = lines[0].split(" ")
    if len(parts) < 2:
        return None
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            name, _, value = line.partition(":")
            headers[name.strip().lower()] = value.strip()
    return {"method": parts[0], "path": parts[1], "headers": headers}


async def read_head(reader: asyncio.StreamReader) -> Optional[dict]:
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10)
    except Exception:  # noqa: BLE001
        return None
    return _read_head(head)


async def _handshake(reader: asyncio.StreamReader,
                     writer: asyncio.StreamWriter,
                     request: Optional[dict] = None) -> Tuple[bool, str]:
    """返回 (是否升级为 WebSocket, 路径)。

    非升级请求（扩展启动时先 HTTP 探测端口）回一个 JSON 200，方便对方确认这是桥。
    """
    info = request if request is not None else await read_head(reader)
    if info is None:
        return False, ""
    headers = info["headers"]
    upgrade = headers.get("upgrade", "").lower()
    key = headers.get("sec-websocket-key", "")
    if upgrade != "websocket" or not key:
        body = json.dumps({"app": "artex-browser-ctl", "protocolVersion": 1,
                           "path": info["path"]}).encode("utf-8")
        writer.write(b"HTTP/1.1 200 OK\r\n"
                     b"Content-Type: application/json\r\n"
                     b"Content-Length: " + str(len(body)).encode() + b"\r\n"
                     b"Connection: close\r\n\r\n" + body)
        try:
            await writer.drain()
        except Exception:  # noqa: BLE001
            pass
        return False, info["path"]
    writer.write(("HTTP/1.1 101 Switching Protocols\r\n"
                  "Upgrade: websocket\r\n"
                  "Connection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept_key(key)}\r\n\r\n").encode("ascii"))
    await writer.drain()
    return True, info["path"]


class WSServer:
    """单端口 WebSocket 服务；同一时刻只保留一条控制连接。

    同一个端口还提供 `POST /artex-browser-bridge/v1/rpc`：持桥进程之外的
    `mcp_server` 子进程经这条本地 HTTP 复用同一条扩展通道（见 `RemoteChannel`）。
    只监听 127.0.0.1，没有 token 或 token 不对一律 403。
    """

    def __init__(self, port: int, handler: Callable[[WSConnection], Awaitable[None]],
                 host: str = "127.0.0.1", token: str = "",
                 rpc: Optional[Callable[[str, dict], Awaitable[dict]]] = None) -> None:
        self.port = port
        self.host = host
        self._handler = handler
        self._rpc = rpc
        self.token = token
        self._server: Optional[asyncio.AbstractServer] = None
        self.connections = 0

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._client, self.host, self.port)
        sockets = self._server.sockets or []
        if sockets:
            self.port = sockets[0].getsockname()[1]

    async def _client(self, reader: asyncio.StreamReader,
                      writer: asyncio.StreamWriter) -> None:
        try:
            info = await read_head(reader)
            if info is None:
                return
            path = str(info.get("path") or "")
            if (self._rpc is not None and str(info.get("method") or "").upper() == "POST"
                    and path.split("?")[0].rstrip("/").endswith("/artex-browser-bridge/v1/rpc")):
                await self._serve_rpc(reader, writer, info)
                return
            ok, _path = await _handshake(reader, writer, request=info)
            if not ok:
                return
            self.connections += 1
            conn = WSConnection(reader, writer)
            try:
                await self._handler(conn)
            finally:
                await conn.close()
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass

    def set_rpc(self, rpc: Optional[Callable[[str, dict], Awaitable[dict]]]) -> None:
        """桥起好、知道实际端口之后再挂 RPC（端口要到 listen 之后才确定）。"""
        self._rpc = rpc

    async def _serve_rpc(self, reader: asyncio.StreamReader,
                         writer: asyncio.StreamWriter, info: dict) -> None:
        headers = info.get("headers") or {}
        try:
            length = int(headers.get("content-length") or 0)
        except ValueError:
            length = 0
        if length > _MAX_HEAD:
            return
        body = b""
        if length:
            try:
                body = await asyncio.wait_for(reader.readexactly(length), timeout=10)
            except Exception:  # noqa: BLE001
                return
        token = headers.get("x-artex-bridge-token", "")
        if not self.token or not hmac.compare_digest(token, self.token):
            await self._reply(writer, {"ok": False, "error": "unauthorized"},
                              status="403 Forbidden")
            return
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
            if not isinstance(payload, dict):
                raise ValueError("rpc body 必须是对象")
            result = await self._rpc(str(payload.get("method") or ""),  # type: ignore[misc]
                                     payload.get("params") or {})
            await self._reply(writer, {"ok": True, **(result or {})})
        except Exception as exc:  # noqa: BLE001
            await self._reply(writer, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    @staticmethod
    async def _reply(writer: asyncio.StreamWriter, payload: dict,
                     status: str = "200 OK") -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        writer.write((f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n"
                      f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n").encode("ascii")
                     + body)
        try:
            await writer.drain()
        except Exception:  # noqa: BLE001
            pass

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            try:
                await self._server.wait_closed()
            except Exception:  # noqa: BLE001
                pass
            self._server = None
