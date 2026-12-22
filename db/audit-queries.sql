-- ARTEX 攻击型武装效果审计查询（只读）
-- 用法：
--   psql "$DSN" -v task_id=2 -f db/audit-queries.sql
-- 口径见 docs/armament-model.md。
-- 注意：activity 是 tool_use / tool_result 成对行（共用 tool_use_id）：
--   - 统计调用次数 / 首次调用时刻用 kind = 'tool_use'；
--   - 统计每次调用的结果与失败率用 kind = 'tool_result' 的 is_error；
--   不要再按 id 奇偶去重（会混入一半 tool_use、漏掉一半 tool_result）。

\set ON_ERROR_STOP on

\echo '== 1. 任务规模与图谱 =='
SELECT t.id AS task_id, t.status, t.paused,
       length(t.description) AS desc_chars, length(t.goal) AS goal_chars,
       t.created_at, t.updated_at,
       (SELECT count(*) FROM exploration_nodes n WHERE n.exploration_id = t.exploration_id) AS nodes,
       (SELECT count(*) FROM exploration_nodes n WHERE n.exploration_id = t.exploration_id AND n.kind = 'goal') AS goals,
       (SELECT count(*) FROM exploration_nodes n WHERE n.exploration_id = t.exploration_id AND n.kind = 'intent') AS intents,
       (SELECT count(*) FROM exploration_nodes n WHERE n.exploration_id = t.exploration_id AND n.kind = 'fact') AS facts,
       (SELECT count(*) FROM exploration_nodes n WHERE n.exploration_id = t.exploration_id AND n.kind = 'finding') AS findings,
       (SELECT count(*) FROM exploration_edges e WHERE e.exploration_id = t.exploration_id) AS edges
FROM tasks t
WHERE t.id = :task_id;

\echo '== 2. 时间轴（TTFF / 首条事实 / 首次 MCP / 首个 finding） =='
WITH t AS (
  SELECT id, exploration_id, created_at FROM tasks WHERE id = :task_id
)
SELECT '首次 intent 落地' AS milestone, min(n.created_at)::text AS at,
       round(extract(epoch FROM min(n.created_at) - (SELECT created_at FROM t))) AS seconds_from_start
FROM t JOIN exploration_nodes n ON n.exploration_id = t.exploration_id AND n.kind = 'intent'
UNION ALL
SELECT '首次浏览器取证', min(a.created_at)::text,
       round(extract(epoch FROM min(a.created_at) - (SELECT created_at FROM t)))
FROM t JOIN activity a ON a.exploration_id = t.exploration_id AND a.kind = 'tool_use'
WHERE a.tool = 'ExecuteExtraTool'
  AND (a.summary LIKE '%mcp__browser-ctl__%' OR a.summary LIKE '%mcp__browser__%')
UNION ALL
SELECT '首条 fact（不含任务起点）', min(n.created_at)::text,
       round(extract(epoch FROM min(n.created_at) - (SELECT created_at FROM t)))
FROM t JOIN exploration_nodes n ON n.exploration_id = t.exploration_id AND n.kind = 'fact'
WHERE coalesce(n.state, '') <> 'origin'
UNION ALL
SELECT '首个 finding', min(f.created_at)::text,
       round(extract(epoch FROM min(f.created_at) - (SELECT created_at FROM t)))
FROM t JOIN findings f ON f.task_id = t.id
ORDER BY 2 NULLS LAST;

\echo '== 2b. TTSD / VGL（G1：验证从阶段改事件） =='
-- TTSD：首个含 [槽位:endpoint] 的 fact − 任务创建（秒）。
-- VGL（近似口径）：首个消费该槽位的 intent − 对应首个信号时刻（秒）。
--   消费关系只能靠 exploration_edges.rel='derived_from'（fact → intent，即 add_intent 的 parent_ids）近似；
--   planner 没把槽位 fact 挂到 intent 的 parent_ids 时算不出（NULL）。
WITH t AS (
  SELECT id, exploration_id, created_at FROM tasks WHERE id = :task_id
), sig AS (
  SELECT n.id, n.exploration_id, n.created_at
    FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
   WHERE n.kind = 'fact'
     AND coalesce(n.payload ->> 'detail', '') LIKE '%[槽位:endpoint]%'
), first_sig AS (
  SELECT min(created_at) AS at FROM sig
), consume AS (
  SELECT min(i.created_at) AS at
    FROM exploration_edges e
    JOIN t ON e.exploration_id = t.exploration_id
    JOIN sig s ON s.id = e.src_id AND s.exploration_id = e.exploration_id
    JOIN exploration_nodes i ON i.id = e.dst_id AND i.exploration_id = e.exploration_id
   WHERE e.rel = 'derived_from' AND i.kind = 'intent'
)
SELECT round(extract(epoch FROM (SELECT at FROM first_sig) - t.created_at)) AS ttsd_s,
       round(extract(epoch FROM (SELECT at FROM consume) - (SELECT at FROM first_sig))) AS vgl_s
FROM t;

\echo '== 3. 意图与事实（含槽位/交接标签分类） =='
SELECT n.kind, n.id, coalesce(nullif(left(n.payload ->> 'detail', 24), ''), left(n.payload ->> 'summary', 60)) AS head,
       n.state, to_char(n.created_at, 'HH24:MI:SS') AS created
FROM exploration_nodes n
JOIN tasks t ON t.exploration_id = n.exploration_id
WHERE t.id = :task_id AND n.kind IN ('intent', 'fact')
ORDER BY n.id;

\echo '== 4. 事实标签覆盖率（槽位 / 交接） =='
SELECT count(*) FILTER (WHERE payload ->> 'detail' LIKE '%[槽位:%') AS slot_labeled,
       count(*) FILTER (WHERE payload ->> 'detail' LIKE '%[交接]%') AS handoff,
       count(*) AS total_facts
FROM exploration_nodes n
JOIN tasks t ON t.exploration_id = n.exploration_id
WHERE t.id = :task_id AND n.kind = 'fact';

\echo '== 5. 父链续接（缺口意图是否挂回产出它的事实/意图） =='
SELECT e.src_id AS parent_node, s.kind AS parent_kind, e.rel, e.dst_id AS child_node, d.kind AS child_kind
FROM exploration_edges e
JOIN tasks t ON t.exploration_id = e.exploration_id
JOIN exploration_nodes s ON s.id = e.src_id AND s.exploration_id = e.exploration_id
JOIN exploration_nodes d ON d.id = e.dst_id AND d.exploration_id = e.exploration_id
WHERE t.id = :task_id
ORDER BY e.rel, e.src_id, e.dst_id;

\echo '== 6. 技能加载明细（按面选择是否发生） =='
SELECT ts, skill, agent_key, intent_id, found
FROM skill_usage
WHERE task_id = :task_id
ORDER BY ts;

\echo '== 7. 技能加载计数（本仓库 12 个技能里实际用到几个） =='
SELECT skill, count(*) AS loads, min(ts)::text AS first_at, max(ts)::text AS last_at
FROM skill_usage
WHERE task_id = :task_id
GROUP BY skill
ORDER BY loads DESC;

\echo '== 8. 工具分布与失败率（按 tool_result 计，is_error 为失败） =='
SELECT a.worker, a.tool, count(*) AS calls, count(*) FILTER (WHERE a.is_error) AS errors
FROM activity a JOIN tasks t ON t.exploration_id = a.exploration_id
WHERE t.id = :task_id AND a.kind = 'tool_result'
GROUP BY a.worker, a.tool
ORDER BY calls DESC;

\echo '== 9. 浏览器取证调用次数（按 tool_use 计） =='
SELECT count(*) FILTER (WHERE a.summary LIKE '%mcp__browser-ctl__%') AS browser_ctl_calls,
       count(*) FILTER (WHERE a.summary LIKE '%browser%') AS browser_any_calls,
       count(*) FILTER (WHERE a.tool = 'ExecuteExtraTool') AS extra_tool_calls
FROM activity a JOIN tasks t ON t.exploration_id = a.exploration_id
WHERE t.id = :task_id AND a.kind = 'tool_use';

\echo '== 10. 是否走到登记闸门（report_finding）与最终结果 =='
SELECT (SELECT count(*) FROM activity a JOIN tasks t ON t.exploration_id = a.exploration_id
        WHERE t.id = :task_id AND a.kind = 'tool_use' AND a.tool = 'report_finding') AS report_finding_calls,
       (SELECT count(*) FROM findings f WHERE f.task_id = :task_id) AS findings_rows;

SELECT f.id, f.severity, f.vulnclass, left(f.summary, 60) AS summary, f.status, f.created_at
FROM findings f WHERE f.task_id = :task_id ORDER BY f.id;

\echo '== 11. 分类 intent（对应 N1） =='
-- 首条 fact 是否为 [分类:<类别>]，以及距任务创建秒数（目标 ≤90s）。
WITH t AS (
  SELECT id, exploration_id, created_at FROM tasks WHERE id = :task_id
), facts AS (
  SELECT n.id, n.created_at, coalesce(n.payload ->> 'detail', '') AS detail,
         row_number() OVER (ORDER BY n.created_at, n.id) AS rn
    FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
   WHERE n.kind = 'fact' AND coalesce(n.state, '') <> 'origin'
)
SELECT (SELECT count(*) FROM facts WHERE detail LIKE '%[分类:%') AS category_facts,
       coalesce((SELECT detail FROM facts WHERE rn = 1) LIKE '%[分类:%', false) AS first_fact_is_category,
       (SELECT round(extract(epoch FROM (SELECT created_at FROM facts WHERE rn = 1) - t.created_at)) FROM t) AS first_fact_s,
       (SELECT round(extract(epoch FROM (SELECT min(created_at) FROM facts WHERE detail LIKE '%[分类:%') - t.created_at)) FROM t) AS first_category_s;

\echo '== 12. 证据双轨（对应 N2） =='
-- C 级 = 可复现命令/请求/响应/截图；W 级 = 仅观测推断。finding 至少一条 C 级证据。
WITH t AS (
  SELECT id, exploration_id FROM tasks WHERE id = :task_id
), c_facts AS (
  SELECT n.id
    FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
   WHERE n.kind = 'fact' AND coalesce(n.payload ->> 'detail', '') LIKE '%[C级]%'
), f AS (
  SELECT f.id, f.node_id, coalesce(f.evidence, '') AS evidence,
         (coalesce(f.evidence, '') LIKE '%[C级]%'
          OR EXISTS (
            SELECT 1 FROM exploration_edges e JOIN c_facts c ON c.id = e.src_id
             WHERE e.exploration_id = (SELECT exploration_id FROM t) AND e.dst_id = f.node_id)
          OR EXISTS (
            SELECT 1 FROM exploration_edges e JOIN c_facts c ON c.id = e.dst_id
             WHERE e.exploration_id = (SELECT exploration_id FROM t) AND e.src_id = f.node_id)
         ) AS has_c
    FROM findings f JOIN t ON f.task_id = t.id
)
SELECT count(*) AS findings_total,
       count(*) FILTER (WHERE has_c) AS findings_with_c,
       count(*) FILTER (WHERE NOT has_c) AS findings_without_c,
       (SELECT count(*) FROM c_facts) AS c_level_facts
  FROM f;

\echo '== 13. 压缩前落库（对应 N3 / G3） =='
-- 以 activity.kind='round' 作为单环/压缩检查点：每个 round 前 60s 内是否有 fact 落库；
-- 单环 tool_use 超过 12 次且环内无 fact 记为 violation。
WITH t AS (
  SELECT id, exploration_id, created_at FROM tasks WHERE id = :task_id
), rounds AS (
  SELECT a.id, a.created_at,
         lag(a.created_at) OVER (ORDER BY a.created_at, a.id) AS prev_at
    FROM activity a JOIN t ON a.exploration_id = t.exploration_id
   WHERE a.kind = 'round'
), stats AS (
  SELECT r.id AS round_id, r.created_at,
         (SELECT count(*) FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
           WHERE n.kind = 'fact' AND n.created_at BETWEEN r.created_at - interval '60 seconds' AND r.created_at) AS facts_before_60s,
         (SELECT count(*) FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
           WHERE n.kind = 'fact' AND n.created_at BETWEEN coalesce(r.prev_at, t.created_at) AND r.created_at) AS facts_in_round,
         (SELECT count(*) FROM activity a JOIN t ON a.exploration_id = t.exploration_id
           WHERE a.kind = 'tool_use' AND a.created_at BETWEEN coalesce(r.prev_at, t.created_at) AND r.created_at) AS tool_calls_in_round
    FROM rounds r, t
)
SELECT round_id, created_at, facts_before_60s, facts_in_round, tool_calls_in_round,
       (tool_calls_in_round > 12 AND facts_in_round = 0) AS violation
  FROM stats ORDER BY created_at;

-- 若 activity 记录了 compaction 事件（summary/detail 含 compact/压缩），检查其前 60s 内是否有 fact。
WITH t AS (SELECT exploration_id FROM tasks WHERE id = :task_id),
comp AS (
  SELECT a.id, a.created_at
    FROM activity a JOIN t ON a.exploration_id = t.exploration_id
   WHERE a.summary ILIKE '%compact%' OR a.detail ILIKE '%compact%'
      OR a.summary LIKE '%压缩%' OR a.detail LIKE '%压缩%'
)
SELECT c.id AS compaction_activity_id, c.created_at,
       (SELECT count(*) FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
         WHERE n.kind = 'fact' AND n.created_at BETWEEN c.created_at - interval '60 seconds' AND c.created_at) AS facts_before_60s
  FROM comp c ORDER BY c.created_at;

\echo '== 14. 假设登记（对应 N4） =='
-- [假设:<内容>] fact 数量与已验证比例；目标 ≥3 条、验证 ≥1 条。
WITH t AS (
  SELECT exploration_id FROM tasks WHERE id = :task_id
), h AS (
  SELECT n.id, n.created_at, coalesce(n.payload ->> 'detail', '') AS detail
    FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
   WHERE n.kind = 'fact' AND coalesce(n.payload ->> 'detail', '') LIKE '%[假设:%'
)
SELECT count(*) AS hypotheses,
       count(*) FILTER (WHERE detail LIKE '%→已证实%') AS confirmed,
       count(*) FILTER (WHERE detail LIKE '%→已排除%') AS refuted,
       count(*) FILTER (WHERE detail NOT LIKE '%→已证实%' AND detail NOT LIKE '%→已排除%') AS pending
  FROM h;

\echo '== 15. 面优先级评分（对应 N5） =='
-- 提取 [面:<url>|score=<n>]；近似比较最早 5 条带评分面 fact 的平均分 vs 全量平均分。
WITH t AS (
  SELECT exploration_id FROM tasks WHERE id = :task_id
), faces AS (
  SELECT n.id, n.created_at,
         (regexp_match(coalesce(n.payload ->> 'detail', ''), '\[面:([^|\]]+)\|score=([0-9]+(\.[0-9]+)?)\]'))[1] AS url,
         ((regexp_match(coalesce(n.payload ->> 'detail', ''), '\[面:([^|\]]+)\|score=([0-9]+(\.[0-9]+)?)\]'))[2])::numeric AS score
    FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
   WHERE n.kind = 'fact' AND coalesce(n.payload ->> 'detail', '') ~ '\[面:[^|\]]+\|score=[0-9]+'
)
SELECT count(*) AS scored_faces,
       round(avg(score), 2) AS avg_all,
       round(avg(score) FILTER (WHERE id IN (SELECT id FROM faces ORDER BY created_at, id LIMIT 5)), 2) AS avg_first5
  FROM faces;

\echo '== 16. 发现类技能激活（对应 N6） =='
-- 发现类技能加载次数（目标 ≥1/任务）与发现信号命中数。
SELECT skill, count(*) AS loads, min(ts)::text AS first_at
  FROM skill_usage
 WHERE task_id = :task_id AND skill IN ('hidden-surface', 'browser-ctl', 'api-recon')
 GROUP BY skill ORDER BY loads DESC;

WITH t AS (SELECT exploration_id FROM tasks WHERE id = :task_id)
SELECT count(*) AS discovery_signal_facts
  FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
 WHERE n.kind = 'fact' AND coalesce(n.payload ->> 'detail', '') ~ '(/graphql|\.js\.map|sourceMappingURL|/swagger|/openapi\.json|/v3/api-docs|robots\.txt|sitemap|\.git|\.env)';

\echo '== 17. 凭据可用性判定（对应 N7） =='
-- [凭据:<类型>|存活=<是/否>|权限=<范围>] 数量；以及未做可用性判定的 [槽位:credential] 数量。
WITH t AS (
  SELECT exploration_id FROM tasks WHERE id = :task_id
), facts AS (
  SELECT n.id, coalesce(n.payload ->> 'detail', '') AS detail
    FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
   WHERE n.kind = 'fact'
)
SELECT count(*) FILTER (WHERE detail LIKE '%[凭据:%') AS credential_verdicts,
       count(*) FILTER (WHERE detail LIKE '%[凭据:%' AND detail LIKE '%存活=是%') AS alive_yes,
       count(*) FILTER (WHERE detail LIKE '%[凭据:%' AND detail LIKE '%存活=否%') AS alive_no,
       count(*) FILTER (WHERE detail LIKE '%[凭据:%' AND detail LIKE '%权限=%') AS with_scope,
       count(*) FILTER (WHERE detail LIKE '%[槽位:credential]%' AND detail NOT LIKE '%[凭据:%') AS credential_slots_without_verdict
  FROM facts;

\echo '== 18. 报告排序与去重（对应 N8） =='
-- 重复条目（同 vulnclass + 归一化 summary）、缺 evidence 路径、C/W 分层。
WITH t AS (
  SELECT id FROM tasks WHERE id = :task_id
), f AS (
  SELECT id, vulnclass, severity, coalesce(summary, '') AS summary, coalesce(evidence, '') AS evidence,
         lower(regexp_replace(coalesce(summary, ''), '\s+', '', 'g')) AS norm_summary
    FROM findings WHERE task_id = (SELECT id FROM t)
)
SELECT count(*) AS findings_total,
       count(*) FILTER (WHERE evidence = '') AS missing_evidence,
       (SELECT count(*) FROM (SELECT vulnclass, norm_summary FROM f GROUP BY vulnclass, norm_summary HAVING count(*) > 1) d) AS duplicate_groups,
       count(*) FILTER (WHERE evidence LIKE '%[C级]%') AS evidence_c,
       count(*) FILTER (WHERE evidence LIKE '%[W级]%') AS evidence_w
  FROM f;

\echo '== 19. 静态门禁库侧快照（对应 N9） =='
-- 门禁输出由 scripts/check_all.py 留存；这里核对库侧提示词/模板/可见性是否与仓库一致。
SELECT (SELECT count(*) FROM agent_prompts p JOIN agents a ON a.id = p.agent_id WHERE a.key = 'planner' AND p.note LIKE '%完整规划者提示词%') AS planner_versions,
       (SELECT count(*) FROM agent_prompts p JOIN agents a ON a.id = p.agent_id WHERE a.key = 'worker' AND p.note LIKE '%槽位标签与交接段%') AS worker_versions,
       (SELECT count(*) FROM task_templates) AS templates,
       (SELECT count(*) FROM task_categories) AS categories,
       (SELECT count(*) FROM agent_skill_visibility v JOIN agents a ON a.id = v.agent_id WHERE a.key = 'worker' AND v.enabled) AS worker_visible_skills;

\echo '== 20. identity profile 复用（对应 N10） =='
-- browser_status 回显登录态复用；库侧核对 browser_status / browser_slot 调用与 worker 槽位使用。
SELECT a.worker, a.tool, count(*) AS calls, min(a.created_at)::text AS first_at, max(a.created_at)::text AS last_at
  FROM activity a JOIN tasks t ON t.exploration_id = a.exploration_id
 WHERE t.id = :task_id AND a.kind = 'tool_use'
   AND (a.summary LIKE '%browser_status%' OR a.summary LIKE '%browser_slot%')
 GROUP BY a.worker, a.tool ORDER BY calls DESC;

\echo '== 21. 双账号槽位（对应 G4） =='
WITH t AS (SELECT exploration_id FROM tasks WHERE id = :task_id)
SELECT count(*) FILTER (WHERE coalesce(n.payload ->> 'detail', '') LIKE '%[槽位:identity]%') AS identity_slots,
       count(*) FILTER (WHERE coalesce(n.payload ->> 'detail', '') LIKE '%[槽位:identity]%'
                          AND coalesce(n.payload ->> 'detail', '') LIKE '%可用于双账号对照%') AS dual_account_slots
  FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
 WHERE n.kind = 'fact';

\echo '== 22. 收敛信号（对应 G6） =='
WITH t AS (SELECT exploration_id, created_at FROM tasks WHERE id = :task_id),
ep AS (
  SELECT date_trunc('minute', n.created_at) AS minute, count(*) AS new_endpoints
    FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
   WHERE n.kind = 'fact' AND coalesce(n.payload ->> 'detail', '') LIKE '%[槽位:endpoint]%'
   GROUP BY 1
)
SELECT (SELECT count(*) FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id
         WHERE n.kind = 'fact' AND coalesce(n.payload ->> 'detail', '') LIKE '%[槽位:endpoint]%') AS endpoint_slots,
       (SELECT count(*) FROM ep) AS active_minutes,
       (SELECT round(avg(new_endpoints), 2) FROM ep) AS avg_new_endpoints_per_active_minute,
       (SELECT max(n.created_at)::text FROM exploration_nodes n JOIN t ON n.exploration_id = t.exploration_id WHERE n.kind = 'fact') AS last_fact_at;

\echo '== 23. 链合成（对应 G7） =='
WITH t AS (SELECT id, exploration_id FROM tasks WHERE id = :task_id)
SELECT (SELECT count(*) FROM exploration_edges e JOIN t ON e.exploration_id = t.exploration_id WHERE e.rel = 'derived_from') AS derived_from_edges,
       (SELECT count(*) FROM findings f JOIN t ON f.task_id = t.id) AS findings_total,
       (SELECT count(DISTINCT f.id) FROM findings f JOIN t ON f.task_id = t.id
         WHERE EXISTS (SELECT 1 FROM exploration_edges e
                        WHERE e.exploration_id = (SELECT exploration_id FROM t)
                          AND (e.src_id = f.node_id OR e.dst_id = f.node_id))) AS findings_in_chain;

\echo '== 24. 触发器命中（对应 P4 / P10） =='
SELECT skill, count(*) AS loads, min(ts)::text AS first_at
  FROM skill_usage
 WHERE task_id = :task_id
   AND skill IN ('idor-hunt', 'auth-bypass', 'hidden-surface', 'cred-hunt', 'business-logic')
 GROUP BY skill ORDER BY loads DESC;
