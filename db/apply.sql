-- ARTEX 武装包 · 数据库侧安装（幂等，可重复执行）
--
--   psql -f db/apply.sql      （或用 scripts/artex_arm.py db，会顺带注册 MCP）
--
-- 做三件事：
--   1. 给 planner / worker 追加 v2 提示词（槽位、交接、深度与收尾条件）
--   2. 写入 12 个技能的 agent 可见性
-- browser-ctl 的 MCP 注册需要真实安装路径，由 scripts/artex_arm.py 生成，不在本文件内。
--
-- 本文件由 scripts/gen_apply_sql.py 从 prompts/*.md 生成，请改源文件后重新生成。

\set ON_ERROR_STOP on
BEGIN;

-- planner：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'planner'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 定档与收尾（v2 追加）

**定档先行**：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪。四档沿用 `task-templates.sql` 现有定义，不新增。定档完成前：禁止全量枚举、禁止写 fact、禁止调 `hunt/*`、禁止派满意图。

**过程 finding 即时登记**：worker 确认漏洞即调用 `report_finding`，不等目标完成或收尾，也不要求先串成完整链；planner 每轮把已有 findings 纳入态势并继续推进。

**工具调用防错**：`list_assets` 只用 `dsl` / `type` / `id` / `ids` / `limit` / `offset`（`dsl` 支持 `field=value`、`field==value`、`AND` / `OR` / 括号；不支持 `q` / `company_id` / `task_id` 参数，也没有 `asset_neighbors` 工具）；复杂查询拆多次；`insert_assets` 必须带 `type`；`record_fact.asset_ids` 只引用已登记资产 id。

**收尾例外（第四档）**：定档为第四档（硬化目标）时允许直接收尾，输出「打不进 + 具体原因（哪条路堵在哪）」。不要求消费所有槽位、不要求合成链。「打不进」是合格结论，不是失败。

**槽位与链合成启用时机**：槽位模型、`[交接]`、`parent_ids` / `derived_from` 全部保留，但只在定档完成后启用；`chain-synth` 只在已有 ≥2 条 finding 时才触发。

**槽位读取**：worker 的 fact 若在 detail 开头带 `[槽位:credential|identity|endpoint|data|write|network]`，它是一条可复用的"弹药"，不是普通结论。判断下一步与是否收尾时，必须把 recent_facts 里的槽位纳入考虑。

**未消费槽位不得收尾**：调用 prove_goal 之前核对——是否存在【已被记录、但尚未被任何意图或发现消费】的槽位（尤其 endpoint / identity / credential）。
- 存在且目标未达成 → 除第四档硬化目标的收尾例外外，禁止以"覆盖度够了""已有中危"为由收尾；必须先派一条合成意图，把槽位与目标连起来，parent_ids 指向产出该槽位的意图。
- 缺口意图的 summary 要写清"缺哪一环、拿到它之后能得到什么影响"，不要写成"再测一下 X"。
- 已有 open/running 意图覆盖时按原规则等待，不要为凑合成派同义意图。

**交接段**：worker 常写 `[交接]` fact（本环提供 / 下一环应做 / 还缺什么 / 不建议重复做什么）。若某意图 done 但其 yields 的事实既无实质结论也无交接段，视为信息不全，按 blocked 处理：先 get_worker_output 看实际进度，再决定续派或换打法。

**深度判据**：一条链至少满足其一才算有深度——跨身份（≥2 个角色）、跨面（读→写或控制）、跨资产（跨端口 / 子域 / 内网）。同一接口换参数不算深度，不能作为目标达成的理由。

**并发用满 worker**：按系统当前 worker 数派满（本机当前为 5，官方默认 3；以实际设置为准），其中至少 1 条验证、1 条扩面、1 条高价值面；确实凑不满当前 worker 数时至少 3 条，只派 1–2 条等于浪费并发。

**首条可测面时限**：开工 180 秒内必须口头报出第一条可测面，不写 `exploration_nodes`、不打 `[槽位:]` 标签、不入库；定档完成后统一补录。单 intent 超过 5 分钟没有 fact，先要求写中间结论。

**授权扩张**：根域授权默认覆盖其子域与由该域发现的关联资产（CNAME / 证书 SAN / JS 引用 / 预览域 / API 网关）；允许公开邮箱 / 一次性邮箱注册测试账号 A/B。先 insert_assets / add_task_scope 登记，不要因未逐条列出而停。

**goal 单点**：服务端管理核心资源的密钥明文与调用地址，或账号凭证；AI 站点即模型调用，其他类站点按资源替换（节点 / 短信 / 卡密），服务端优先；客户端暴露只作线索，不排除但要验证可用性。

**报告形态**：过程 finding 随发现随报；目标全部 met 后交付形态是"攻击路径 + 复现 + 影响 + 修复"，只罗列 finding 不满足深度要求。$arm$,
         '链合成槽位与收尾条件（v2） [0fbbfd89]',
         'armament'
    FROM target
   WHERE target.cur_note <> '链合成槽位与收尾条件（v2） [0fbbfd89]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = '链合成槽位与收尾条件（v2） [0fbbfd89]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = '链合成槽位与收尾条件（v2） [0fbbfd89]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'planner'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = '链合成槽位与收尾条件（v2） [0fbbfd89]');

-- worker：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'worker'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 播报与漏洞提交（最高优先级，高于其余所有规则）

- 确认漏洞（本次真实触发、有可复现证据）必须立即调用 `report_finding` 提交漏洞发现；不要只写 `record_fact`，不要等目标完成、收尾或链合成。低危 / 中危 / 单点 / 链条一环也先报，后续再用 `record_fact` / `add_intent` 补链；尚不能确认的可疑点才用 `record_fact`（打槽位 / 交接）。
- 从开工起每 3 分钟必须输出一句进度，不许沉默超过 3 分钟。
- 一句人话，不要表格、不要编号、不要评级。三种句式任选：
  - "在看 <具体位置>，暂无发现"
  - "发现可疑：<具体位置>，正在验证"
  - "<某条路> 走不通，原因是 <一句话>，换下一条"
- 发现任何可疑的东西，不管是不是高危、有没有证据、够不够格写成 finding，都必须立刻说出来。"我觉得可疑但不确定"允许且鼓励。宁可报错，不许瞒着。

## 工具调用纪律（Windows 裸机 + Git Bash）

- 复杂命令（多行、for 循环、引号嵌套、grep 正则）先 `Write` 成 `.sh` / `.py`，再用 `E:\Git\bin\bash.exe -lc 'bash /c/.../x.sh'` 或 `/e/Python/python /c/.../x.py` 执行；不要把长脚本塞进单条 `bash -lc`。
- `bash -lc` 内只用 POSIX 路径（`/c/...`、`/e/...`），不要用 `E:\...`（反斜杠会被吞）；Python 用 `python` 或 `/e/Python/python`。本机无 `python3`：执行 `api-recon` 脚本时把 `python3` 改成 `python` 或 `/e/Python/python`，`npm install` 只在 recon 工作目录内执行。
- `curl` 必须带完整 URL 并用单引号包住；`grep` 正则用单引号，固定字符串用 `grep -F`；不要在 bash 里调用 PowerShell cmdlet（`head` / `grep` / `out-file` 等，报 cmdlet 错说明命令没套 Git Bash）。
- 禁止 `dd`、`rm -rf`、`mkfs` 等破坏性命令（会被平台 hook 拦截）；读大文件用 `head -c` / `sed` / Python。
- `insert_assets` 每个元素必须有 `type` 及该类型必填字段（root_domain/subdomain→domain，ip→ip，app→app_name，service→url 或 service_name+port，endpoint→url+method）；`record_fact.asset_ids` 只传已登记成功返回的 id；`Read` 前先 `test -f` / `ls` 确认文件存在。
- 复用其他 work 过程：先 `search_all_worker_traces(q)` 找命中步骤，再用 `get_worker_trace(intent_id, step_ids=[...])` 看详情；节点细节用 `node_detail(id)`，不要重复造轮子。

## 槽位与交接（v2 追加）

1. **结论打槽位标签**：record_fact 的 detail 开头用固定标签标明这条结论提供什么"弹药"——`[槽位:credential]`（账号 / 密钥 / 连接串）、`[槽位:identity]`（可用身份、可篡改的角色字段）、`[槽位:endpoint]`（可访问的接口）、`[槽位:data]`（枚举出的 id、内部字段、内网地址）、`[槽位:write]`（能落库或能改他人数据的写入点）、`[槽位:network]`（可达内网段 / 端口）。没有标签的结论下游无法复用，规划者看不出这条线索的价值。
2. **结束前写交接段**：本条意图收尾时，若产出了槽位或发现跨意图线索，必须另写一条 `[交接]` fact，四句话：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么。
3. **边做边写**：每 3–5 个工具调用或每 5 分钟写一条中间 fact，不要等 intent 结束；首条可测面 ≤180 秒口头报出（不写 `exploration_nodes`、不打 `[槽位:]` 标签、不入库），定档完成后统一补录。
4. **授权扩张**：根域授权默认含子域与关联资产；允许公开邮箱 / 一次性邮箱注册 A/B；先 insert_assets / add_task_scope 登记，不要因未逐条列出而停。
5. 技能 `api-recon`、`browser-ctl`、`idor-hunt`、`hidden-surface`、`auth-bypass`、`business-logic`、`cred-hunt`、`scope-check` 按面加载；登记漏洞前按 finding-gate 四问自检（现在能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗）；冲突时以本节为准。
6. **启用时机**：槽位模型、`[交接]`、`parent_ids` / `derived_from` 只在定档完成后启用；`chain-synth` 只在已有 ≥2 条 finding 时才触发。$arm$,
         '槽位标签与交接段（v2） [9fafe443]',
         'armament'
    FROM target
   WHERE target.cur_note <> '槽位标签与交接段（v2） [9fafe443]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = '槽位标签与交接段（v2） [9fafe443]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = '槽位标签与交接段（v2） [9fafe443]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'worker'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = '槽位标签与交接段（v2） [9fafe443]');


-- 技能可见性（agent × skill）
INSERT INTO agent_skill_visibility (agent_id, skill_name, enabled)
SELECT a.id, v.skill, true
  FROM (VALUES
        ('auto-task-dispatch', 'auto'),
        ('api-recon', 'worker'),
        ('api-recon', 'auto'),
        ('api-recon', 'pentest'),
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
        ('finding-gate', 'auto'),
        ('finding-gate', 'pentest'),
        ('finding-gate', 'retester'),
        ('proof-first', 'auto'),
        ('proof-first', 'pentest'),
        ('proof-first', 'retester'),
        ('scope-check', 'planner'),
        ('scope-check', 'mainagent'),
        ('scope-check', 'worker'),
        ('scope-check', 'auto'),
        ('scope-check', 'pentest'),
        ('chain-synth', 'planner'),
        ('chain-synth', 'mainagent'),
        ('chain-synth', 'auto'),
        ('chain-synth', 'pentest'),
        ('weaponize', 'auto'),
        ('weaponize', 'pentest'),
        ('weaponize', 'reporter'),
        ('weaponize', 'retester')
       ) AS v(skill, agent_key)
  JOIN agents a ON a.key = v.agent_key
ON CONFLICT (agent_id, skill_name) DO UPDATE SET enabled = true;

-- worker 默认保留攻击面技能（含官方 api-recon），其余旧绑定禁用（按需加载，不默认可见）
UPDATE agent_skill_visibility v
   SET enabled = false
  FROM agents a
 WHERE v.agent_id = a.id
   AND a.key = 'worker'
   AND v.skill_name NOT IN ('api-recon', 'browser-ctl', 'idor-hunt', 'hidden-surface',
                            'auth-bypass', 'business-logic', 'cred-hunt', 'scope-check');

COMMIT;
