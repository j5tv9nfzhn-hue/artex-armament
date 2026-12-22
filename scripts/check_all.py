#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""静态门禁单入口（N9）：一条命令跑完静态完工检查。

检查项：
  1. pytest（browser-ctl 单测）
  2. artex_arm verify（技能数 / listing / 正文体积 / 区间，并与 catalog 实测值比对）
  3. 文档数字核对（技能数 / listing / 正文区间 / 描述上限 / 工具数 / 单测数 / 门禁数 / 模板门槛）
  4. 矛盾扫描（跨文档数字与口径互相矛盾）
  5. check_prompt_keywords（禁用提示词关键词）
  6. audit SQL 语法校验（有 psql + DSN 时真跑；否则静态检查）
  7. 生成物哈希对比（在临时目录重生成 apply.sql / task-templates.sql）
  8. 冲突预检（shell 纪律 / 并行措辞 / 验证优先 / 脱敏口径 / 体积区间）

全绿才算「静态完工」；任一红退出码 1。

用法：
    python scripts/check_all.py
    set ARTEX_DSN=postgres://...   # 可选：让 audit SQL 真跑一遍
    set PSQL=C:\\path\\psql.exe     # 可选：显式指定 psql
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def _run(cmd: list[str], cwd: Path = ROOT, env: dict | None = None,
         timeout: int = 900) -> tuple[int, str, str]:
    merged = dict(os.environ)
    merged["PYTHONDONTWRITEBYTECODE"] = "1"
    merged["PYTHONIOENCODING"] = "utf-8"
    if env:
        merged.update(env)
    proc = subprocess.run(cmd, cwd=str(cwd), env=merged, capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          timeout=timeout)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _tail(text: str, n: int = 2) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " | ".join(lines[-n:]) if lines else ""


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def check_pytest() -> tuple[bool, str]:
    code, out, err = _run([PY, "-m", "pytest", "skills/recon/browser-ctl/tests",
                           "-q", "-p", "no:cacheprovider"])
    ok = code == 0 and re.search(r"\d+\s+passed", out) is not None
    return ok, _tail(out + "\n" + err, 2)


def _parse_verify(out: str) -> tuple[dict[str, tuple[int, int]], int, int, int]:
    rows: dict[str, tuple[int, int]] = {}
    for line in out.splitlines():
        match = re.match(r"^(\S+)\s+(\S+)\s+(\d+)\s+(\d+)\s+(\S+)\s*$", line)
        if match and match.group(1) != "category":
            rows[match.group(2)] = (int(match.group(3)), int(match.group(4)))
    match = re.search(r"(\d+)\s*个技能，全可见 listing = (\d+) / (\d+)", out)
    if not match:
        return rows, 0, 0, 0
    return rows, int(match.group(1)), int(match.group(2)), int(match.group(3))


def check_verify() -> tuple[bool, str]:
    code, out, err = _run([PY, "scripts/artex_arm.py", "verify"])
    if code != 0:
        return False, _tail(out + "\n" + err, 2)
    rows, count, listing, budget = _parse_verify(out)
    problems: list[str] = []
    if count != 12:
        problems.append(f"技能数 {count} != 12")
    if not rows:
        problems.append("verify 输出里没有解析到技能行")
    if listing > budget:
        problems.append(f"listing {listing} > {budget}")
    catalog = _read("docs/catalog.md")
    cat_rows: dict[str, tuple[int, int]] = {}
    for line in catalog.splitlines():
        match = re.match(r"^\|\s*\w+\s*\|\s*`([^`]+)`\s*\|\s*([\d,]+)\s*\|\s*(\d+)\s*\|", line)
        if match:
            cat_rows[match.group(1)] = (int(match.group(2).replace(",", "")), int(match.group(3)))
    if set(cat_rows) != set(rows):
        problems.append(f"catalog 技能集合与 verify 不一致：{sorted(set(cat_rows) ^ set(rows))}")
    for name, (desc, chars) in rows.items():
        if name not in cat_rows:
            continue
        c_chars, c_desc = cat_rows[name]
        if c_chars != chars:
            problems.append(f"{name} 正文 {c_chars} != verify {chars}")
        if c_desc != desc:
            problems.append(f"{name} 描述 {c_desc} != verify {desc}")
    if rows:
        kb = sorted(round(chars / 1024, 1) for _, chars in rows.values())
        range_str = f"{kb[0]:.1f}–{kb[-1]:.1f} KB"
        listing_str = f"{listing:,} / {budget:,}"
        if listing_str not in catalog:
            problems.append(f"catalog 缺少实测 listing {listing_str}")
        if range_str not in catalog:
            problems.append(f"catalog 缺少实测区间 {range_str}")
        if range_str not in _read("docs/armament-model.md"):
            problems.append(f"armament-model 缺少实测区间 {range_str}")
    detail = f"{count} 技能 · listing {listing}/{budget} · 正文 {range_str if rows else '-'}"
    if problems:
        return False, detail + "；" + "；".join(problems)
    return True, detail


def _read_optional(rel: str) -> str:
    path = ROOT / rel
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _collect_test_count() -> int:
    code, out, err = _run([PY, "-m", "pytest", "skills/recon/browser-ctl/tests",
                           "--collect-only", "-q", "-p", "no:cacheprovider"])
    if code != 0:
        return 0
    match = re.search(r"(\d+)\s+tests?\s+collected", out)
    return int(match.group(1)) if match else 0


def _tool_counts() -> tuple[int, int]:
    code, out, err = _run([PY, "-c",
                           "import sys; sys.path.insert(0, 'skills/recon/browser-ctl'); "
                           "import mcp_server as m; print(len(m.TOOLS))"])
    tool_count = 0
    if code == 0 and out.strip():
        try:
            tool_count = int(out.strip().splitlines()[-1])
        except ValueError:
            tool_count = 0
    legacy_count = 0
    path = ROOT / "skills/recon/browser-ctl/tests/test_mcp.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "legacy" for t in node.targets)):
                legacy_count = len(ast.literal_eval(node.value))
                break
    except (OSError, SyntaxError, ValueError):
        pass
    return tool_count, legacy_count


def _core_rule_count() -> int:
    path = ROOT / "scripts/gen_task_templates.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if (isinstance(node, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "CORE" for t in node.targets)):
                core = ast.literal_eval(node.value)
                nums = [int(m.group(1)) for line in core.splitlines()
                        if (m := re.match(r"^(\d+)\.", line))]
                if not nums:
                    return 0
                seq = [nums[0]]
                for number in nums[1:]:
                    if number == seq[-1] + 1:
                        seq.append(number)
                    else:
                        seq = [number]
                return len(seq)
    except (OSError, SyntaxError, ValueError):
        pass
    return 0


def _category_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in sorted((ROOT / "skills").glob("*/*/SKILL.md")):
        category = path.parent.parent.name
        counts[category] = counts.get(category, 0) + 1
    return counts


def check_doc_numbers() -> tuple[bool, str]:
    """核对当前文档里声明的数字与实测值，避免手工维护漂移。"""
    code, out, err = _run([PY, "scripts/artex_arm.py", "verify"])
    if code != 0:
        return False, "verify 失败，无法核对文档数字"
    rows, count, listing, budget = _parse_verify(out)
    if not rows:
        return False, "verify 输出无法解析"
    kb = sorted(round(chars / 1024, 1) for _, chars in rows.values())
    range_str = f"{kb[0]:.1f}–{kb[-1]:.1f} KB"
    max_desc = max(desc for desc, _ in rows.values())
    browser_chars = rows.get("browser-ctl", (0, 0))[1]
    pct = listing * 100 // budget if budget else 0
    test_count = _collect_test_count()
    tool_count, legacy_count = _tool_counts()
    new_count = tool_count - legacy_count if tool_count and legacy_count else 0
    core_rules = _core_rule_count()
    check_count = len(CHECKS)
    problems: list[str] = []
    if not test_count:
        problems.append("无法统计 pytest 用例数")
    if not tool_count:
        problems.append("无法统计 MCP 工具数")
    if not core_rules:
        problems.append("无法统计模板门槛条数")

    for rel in ("README.md", "docs/catalog.md", "docs/armament-model.md",
                "docs/check-all-report.txt"):
        text = _read_optional(rel)
        for match in re.finditer(r"listing\s*(?:占\s*)?\*{0,2}([\d,]+)\s*/\s*([\d,]+)", text):
            got = (int(match.group(1).replace(",", "")), int(match.group(2).replace(",", "")))
            if got != (listing, budget):
                problems.append(f"{rel} listing {got[0]}/{got[1]} != 实测 {listing}/{budget}")
        for match in re.finditer(r"listing[^\n]*?(\d+)%", text):
            if int(match.group(1)) != pct:
                problems.append(f"{rel} listing 占比 {match.group(1)}% != 实测 {pct}%")
        for match in re.finditer(r"正文\s*([\d.]+–[\d.]+\s*KB)", text):
            if match.group(1) != range_str:
                problems.append(f"{rel} 正文区间 {match.group(1)} != 实测 {range_str}")

    for rel in ("README.md",):
        for match in re.finditer(r"正文控制在\s*([\d.]+)–([\d.]+)\s*KB", _read_optional(rel)):
            low, high = float(match.group(1)), float(match.group(2))
            if not (low <= kb[0] and kb[-1] <= high):
                problems.append(f"{rel} 正文控制区间 {match.group(1)}–{match.group(2)} KB "
                                f"未覆盖实测 {range_str}")

    for rel in ("docs/catalog.md", "docs/armament-model.md"):
        for match in re.finditer(r"描述(?:全部)?\s*≤\s*(\d+)\s*字符", _read_optional(rel)):
            if int(match.group(1)) != max_desc:
                problems.append(f"{rel} 描述上限 {match.group(1)} != 实测 {max_desc}")

    for match in re.finditer(r"browser-ctl`?\s*正文\s*([\d,]+)\s*字符", _read_optional("README.md")):
        if int(match.group(1).replace(",", "")) != browser_chars:
            problems.append(f"README.md browser-ctl 正文 {match.group(1)} != 实测 {browser_chars}")

    for rel in ("README.md", "docs/demos/browser-ctl-demo.md",
                "skills/recon/browser-ctl/README.md", "docs/check-all-report.txt"):
        text = _read_optional(rel)
        for match in re.finditer(r"(\d+)\s+passed", text):
            if int(match.group(1)) != test_count:
                problems.append(f"{rel} passed {match.group(1)} != 实测 {test_count}")
        for match in re.finditer(r"(\d+)\s*个纯逻辑单测", text):
            if int(match.group(1)) != test_count:
                problems.append(f"{rel} 单测数 {match.group(1)} != 实测 {test_count}")

    tool_patterns = (
        (r"(\d+)\s*个\s*`?browser_\*`?\s*工具", "工具数"),
        (r"(\d+)\s*个\s*MCP\s*工具", "MCP 工具数"),
        (r"共\s*\*\*(\d+)\s*个工具", "工具数"),
        (r"发现\s*(\d+)\s*个工具", "工具数"),
        (r"(\d+)\s*个工具", "工具数"),
        (r"(\d+)\s*个方法", "方法数"),
        (r"(\d+)\s*工具", "工具数"),
    )
    for rel in ("README.md", "docs/catalog.md", "docs/install.md",
                "skills/recon/browser-ctl/SKILL.md", "skills/recon/browser-ctl/README.md",
                "skills/recon/browser-ctl/references/tools.md",
                "skills/recon/browser-ctl/engines/proxy.py"):
        text = _read_optional(rel)
        for pattern, label in tool_patterns:
            for match in re.finditer(pattern, text):
                if int(match.group(1)) != tool_count:
                    problems.append(f"{rel} {label} {match.group(1)} != 实测 {tool_count}")

    for rel in ("skills/recon/browser-ctl/README.md", "skills/recon/browser-ctl/SKILL.md"):
        text = _read_optional(rel)
        for match in re.finditer(r"新增\s*(\d+)\s*个", text):
            if int(match.group(1)) != new_count:
                problems.append(f"{rel} 新增工具数 {match.group(1)} != 实测 {new_count}")
        for match in re.finditer(r"(\d+)\s*个新增", text):
            if int(match.group(1)) != new_count:
                problems.append(f"{rel} 新增工具数 {match.group(1)} != 实测 {new_count}")
        for match in re.finditer(r"(\d+)\s*个沿用", text):
            if int(match.group(1)) != legacy_count:
                problems.append(f"{rel} 沿用工具数 {match.group(1)} != 实测 {legacy_count}")
        for line in text.splitlines():
            if "新增" in line and "个：" in line:
                names = re.findall(r"`(browser_[a-z0-9_]+)`", line)
                if names and len(names) != new_count:
                    problems.append(f"{rel} 新增工具清单 {len(names)} 个 != 实测 {new_count}")

    skill_patterns = (
        ("README.md", r"为什么是\s*(\d+)\s*个技能"),
        ("README.md", r"只保留\s*(\d+)\s*个"),
        ("README.md", r"全部\s*(\d+)\s*个可见"),
        ("docs/catalog.md", r"^(\d+)\s*个技能"),
        ("docs/catalog.md", r"\*\*(\d+)\s*个全部可见"),
        ("docs/armament-model.md", r"只保留\s*(\d+)\s*个"),
    )
    for rel, pattern in skill_patterns:
        for match in re.finditer(pattern, _read_optional(rel), re.M):
            if int(match.group(1)) != count:
                problems.append(f"{rel} 技能数 {match.group(1)} != 实测 {count}")

    diff = _read_optional("docs/differentiation.md")
    match = re.search(r"(\d+)\s*个：hunt（(\d+)）\+ discipline（(\d+)）\+ synthesis（(\d+)）\+ browser-ctl", diff)
    if match:
        total, hunt, discipline, synthesis = (int(x) for x in match.groups())
        cats = _category_counts()
        if (total != count or hunt != cats.get("hunt", 0)
                or discipline != cats.get("discipline", 0)
                or synthesis != cats.get("synthesis", 0)):
            problems.append("docs/differentiation.md 技能分组数字与实测不一致")

    for match in re.finditer(r"通用满血门槛（(\d+)\s*条", _read_optional("scripts/gen_task_templates.py")):
        if int(match.group(1)) != core_rules:
            problems.append(f"gen_task_templates.py 门槛条数 {match.group(1)} != 实测 {core_rules}")

    agent_count = 0
    agent_match = re.search(r"a\.key IN \(([^)]+)\)", _read_optional("scripts/artex_arm.py"))
    if agent_match:
        agent_count = len(re.findall(r"'[^']+'", agent_match.group(1)))
    if agent_count:
        catalog = _read_optional("docs/catalog.md")
        for match in re.finditer(r"只给真正要浏览器的\s*(\d+)\s*个", catalog):
            if int(match.group(1)) != agent_count:
                problems.append(f"docs/catalog.md MCP agent 绑定数 {match.group(1)} != 实测 {agent_count}")
        for match in re.finditer(r"写入这\s*(\d+)\s*行", catalog):
            if int(match.group(1)) != agent_count:
                problems.append(f"docs/catalog.md MCP agent 绑定行数 {match.group(1)} != 实测 {agent_count}")

    for rel in ("README.md", "docs/check-all-report.txt"):
        text = _read_optional(rel)
        for match in re.finditer(r"(\d+)/(\d+)\s*全绿", text):
            if (int(match.group(1)), int(match.group(2))) != (check_count, check_count):
                problems.append(f"{rel} 门禁数 {match.group(1)}/{match.group(2)} != 实测 {check_count}/{check_count}")
        for match in re.finditer(r"静态门禁：(\d+)/(\d+)\s*通过", text):
            if (int(match.group(1)), int(match.group(2))) != (check_count, check_count):
                problems.append(f"{rel} 门禁数 {match.group(1)}/{match.group(2)} != 实测 {check_count}/{check_count}")
    for match in re.finditer(r"(\d+)\s*项检查", _read_optional("docs/install.md")):
        if int(match.group(1)) != check_count:
            problems.append(f"docs/install.md 检查项 {match.group(1)} != 实测 {check_count}")

    detail = (f"{count} 技能 · listing {listing}/{budget} · 正文 {range_str} · "
              f"描述≤{max_desc} · 工具 {tool_count}（新增 {new_count}）· "
              f"单测 {test_count} · 门禁 {check_count} 项 · 模板门槛 {core_rules} 条")
    if problems:
        return False, detail + "；" + "；".join(problems)
    return True, detail


def check_contradictions() -> tuple[bool, str]:
    """扫描当前文档之间互相矛盾的数字与口径。"""
    docs = (
        "README.md",
        "docs/catalog.md",
        "docs/install.md",
        "docs/armament-model.md",
        "docs/differentiation.md",
        "docs/demos/browser-ctl-demo.md",
        "docs/check-all-report.txt",
        "skills/recon/browser-ctl/SKILL.md",
        "skills/recon/browser-ctl/README.md",
        "skills/recon/browser-ctl/references/tools.md",
        "skills/recon/browser-ctl/references/refs-and-locator.md",
        "skills/recon/browser-ctl/references/storage-state.md",
        "skills/recon/browser-ctl/references/network-capture.md",
    )
    texts = {rel: _read_optional(rel) for rel in docs}
    problems: list[str] = []

    def collect(pattern: str, flags: int = 0) -> dict[str, set[str]]:
        found: dict[str, set[str]] = {}
        for rel, text in texts.items():
            for match in re.finditer(pattern, text, flags):
                found.setdefault(match.group(1), set()).add(rel)
        return found

    def check_single(label: str, pattern: str, flags: int = 0) -> None:
        found = collect(pattern, flags)
        if len(found) > 1:
            detail = "；".join(f"{value}（{', '.join(sorted(rels))}）"
                              for value, rels in sorted(found.items()))
            problems.append(f"{label}互相矛盾：{detail}")

    def check_pair(label: str, pattern: str, flags: int = 0) -> None:
        found: dict[str, set[str]] = {}
        for rel, text in texts.items():
            for match in re.finditer(pattern, text, flags):
                key = f"{match.group(1).replace(',', '')}/{match.group(2).replace(',', '')}"
                found.setdefault(key, set()).add(rel)
        if len(found) > 1:
            detail = "；".join(f"{value}（{', '.join(sorted(rels))}）"
                              for value, rels in sorted(found.items()))
            problems.append(f"{label}互相矛盾：{detail}")

    check_single("测试通过数", r"(\d+)\s+passed")
    check_single("纯逻辑单测数", r"(\d+)\s*个纯逻辑单测")
    check_single("工具数", r"(\d+)\s*个工具")
    check_single("工具数", r"(\d+)\s*个\s*`?browser_\*`?\s*工具")
    check_single("工具数", r"(\d+)\s*个\s*MCP\s*工具")
    check_single("工具数", r"(\d+)\s*工具")
    check_single("方法数", r"(\d+)\s*个方法")
    check_single("新增工具数", r"新增\s*(\d+)\s*个")
    check_single("新增工具数", r"(\d+)\s*个新增")
    check_single("沿用工具数", r"(\d+)\s*个沿用")
    check_single("描述上限", r"描述(?:全部)?\s*≤\s*(\d+)\s*字符")
    check_single("正文区间", r"正文\s*([\d.]+–[\d.]+\s*KB)")
    check_pair("listing 数值", r"listing\s*(?:占\s*)?\*{0,2}([\d,]+)\s*/\s*([\d,]+)")
    check_single("技能数", r"为什么是\s*(\d+)\s*个技能")
    check_single("技能数", r"只保留\s*(\d+)\s*个")
    check_single("技能数", r"全部\s*(\d+)\s*个可见")
    check_single("技能数", r"^(\d+)\s*个技能", re.M)
    check_single("技能数", r"\*\*(\d+)\s*个全部可见")
    check_pair("门禁数", r"(\d+)/(\d+)\s*全绿")
    check_pair("门禁数", r"静态门禁：(\d+)/(\d+)\s*通过")

    default_engines: dict[str, set[str]] = {}
    for rel, text in texts.items():
        for match in re.finditer(r"默认(?:引擎)?(?:是|为|用|使用)?\s*(patchright|chrome|cdp|DrissionPage)", text):
            default_engines.setdefault(match.group(1).lower(), set()).add(rel)
        for match in re.finditer(r"engine`?\s*默认\s*`?(patchright|chrome|cdp)", text):
            default_engines.setdefault(match.group(1).lower(), set()).add(rel)
    if len(default_engines) > 1:
        detail = "；".join(f"{value}（{', '.join(sorted(rels))}）"
                          for value, rels in sorted(default_engines.items()))
        problems.append(f"默认引擎说法互相矛盾：{detail}")

    for rel, text in texts.items():
        for lineno, line in enumerate(text.splitlines(), 1):
            if re.search(r"(?:仅|只有|只支持)\s*chrome", line) and not re.search(r"从「|变成|改为|迁移|历史", line):
                problems.append(f"{rel}:{lineno}: 声称仅 chrome 支持，与多引擎能力冲突")
            if re.search(r"browser_network_requests[^。；\n]{0,40}默认给原文", line):
                problems.append(f"{rel}:{lineno}: browser_network_requests 应默认脱敏")
            if re.search(r"browser_network_request(?!s)[^。；\n]{0,40}默认脱敏", line):
                problems.append(f"{rel}:{lineno}: browser_network_request 应默认给原文")
            if re.search(r"browser_http_request[^。；\n]{0,40}默认脱敏", line):
                problems.append(f"{rel}:{lineno}: browser_http_request 应默认给原文")
            if re.search(r"(?:list|列表)[^\n]{0,20}默认给原文", line):
                problems.append(f"{rel}:{lineno}: 列表应默认脱敏")
            if re.search(r"只认(?:这个)?序号|只接受(?:这个)?序号|只支持(?:这个)?序号", line):
                problems.append(f"{rel}:{lineno}: ref 只认序号与选择器兼容口径冲突")

    if problems:
        return False, "；".join(problems)
    return True, f"扫描 {len(docs)} 份当前文档，未发现互相矛盾的数字/口径"


def check_prompt_keywords() -> tuple[bool, str]:
    code, out, err = _run([PY, "scripts/check_prompt_keywords.py"])
    ok = code == 0 and "OK" in out
    return ok, _tail(out + "\n" + err, 2)


def _find_psql() -> str:
    explicit = os.environ.get("PSQL")
    if explicit:
        return explicit
    found = shutil.which("psql")
    if found:
        return found
    for candidate in (r"E:\PostgreSQL\bin\psql.exe",
                      r"C:\Program Files\PostgreSQL\16\bin\psql.exe",
                      r"C:\Program Files\PostgreSQL\15\bin\psql.exe"):
        if Path(candidate).is_file():
            return candidate
    return ""


def _dsn_from_env() -> str:
    dsn = os.environ.get("ARTEX_DSN", "").strip()
    if dsn:
        return dsn
    cfg_path = os.environ.get("ARTEX_CONFIG", "").strip()
    if not cfg_path:
        return ""
    try:
        cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    db = cfg.get("database") or {}
    if db.get("dsn"):
        return str(db["dsn"])
    user, pwd = db.get("user", ""), db.get("password", "")
    auth = f"{user}:{pwd}" if pwd else user
    return (f"postgres://{auth}@{db.get('host', '127.0.0.1')}:{db.get('port', 5432)}"
            f"/{db.get('dbname', 'artex')}?sslmode={db.get('sslmode', 'disable')}")


def check_audit_sql() -> tuple[bool, str]:
    sql = _read("db/audit-queries.sql")
    problems: list[str] = []
    if "\\set ON_ERROR_STOP on" not in sql:
        problems.append("缺少 \\set ON_ERROR_STOP on")
    if "id % 2 = 0" in sql:
        problems.append("仍残留 id % 2 = 0 旧口径")
    for number in range(1, 11):
        if f"对应 N{number}" not in sql:
            problems.append(f"缺少「对应 N{number}」查询")
    body_lines: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--") or stripped.startswith("\\"):
            continue
        body_lines.append(line)
    body = "\n".join(body_lines)
    no_strings = re.sub(r"'(?:''|[^'])*'", "''", body)
    depth = 0
    for char in no_strings:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if depth < 0:
            problems.append("括号不配对（多余的 )）")
            break
    if depth > 0:
        problems.append("括号不配对（缺少 )）")
    if not no_strings.rstrip().endswith(";"):
        problems.append("最后一条语句缺少分号")
    if ":task_id" not in sql:
        problems.append("缺少 :task_id 变量")
    detail = "静态检查通过"
    psql = _find_psql()
    dsn = _dsn_from_env()
    if psql and dsn:
        code, out, err = _run([psql, "-v", "ON_ERROR_STOP=1", "-v", "task_id=1",
                               "-f", "db/audit-queries.sql", "-d", dsn],
                              env={"PGCLIENTENCODING": "UTF8"})
        if code != 0:
            problems.append("psql 执行失败：" + _tail(err or out, 2))
        else:
            detail += "；psql 已在 task 1 上执行"
    else:
        detail += "；未配置 psql/DSN，仅静态检查"
    if problems:
        return False, "；".join(problems)
    return True, detail


def check_generated() -> tuple[bool, str]:
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="artex-check-all-") as tmp_name:
        tmp = Path(tmp_name)
        for rel in ("scripts/gen_apply_sql.py", "scripts/gen_task_templates.py"):
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, dst)
        shutil.copytree(ROOT / "prompts", tmp / "prompts")
        (tmp / "db").mkdir(parents=True, exist_ok=True)
        for script in ("scripts/gen_apply_sql.py", "scripts/gen_task_templates.py"):
            code, out, err = _run([PY, script], cwd=tmp)
            if code != 0:
                problems.append(f"{script} 失败：{_tail(out + err, 2)}")
        for rel in ("db/apply.sql", "db/task-templates.sql"):
            current = (ROOT / rel).read_bytes()
            regenerated = (tmp / rel).read_bytes()
            if current != regenerated:
                problems.append(f"{rel} 与重生成结果不一致（{len(current)} vs {len(regenerated)} 字节）")
    if problems:
        return False, "；".join(problems)
    return True, "apply.sql / task-templates.sql 与重生成结果一致"


def _scan_forbidden(files: list[str], patterns: list[tuple[str, str]]) -> list[str]:
    hits: list[str] = []
    for rel in files:
        path = ROOT / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            for pattern, label in patterns:
                if re.search(pattern, line):
                    hits.append(f"{rel}:{lineno}: {label}")
    return hits


def _prompt_files() -> list[str]:
    files = [str(p.relative_to(ROOT)) for p in sorted((ROOT / "prompts").glob("*.md"))]
    files += ["scripts/gen_task_templates.py", "scripts/gen_apply_sql.py",
              "db/apply.sql", "db/task-templates.sql"]
    files += [str(p.relative_to(ROOT)) for p in sorted((ROOT / "skills").glob("*/*/SKILL.md"))]
    files += [str(p.relative_to(ROOT)) for p in sorted((ROOT / "docs").glob("*.md"))]
    files += ["README.md"]
    return files


def check_conflicts() -> tuple[bool, str]:
    problems: list[str] = []
    files = _prompt_files()

    shell_forbidden = [
        (r"用\s*`?;\s*`?\s*串联", "仍允许用 ; 串联"),
        (r"用\s*`?;\s*`?\s*与\s*`?\$LASTEXITCODE", "仍允许用 ; 与 $LASTEXITCODE"),
        (r"cmd1;\s*if\s*\(", "示例仍用 cmd1; if (...) 串联"),
        (r"不要用\s*`?&&`?\s*/\s*`?\|\|`?\s*[（(]用\s*;", "仍写「不要用 && / ||（用 ; ...）」"),
        (r"不用\s*&&\s*/\s*\|\|\s*[（(]用\s*;", "仍写「不用 && / ||（用 ; ...）」"),
    ]
    problems += _scan_forbidden(files, shell_forbidden)
    shell_required = [
        ("prompts/worker-v2.md", r"禁用\s*`?&&`?\s*/\s*`?\|\|`?\s*/\s*`?;`?\s*串联"),
        ("prompts/planner.md", r"禁用\s*`?&&`?\s*/\s*`?\|\|`?\s*/\s*`?;`?\s*串联"),
        ("prompts/powershell-env.md", r"禁用\s*`?&&`?\s*/\s*`?\|\|`?\s*/\s*`?;`?\s*串联"),
        ("scripts/gen_task_templates.py", r"(?:禁用|不用)\s*`?&&`?\s*/\s*`?\|\|`?\s*/\s*`?;`?\s*串联"),
        ("scripts/gen_apply_sql.py", r"(?:禁用|不用)\s*`?&&`?\s*/\s*`?\|\|`?\s*/\s*`?;`?\s*串联"),
    ]
    for rel, pattern in shell_required:
        if not re.search(pattern, _read(rel)):
            problems.append(f"{rel} 缺少统一的 shell 禁用串联措辞")

    problems += _scan_forbidden(files, [(r"验证与侦察并行", "仍写「验证与侦察并行」")])
    for rel in ("scripts/gen_task_templates.py", "prompts/planner.md", "prompts/worker-v2.md"):
        if "同时在场、按槽位排队" not in _read(rel):
            problems.append(f"{rel} 缺少「同时在场、按槽位排队」措辞")

    core = _read("scripts/gen_task_templates.py")
    if "优先于枚举完整性" not in core:
        problems.append("模板 CORE 缺少「优先于枚举完整性」")
    if "不得等全量枚举" not in core:
        problems.append("模板 CORE 缺少「不得等全量枚举」")
    for rel in files:
        path = ROOT / rel
        if not path.is_file():
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(word in line for word in ("必须完成枚举", "枚举完成才", "全量枚举后")):
                problems.append(f"{rel}:{lineno}: 与「验证优先于枚举完整性」冲突")
            if "等全量枚举" in line and "不得等全量枚举" not in line and "不等全量枚举" not in line:
                problems.append(f"{rel}:{lineno}: 与「不得等全量枚举」冲突")

    mcp = _read("skills/recon/browser-ctl/mcp_server.py")
    redaction_required = [
        ("默认给原文（复放要用），reveal=false 才脱敏", "browser_network_request 默认原文"),
        ("默认脱敏（reveal=true 才给原文头）", "browser_network_requests 默认脱敏"),
        ("默认给原文（复放要用）并落 evidence；reveal=false 才脱敏", "browser_http_request 默认原文"),
    ]
    for needle, label in redaction_required:
        if needle not in mcp:
            problems.append(f"mcp_server.py 缺少脱敏口径：{label}")
    for rel in files:
        path = ROOT / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for needle in ("缩略或脱敏", "detail 默认脱敏", "全部默认脱敏"):
            if needle in text:
                problems.append(f"{rel} 出现反向脱敏措辞：{needle}")

    verify_code, verify_out, _ = _run([PY, "scripts/artex_arm.py", "verify"])
    rows, _, _, _ = _parse_verify(verify_out) if verify_code == 0 else ({}, 0, 0, 0)
    if rows:
        kb = sorted(round(chars / 1024, 1) for _, chars in rows.values())
        range_str = f"{kb[0]:.1f}–{kb[-1]:.1f} KB"
        for rel in [str(p.relative_to(ROOT)) for p in sorted((ROOT / "docs").glob("*.md"))] + ["README.md"]:
            text = _read(rel)
            for match in re.finditer(r"正文\s*(\d+\.\d+–\d+\.\d+\s*KB)", text):
                if match.group(1) != range_str:
                    problems.append(f"{rel} 正文区间 {match.group(1)} != verify {range_str}")

    if problems:
        return False, "；".join(problems)
    return True, "shell / 并行 / 验证优先 / 脱敏 / 体积区间 均无冲突"


CHECKS = [
    ("pytest", check_pytest),
    ("artex_arm verify", check_verify),
    ("文档数字核对", check_doc_numbers),
    ("矛盾扫描", check_contradictions),
    ("check_prompt_keywords", check_prompt_keywords),
    ("audit SQL", check_audit_sql),
    ("生成物哈希", check_generated),
    ("冲突预检", check_conflicts),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="ARTEX 静态门禁单入口（N9）")
    parser.add_argument("--log", help="把门禁输出同时写入该文件（留存全绿输出）")
    args = parser.parse_args()
    failed = 0
    lines: list[str] = []
    for name, func in CHECKS:
        try:
            ok, detail = func()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        line = f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}"
        print(line)
        lines.append(line)
        if not ok:
            failed += 1
    summary = (f"\n静态门禁：{len(CHECKS) - failed}/{len(CHECKS)} 通过"
               + ("（全绿 = 静态完工）" if failed == 0 else "（有红项，不许宣布完工）"))
    print(summary)
    lines.append(summary)
    if args.log:
        Path(args.log).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
