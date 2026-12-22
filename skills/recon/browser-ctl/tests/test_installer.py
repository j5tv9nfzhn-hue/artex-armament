# -*- coding: utf-8 -*-
"""安装器过滤：本地配置 / profile / 证据 / 缓存不随技能复制。"""
import importlib.util
import pathlib


def _load_installer():
    root = pathlib.Path(__file__).resolve().parents[4]
    path = root / "scripts" / "artex_arm.py"
    spec = importlib.util.spec_from_file_location("artex_arm_installer", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_installer_skips_runtime_artifacts():
    mod = _load_installer()
    for rel in ("config.json", "profiles/A/chrome-profile/Cookies",
                "evidence/http.json", "screenshots/a.png", "storage_state/a.storage_state.json",
                "__pycache__/x.pyc", ".pytest_cache/v", "rpc.token", "daemon.log"):
        assert mod._is_runtime_artifact(pathlib.Path(rel)), rel
    for rel in ("config.example.json", "mcp_server.py", "engines/cdp.py",
                "references/tools.md", ".gitignore"):
        assert not mod._is_runtime_artifact(pathlib.Path(rel)), rel
