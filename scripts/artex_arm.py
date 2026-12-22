#!/usr/bin/env python3
"""ARTEX 攻击型武装 installer / verifier.

子命令
  verify                       校验仓库内全部技能（front matter / 命名 / 预算）
  install --artex-dir DIR      把技能摊平拷贝进 <ARTEX>/skills（保留本地已有文件）
  db --artex-dir DIR           执行 db/apply.sql，并按真实路径注册 browser-ctl MCP

示例
  python scripts/artex_arm.py verify
  python scripts/artex_arm.py install --artex-dir "C:/path/to/ARTEX"
  python scripts/artex_arm.py db --artex-dir "C:/path/to/ARTEX"

依赖：PyYAML；psql（PostgreSQL 客户端，db 子命令需要）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import pathlib
import shutil
import subprocess
import sys
import tempfile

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
        })
    return out


def cmd_verify(args: argparse.Namespace) -> int:
    skills = discover()
    bad = 0
    print(f"{'category':<14}{'skill':<16}{'desc':<6}{'chars':<7}mcps")
    for s in skills:
        ok = s["name"] == s["dir"]
        bad += 0 if ok else 1
        print(f"{s['category']:<14}{s['dir']:<16}{len(s['description']):<6}{s['chars']:<7}{s['mcps'] or '-'}"
              + ("" if ok else "  <- name 与目录名不一致"))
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
        print("保留既有文件（如 browser-ctl/config.json）；需要覆盖请加 --force")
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
    mcp_script = (artex / "skills" / "browser-ctl" / "mcp_server.py").as_posix()
    mcp_script_sql = mcp_script.replace("'", "''")
    dsn = args.dsn or _dsn_from_config(artex)
    if not dsn.startswith("postgres"):
        raise SystemExit("--dsn 需要 postgres:// URL")
    mcp_sql = f"""INSERT INTO mcp_servers (name, transport, command, args, env, enabled)
VALUES ('browser-ctl', 'stdio', 'python', jsonb_build_array('{mcp_script_sql}'), '{{}}'::jsonb, true)
ON CONFLICT (name) DO UPDATE
   SET transport = EXCLUDED.transport, command = EXCLUDED.command,
       args = EXCLUDED.args, enabled = true, updated_at = now();

-- 只给真正要用浏览器的 agent：planner 的提示词禁止自行探测，goals/reporter 不需要浏览器
INSERT INTO agent_visibility (agent_id, resource_kind, resource_id, mcp_tool_name, enabled)
SELECT a.id, 'mcp', m.id, '', true FROM agents a CROSS JOIN mcp_servers m
 WHERE m.name = 'browser-ctl'
   AND a.key IN ('worker', 'auto', 'pentest', 'mainagent', 'retester')
ON CONFLICT (agent_id, resource_kind, resource_id, mcp_tool_name) DO UPDATE SET enabled = true;

DELETE FROM agent_visibility v
 USING mcp_servers m, agents a
 WHERE v.resource_kind = 'mcp' AND v.resource_id = m.id AND m.name = 'browser-ctl'
   AND v.agent_id = a.id
   AND a.key NOT IN ('worker', 'auto', 'pentest', 'mainagent', 'retester');

-- 工具清单变更后必须让 ARTEX 重新发现，否则会继续用旧缓存（例如 44 个工具）
DELETE FROM mcp_tools_cache
 WHERE server_id IN (SELECT id FROM mcp_servers WHERE name = 'browser-ctl');
"""
    psql = args.psql or ("psql" if args.dry_run else _find_psql(args.psql))
    env = dict(os.environ, PGCLIENTENCODING="UTF8")
    fd, tmp_name = tempfile.mkstemp(suffix=".sql")
    os.close(fd)
    tmp = pathlib.Path(tmp_name)
    tmp.write_text(mcp_sql, encoding="utf-8")
    try:
        for sql_file in (ROOT / "db" / "apply.sql", tmp):
            cmd = [psql, "-v", "ON_ERROR_STOP=1", "-f", str(sql_file), "-d", dsn]
            print("$ " + re.sub(r"://([^:/@]+):[^@]*@", r"://\1:***@", " ".join(cmd)))
            if args.dry_run:
                continue
            proc = subprocess.run(cmd, env=env, text=True, capture_output=True)
            if proc.returncode != 0:
                print(proc.stdout, proc.stderr, sep="\n")
                return proc.returncode
            print(proc.stdout.strip() or "(no output)")
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    print(f"\nMCP 注册路径: {mcp_script}")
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

    d = sub.add_parser("db", help="应用提示词与可见性，并注册 MCP")
    d.add_argument("--artex-dir", required=True)
    d.add_argument("--dsn", help="postgres:// 连接串，默认读 <ARTEX>/config.json")
    d.add_argument("--psql", help="psql 可执行文件路径")
    d.add_argument("--dry-run", action="store_true")
    d.set_defaults(func=cmd_db)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
