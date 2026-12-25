#!/usr/bin/env python3
"""由 prompts/*.md 生成 db/apply.sql（幂等）。

用法：python scripts/gen_apply_sql.py
产物：db/apply.sql（把提示词追加段与技能可见性写进 ARTEX 的 PostgreSQL）
"""
from __future__ import annotations

import hashlib
import pathlib
import sys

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
        "note": "播报、goal、工具纪律、技能与 MCP 契约、技能加载检查点、shell 硬规则及边做边写/续接补写（v2）",
    },
    *[
        {
            "key": key,
            "files": ["prompts/powershell-env.md", "prompts/skills-mcp.md"],
            "note": "Windows PowerShell 执行环境 + 技能/MCP 触发·加载·分配·主动性（v3）",
        }
        for key in ("auto", "pentest", "mainagent", "reporter", "retester")
    ],
    {
        "key": "goals",
        "file": "prompts/powershell-env.md",
        "note": "Windows PowerShell 执行环境（v2）",
    },
]

VISIBILITY = [
    ("api-recon", ["worker", "auto", "pentest"]),
    ("patchright-cli", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("idor-hunt", ["worker", "auto", "pentest", "retester"]),
    ("hidden-surface", ["worker", "auto", "pentest", "mainagent"]),
    ("auth-bypass", ["worker", "auto", "pentest", "mainagent"]),
    ("business-logic", ["worker", "auto", "pentest", "mainagent"]),
    ("account-register", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("cred-hunt", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("rce-hunt", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("ssrf-hunt", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("upload-hunt", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("inject-hunt", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("external-surface", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("web-protocol", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("web-search", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("cve-lookup", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("internal-recon", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("ad-attack", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("privesc", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("tunnel-pivot", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("internal-service", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("social-recon", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("social-eng", ["worker", "auto", "pentest", "mainagent", "retester"]),
    ("finding-gate", ["worker", "mainagent", "auto", "pentest", "retester"]),
    ("proof-first", ["worker", "auto", "pentest", "retester"]),
    ("win-exec", ["planner", "mainagent", "worker", "auto", "pentest"]),
    ("chain-synth", ["planner", "worker", "mainagent", "auto", "pentest"]),
    ("weaponize", ["worker", "auto", "pentest", "reporter", "retester"]),
    # 平台管理技能（原版默认不可见，主动增强）；playwright-cli 已移除（浏览器统一用 ARTEX 自带 patchright-cli）
    ("scopesentry", ["planner", "mainagent", "worker", "auto", "pentest"]),
]


TOOL_SQL = """
-- shell 环境描述统一为 Windows PowerShell（删除历史 git-bash 描述）
INSERT INTO tools (key, system, description, schema, agents, enabled, kind, exec, deferred, updated_at)
VALUES (
  'powershell',
  false,
  $tool$Windows PowerShell 5.1+（本机默认执行环境）。Bash 工具的外层执行器就是 PowerShell：命令直接按 PowerShell 语法写，不要套 bash.exe / git-bash.exe，也不要写 /c/... POSIX 路径。路径用 C:\\...；字符串优先单引号，双引号注意 $ 插值与反引号转义；禁用 && / || / ; 串联（一条命令只做一件事；多步逻辑落 .ps1/.py，用 if ($LASTEXITCODE -eq 0) 判断）；curl 用 curl.exe，grep 用 Select-String；复杂命令先 Write 成 .py/.ps1 并语法检查（python -m py_compile / PowerShell Parser）；禁止用 > 写文本（UTF-16LE）；python 用 -X utf8；.ps1 含中文带 UTF-8 BOM；curl.exe 请求体用 --data-binary @file；大输出落盘再读（Get-Content / Select-String）。每次 Bash 都是新的 PowerShell 进程（编码设置不跨调用）：需要中文输出时在命令内联 chcp 65001 | Out-Null; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Text.Encoding]::UTF8;，或走 .py / run.py；禁止长内联 python -X utf8 -c（超过一行 / 含引号嵌套 → 写 .py）、禁止 heredoc（<<）；one-liner vs script 判据：含引号嵌套 / 分号 / 多行 / -c / 多步 → 落 .py。$tool$,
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


MCP_SQL = """
-- patchright-cli MCP：ARTEX 源码 db/db.go 只 seed 了 browser（disabled），不 seed patchright-cli；
-- 且 <ARTEX>/skills/patchright-cli/SKILL.md 当前没有 mcps: 字段，Skill({"name":"patchright-cli"}) 不会解锁任何工具。
-- 这里注册 stdio MCP（patchright-cli mcp）并直接绑定给 worker/auto/pentest/mainagent/retester：
-- 直接绑定且未被技能 gating 的 MCP 工具是全局工具（session 开始即解锁），无需 Skill 解锁。
INSERT INTO mcp_servers (name, transport, command, args, env, enabled)
VALUES ('patchright-cli', 'stdio', 'patchright-cli', '["mcp"]'::jsonb, '{}'::jsonb, true)
ON CONFLICT (name) DO UPDATE
   SET transport = EXCLUDED.transport,
       command = EXCLUDED.command,
       args = EXCLUDED.args,
       enabled = true,
       updated_at = now();

INSERT INTO agent_visibility (agent_id, resource_kind, resource_id, mcp_tool_name, enabled)
SELECT a.id, 'mcp', m.id, '', true
  FROM agents a
  JOIN mcp_servers m ON m.name = 'patchright-cli'
 WHERE a.key IN ('worker', 'auto', 'pentest', 'mainagent', 'retester')
ON CONFLICT (agent_id, resource_kind, resource_id, mcp_tool_name) DO UPDATE
   SET enabled = true;

-- 清空工具缓存，让 ARTEX 重新发现 patchright-cli 的工具（启动自动发现或 UI 刷新）
DELETE FROM mcp_tools_cache
 WHERE server_id IN (SELECT id FROM mcp_servers WHERE name = 'patchright-cli');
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


def entry_files(entry: dict) -> list[str]:
    if entry.get("files"):
        return list(entry["files"])
    return [entry["file"]]


def sql_quote(text: str) -> str:
    return text.replace("'", "''")


def prompt_block(entry: dict) -> str:
    if entry.get("full"):
        body = (ROOT / entry["file"]).read_text(encoding="utf-8").rstrip("\n")
        stamp = body
        template_expr = "$arm$" + body + "$arm$"
        base_guard = ""
        base_guard_where = ""
        comment = "完整提示词（不拼接内置 v1）"
        digest = hashlib.sha1(stamp.encode("utf-8")).hexdigest()[:8]
        note_expr = "'" + sql_quote(f"{entry['note']} [{digest}]") + "'"
    else:
        segments = [prompt_body(rel) for rel in entry_files(entry)]
        body = "\n\n".join(segments)
        # 摘要要含 base 补丁：只改 v1 替换规则时也必须生成新版本
        stamp = body + repr(BASE_PATCHES.get(entry["key"], []))
        template_expr = (
            base_patch_sql(entry["key"], "target.base_text")
            + " || E'\\n\\n' || $arm$"
            + body
            + "$arm$"
        )
        base_guard = "\n     AND target.base_text IS NOT NULL"
        base_guard_where = "\n   AND base.template_text IS NOT NULL"
        comment = "基于内置 v1 重建干净版本（避免在旧版本上重复追加）"
        digest = hashlib.sha1(stamp.encode("utf-8")).hexdigest()[:8]
        # 多段合并时在 note 里同时记录各段正文摘要，改动任一段都会生成新版本；
        # 再拼接 base_text 的 md5 前 8 位：ARTEX 升级后内置 v1 变化时，
        # 重跑本文件会自动基于新 v1 生成新版本（不会沿用旧 base 且 digest 不变）。
        digest_tag = digest
        if len(segments) > 1:
            seg_digests = "+".join(
                hashlib.sha1(seg.encode("utf-8")).hexdigest()[:6] for seg in segments
            )
            digest_tag = f"{digest}:{seg_digests}"
        note_expr = (
            "'" + sql_quote(f"{entry['note']} [{digest_tag}-") + "'"
            " || left(md5(base.template_text), 8) || ']'"
        )
    key = entry["key"]
    return f"""
-- {key}：{comment}，仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note,
         {note_expr} AS note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = '{key}'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         {template_expr},
         target.note,
         'armament'
    FROM target
   WHERE target.cur_note <> target.note{base_guard}
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = target.note)
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
WITH target AS (
  SELECT a.id AS aid,
         {note_expr} AS note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
   WHERE a.key = '{key}'{base_guard_where}
)
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = target.note
          ORDER BY p.version DESC LIMIT 1)
  FROM target
 WHERE a.id = target.aid
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = target.note);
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
  IF position('最多 4 个最高价值的' in p) > 0 OR position('最多 4 条' in p) > 0
     OR position('2–3 条' in p) > 0 OR position('2-3 条' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still hardcodes a route count';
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
  IF position('patchright-cli' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the patchright-cli language';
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
  IF position('chain-synth' in p) = 0 OR position('finding-gate' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing skill pointers';
  END IF;
  IF position('不按固定 finding 条数' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the no-fixed-finding-count rule';
  END IF;
  IF position('无进展检测' in p) = 0 OR position('重试纪律' in p) = 0
     OR position('预算纪律' in p) = 0 OR position('证据纪律' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the resilience rules';
  END IF;
  IF position('目标未 met、预算耗尽' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the unmet/budget-exhausted delivery form';
  END IF;
  IF position('不是放弃档' in p) = 0 OR position('面已穷尽 + 证据' in p) = 0
     OR position('不空耗在同一挑战上' in p) = 0 OR position('定档只约束第一条 fact 的顺序' in p) = 0
     OR position('矩阵即触发器' in p) = 0 OR position('信号命中即派' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the hardened fourth-tier / non-blocking classification / matrix-as-trigger rules';
  END IF;
  IF position('允许直接收尾' in p) > 0 OR position('只做低成本探测' in p) > 0
     OR position('不硬刚' in p) > 0 OR position('禁止全量枚举' in p) > 0
     OR position('是合格结论' in p) > 0 OR position('定档完成前' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still contains give-up / blocking-gate wording';
  END IF;
  IF position('goal 是唯一验收口径' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the goal-authority rule';
  END IF;
  IF position('写入与利用' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the write-and-exploit rule';
  END IF;
  IF position('攻击升级阶梯' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the attack escalation ladder';
  END IF;
  IF position('rce-hunt' in p) = 0 OR position('ssrf-hunt' in p) = 0
     OR position('upload-hunt' in p) = 0 OR position('inject-hunt' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the high-impact skill triggers';
  END IF;
  IF position('social-recon' in p) = 0 OR position('social-eng' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the social skill triggers';
  END IF;
  IF position('external-surface' in p) = 0 OR position('web-protocol' in p) = 0
     OR position('internal-recon' in p) = 0 OR position('ad-attack' in p) = 0
     OR position('privesc' in p) = 0 OR position('tunnel-pivot' in p) = 0
     OR position('internal-service' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the external/internal skill triggers';
  END IF;
  IF position('external-surface' in w) = 0 OR position('web-protocol' in w) = 0
     OR position('internal-recon' in w) = 0 OR position('ad-attack' in w) = 0
     OR position('privesc' in w) = 0 OR position('tunnel-pivot' in w) = 0
     OR position('internal-service' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the external/internal skills';
  END IF;
  IF position('social-eng 人工授权门槛' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the social-eng manual-authorization gate';
  END IF;
  IF position('仅人工授权批准后执行' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the social-eng manual-authorization gate';
  END IF;
  IF position('唯一验收口径' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the goal-authority rule';
  END IF;
  IF position('定档完成后' in w) > 0 THEN
    RAISE EXCEPTION 'worker prompt still gates skill loading on classification completion';
  END IF;
  IF position('分类 intent 只落分类 fact' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the non-blocking classification rule';
  END IF;
  IF position('chain-synth' in w) = 0 OR position('finding-gate' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing skill pointers';
  END IF;
  IF position('写入与利用' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the write-and-exploit rule';
  END IF;
  IF position('rce-hunt' in w) = 0 OR position('ssrf-hunt' in w) = 0
     OR position('upload-hunt' in w) = 0 OR position('inject-hunt' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the high-impact skills';
  END IF;
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key = 'worker' AND v.enabled
         AND v.skill_name IN ('rce-hunt', 'ssrf-hunt', 'upload-hunt', 'inject-hunt')) < 4 THEN
    RAISE EXCEPTION 'worker is missing high-impact hunt skills';
  END IF;
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key = 'worker' AND v.enabled
         AND v.skill_name IN ('social-recon', 'social-eng')) < 2 THEN
    RAISE EXCEPTION 'worker is missing social skills';
  END IF;
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key IN ('worker', 'auto', 'pentest', 'mainagent', 'retester') AND v.enabled
         AND v.skill_name = 'account-register') <> 5 THEN
    RAISE EXCEPTION 'account-register is not visible to all execution agents';
  END IF;
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key = 'worker' AND v.enabled
         AND v.skill_name = 'patchright-cli') < 1 THEN
    RAISE EXCEPTION 'worker is missing patchright-cli';
  END IF;
  IF position('浏览器必须是用户那台真实 Chrome' in w) > 0 THEN
    RAISE EXCEPTION 'worker prompt still requires the user''s real Chrome';
  END IF;
  IF position('patchright-cli' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the patchright-cli language';
  END IF;
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key = 'worker' AND v.enabled
         AND v.skill_name = 'scopesentry') < 1 THEN
    RAISE EXCEPTION 'worker is missing scopesentry';
  END IF;
  IF EXISTS (SELECT 1 FROM agent_skill_visibility
              WHERE skill_name = 'playwright-cli' AND enabled) THEN
    RAISE EXCEPTION 'playwright-cli visibility should be removed (browser uses patchright-cli)';
  END IF;
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key = 'worker' AND v.enabled
         AND v.skill_name IN ('external-surface', 'web-protocol', 'internal-recon', 'ad-attack',
                              'privesc', 'tunnel-pivot', 'internal-service')) < 7 THEN
    RAISE EXCEPTION 'worker is missing external/internal skills';
  END IF;
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key IN ('worker', 'auto', 'pentest', 'mainagent', 'retester') AND v.enabled
         AND v.skill_name IN ('external-surface', 'web-protocol', 'internal-recon', 'ad-attack',
                              'privesc', 'tunnel-pivot', 'internal-service'))
     < 7 * (SELECT count(*) FROM agents WHERE key IN ('worker', 'auto', 'pentest', 'mainagent', 'retester')) THEN
    RAISE EXCEPTION 'external/internal skills are not visible to all execution agents';
  END IF;
  -- 联网搜索与 CVE 批量查询（web-search / cve-lookup）：5 个执行类 agent 全部可见，提示词含触发词
  IF (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id
       WHERE a.key IN ('worker', 'auto', 'pentest', 'mainagent', 'retester') AND v.enabled
         AND v.skill_name IN ('web-search', 'cve-lookup')) <> 10 THEN
    RAISE EXCEPTION 'web-search/cve-lookup are not visible to all execution agents';
  END IF;
  IF position('web-search' in p) = 0 OR position('cve-lookup' in p) = 0
     OR position('InternetDB' in p) = 0
     OR position('--origin-mode' in p) = 0 OR position('origin_vulns' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the web-search/cve-lookup triggers';
  END IF;
  IF position('web-search' in w) = 0 OR position('cve-lookup' in w) = 0
     OR position('InternetDB' in w) = 0
     OR position('--origin-mode' in w) = 0 OR position('origin_vulns' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the web-search/cve-lookup triggers';
  END IF;
  IF (SELECT count(*)
        FROM agents a
        JOIN agent_prompts p ON p.id = a.current_prompt_id
       WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
         AND position('web-search' in p.template_text) > 0
         AND position('cve-lookup' in p.template_text) > 0
         AND position('InternetDB' in p.template_text) > 0
         AND position('--origin-mode' in p.template_text) > 0
         AND position('origin_vulns' in p.template_text) > 0
         AND position('单上下文' in p.template_text) > 0
         AND position('websearch.py' in p.template_text) > 0
         AND position('cve_lookup.py' in p.template_text) > 0
      ) <> 5 THEN
    RAISE EXCEPTION 'execution agents missing the web-search/cve-lookup triggers';
  END IF;
  IF position('压缩前' in p) > 0 OR position('压缩前' in w) > 0 THEN
    RAISE EXCEPTION 'prompt still contains the impossible pre-compaction rule';
  END IF;
  IF position('未落库不得进入压缩' in w) > 0 OR position('收到 compaction 信号仍未落库' in w) > 0 THEN
    RAISE EXCEPTION 'worker prompt still contains the impossible pre-compaction rule';
  END IF;
  IF position('按规程违反处理' in replace(p, '不按规程违反处理', '')) > 0 THEN
    RAISE EXCEPTION 'planner prompt still treats post-compaction as a violation';
  END IF;
  IF position('禁止调 hunt/*' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still contains the hunt/* namespace';
  END IF;
  IF position('若当前 planner 工具集没有 record_fact' in p) > 0 THEN
    RAISE EXCEPTION 'planner prompt still contains the misleading record_fact fallback';
  END IF;
  IF position('直接绑定' in p) = 0 OR position('无需解锁' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the direct-bound patchright-cli wording';
  END IF;
  IF position('直接绑定' in w) = 0 OR position('无需解锁' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the direct-bound patchright-cli wording';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM mcp_servers WHERE name = 'patchright-cli' AND enabled AND transport = 'stdio') THEN
    RAISE EXCEPTION 'patchright-cli MCP is not registered/enabled';
  END IF;
  IF (SELECT count(*) FROM agent_visibility v
        JOIN agents a ON a.id = v.agent_id
        JOIN mcp_servers m ON m.id = v.resource_id
       WHERE v.resource_kind = 'mcp' AND v.enabled AND v.mcp_tool_name = ''
         AND m.name = 'patchright-cli'
         AND a.key IN ('worker', 'auto', 'pentest', 'mainagent', 'retester'))
     <> (SELECT count(*) FROM agents WHERE key IN ('worker', 'auto', 'pentest', 'mainagent', 'retester')) THEN
    RAISE EXCEPTION 'patchright-cli MCP is missing direct agent bindings';
  END IF;
  -- 技能/MCP 契约：planner / worker / 5 个执行类 agent 的当前提示词都必须含触发、加载、兜底、MCP、主动性规则
  IF (SELECT count(*)
        FROM agents a
        JOIN agent_prompts p ON p.id = a.current_prompt_id
       WHERE a.key IN ('planner', 'worker', 'auto', 'pentest', 'mainagent', 'retester', 'reporter')
         AND position('Skill({' in p.template_text) > 0
         AND position('Available' in p.template_text) > 0
         AND position('Read' in p.template_text) > 0
         AND position('/skills/' in p.template_text) > 0
         AND position('SearchExtraTools' in p.template_text) > 0
         AND position('ExecuteExtraTool' in p.template_text) > 0
         AND position('available-deferred-tools' in p.template_text) > 0
         AND position('激活条件' in p.template_text) > 0
         AND position('按需加载' in p.template_text) > 0
         AND position('不等' in p.template_text) > 0
         AND position('兜底' in p.template_text) > 0
         AND position('降级' in p.template_text) > 0
         AND position('not unlocked' in p.template_text) > 0
         AND position('unknown skill' in p.template_text) > 0
         AND position('params' in p.template_text) > 0
         AND position('arguments' in p.template_text) > 0
         AND position('仅人工授权批准后执行' in p.template_text) > 0
         AND position('account-register' in p.template_text) > 0
         AND position('技能提示：' in p.template_text) > 0
         AND position('win-exec' in p.template_text) > 0
         AND position('py_compile' in p.template_text) > 0
      ) <> 7 THEN
    RAISE EXCEPTION 'planner/worker/execution agents missing the skill-MCP contract in current prompt';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM tools WHERE key = 'powershell' AND description LIKE '%py_compile%') THEN
    RAISE EXCEPTION 'powershell tool description missing the Windows exec hard rules';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM tools WHERE key = 'powershell'
                   AND description LIKE '%每次 Bash%'
                   AND description LIKE '%chcp 65001%'
                   AND description LIKE '%heredoc%'
                   AND description LIKE '%python -X utf8 -c%') THEN
    RAISE EXCEPTION 'powershell tool description missing the new Windows exec rules';
  END IF;
  -- 本轮加固：攻击面覆盖矩阵 / 覆盖回查 / finding 闭环 / 社工预算 / 目标以 goal 为准 / goal 口径 / 预算与克隆护栏
  IF position('攻击面覆盖矩阵' in p) = 0 OR position('覆盖回查' in p) = 0
     OR position('finding 闭环' in p) = 0 OR position('社工预算' in p) = 0
     OR position('目标以 goal 为准' in p) = 0 OR position('平台侧管理/计费凭据' in p) = 0
     OR position('2400 秒' in p) = 0 OR position('GIT_LFS_SKIP_SMUDGE' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the coverage/finding-loop/social-budget/goal/budget rules';
  END IF;
  IF position('2400 秒' in w) = 0 OR position('GIT_LFS_SKIP_SMUDGE' in w) = 0
     OR position('每次 Bash' in w) = 0 OR position('python -X utf8 -c' in w) = 0
     OR position('heredoc' in w) = 0 OR position('平台侧管理' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the budget/clone/shell/goal rules';
  END IF;
  IF (SELECT count(*)
        FROM agents a
        JOIN agent_prompts p ON p.id = a.current_prompt_id
       WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
         AND position('2400 秒' in p.template_text) > 0
         AND position('GIT_LFS_SKIP_SMUDGE' in p.template_text) > 0
         AND position('每次 Bash' in p.template_text) > 0
         AND position('heredoc' in p.template_text) > 0
         AND position('平台侧管理' in p.template_text) > 0
      ) <> 5 THEN
    RAISE EXCEPTION 'execution agents missing the budget/clone/shell/goal rules';
  END IF;
  -- 本轮加固（任务 #4）：调度硬规则（在途上限 / 补位派单 / 单意图单闭环 / 优先级 / 重派查重）、浏览器仅挑战时用、批量执行（减少 LLM 往返）
  IF position('在途上限' in p) = 0 OR position('不 add_intent' in p) = 0
     OR position('补位派单' in p) = 0 OR position('单意图单闭环' in p) = 0
     OR position('20–35 分钟' in p) = 0 OR position('不降低并行度' in p) = 0
     OR position('priority 9–10' in p) = 0
     OR position('重派查重' in p) = 0 OR position('浏览器只在遇到挑战时用' in p) = 0
     OR position('减少 LLM 往返' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the in-flight cap / just-in-time dispatch / intent sizing / browser-on-challenge rules';
  END IF;
  IF position('浏览器只在遇到挑战时用' in w) = 0 OR position('state-save' in w) = 0
     OR position('patchright-cli close' in w) = 0
     OR position('批量执行' in w) = 0 OR position('减少 LLM 往返' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the browser-on-challenge / batch-execution rules';
  END IF;
  IF (SELECT count(*)
        FROM agents a
        JOIN agent_prompts p ON p.id = a.current_prompt_id
       WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
         AND position('浏览器只在遇到挑战时用' in p.template_text) > 0
         AND position('state-save' in p.template_text) > 0
         AND position('patchright-cli close' in p.template_text) > 0
         AND position('批量执行' in p.template_text) > 0
         AND position('减少 LLM 往返' in p.template_text) > 0
      ) <> 5 THEN
    RAISE EXCEPTION 'execution agents missing the browser-on-challenge / batch-execution rules';
  END IF;
  IF position('15–20 分钟' in p) > 0 OR position('15–20 分钟' in w) > 0
     OR EXISTS (
       SELECT 1 FROM agents a JOIN agent_prompts p ON p.id = a.current_prompt_id
        WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
          AND position('15–20 分钟' in p.template_text) > 0
     ) THEN
    RAISE EXCEPTION 'prompt still contains the old 15–20 minute intent sizing';
  END IF;
  IF position('需要 JS 渲染、人机验证、登录态、抓包/前端逆向细节、浏览器专属流程时用' in p) > 0
     OR position('需要 JS 渲染、人机验证、登录态、抓包/前端逆向细节、浏览器专属流程时用' in w) > 0
     OR position('浏览器只用于 JS 渲染细节与人机验证' in p) > 0
     OR position('浏览器只用于 JS 渲染细节与人机验证' in w) > 0
     OR EXISTS (
       SELECT 1 FROM agents a JOIN agent_prompts p ON p.id = a.current_prompt_id
        WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
          AND (position('需要 JS 渲染、人机验证、登录态、抓包/前端逆向细节、浏览器专属流程时用' in p.template_text) > 0
            OR position('浏览器只用于 JS 渲染细节与人机验证' in p.template_text) > 0)
     ) THEN
    RAISE EXCEPTION 'prompt still contains the old broad browser wording';
  END IF;
  -- 附件规则：planner / worker / 5 个执行类 agent 当前提示词必须含附件读取规则
  IF position('附件优先' in p) = 0 OR position('【上传文件（绝对路径）】' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the attachment-first rule';
  END IF;
  IF position('附件读取' in w) = 0 OR position('【上传文件（绝对路径）】' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the attachment-read rule';
  END IF;
  IF (SELECT count(*)
        FROM agents a
        JOIN agent_prompts p ON p.id = a.current_prompt_id
       WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
         AND position('【上传文件（绝对路径）】' in p.template_text) > 0
      ) <> 5 THEN
    RAISE EXCEPTION 'execution agents missing the attachment rule';
  END IF;
  -- auto / pentest / mainagent / retester / reporter 当前提示词还必须含合并进来的 PowerShell 环境段
  IF (SELECT count(*)
        FROM agents a
        JOIN agent_prompts p ON p.id = a.current_prompt_id
       WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
         AND position('Windows PowerShell' in p.template_text) > 0
         AND position('ExecuteExtraTool' in p.template_text) > 0
      ) <> 5 THEN
    RAISE EXCEPTION 'execution agents missing the merged PowerShell + skill-MCP prompt';
  END IF;
  IF position('12 次' in p) > 0 OR position('12 次' in w) > 0
     OR position('180 秒' in p) > 0 OR position('180 秒' in w) > 0
     OR position('每 3 分钟' in p) > 0 OR position('每 3 分钟' in w) > 0
     OR position('80%' in p) > 0 OR position('80%' in w) > 0
     OR position('score=<n>' in p) > 0 OR position('score=<n>' in w) > 0
     OR position('0–10' in p) > 0 OR position('0–10' in w) > 0
     OR position('≥2 条' in p) > 0 OR position('≥2 条' in w) > 0
     OR position('前 5 个' in p) > 0 OR position('前 5 个' in w) > 0
     OR position('5 秒盾' in p) > 0 OR position('5 秒盾' in w) > 0
     OR position('三次法则' in p) > 0 OR position('三次法则' in w) > 0
     OR position('连败 3 次' in p) > 0 OR position('连败 3 次' in w) > 0
     OR position('复现两次' in p) > 0 OR position('复现两次' in w) > 0
     OR position('每 6–8 步' in p) > 0 OR position('每 6–8 步' in w) > 0
     OR position('≤ 20' in p) > 0 OR position('≤ 20' in w) > 0
     OR position('≤ 4' in p) > 0 OR position('≤ 4' in w) > 0
     OR position('1–3 条' in p) > 0 OR position('1–3 条' in w) > 0
     OR position('1-3 条' in p) > 0 OR position('1-3 条' in w) > 0 THEN
    RAISE EXCEPTION 'prompt still contains a hardcoded operational limit';
  END IF;
  IF EXISTS (
    SELECT 1 FROM agents a JOIN agent_prompts p ON p.id = a.current_prompt_id
     WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
       AND (position('12 次' in p.template_text) > 0
         OR position('180 秒' in p.template_text) > 0
         OR position('每 3 分钟' in p.template_text) > 0
         OR position('80%' in p.template_text) > 0
         OR position('score=<n>' in p.template_text) > 0
         OR position('0–10' in p.template_text) > 0
         OR position('≥2 条' in p.template_text) > 0
         OR position('前 5 个' in p.template_text) > 0
         OR position('5 秒盾' in p.template_text) > 0
         OR position('三次法则' in p.template_text) > 0
         OR position('连败 3 次' in p.template_text) > 0
         OR position('复现两次' in p.template_text) > 0
         OR position('每 6–8 步' in p.template_text) > 0
         OR position('≤ 20' in p.template_text) > 0
         OR position('≤ 4' in p.template_text) > 0
         OR position('1–3 条' in p.template_text) > 0
         OR position('1-3 条' in p.template_text) > 0)
  ) THEN
    RAISE EXCEPTION 'execution agent prompt still contains a hardcoded operational limit';
  END IF;
  -- 本轮加固（ARAR-27）：禁止二进制进上下文（防 TokenRouter NUL 400）
  IF position('二进制' in p) = 0 OR position('NUL' in p) = 0
     OR position('只提取文本' in p) = 0
     OR position('上次因二进制输出污染上下文' in p) = 0 THEN
    RAISE EXCEPTION 'planner prompt missing the no-binary-in-context (NUL 400) rules';
  END IF;
  IF position('禁止二进制进上下文' in w) = 0 OR position('NUL' in w) = 0
     OR position('不打印 body' in w) = 0 THEN
    RAISE EXCEPTION 'worker prompt missing the no-binary-in-context (NUL 400) rule';
  END IF;
  IF (SELECT count(*)
        FROM agents a
        JOIN agent_prompts p ON p.id = a.current_prompt_id
       WHERE a.key IN ('auto', 'pentest', 'mainagent', 'retester', 'reporter')
         AND position('禁止二进制进上下文' in p.template_text) > 0
         AND position('NUL' in p.template_text) > 0
         AND position('不打印 body' in p.template_text) > 0
      ) <> 5 THEN
    RAISE EXCEPTION 'execution agents missing the no-binary-in-context (NUL 400) rule';
  END IF;
END $$;
"""


def main() -> None:
    rows = []
    for skill, agents in VISIBILITY:
        for agent in agents:
            rows.append(f"        ('{skill}', '{agent}')")
    values_sql = ",\n".join(rows)

    sql = f"""-- ARTEX 攻击型武装 · 数据库侧安装（幂等，可重复执行）
--
--   psql -f db/apply.sql      （或用 scripts/artex_arm.py db）
--
-- 做五件事：
--   1. 写入 planner 完整提示词（v3）与 worker 追加段（v2，含技能/MCP 契约、技能加载检查点与 shell 硬规则）
--   2. 给 auto / pentest / mainagent / reporter / retester 合并追加 Windows PowerShell 环境段 + 技能/MCP 契约段
--      （含 Windows shell 硬规则；同一版本按顺序拼接，单条目写入）；goals 仅追加 Windows PowerShell 环境段
--   3. 写入本仓库技能的 agent 可见性（不修改其他技能），并清除旧版写入的 playwright-cli 可见性行
--      （浏览器层统一用 ARTEX 自带 patchright-cli，playwright-cli 重复且原版默认不可见）
--   4. 写入 powershell shell 描述（含 Windows 执行硬规则）
--   5. 注册 patchright-cli MCP（stdio：patchright-cli mcp）并直接绑定给 worker/auto/pentest/mainagent/retester，
--      清空其 mcp_tools_cache 让 ARTEX 重新发现工具
-- patchright-cli 技能由 ARTEX 自带（<ARTEX>/skills/patchright-cli），其 SKILL.md 当前没有 mcps: 字段；
-- 因此这里用 agent_visibility 直接绑定让工具全局可用（无需 Skill 解锁），Skill 调用（name 用目录名）只加载用法。
--
-- 本文件由 scripts/gen_apply_sql.py 从 prompts/*.md 生成，请改源文件后重新生成。

\\set ON_ERROR_STOP on
BEGIN;
{''.join(prompt_block(p) for p in PROMPTS)}

-- 技能可见性（agent × skill）
-- playwright-cli 已由 ARTEX 自带 patchright-cli 取代：清除本包旧版写入的行（原版默认也不可见）
DELETE FROM agent_skill_visibility WHERE skill_name = 'playwright-cli';

INSERT INTO agent_skill_visibility (agent_id, skill_name, enabled)
SELECT a.id, v.skill, true
  FROM (VALUES
{values_sql}
       ) AS v(skill, agent_key)
  JOIN agents a ON a.key = v.agent_key
ON CONFLICT (agent_id, skill_name) DO UPDATE SET enabled = true;

{TOOL_SQL}

{MCP_SQL}

{VERIFY_SQL}

COMMIT;
"""
    if "--stdout" in sys.argv:
        sys.stdout.buffer.write(sql.encode("utf-8"))
        return
    out = ROOT / "db" / "apply.sql"
    out.write_text(sql, encoding="utf-8", newline=chr(10))
    print(f"wrote {out.relative_to(ROOT)} ({len(sql)} chars)")


if __name__ == "__main__":
    main()
