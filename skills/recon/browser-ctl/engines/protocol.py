# -*- coding: utf-8 -*-
"""protocol 引擎：不开浏览器就能复放浏览器会话的 HTTP 请求。

对应 grokRegister-cpa 的 protocol_signup.py 定位：协议优先，浏览器只为拿 cookie/cf_clearance。
"""
from __future__ import annotations

import os
import time
from typing import Dict, List, Optional

import protocol_http as ph
import session_store as ss
from config import load_config, resolve_dir
from engines.common import normalize_url

NAME = "protocol"


def _cfg() -> Dict:
    import browser_session as bs

    return bs.cfg() or load_config()


def _evidence_dir() -> str:
    return resolve_dir(_cfg(), "evidence_dir", "evidence")


def _state_dir() -> str:
    return resolve_dir(_cfg(), "storage_state_dir", "storage_state")


def _pick_state(state_path: str, url: str, use_state: bool) -> Optional[Dict]:
    """显式路径 > 按主机名找最近导出 > 不用。"""
    if state_path:
        return ss.load_state(state_path)
    if not use_state:
        return None
    from engines.common import host_of

    latest = ss.latest_state(_state_dir(), host_of(url))
    return ss.load_state(latest) if latest else None


def status() -> Dict:
    chain = list(ph.IMPERSONATE_CHAIN)
    states = []
    if os.path.isdir(_state_dir()):
        states = sorted((n for n in os.listdir(_state_dir())
                         if n.endswith(".storage_state.json")), reverse=True)[:5]
    return {"engine": NAME, "impersonate_chain": chain, "proxy": str(_cfg().get("proxy") or ""),
            "state_dir": _state_dir(), "latest_states": states}


def http_request(method: str = "GET", url: str = "", headers: Optional[Dict] = None,
                 params: Optional[Dict] = None, data=None, payload=None,
                 cookies: Optional[Dict] = None, state_path: str = "",
                 use_state: bool = True, timeout: float = 0,
                 impersonate: str = "", allow_redirects: bool = True,
                 as_curl_only: bool = False, reveal: bool = False) -> Dict:
    target = normalize_url(url)
    if as_curl_only:
        return {"engine": NAME, "curl": ph.as_curl(method, target, headers, data, cookies,
                                                   reveal=reveal)}

    cfg = _cfg()
    state = _pick_state(state_path, target, use_state)
    client = ph.ProtocolClient(cfg)
    result = client.request(
        method=method, url=target,
        headers={str(k): str(v) for k, v in (headers or {}).items()} or None,
        params={str(k): str(v) for k, v in (params or {}).items()} or None,
        data=data, payload=payload,
        cookies={str(k): str(v) for k, v in (cookies or {}).items()} or None,
        state=state,
        timeout=float(timeout) if timeout else None,
        impersonate=impersonate or None,
        allow_redirects=bool(allow_redirects),
        evidence_dir=_evidence_dir(), reveal=reveal)
    if state:
        result["state_source"] = state_path or "按主机名匹配的最近导出"
    result["curl"] = ph.as_curl(method, target, headers, data, cookies, reveal=reveal)
    return result


def _one_row(i: int, spec: Dict, body_limit: int = 200) -> Dict:
    if not isinstance(spec, dict):
        return {"i": i, "error": "元素必须是对象"}
    try:
        one = http_request(**spec)
        return {"i": i, "status": one["status"], "url": one["url"],
                "body_len": one["body_len"], "impersonate": one["impersonate"],
                "body_head": str(one["body"])[:max(0, int(body_limit or 200))]}
    except Exception as exc:  # noqa: BLE001
        return {"i": i, "error": f"{type(exc).__name__}: {exc}"}


def batch(requests: List[Dict], stop_on_error: bool = False,
          concurrency: int = 0, body_limit: int = 200) -> Dict:
    """批量复放（浏览器内核做不到，这是 protocol 引擎的存在理由）。

    并发**不设自带上限**：`concurrency<=0`（默认）就按请求条数开满，显式给多少就多少——
    ARTEX 自己的 worker 并发与 planner 下发意图决定节奏，MCP 不再偷偷压一半。
    每个线程复用自己的连接，结果按请求顺序返回；`stop_on_error` 语义只在串行成立，传了就串行。
    """
    items = list(requests or [])
    wanted = int(concurrency or 0)
    if wanted <= 0:
        workers = max(1, len(items))
    else:
        workers = wanted
    if stop_on_error or workers == 1 or len(items) <= 1:
        started = time.monotonic()
        rows: List[Dict] = []
        for i, spec in enumerate(items, start=1):
            row = _one_row(i, spec, body_limit)
            rows.append(row)
            if stop_on_error and "error" in row:
                break
        return {"total": len(rows), "rows": rows, "concurrency": 1,
                "concurrency_requested": wanted or "auto",
                "elapsed_s": round(time.monotonic() - started, 3)}

    from concurrent.futures import ThreadPoolExecutor

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_one_row, i, spec, body_limit)
                   for i, spec in enumerate(items, start=1)]
        rows = [future.result() for future in futures]
    return {"total": len(rows), "rows": rows, "concurrency": workers,
            "concurrency_requested": wanted or "auto",
            "elapsed_s": round(time.monotonic() - started, 3)}
