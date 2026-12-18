-- ARTEX 武装包 · 数据库侧安装（幂等，可重复执行）
--
--   psql -f db/apply.sql      （或用 scripts/artex_arm.py db，会顺带注册 MCP）
--
-- 做三件事：
--   1. 给 planner / worker 追加 v2 提示词（槽位、交接、深度与收尾条件）
--   2. 写入 11 个技能的 agent 可见性
-- browser-ctl 的 MCP 注册需要真实安装路径，由 scripts/artex_arm.py 生成，不在本文件内。
--
-- 本文件由 scripts/gen_apply_sql.py 从 prompts/*.md 生成，请改源文件后重新生成。

\set ON_ERROR_STOP on
BEGIN;

-- planner：仅在当前提示词不是本版本、且本版本尚不存在时追加
WITH target AS (
  SELECT a.id AS aid,
         p.template_text AS cur_text,
         coalesce(p.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts p ON p.id = a.current_prompt_id
   WHERE a.key = 'planner'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.cur_text || $arm$## 链合成与收尾条件（v2 追加）

**槽位读取**：worker 的 fact 若在 detail 开头带 `[槽位:credential|identity|endpoint|data|write|network]`，它是一条可复用的"弹药"，不是普通结论。判断下一步与是否收尾时，必须把 recent_facts 里的槽位纳入考虑。

**未消费槽位不得收尾**：调用 prove_goal 之前核对——是否存在【已被记录、但尚未被任何意图或发现消费】的槽位（尤其 endpoint / identity / credential）。
- 存在且目标未达成 → 禁止以"覆盖度够了""已有中危"为由收尾；必须先派一条合成意图，把槽位与目标连起来，parent_ids 指向产出该槽位的意图。
- 缺口意图的 summary 要写清"缺哪一环、拿到它之后能得到什么影响"，不要写成"再测一下 X"。
- 已有 open/running 意图覆盖时按原规则等待，不要为凑合成派同义意图。

**交接段**：worker 常写 `[交接]` fact（本环提供 / 下一环应做 / 还缺什么 / 不建议重复做什么）。若某意图 done 但其 yields 的事实既无实质结论也无交接段，视为信息不全，按 blocked 处理：先 get_worker_output 看实际进度，再决定续派或换打法。

**深度判据**：一条链至少满足其一才算有深度——跨身份（≥2 个角色）、跨面（读→写或控制）、跨资产（跨端口 / 子域 / 内网）。同一接口换参数不算深度，不能作为目标达成的理由。

**报告形态**：目标全部 met 之前，交付形态应是"攻击路径 + 复现 + 影响 + 修复"；只罗列 finding 不满足深度要求。$arm$,
         '链合成槽位与收尾条件（v2）',
         'armament'
    FROM target
   WHERE target.cur_note <> '链合成槽位与收尾条件（v2）'
     AND target.cur_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = '链合成槽位与收尾条件（v2）')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来追加的环境段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = '链合成槽位与收尾条件（v2）'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'planner'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = '链合成槽位与收尾条件（v2）');

-- worker：仅在当前提示词不是本版本、且本版本尚不存在时追加
WITH target AS (
  SELECT a.id AS aid,
         p.template_text AS cur_text,
         coalesce(p.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts p ON p.id = a.current_prompt_id
   WHERE a.key = 'worker'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.cur_text || $arm$## 槽位与交接（v2 追加）

1. **结论打槽位标签**：record_fact 的 detail 开头用固定标签标明这条结论提供什么"弹药"——`[槽位:credential]`（账号 / 密钥 / 连接串）、`[槽位:identity]`（可用身份、可篡改的角色字段）、`[槽位:endpoint]`（可访问的接口）、`[槽位:data]`（枚举出的 id、内部字段、内网地址）、`[槽位:write]`（能落库或能改他人数据的写入点）、`[槽位:network]`（可达内网段 / 端口）。没有标签的结论下游无法复用，规划者看不出这条线索的价值。
2. **结束前写交接段**：本条意图收尾时，若产出了槽位或发现跨意图线索，必须另写一条 `[交接]` fact，四句话：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么。
3. 技能 `chain-synth`、`hidden-surface`、`weaponize`、`finding-gate`、`idor-hunt` 与本规则配套使用；冲突时以本节为准。$arm$,
         '槽位标签与交接段（v2）',
         'armament'
    FROM target
   WHERE target.cur_note <> '槽位标签与交接段（v2）'
     AND target.cur_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = '槽位标签与交接段（v2）')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来追加的环境段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = '槽位标签与交接段（v2）'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'worker'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = '槽位标签与交接段（v2）');


-- 技能可见性（agent × skill）
INSERT INTO agent_skill_visibility (agent_id, skill_name, enabled)
SELECT a.id, v.skill, true
  FROM (VALUES
        ('auto-task-dispatch', 'auto'),
        ('browser-ctl', 'worker'),
        ('browser-ctl', 'auto'),
        ('browser-ctl', 'pentest'),
        ('idor-hunt', 'worker'),
        ('idor-hunt', 'auto'),
        ('idor-hunt', 'pentest'),
        ('idor-hunt', 'retester'),
        ('hidden-surface', 'worker'),
        ('hidden-surface', 'auto'),
        ('hidden-surface', 'pentest'),
        ('hidden-surface', 'mainagent'),
        ('auth-bypass', 'worker'),
        ('auth-bypass', 'auto'),
        ('auth-bypass', 'pentest'),
        ('auth-bypass', 'mainagent'),
        ('business-logic', 'worker'),
        ('business-logic', 'auto'),
        ('business-logic', 'pentest'),
        ('business-logic', 'mainagent'),
        ('cred-hunt', 'worker'),
        ('cred-hunt', 'auto'),
        ('cred-hunt', 'pentest'),
        ('cred-hunt', 'mainagent'),
        ('cred-hunt', 'retester'),
        ('finding-gate', 'mainagent'),
        ('finding-gate', 'worker'),
        ('finding-gate', 'auto'),
        ('finding-gate', 'pentest'),
        ('finding-gate', 'retester'),
        ('proof-first', 'worker'),
        ('proof-first', 'auto'),
        ('proof-first', 'pentest'),
        ('proof-first', 'retester'),
        ('scope-check', 'planner'),
        ('scope-check', 'mainagent'),
        ('scope-check', 'worker'),
        ('scope-check', 'auto'),
        ('scope-check', 'pentest'),
        ('gitbash-env', 'planner'),
        ('gitbash-env', 'mainagent'),
        ('gitbash-env', 'worker'),
        ('gitbash-env', 'auto'),
        ('gitbash-env', 'pentest'),
        ('gitbash-env', 'reporter'),
        ('gitbash-env', 'retester'),
        ('chain-synth', 'planner'),
        ('chain-synth', 'mainagent'),
        ('chain-synth', 'auto'),
        ('chain-synth', 'pentest'),
        ('weaponize', 'worker'),
        ('weaponize', 'auto'),
        ('weaponize', 'pentest'),
        ('weaponize', 'reporter'),
        ('weaponize', 'retester')
       ) AS v(skill, agent_key)
  JOIN agents a ON a.key = v.agent_key
ON CONFLICT (agent_id, skill_name) DO UPDATE SET enabled = true;

COMMIT;
