#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 db/env-gitbash.sql：把 Git Bash 执行环境约束写进 ARTEX。

三件事：
1. 给**每个** agent 的当前提示词追加一段「执行环境（Windows + Git Bash）」并升为新版本。
   幂等规则：当前提示词**结尾正是本段**就跳过；否则先剥掉旧的同名段再追加（版本号 +1）。
2. 写一条 kind=shell 的工具行——`shell` 类型不是可调用工具，而是环境声明，会被拼到
   Bash 工具描述后面，即使 agent 没加载技能也能看到约束。
3. 技能可见性（gitbash-env）由 db/apply.sql 统一管理，这里不重复。

用法：python scripts/gen_env_sql.py && psql "$DSN" -f db/env-gitbash.sql
"""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "prompts" / "env-windows.md"
TARGET = ROOT / "db" / "env-gitbash.sql"

MARKER = "## 执行环境（Windows + Git Bash，强制）"
NOTE = "环境：Git Bash（Windows）"

SHELL_HINT_KEY = "git-bash"
SHELL_HINT_DESC = (
    "Git Bash 5.3（安装于 E:\\Git）。本机 Bash 工具的外层执行器是 PowerShell，"
    "所有命令必须套绝对路径的 Git Bash：E:\\Git\\bin\\bash.exe -lc '<命令>'，"
    "例：E:\\Git\\bin\\bash.exe -lc 'curl -sS https://t/api | head -n 20'；"
    "路径用 POSIX 形式（/c/Users/...、/e/PostgreSQL/bin/psql.exe）。"
    "已装：git curl sed awk grep find head tail uniq xargs tee unzip ssh openssl python node nslookup base64 md5sum sha256sum；"
    "未装：rg jq dig nmap gobuster ffuf sqlmap python3（搜索用 grep -rn，JSON 用 python -c，DNS 用 nslookup）。"
    "长脚本先 Write 落盘再 E:\\Git\\bin\\bash.exe -lc 'bash /c/.../x.sh'。"
)

AGENTS = ["goals", "planner", "mainagent", "worker", "auto", "pentest", "reporter", "retester"]


def block() -> str:
    text = SOURCE.read_text(encoding="utf-8")
    idx = text.find(MARKER)
    if idx < 0:
        raise SystemExit(f"{SOURCE} 里找不到标记：{MARKER}")
    return text[idx:].rstrip("\n")


def main() -> None:
    body = block()
    agents_json = "[" + ", ".join(f'"{a}"' for a in AGENTS) + "]"
    # 结尾比对用：把 block 作为 SQL 字面量放两次（一次正文、一次长度），都用 $env$ 括起来
    sql = f"""-- ARTEX 执行环境约束：Windows 下所有命令走 Git Bash（绝对路径）
-- 由 scripts/gen_env_sql.py 生成，请改 prompts/env-windows.md / 本脚本后重新生成。
-- 幂等：当前提示词结尾已是本段则跳过；否则剥掉旧段再追加，版本 +1。

BEGIN;

-- ① 每个 agent 追加/更新环境段
WITH cur AS (
  SELECT a.id AS agent_id,
         coalesce(max(p.version), 0) AS max_ver,
         (SELECT p2.template_text FROM agent_prompts p2 WHERE p2.id = a.current_prompt_id) AS cur_text
    FROM agents a
    LEFT JOIN agent_prompts p ON p.agent_id = a.id
   GROUP BY a.id, a.current_prompt_id
), shaped AS (
  SELECT agent_id,
         max_ver,
         cur_text,
         rtrim(split_part(cur_text, '{MARKER}', 1)) AS base_text
    FROM cur
   WHERE coalesce(cur_text, '') <> ''
), need AS (
  SELECT agent_id, max_ver, base_text
    FROM shaped
   WHERE right(cur_text, length($env${body}$env$)) <> $env${body}$env$
), ins AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT agent_id, max_ver + 1, base_text || E'\\n\\n' || $env${body}$env$, '{NOTE}', 'capy'
    FROM need
  RETURNING id, agent_id
)
UPDATE agents a
   SET current_prompt_id = ins.id, updated_at = now()
  FROM ins
 WHERE a.id = ins.agent_id;

-- ② shell 类型环境声明：会被拼到 Bash 工具描述后面
INSERT INTO tools (key, system, description, schema, agents, enabled, kind, exec, deferred)
VALUES ('{SHELL_HINT_KEY}', false, $hint$
{SHELL_HINT_DESC}
$hint$, '{{}}'::jsonb, '{agents_json}'::jsonb, true, 'shell', '{{}}'::jsonb, false)
ON CONFLICT (key) DO UPDATE
   SET description = EXCLUDED.description,
       agents = EXCLUDED.agents,
       enabled = true,
       kind = 'shell',
       updated_at = now();

COMMIT;

-- 校验：每个 agent 的当前提示词都该带标记
SELECT a.key,
       p.version,
       length(p.template_text) AS prompt_chars,
       right(p.template_text, 60) LIKE '%Git Bash%' AS tail_is_env_block
  FROM agents a
  LEFT JOIN agent_prompts p ON p.id = a.current_prompt_id
 ORDER BY a.id;
"""
    TARGET.write_bytes(sql.encode("utf-8"))
    print("wrote", TARGET, len(sql), "bytes; env block", len(body), "chars")


if __name__ == "__main__":
    main()
