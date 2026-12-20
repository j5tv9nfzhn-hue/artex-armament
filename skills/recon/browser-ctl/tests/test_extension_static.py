# -*- coding: utf-8 -*-
"""扩展本身的静态检查：manifest 合法、worker 能按 module 解析。

这组测试的由来：`probe` 与端口探测函数重名，脚本模式下不报错，但 MV3 的
`type: module` worker 是重复声明即 SyntaxError，整个扩展静默不启动。
`node --check` 也发现不了，只有按 module 解析才拦得住。
"""
from __future__ import annotations

import json
import pathlib
import re

EXT_DIR = pathlib.Path(__file__).resolve().parents[1] / "extension"


def test_manifest_is_valid_mv3():
    manifest = json.loads((EXT_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    assert manifest["background"]["service_worker"] == "service-worker.js"
    assert manifest["background"]["type"] == "module"
    assert (EXT_DIR / manifest["background"]["service_worker"]).is_file()
    for permission in ("debugger", "tabs", "scripting", "alarms"):
        assert permission in manifest["permissions"]
    assert "<all_urls>" in manifest["host_permissions"]


def test_worker_declares_each_top_level_name_once():
    """module worker 里重复声明同名函数会让整个 worker 起不来。"""
    source = (EXT_DIR / "service-worker.js").read_text(encoding="utf-8")
    names = re.findall(r"^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(", source, re.M)
    duplicates = sorted({name for name in names if names.count(name) > 1})
    assert duplicates == [], f"重复声明：{duplicates}"


def test_worker_handles_bridge_protocol_methods():
    source = (EXT_DIR / "service-worker.js").read_text(encoding="utf-8")
    for method in ("tabs.list", "tabs.create", "tabs.activate", "attach", "send",
                   "probe", "eval", "screenshot"):
        assert f'case "{method}"' in source, f"扩展没有处理 {method}"
