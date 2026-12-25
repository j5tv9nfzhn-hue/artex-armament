#!/usr/bin/env python3
"""ARTEX 攻击型武装 installer / verifier.

子命令
  verify                       校验仓库内全部技能（front matter / 命名 / 预算）
  install --artex-dir DIR      把技能摊平拷贝进 <ARTEX>/skills（保留本地已有文件）
  db --artex-dir DIR           执行 db/apply.sql（提示词、技能可见性、PowerShell shell 描述与 patchright-cli MCP 注册/绑定）

示例
  python scripts/artex_arm.py verify
  python scripts/artex_arm.py install --artex-dir "C:/path/to/ARTEX"
  python scripts/artex_arm.py db --artex-dir "C:/path/to/ARTEX"

依赖：PyYAML；psql（PostgreSQL 客户端，db 子命令需要）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import pathlib
import shutil
import subprocess
import sys

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("需要 PyYAML：python -m pip install pyyaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
MAX_LISTING, MAX_DESC = 8000, 500


def discover() -> list[dict]:
    out = []
    for p in sorted((ROOT / "skills").glob("*/*/SKILL.md")):
        raw = p.read_text(encoding="utf-8")
        if raw.startswith("\ufeff"):
            raise SystemExit(f"{p}: 存在 BOM")
        parts = raw.split("---", 2)
        if len(parts) < 3:
            raise SystemExit(f"{p}: 缺少 front matter")
        meta = yaml.safe_load(parts[1]) or {}
        out.append({
            "category": p.parent.parent.name,
            "dir": p.parent.name,
            "path": p.parent,
            "name": meta.get("name", ""),
            "description": meta.get("description", "") or "",
            "chars": len(raw),
            "mcps": meta.get("mcps") or meta.get("mcp"),
            "has_activation": "激活条件" in raw,
        })
    return out


def cmd_verify(args: argparse.Namespace) -> int:
    skills = discover()
    bad = 0
    print(f"{'category':<14}{'skill':<16}{'desc':<6}{'chars':<7}mcps")
    for s in skills:
        ok = s["name"] == s["dir"]
        bad += 0 if ok else 1
        act = s["has_activation"]
        bad += 0 if act else 1
        print(f"{s['category']:<14}{s['dir']:<16}{len(s['description']):<6}{s['chars']:<7}{s['mcps'] or '-'}"
              + ("" if ok else "  <- name 与目录名不一致")
              + ("" if act else "  <- 缺「激活条件」"))
        if len(s["description"]) > MAX_DESC:
            bad += 1
            print(f"    description 超过 {MAX_DESC} 字符")
    used = 0
    for s in skills:
        desc = s["description"][:MAX_DESC]
        used += len(f"\n- {s['dir']}: {desc}")
    print(f"\n{len(skills)} 个技能，全可见 listing = {used} / {MAX_LISTING}（{used * 100 // MAX_LISTING}%）")
    if used > MAX_LISTING:
        bad += 1
        print("listing 超出预算：部分技能会退化成只有名字")

    se = next((s for s in skills if s["dir"] == "social-eng"), None)
    if se is None:
        bad += 1
        print("缺少 social-eng 技能")
    else:
        se_raw = (se["path"] / "SKILL.md").read_text(encoding="utf-8")
        if "仅人工授权批准后执行" not in se_raw or "默认视为未批准" not in se_raw:
            bad += 1
            print("social-eng 人工授权门槛不完整（缺「仅人工授权批准后执行」或「默认视为未批准」）")

    prompt_checks = [
        ("prompts/planner.md", ["在途上限", "不 add_intent", "补位派单", "单意图单闭环", "20–35 分钟", "不降低并行度", "priority 9–10", "重派查重", "浏览器只在遇到挑战时用", "减少 LLM 往返", "二进制", "NUL", "只提取文本", "上次因二进制输出污染上下文", "web-search", "cve-lookup", "InternetDB", "--origin-mode", "origin_vulns"]),
        ("prompts/worker-v2.md", ["浏览器只在遇到挑战时用", "state-save", "patchright-cli close", "批量执行", "减少 LLM 往返", "禁止二进制进上下文", "NUL", "不打印 body", "web-search", "cve-lookup", "InternetDB", "--origin-mode", "origin_vulns"]),
        ("prompts/skills-mcp.md", ["浏览器只在遇到挑战时用", "state-save", "patchright-cli close", "批量执行", "减少 LLM 往返", "禁止二进制进上下文", "NUL", "不打印 body", "web-search", "cve-lookup", "InternetDB", "--origin-mode", "origin_vulns", "单上下文", "websearch.py", "cve_lookup.py"]),
        ("skills/discipline/win-exec/SKILL.md", ["批量执行", "减少 LLM 往返", "禁止二进制进上下文", "NUL", "只落盘不读原文"]),
    ]
    stale_browser = "需要 JS 渲染、人机验证、登录态、抓包/前端逆向细节、浏览器专属流程时用"
    for rel, needles in prompt_checks:
        p = ROOT / rel
        if not p.is_file():
            bad += 1
            print(f"缺少 {rel}")
            continue
        text = p.read_text(encoding="utf-8")
        missing = [n for n in needles if n not in text]
        if missing:
            bad += 1
            print(f"{rel} 缺少规则：{'、'.join(missing)}")
        elif rel.startswith("prompts/") and (stale_browser in text or "浏览器只用于 JS 渲染细节与人机验证" in text or "15–20 分钟" in text):
            bad += 1
            print(f"{rel} 仍含旧措辞（宽泛浏览器 / 15–20 分钟）")
        else:
            print(f"{rel} 规则检查通过：{'、'.join(needles)}")

    # 联网搜索 / CVE 批量查询：技能正文与随附脚本（stdlib only）必须存在且带触发词
    for name, rel_script, needles, script_needles in (
        ("web-search", "skills/hunt/web-search/websearch.py", ["联网", "搜索", "抓取", "websearch.py"], ["def cmd_search", "def cmd_fetch"]),
        ("cve-lookup", "skills/hunt/cve-lookup/cve_lookup.py", ["InternetDB", "internetdb.shodan.io", "CVE", "cve_lookup.py", "--origin-mode", "origin_vulns", "balanced"], ["def discover_origin", "def detect_edge", "--origin-mode"]),
    ):
        sk = next((s for s in skills if s["dir"] == name), None)
        if sk is None:
            bad += 1
            print(f"缺少技能 {name}")
            continue
        raw = (sk["path"] / "SKILL.md").read_text(encoding="utf-8")
        missing = [n for n in needles if n not in raw]
        if missing:
            bad += 1
            print(f"{name} 技能正文缺少：{'、'.join(missing)}")
        script = ROOT / rel_script
        if not script.is_file():
            bad += 1
            print(f"缺少 {rel_script}")
        else:
            code = script.read_text(encoding="utf-8")
            missing_code = [n for n in script_needles if n not in code]
            if missing_code:
                bad += 1
                print(f"{rel_script} 缺少：{'、'.join(missing_code)}")
            else:
                print(f"{name} 技能与脚本检查通过：{rel_script}")

    win_exec = ROOT / "scripts" / "win_exec.py"
    run_py = ROOT / "skills" / "discipline" / "win-exec" / "run.py"
    if win_exec.is_file() and run_py.is_file():
        h1 = hashlib.md5(win_exec.read_bytes()).hexdigest()
        h2 = hashlib.md5(run_py.read_bytes()).hexdigest()
        if h1 != h2:
            bad += 1
            print(f"win_exec.py 与 win-exec/run.py 不一致：{h1} != {h2}")
        else:
            print(f"win_exec.py == win-exec/run.py md5 {h1}")
    else:
        bad += 1
        print("缺少 scripts/win_exec.py 或 skills/discipline/win-exec/run.py")

    tpl_sql = ROOT / "db" / "task-templates.sql"
    if tpl_sql.is_file():
        raw = tpl_sql.read_text(encoding="utf-8")
        descs = re.findall(r"\$d\$(.*?)\$d\$", raw, re.S)
        goals = re.findall(r"\$g\$(.*?)\$g\$", raw, re.S)
        tpl_bad = 0
        if len(descs) != 5:
            tpl_bad += 1
            print(f"模板描述数量异常：{len(descs)}（应为 5）")
        if len(goals) != 5:
            tpl_bad += 1
            print(f"模板目标数量异常：{len(goals)}（应为 5）")
        for i, d in enumerate(descs, 1):
            problems = []
            if "{{" in d:
                problems.append("含 {{")
            if "169.254.169.254" in d:
                problems.append("含 169.254.169.254")
            m = re.search(r"[A-Za-z0-9][A-Za-z0-9-]*\.[A-Za-z]{2,}", d)
            if m:
                problems.append(f"含域名样式 token {m.group(0)!r}")
            if not d.startswith("满血攻击运行："):
                problems.append("未以「满血攻击运行：」开头")
            if "【附件】" not in d:
                problems.append("缺【附件】")
            if "不阻塞探测派单" not in d:
                problems.append("缺「不阻塞探测派单」")
            if problems:
                tpl_bad += 1
                print(f"模板描述 #{i} 不通过：" + "；".join(problems))
        for i, g in enumerate(goals, 1):
            problems = []
            if g.count("{{目标URL}}") != 1:
                problems.append(f"{{{{目标URL}}}} 数量为 {g.count('{{目标URL}}')}（应为 1）")
            if not g.startswith("【目标 · 验收口径】目标对象 {{目标URL}}："):
                problems.append("未以「【目标 · 验收口径】目标对象 {{目标URL}}：」开头")
            if "不算达成" not in g:
                problems.append("缺「不算达成」口径")
            if problems:
                tpl_bad += 1
                print(f"模板目标 #{i} 不通过：" + "；".join(problems))
        if tpl_bad:
            bad += 1
            print(f"模板检查不通过：{tpl_bad} 项")
        else:
            print(f"模板检查通过：{len(descs)} 套描述（无 {{{{ / 无 169.254.169.254 / 无域名样式 token / 满血攻击运行开头 / 含【附件】）、"
                  f"{len(goals)} 套目标（各 1 个 {{{{目标URL}}}} 且以「【目标 · 验收口径】目标对象 {{{{目标URL}}}}：」开头）")

    if args.artex_dir:
        target = pathlib.Path(args.artex_dir) / "skills"
        missing = [s["dir"] for s in skills if not (target / s["dir"] / "SKILL.md").is_file()]
        print(f"\n目标 {target}")
        print("已安装: " + (", ".join(s["dir"] for s in skills if s["dir"] not in missing) or "-"))
        print("未安装: " + (", ".join(missing) or "-"))
    return 1 if bad else 0


RUNTIME_DIRS = {"profiles", "evidence", "screenshots", "storage_state",
                "__pycache__", ".pytest_cache", ".git"}
RUNTIME_FILES = {"config.json", "rpc.token", "lock", "daemon.log", "profile_state.json",
                 ".DS_Store", "Thumbs.db"}
RUNTIME_SUFFIXES = (".pyc", ".pyo", ".log", ".tmp", ".storage_state.json")


def _is_runtime_artifact(rel: pathlib.Path) -> bool:
    """本地配置、profile、证据、缓存等运行产物不随安装器复制。"""
    if any(part in RUNTIME_DIRS for part in rel.parts):
        return True
    name = rel.name
    if name in RUNTIME_FILES:
        return True
    return name.endswith(RUNTIME_SUFFIXES)


def cmd_install(args: argparse.Namespace) -> int:
    artex = pathlib.Path(args.artex_dir)
    if not (artex / "artex.exe").exists() and not (artex / "artex").exists():
        print(f"[warn] {artex} 下没找到 artex 可执行文件，确认路径是否正确", file=sys.stderr)
    target = artex / "skills"
    target.mkdir(parents=True, exist_ok=True)
    skills = discover()
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        skills = [s for s in skills if s["dir"] in wanted]
    if args.exclude:
        unwanted = {x.strip() for x in args.exclude.split(",") if x.strip()}
        skills = [s for s in skills if s["dir"] not in unwanted]
    copied = skipped = ignored = 0
    for s in skills:
        dst = target / s["dir"]
        for src_file in sorted(p for p in s["path"].rglob("*") if p.is_file()):
            rel = src_file.relative_to(s["path"])
            if _is_runtime_artifact(rel):
                ignored += 1
                continue
            out = dst / rel
            if out.exists() and not args.force:
                skipped += 1
                continue
            if args.dry_run:
                print(f"[dry-run] {rel.as_posix():<42} -> {dst.name}")
                copied += 1
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, out)
            copied += 1
        print(f"[ok] {s['category']}/{s['dir']}")
    print(f"\n复制 {copied} 个文件，跳过已有 {skipped} 个，忽略运行产物 {ignored} 个"
          + ("（dry-run，未落盘）" if args.dry_run else ""))
    if skipped:
        print("保留既有文件；需要覆盖请加 --force")
    return 0


def _dsn_from_config(artex: pathlib.Path) -> str:
    cfg_path = artex / "config.json"
    if not cfg_path.is_file():
        raise SystemExit(f"未找到 {cfg_path}，请用 --dsn 直接给连接串")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    db = cfg.get("database") or {}
    if db.get("dsn"):
        return db["dsn"]
    user, pwd = db.get("user", ""), db.get("password", "")
    auth = f"{user}:{pwd}" if pwd else user
    return (f"postgres://{auth}@{db.get('host', '127.0.0.1')}:{db.get('port', 5432)}"
            f"/{db.get('dbname', 'artex')}?sslmode={db.get('sslmode', 'disable')}")


def _find_psql(explicit: str | None) -> str:
    if explicit:
        return explicit
    found = shutil.which("psql")
    if found:
        return found
    roots = (
        r"C:\Program Files\PostgreSQL",
        r"C:\Program Files (x86)\PostgreSQL",
        r"E:\PostgreSQL",
        r"D:\PostgreSQL",
    )
    for root in roots:
        base = pathlib.Path(root)
        direct = base / "bin" / "psql.exe"
        if direct.is_file():
            return str(direct)
        for candidate in sorted(base.glob("*/bin/psql.exe"), reverse=True):
            return str(candidate)
    raise SystemExit("未找到 psql，请用 --psql 指定路径")


def cmd_db(args: argparse.Namespace) -> int:
    artex = pathlib.Path(args.artex_dir).resolve()
    dsn = args.dsn or _dsn_from_config(artex)
    if not dsn.startswith("postgres"):
        raise SystemExit("--dsn 需要 postgres:// URL")
    psql = args.psql or ("psql" if args.dry_run else _find_psql(args.psql))
    env = dict(os.environ, PGCLIENTENCODING="UTF8")
    cmd = [psql, "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / "db" / "apply.sql"), "-d", dsn]
    shown = re.sub(r"://([^:/@]+):[^@]*@", r"://\1:***@", " ".join(cmd))
    print(f"$ {shown}")
    if args.dry_run:
        return 0
    proc = subprocess.run(cmd, env=env, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if proc.returncode != 0:
        print(proc.stdout, proc.stderr, sep="\n")
        return proc.returncode
    print(proc.stdout.strip() or "(no output)")
    return 0


def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main() -> int:
    _force_utf8_stdout()
    ap = argparse.ArgumentParser(description="ARTEX 攻击型武装 installer / verifier")
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("verify", help="校验技能格式与清单预算")
    v.add_argument("--artex-dir", help="同时对比已安装情况")
    v.set_defaults(func=cmd_verify)

    i = sub.add_parser("install", help="拷贝技能到 ARTEX")
    i.add_argument("--artex-dir", required=True)
    i.add_argument("--force", action="store_true", help="覆盖已有文件")
    i.add_argument("--dry-run", action="store_true")
    i.add_argument("--only", help="只装这些技能，逗号分隔")
    i.add_argument("--exclude", help="跳过这些技能，逗号分隔")
    i.set_defaults(func=cmd_install)

    d = sub.add_parser("db", help="应用提示词、技能可见性与 shell 描述")
    d.add_argument("--artex-dir", required=True)
    d.add_argument("--dsn", help="postgres:// 连接串，默认读 <ARTEX>/config.json")
    d.add_argument("--psql", help="psql 可执行文件路径")
    d.add_argument("--dry-run", action="store_true")
    d.set_defaults(func=cmd_db)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
