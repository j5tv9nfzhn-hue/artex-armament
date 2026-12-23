#!/usr/bin/env python3
"""Windows 执行层统一入口（stdlib only）。

子命令
  run   --shell {pwsh,powershell,cmd,bash} [--timeout 120] [--cwd DIR] -- <command>
        统一 UTF-8、超时、JSON 输出；避免引号/编码/路径踩雷。
  map   <command>
        打印 Linux 命令的 Windows 等价写法（只做首 token 映射，复杂命令给建议）。
  check <tool> [<tool> ...]
        检查工具是否在 PATH（等价 Get-Command / command -v）。

示例
  python scripts/win_exec.py run --shell pwsh -- "Get-ChildItem C:\\path"
  python scripts/win_exec.py run --shell bash -- "rg -n foo ."
  python scripts/win_exec.py map "grep -r foo ."
  python scripts/win_exec.py check rg curl.exe python
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

UTF8_SETUP = (
    "chcp 65001 > $null; "
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    "$OutputEncoding = [Text.Encoding]::UTF8; "
)

MAPPING = {
    "grep": ("Select-String", "grep 是 Unix 命令；用 Select-String -Pattern <pat> -Path <path>"),
    "rg": ("rg", "若未安装 rg，用 Select-String；先 Get-Command rg"),
    "head": ("Get-Content -TotalCount N", "head -n N -> Get-Content -TotalCount N"),
    "tail": ("Get-Content -Tail N", "tail -n N -> Get-Content -Tail N"),
    "cat": ("Get-Content", "cat -> Get-Content"),
    "ls": ("Get-ChildItem", "ls -> Get-ChildItem"),
    "find": ("Get-ChildItem -Recurse -Filter", "find . -name x -> Get-ChildItem -Recurse -Filter x"),
    "curl": ("curl.exe", "curl 是 Invoke-WebRequest 别名；用 curl.exe"),
    "dig": ("Resolve-DnsName", "dig -> Resolve-DnsName"),
    "nslookup": ("Resolve-DnsName", "nslookup -> Resolve-DnsName（或 nslookup.exe）"),
    "nc": ("Test-NetConnection", "nc -zv host port -> Test-NetConnection host -Port port"),
    "nmap": ("nmap.exe", "先 Get-Command nmap；未安装则跳过并记录"),
    "python3": ("python / py -3", "python3 -> python 或 py -3"),
    "export": ("$env:X = '1'", "export X=1 -> $env:X = '1'（仅当前进程）"),
    "chmod": ("（不需要）", "Windows 无执行位；跳过"),
    "sed": ("Python / -replace", "复杂替换用 Python；简单替换用 (Get-Content) -replace"),
    "xargs": ("ForEach-Object", "xargs -> ForEach-Object"),
    "which": ("Get-Command", "which x -> Get-Command x"),
}


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def _env() -> dict:
    env = dict(os.environ)
    env.update({
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    })
    return env


def _run(shell: str, command: str, timeout: int, cwd: str | None) -> dict:
    if shell == "pwsh":
        argv = ["pwsh", "-NoProfile", "-Command", UTF8_SETUP + command]
    elif shell == "powershell":
        argv = ["powershell", "-NoProfile", "-Command", UTF8_SETUP + command]
    elif shell == "cmd":
        argv = ["cmd", "/c", "chcp 65001 > nul & " + command]
    elif shell == "bash":
        argv = ["bash", "-lc", command]
    else:
        raise SystemExit(f"unknown shell: {shell}")

    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=cwd,
            env=_env(),
        )
        return {
            "ok": proc.returncode == 0,
            "exit": proc.returncode,
            "shell": shell,
            "command": command,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "exit": -1,
            "shell": shell,
            "command": command,
            "stdout": (exc.stdout or "") if isinstance(exc.stdout, str) else "",
            "stderr": f"timeout after {timeout}s",
        }
    except FileNotFoundError as exc:
        return {
            "ok": False,
            "exit": -2,
            "shell": shell,
            "command": command,
            "stdout": "",
            "stderr": f"shell not found: {exc}",
        }


def main() -> int:
    _utf8_stdio()
    ap = argparse.ArgumentParser(description="Windows execution helper (UTF-8, timeout, JSON)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="run a command with UTF-8 and timeout")
    run.add_argument("--shell", choices=["pwsh", "powershell", "cmd", "bash"], default="powershell")
    run.add_argument("--timeout", type=int, default=120)
    run.add_argument("--cwd", default=None)
    run.add_argument("command", nargs=argparse.REMAINDER)

    mp = sub.add_parser("map", help="print the Windows equivalent of a Linux command")
    mp.add_argument("command", nargs=argparse.REMAINDER)

    ck = sub.add_parser("check", help="check tool availability")
    ck.add_argument("tools", nargs="+")

    args = ap.parse_args()

    if args.cmd == "run":
        command = " ".join(args.command).strip()
        if command.startswith("--"):
            command = command[2:].strip()
        if not command:
            print(json.dumps({"ok": False, "error": "empty command"}, ensure_ascii=False))
            return 2
        result = _run(args.shell, command, args.timeout, args.cwd)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1

    if args.cmd == "map":
        command = " ".join(args.command).strip()
        first = command.split()[0] if command.split() else ""
        if first in MAPPING:
            repl, note = MAPPING[first]
            print(json.dumps({"input": command, "windows": repl, "note": note}, ensure_ascii=False, indent=2))
        else:
            print(json.dumps({
                "input": command,
                "windows": None,
                "note": "无首 token 映射；先 Get-Command <tool> 确认存在，再按 PowerShell 语法改写",
            }, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "check":
        out = {t: shutil.which(t) for t in args.tools}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if all(out.values()) else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
