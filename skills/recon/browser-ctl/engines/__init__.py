# -*- coding: utf-8 -*-
"""引擎注册表（对应 grokRegister-cpa 的 email_providers/__init__.py：一个 config 键选后端）。"""
from __future__ import annotations

from typing import Any, Dict, List

from . import cdp, chrome, extension, patchright, protocol

ENGINES: Dict[str, Any] = {
    "chrome": chrome,
    "protocol": protocol,
    "extension": extension,
    "cdp": cdp,
    "patchright": patchright,
}

ALIAS = {
    "browser": "chrome",
    "drission": "chrome",
    "http": "protocol",
    "curl": "protocol",
    "requests": "protocol",
    "ext": "extension",
    "bridge": "extension",
    "real": "extension",
    "native": "cdp",
    "zero": "cdp",
    "pr": "patchright",
    "stealth": "patchright",
}


def resolve(name: str) -> str:
    key = str(name or "chrome").strip().lower()
    key = ALIAS.get(key, key)
    if key == "hybrid":
        return "hybrid"
    return key if key in ENGINES else "chrome"


def get_engine(name: str):
    return ENGINES[resolve(name)]


def names() -> List[str]:
    return sorted(ENGINES)
