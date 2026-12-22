#!/usr/bin/env python3
"""由 prompts/*.md 生成 db/apply.sql（幂等）。

用法：python scripts/gen_apply_sql.py
产物：db/apply.sql（把提示词追加段与技能可见性、browser-ctl MCP 注册写进 ARTEX 的 PostgreSQL）
"""
from __future__ import annotations

import hashlib
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]

PROMPTS = [
    {
        "key": "planner",
        "file": "prompts/planner.md",
        "note": "完整规划者提示词（v3）",
        "full": True,
    },
    {
        "key": "worker",
        "file": "prompts/worker-v2.md",
        "note": "槽位标签与交接段（v2）",
    },
    *[
        {
            "key": key,
            "file": "prompts/powershell-env.md",
            "note": "Windows PowerShell 执行环境（v2）",
        }
        for key in ("auto", "goals", "mainagent", "pentest", "reporter", "retester")
    ],
]

VISIBILITY = [
    ("api-recon", ["worker", "auto", "pentest"]),
    ("browser-ctl", ["worker", "auto", "pentest"]),
    ("idor-hunt", ["worker", "auto", "pentest", "retester"]),
    ("hidden-surface", ["worker", "auto", "pentest", "mainagent"]),
    ("auth-bypass", ["worker", "auto", "pentest", "mainagent"]),
    ("business-logic", ["worker", "auto", "pentest", "mainagent"]),
    ("cred-hunt", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("finding-gate", ["worker", "mainagent", "auto", "pentest", "retester"]),
    ("proof-first", ["worker", "auto", "pentest", "retester"]),
    ("scope-check", ["planner", "mainagent", "worker", "auto", "pentest"]),
    ("win-exec", ["planner", "mainagent", "worker", "auto", "pentest"]),
    ("chain-synth", ["planner", "worker", "mainagent", "auto", "pentest"]),
    ("weaponize", ["worker", "auto", "pentest", "reporter", "retester"]),
    # 原版 v0.3.15 自带、武装版替换掉的两个技能（恢复，避免负优化）
    ("playwright-cli", ["worker", "auto", "pentest"]),
    ("scopesentry", ["planner", "mainagent", "worker", "auto", "pentest"]),
]


TOOL_SQL = """
-- shell 环境描述统一为 Windows PowerShell（删除历史 git-bash 描述）
INSERT INTO tools (key, system, description, schema, agents, enabled, kind, exec, deferred, updated_at)
VALUES (
  'powershell',
  false,
  $tool$Windows PowerShell 5.1+（本机默认执行环境）。Bash 工具的外层执行器就是 PowerShell：命令直接按 PowerShell 语法写，不要套 bash.exe / git-bash.exe，也不要写 /c/... POSIX 路径。路径用 C:\\...；字符串优先单引号，双引号注意 $ 插值与反引号转义；禁用 && / || / ; 串联（一条命令只做一件事；多步逻辑落 .ps1/.py，用 if ($LASTEXITCODE -eq 0) 判断）；curl 用 curl.exe，grep 用 Select-String；复杂命令先 Write 成 .ps1/.py 再执行（.ps1 用 powershell -NoProfile -ExecutionPolicy Bypass -File）。输出过大先落盘，再用 Get-Content / Select-String 读。$tool$,
  '{}'::jsonb,
  '["goals", "planner", "mainagent", "worker", "auto", "pentest", "reporter", "retester"]'::jsonb,
  true,
  'shell',
  '{}'::jsonb,
  false,
  now()
)
ON CONFLICT (key) DO UPDATE
   SET description = EXCLUDED.description,
       agents = EXCLUDED.agents,
       enabled = true,
       kind = 'shell',
       updated_at = now();

DELETE FROM tools WHERE key = 'git-bash' AND system = false;
"""


# planner 已改为完整提示词（prompts/planner.md），不再拼接内置 v1，也不再需要字符串补丁。
# 其余 agent 仍走 "v1 + 追加段"；如果以后要给它们打补丁，在这里加 (old, new)。
BASE_PATCHES: dict[str, list[tuple[str, str]]] = {}


def sql_literal(text: str) -> str:
    return "$p$" + text + "$p$"


def base_patch_sql(key: str, expr: str) -> str:
    for old, new in BASE_PATCHES.get(key, []):
        expr = f"replace({expr}, {sql_literal(old)}, {sql_literal(new)})"
    return expr


def prompt_body(rel: str) -> str:
    text = (ROOT / rel).read_text(encoding="utf-8")
    marker = "\n---\n\n"
    idx = text.find(marker)
    if idx < 0:
        raise SystemExit(f"{rel}: 缺少 '---' 分隔，无法提取追加段")
    return text[idx + len(marker):].rstrip("\n")


def prompt_block(entry: dict) -> str:
    if entry.get("full"):
        body = (ROOT / entry["file"]).read_text(encoding="utf-8").rstrip("\n")
        stamp = body
        template_expr = "$arm$" + body + "$arm$"
        base_guard = ""
        comment = "完整提示词（不拼接内置 v1）"
    else:
        body = prompt_body(entry["file"])
        # 摘要要含 base 补丁：只改 v1 替换规则时也必须生成新版本
        stamp = body + repr(BASE_PATCHES.get(entry["key"], []))
        template_expr = (
            base_patch_sql(entry["key"], "target.base_text")
            + " || E'\\n\\n' || $arm$"
            + body
            + "$arm$"
        )
        base_guard = "\n     AND target.base_text IS NOT NULL"
        comment = "基于内置 v1 重建干净版本（避免在旧版本上重复追加）"
    digest = hashlib.sha1(stamp.encode("utf-8")).hexdigest()[:8]
    key, note = entry["key"], f"{entry['note']} [{digest}]"
    return f"""
-- {key}：{comment}，仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = '{key}'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         {template_expr},
         '{note}',
         'armament'
    FROM target
   WHERE target.cur_note <> '{note}'{base_guard}
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = '{note}')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = '{note}'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = '{key}'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = '{note}');
"""


VERIFY_SQL = """
-- 硬断言：planner/worker 提示词里不允许再出现这些旧句子；替换失败/追加段回潮都会在这里炸掉
DO $$
DECLARE
  p text;
  w text;
BEGIN
  SELECT template_text INTO p
    FROM agent_prompts
   WHERE agent_id = (SELECT id FROM agents WHERE key = 'planner')
   ORDER BY version DESC LIMIT 1;
  SELECT template_text INTO w
    FROM agent_prompts
   WHERE agent_id = (SELECT id FROM agents WHERE key = 'worker')
   ORDER BY version DESC LIMIT 1;

  IF position('按空槽派满' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still contains "按空槽派满"';
  END IF;
  IF position('每轮把【空槽派满】' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still contains "每轮把【空槽派满】"';
  END IF;
  IF position('最多 8 条' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still contains "最多 8 条"';
  END IF;
  IF position('最多 4 个最高价值的' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt lost the v1 "最多 4 个最高价值的"';
  END IF;
  IF position('q 搜索、type/company_id/task_id 过滤' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still contains the old list_assets signature';
  END IF;
  IF position('不支持 q / company_id / task_id' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the corrected list_assets signature';
  END IF;
  IF position('、asset_neighbors。' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still contains the old asset_neighbors sentence';
  END IF;
  IF position('必须是用户真实 Chrome' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still requires the user''s real Chrome';
  END IF;
  IF position('engine_effective 是 patchright' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the patchright engine language';
  END IF;
  IF position('四档沿用' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still references the missing four-tier definition';
  END IF;
  IF position('第一档' in p) = 0 OR position('第二档' in p) = 0
     OR position('第三档' in p) = 0 OR position('第四档' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the self-contained four-tier definition';
  END IF;
  IF position('主路未出 fact 前不增派侧路' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the main-route-first rule';
  END IF;
  IF position('理想是 2–3 条' in p) = 0 OR position('最多 4 条' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the merged route-count rule';
  END IF;
  IF position('无进展检测' in p) = 0 OR position('重试纪律' in p) = 0
     OR position('预算纪律' in p) = 0 OR position('证据纪律' in p) = 0
     OR position('范围纪律' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the resilience rules';
  END IF;
  IF position('非第四档、目标未 met、预算耗尽' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the non-fourth-tier unmet delivery form';
  END IF;
  IF position('浏览器必须是用户那台真实 Chrome' in w) > 0 THEN
    RAISE EXCEPTION 'worker prompt still requires the user''s real Chrome';
  END IF;
  IF position('engine=patchright` 能过' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the patchright engine language';
  END IF;
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key = 'worker' AND v.enabled
         AND v.skill_name IN ('playwright-cli', 'scopesentry')) < 2 THEN
    RAISE EXCEPTION 'worker is missing original v0.3.15 skills';
  END IF;
END $$;
"""


def main() -> None:
    rows = []
    for skill, agents in VISIBILITY:
        for agent in agents:
            rows.append(f"        ('{skill}', '{agent}')")
    values_sql = ",\n".join(rows)
    worker_keep = ", ".join(
        f"'{skill}'" for skill, agents in VISIBILITY if "worker" in agents
    )

    sql = f"""-- ARTEX 攻击型武装 · 数据库侧安装（幂等，可重复执行）
--
--   psql -f db/apply.sql      （或用 scripts/artex_arm.py db，会顺带注册 MCP）
--
-- 做四件事：
--   1. 给 planner / worker 追加 v2 提示词（槽位、交接、深度与收尾条件）
--   2. 给 auto / goals / mainagent / pentest / reporter / retester 追加 Windows PowerShell 环境段
--   3. 写入本仓库技能的 agent 可见性，并禁用历史 gitbash-env
--   4. 写入 powershell shell 描述，删除历史 git-bash shell 描述
-- browser-ctl 的 MCP 注册需要真实安装路径，由 scripts/artex_arm.py 生成，不在本文件内。
--
-- 本文件由 scripts/gen_apply_sql.py 从 prompts/*.md 生成，请改源文件后重新生成。

\\set ON_ERROR_STOP on
BEGIN;
{''.join(prompt_block(p) for p in PROMPTS)}

-- 技能可见性（agent × skill）
INSERT INTO agent_skill_visibility (agent_id, skill_name, enabled)
SELECT a.id, v.skill, true
  FROM (VALUES
{values_sql}
       ) AS v(skill, agent_key)
  JOIN agents a ON a.key = v.agent_key
ON CONFLICT (agent_id, skill_name) DO UPDATE SET enabled = true;

-- worker 满血全开：保留武装技能 + 原版 v0.3.15 技能，其余旧绑定禁用
UPDATE agent_skill_visibility v
   SET enabled = false
  FROM agents a
 WHERE v.agent_id = a.id
   AND a.key = 'worker'
   AND v.skill_name NOT IN ({worker_keep});

-- 清理误加的非原版技能（原版 v0.3.15 的 skills/ 只有 api-recon / playwright-cli / scopesentry）
DELETE FROM agent_skill_visibility
 WHERE skill_name IN ('api-security', 'bbot-recon', 'codeaudit', 'edr-bypass-re',
                      'patch-diff', 'php2shell', 'rea');

-- auto-task-dispatch 已下线：清理历史可见性行（技能目录需手工删除）
DELETE FROM agent_skill_visibility WHERE skill_name = 'auto-task-dispatch';

-- gitbash-env 已下线：从所有 agent 的可见技能中移除（技能目录需手工删除）
UPDATE agent_skill_visibility SET enabled = false WHERE skill_name = 'gitbash-env';

{TOOL_SQL}

{VERIFY_SQL}

COMMIT;
"""
    out = ROOT / "db" / "apply.sql"
    out.write_text(sql, encoding="utf-8", newline=chr(10))
    print(f"wrote {out.relative_to(ROOT)} ({len(sql)} chars)")


if __name__ == "__main__":
    main()
