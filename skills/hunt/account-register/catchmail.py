#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""catchmail.io 临时邮箱客户端（stdlib only）。

子命令
  new    生成随机地址
  inbox  列出收件箱邮件
  read   读取单封邮件正文
  code   提取验证码 / 确认链接
  wait   轮询等待新邮件（默认间隔遵守匿名限速 1 请求/20 秒）

示例
  python -X utf8 catchmail.py new
  python -X utf8 catchmail.py inbox --address abc123@catchmail.io
  python -X utf8 catchmail.py read --address abc123@catchmail.io --id <id>
  python -X utf8 catchmail.py code --address abc123@catchmail.io
  python -X utf8 catchmail.py wait --address abc123@catchmail.io
"""
from __future__ import annotations

import argparse
import json
import random
import re
import string
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime

DEFAULT_API_BASE = "https://api.catchmail.io"
DEFAULT_DOMAIN = "catchmail.io"
DEFAULT_HTTP_TIMEOUT = 30.0
DEFAULT_RETRIES = 4
DEFAULT_RETRY_AFTER = 20.0
DEFAULT_WAIT_INTERVAL = 21.0
DEFAULT_WAIT_TIMEOUT = 300.0

CODE_KEYWORDS = (
    r"(?:(?<![A-Za-z])(?:verification\s*code|verify\s*code|security\s*code|login\s*code"
    r"|one[- ]?time\s*(?:code|password)?|otp|passcode|code|pin)(?![A-Za-z])"
    r"|验证码|校验码|确认码|动态码)"
)


class CatchmailError(Exception):
    pass


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _build_opener(proxy: str | None) -> urllib.request.OpenerDirector:
    if proxy:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    return urllib.request.build_opener()


def _retry_after_seconds(headers, default: float = DEFAULT_RETRY_AFTER) -> float:
    raw = headers.get("Retry-After") if headers else None
    if not raw:
        return default
    raw = str(raw).strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(raw).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
        return default


def _request_json(
    method: str,
    url: str,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    proxy: str | None = None,
    retries: int = DEFAULT_RETRIES,
    opener: urllib.request.OpenerDirector | None = None,
    sleep=time.sleep,
):
    opener = opener or _build_opener(proxy)
    attempt = 0
    while True:
        req = urllib.request.Request(
            url,
            method=method,
            headers={
                "Accept": "application/json",
                "User-Agent": "artex-account-register/1.0",
            },
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                if not body.strip():
                    return {}
                try:
                    return json.loads(body)
                except json.JSONDecodeError:
                    return {"raw": body}
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < retries:
                wait = _retry_after_seconds(exc.headers)
                attempt += 1
                sleep(wait)
                continue
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:  # noqa: BLE001
                pass
            raise CatchmailError(f"HTTP {exc.code} {method} {url}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise CatchmailError(f"network error {method} {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise CatchmailError(f"timeout {method} {url}") from exc


def _mailbox_url(api_base: str, address: str, page: int = 1, page_size: int = 50) -> str:
    query = urllib.parse.urlencode(
        {"address": address, "page": page, "page_size": page_size}
    )
    return f"{api_base.rstrip('/')}/api/v1/mailbox?{query}"


def _message_url(api_base: str, msg_id: str, address: str) -> str:
    query = urllib.parse.urlencode({"mailbox": address})
    quoted = urllib.parse.quote(str(msg_id), safe="")
    return f"{api_base.rstrip('/')}/api/v1/message/{quoted}?{query}"


def _normalize_message(item: dict) -> dict:
    sender = item.get("from") or item.get("sender") or item.get("from_address") or item.get("from_email") or ""
    if isinstance(sender, dict):
        sender = sender.get("address") or sender.get("email") or sender.get("name") or ""
    msg_id = item.get("id") or item.get("message_id") or item.get("mail_id") or item.get("uid") or ""
    date = (
        item.get("date")
        or item.get("created_at")
        or item.get("received_at")
        or item.get("time")
        or item.get("timestamp")
        or ""
    )
    preview = item.get("preview") or item.get("snippet") or item.get("text_preview") or item.get("intro") or ""
    return {
        "id": _as_text(msg_id),
        "from": _as_text(sender),
        "subject": _as_text(item.get("subject") or item.get("title") or ""),
        "date": _as_text(date),
        "preview": _as_text(preview),
    }


def _extract_messages(payload) -> list[dict]:
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = None
        for key in ("messages", "mails", "emails", "items", "data", "results", "list"):
            value = payload.get(key)
            if isinstance(value, list):
                items = value
                break
            if isinstance(value, dict):
                for sub in ("messages", "mails", "emails", "items", "list"):
                    if isinstance(value.get(sub), list):
                        items = value[sub]
                        break
                if items is not None:
                    break
        if items is None:
            items = []
    else:
        items = []
    return [_normalize_message(item) for item in items if isinstance(item, dict)]


def _parse_to(value) -> str:
    if isinstance(value, list):
        return ", ".join(_as_text(item) for item in value)
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return ", ".join(_as_text(item) for item in parsed)
        except json.JSONDecodeError:
            pass
    return _as_text(value)


def _normalize_full(payload) -> dict:
    if isinstance(payload, list):
        payload = payload[0] if payload else {}
    if not isinstance(payload, dict):
        return {"raw": payload}
    item = payload
    if "data" in item and isinstance(item["data"], dict) and not any(
        key in item for key in ("text", "html", "subject")
    ):
        item = item["data"]
    if "message" in item and isinstance(item["message"], dict) and not any(
        key in item for key in ("text", "html", "subject")
    ):
        item = item["message"]
    out = _normalize_message(item)
    out["to"] = _parse_to(item.get("to") or item.get("recipient") or item.get("mailbox") or "")
    text_value = item.get("text") or item.get("text_body") or item.get("plain") or ""
    html_value = item.get("html") or item.get("html_body") or item.get("body_html") or ""
    attachments = item.get("attachments") or []
    body_value = item.get("body")
    if isinstance(body_value, dict):
        if not text_value:
            text_value = body_value.get("text") or body_value.get("plain") or ""
        if not html_value:
            html_value = body_value.get("html") or body_value.get("body_html") or ""
        if not attachments and body_value.get("attachments"):
            attachments = body_value["attachments"]
    elif isinstance(body_value, str) and not text_value:
        text_value = body_value
    if isinstance(text_value, str) and text_value.lstrip().startswith("{"):
        try:
            inner = json.loads(text_value)
        except json.JSONDecodeError:
            inner = None
        if isinstance(inner, dict) and ("text" in inner or "html" in inner):
            if not html_value:
                html_value = inner.get("html") or ""
            text_value = inner.get("text") or ""
            if not attachments and inner.get("attachments"):
                attachments = inner["attachments"]
    out["text"] = _as_text(text_value)
    out["html"] = _as_text(html_value)
    if isinstance(attachments, dict):
        attachments = [attachments]
    out["attachments"] = []
    for att in attachments if isinstance(attachments, list) else []:
        if not isinstance(att, dict):
            continue
        out["attachments"].append(
            {
                "filename": _as_text(att.get("filename") or att.get("name") or ""),
                "content_type": _as_text(
                    att.get("content_type") or att.get("mime") or att.get("type") or ""
                ),
                "size": att.get("size") or att.get("length") or 0,
                "download_url": _as_text(att.get("download_url") or att.get("url") or ""),
            }
        )
    return out


def _strip_html(html: str) -> str:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", text).strip()


def extract_codes(text: str) -> list[str]:
    codes: list[str] = []

    def add(value: str) -> None:
        value = value.strip()
        if value and value not in codes:
            codes.append(value)

    for match in re.finditer(CODE_KEYWORDS + r"[^0-9A-Za-z]{0,24}([A-Za-z0-9]{4,8})", text, flags=re.I):
        add(match.group(1))
    for match in re.finditer(r"(?<!\d)(\d{6})(?!\d)", text):
        add(match.group(1))
    return codes


def extract_links(text: str) -> list[str]:
    links: list[str] = []
    for match in re.finditer(r"https?://[^\s<>\"'）)】\]]+", text):
        url = match.group(0).rstrip(".,;:!?。，；：！？")
        if url and url not in links:
            links.append(url)
    return links


def _fetch_inbox(args, address: str, page: int = 1, page_size: int = 50) -> list[dict]:
    url = _mailbox_url(args.api_base, address, page=page, page_size=page_size)
    payload = _request_json(
        "GET",
        url,
        timeout=args.http_timeout,
        proxy=args.proxy,
        retries=args.retries,
    )
    return _extract_messages(payload)


def _fetch_message(args, address: str, msg_id: str) -> dict:
    url = _message_url(args.api_base, msg_id, address)
    payload = _request_json(
        "GET",
        url,
        timeout=args.http_timeout,
        proxy=args.proxy,
        retries=args.retries,
    )
    return _normalize_full(payload)


def _message_text(message: dict) -> str:
    parts = [message.get("text") or ""]
    if message.get("html"):
        parts.append(_strip_html(message["html"]))
    return "\n".join(part for part in parts if part)


def cmd_new(args) -> dict:
    length = max(6, args.length)
    alphabet = string.ascii_lowercase + string.digits
    local = random.choice(string.ascii_lowercase) + "".join(
        random.choice(alphabet) for _ in range(length - 1)
    )
    if args.local:
        local = args.local
    if args.tag:
        local = f"{local}+{args.tag}"
    return {
        "ok": True,
        "address": f"{local}@{args.domain}",
        "service": "catchmail.io",
        "api_base": args.api_base,
    }


def cmd_inbox(args) -> dict:
    messages = _fetch_inbox(args, args.address, page=args.page, page_size=args.page_size)
    return {
        "ok": True,
        "address": args.address,
        "page": args.page,
        "page_size": args.page_size,
        "count": len(messages),
        "messages": messages,
    }


def cmd_read(args) -> dict:
    message = _fetch_message(args, args.address, args.id)
    return {"ok": True, "address": args.address, "message": message}


def cmd_code(args) -> dict:
    if args.id:
        message = _fetch_message(args, args.address, args.id)
        messages = [message]
    else:
        listed = _fetch_inbox(args, args.address, page=1, page_size=args.page_size)
        messages = []
        for item in listed[: max(1, args.limit)]:
            if item.get("id"):
                messages.append(_fetch_message(args, args.address, item["id"]))
            else:
                messages.append(item)
    for message in messages:
        text = _message_text(message)
        codes = extract_codes(text)
        links = extract_links(text)
        if codes or links:
            return {
                "ok": True,
                "address": args.address,
                "message_id": message.get("id") or None,
                "from": message.get("from") or "",
                "subject": message.get("subject") or "",
                "codes": codes,
                "links": links,
                "text_excerpt": text[:500],
            }
    if not messages:
        return {
            "ok": True,
            "address": args.address,
            "message_id": None,
            "codes": [],
            "links": [],
            "note": "inbox empty",
        }
    message = messages[0]
    text = _message_text(message)
    return {
        "ok": True,
        "address": args.address,
        "message_id": message.get("id") or None,
        "from": message.get("from") or "",
        "subject": message.get("subject") or "",
        "codes": [],
        "links": [],
        "text_excerpt": text[:500],
    }


def cmd_wait(args) -> dict:
    started = time.monotonic()
    deadline = started + max(0.0, args.timeout)
    baseline = {
        item["id"]
        for item in _fetch_inbox(args, args.address, page=1, page_size=args.page_size)
        if item.get("id")
    }
    while True:
        elapsed = time.monotonic() - started
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return {
                "ok": False,
                "found": False,
                "error": "timeout",
                "address": args.address,
                "waited": round(elapsed, 2),
            }
        sleep_for = min(max(0.0, args.interval), remaining)
        if sleep_for > 0:
            time.sleep(sleep_for)
        listed = _fetch_inbox(args, args.address, page=1, page_size=args.page_size)
        fresh = [item for item in listed if item.get("id") and item["id"] not in baseline]
        if not fresh:
            continue
        message = _fetch_message(args, args.address, fresh[0]["id"])
        text = _message_text(message)
        return {
            "ok": True,
            "found": True,
            "address": args.address,
            "waited": round(time.monotonic() - started, 2),
            "message": message,
            "codes": extract_codes(text),
            "links": extract_links(text),
        }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="catchmail.io 临时邮箱客户端（stdlib only）"
    )
    parser.add_argument("--api-base", default=DEFAULT_API_BASE, help="API base URL")
    parser.add_argument("--proxy", default=None, help="HTTP(S) proxy URL（默认走环境变量代理）")
    parser.add_argument("--http-timeout", type=float, default=DEFAULT_HTTP_TIMEOUT, help="单次 HTTP 超时秒数")
    parser.add_argument("--retries", type=int, default=DEFAULT_RETRIES, help="429 重试次数")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new", help="生成随机地址")
    p_new.add_argument("--domain", default=DEFAULT_DOMAIN)
    p_new.add_argument("--local", default=None, help="指定本地部分（默认随机）")
    p_new.add_argument("--tag", default=None, help="加 +tag 共享基础邮箱")
    p_new.add_argument("--length", type=int, default=10)
    p_new.set_defaults(func=cmd_new)

    p_inbox = sub.add_parser("inbox", help="列出收件箱邮件")
    p_inbox.add_argument("--address", required=True)
    p_inbox.add_argument("--page", type=int, default=1)
    p_inbox.add_argument("--page-size", type=int, default=50)
    p_inbox.set_defaults(func=cmd_inbox)

    p_read = sub.add_parser("read", help="读取单封邮件正文")
    p_read.add_argument("--address", required=True)
    p_read.add_argument("--id", required=True)
    p_read.set_defaults(func=cmd_read)

    p_code = sub.add_parser("code", help="提取验证码 / 确认链接")
    p_code.add_argument("--address", required=True)
    p_code.add_argument("--id", default=None)
    p_code.add_argument("--limit", type=int, default=3)
    p_code.add_argument("--page-size", type=int, default=20)
    p_code.set_defaults(func=cmd_code)

    p_wait = sub.add_parser("wait", help="轮询等待新邮件")
    p_wait.add_argument("--address", required=True)
    p_wait.add_argument("--interval", type=float, default=DEFAULT_WAIT_INTERVAL)
    p_wait.add_argument("--timeout", type=float, default=DEFAULT_WAIT_TIMEOUT)
    p_wait.add_argument("--page-size", type=int, default=20)
    p_wait.set_defaults(func=cmd_wait)
    return parser


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", True) else 1
    except CatchmailError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    except KeyboardInterrupt:
        print(json.dumps({"ok": False, "error": "interrupted"}, ensure_ascii=False))
        return 130
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
