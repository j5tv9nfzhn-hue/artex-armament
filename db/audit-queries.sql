-- ARTEX 攻击型武装效果审计查询（只读）
-- 用法：
--   psql "$DSN" -v task_id=2 -f db/audit-queries.sql
-- 口径见 docs/effectiveness-audit.md 与 docs/armament-model.md。
-- 注意：活动表在本机观察到每个事件写两遍（id 奇偶成对），统计一律加 a.id % 2 = 0 去重。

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
FROM t JOIN activity a ON a.exploration_id = t.exploration_id AND a.id % 2 = 0
WHERE a.tool = 'ExecuteExtraTool' AND a.summary LIKE '%mcp__browser-ctl__%'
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

\echo '== 7. 技能加载计数（本仓库 11 个技能里实际用到几个） =='
SELECT skill, count(*) AS loads, min(ts)::text AS first_at, max(ts)::text AS last_at
FROM skill_usage
WHERE task_id = :task_id
GROUP BY skill
ORDER BY loads DESC;

\echo '== 8. 工具分布与失败率 =='
SELECT a.worker, a.tool, count(*) AS calls, count(*) FILTER (WHERE a.is_error) AS errors
FROM activity a JOIN tasks t ON t.exploration_id = a.exploration_id
WHERE t.id = :task_id AND a.id % 2 = 0
GROUP BY a.worker, a.tool
ORDER BY calls DESC;

\echo '== 9. 浏览器取证调用次数 =='
SELECT count(*) FILTER (WHERE a.summary LIKE '%mcp__browser-ctl__%') AS browser_ctl_calls,
       count(*) FILTER (WHERE a.summary LIKE '%browser%') AS browser_any_calls,
       count(*) FILTER (WHERE a.tool = 'ExecuteExtraTool') AS extra_tool_calls
FROM activity a JOIN tasks t ON t.exploration_id = a.exploration_id
WHERE t.id = :task_id AND a.id % 2 = 0;

\echo '== 10. 是否走到登记闸门（report_finding）与最终结果 =='
SELECT (SELECT count(*) FROM activity a JOIN tasks t ON t.exploration_id = a.exploration_id
        WHERE t.id = :task_id AND a.id % 2 = 0 AND a.tool = 'report_finding') AS report_finding_calls,
       (SELECT count(*) FROM findings f WHERE f.task_id = :task_id) AS findings_rows;

SELECT f.id, f.severity, f.vulnclass, left(f.summary, 60) AS summary, f.status, f.created_at
FROM findings f WHERE f.task_id = :task_id ORDER BY f.id;
