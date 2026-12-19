# 提示词加固：planner v2 / worker v2

技能只能约束"怎么写"，管不了"谁来收尾"。ARTEX 的多代理结构里，链条断在交接处：worker A 拿到了线索、跑完就结束，planner 在另一头看不到价值，于是按覆盖度收了尾。这一层必须改提示词。

改动方式：**基于内置 v1 重建干净版本**（v1 + 最新 v2 正文），不动内置默认，指针切到新版本。`db/apply.sql` 幂等，重复执行不会生成重复版本，也不会在旧版本上叠加重复规则。

> 字符口径：`prompts/*.md` 头部标注的是**整个 markdown 文件**长度；真正拼进提示词的是 `---` 之后的正文。当前正文以磁盘实际为准（见版本表）。

## 一、worker v2：会说话 + 让线索有结构地留下来

追加正文 2,724 字符，规则按优先级排列：

1. **漏洞即时提交（最高优先级，高于其余所有规则）**：确认漏洞（本次真实触发、有可复现证据）必须立即调用 `report_finding` 提交漏洞发现；不要只写 `record_fact`，不要等目标完成、收尾或链合成。低危 / 中危 / 单点 / 链条一环也先报，后续再用 `record_fact` / `add_intent` 补链；尚不能确认的可疑点才用 `record_fact`（打槽位 / 交接）。
2. **播报规则（最高优先级）**：从开工起每 3 分钟必须输出一句进度，不许沉默超过 3 分钟。一句人话，不要表格、不要编号、不要评级，三种句式任选：
   - "在看 <具体位置>，暂无发现"
   - "发现可疑：<具体位置>，正在验证"
   - "<某条路> 走不通，原因是 <一句话>，换下一条"
3. **可疑即报**：发现任何可疑的东西，不管是不是高危、有没有证据、够不够格写成 finding，都必须立刻说出来；"我觉得可疑但不确定"允许且鼓励。宁可报错，不许瞒着。
4. **槽位标签**：`record_fact` 的 detail 开头用固定标签标注弹药类型——`[槽位:credential]` 账号 / 密钥 / 连接串、`[槽位:identity]` 可用身份或可篡改的角色字段、`[槽位:endpoint]` 可访问的接口、`[槽位:data]` 枚举出的 id / 内部字段 / 内网地址、`[槽位:write]` 能落库或能改他人数据的写入点、`[槽位:network]` 可达内网段 / 端口。
5. **交接段**：收尾前写一条 `[交接]` fact，四句话：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么。
6. **边做边写**：每 3–5 个工具调用或每 5 分钟写一条中间 fact，不要等 intent 结束；首条可测面 ≤180 秒口头报出（不写 `exploration_nodes`、不打 `[槽位:]` 标签、不入库），定档完成后统一补录。
7. **授权扩张**：根域授权默认含子域与关联资产；允许公开邮箱 / 一次性邮箱注册 A/B；先 insert_assets / add_task_scope 登记。
8. **启用时机**：槽位模型、`[交接]`、`parent_ids` / `derived_from` 只在定档完成后启用；`chain-synth` 只在已有 ≥2 条 finding 时才触发。
9. **工具调用纪律（Windows PowerShell 5.1+）**：平台默认 shell 是 PowerShell，按 PowerShell 语法写命令，路径用 `C:\...`；字符串优先用单引号，双引号内注意 `$` 插值与反引号转义，JSON / 正则 / URL 用单引号或 here-string；复杂命令先 Write 成 `.ps1` / `.py` 再执行，不用 `&&` / `||`（用 `;` 与 `$LASTEXITCODE` 判断），并发 worker 各用独立脚本文件；`curl` 用 `curl.exe`，`grep` 用 `Select-String`；禁止 `Remove-Item -Recurse -Force` / `dd` 等破坏性命令；`insert_assets` 必须有 `type` 及类型必填字段；`record_fact.asset_ids` 只传已登记 id；`Read` 前先用 `Test-Path` 确认文件存在；复用其他 work 过程用 `search_all_worker_traces` / `get_worker_trace` / `node_detail`。

## 二、planner v2：定档先行 + 收尾例外

追加正文 2,211 字符：

1. **定档先行**：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪。四档沿用 `task-templates.sql` 现有定义，不新增。定档完成前：禁止全量枚举、禁止写 fact、禁止调 `hunt/*`、禁止派满意图。
2. **过程 finding 即时登记**：worker 确认漏洞即调用 `report_finding`，不等目标完成或收尾，也不要求先串成完整链；planner 每轮把已有 findings 纳入态势并继续推进。
3. **收尾例外（第四档）**：定档为第四档（硬化目标）时允许直接收尾，输出「打不进 + 具体原因（哪条路堵在哪）」；不要求消费所有槽位、不要求合成链。「打不进」是合格结论，不是失败。
4. **槽位读取**：`recent_facts` 里带 `[槽位:*]` 的事实是可复用弹药，不是普通结论。
5. **未消费槽位不得收尾**：`prove_goal` 之前核对是否存在「已记录但未被任何意图或发现消费」的槽位；存在且目标未达成 → 除第四档收尾例外外，禁止以"覆盖度够了""已有中危"为由收尾，必须先派合成意图，`parent_ids` 指向产出该槽位的意图。
6. **交接段判定**：意图 `done` 但 yields 的事实既无实质结论也无交接段 → 视为信息不全，按 `blocked` 处理，先 `get_worker_output` 看实际进度再决定续派或换打法。
7. **深度判据**：跨身份（≥2 个角色）/ 跨面（读→写或控制）/ 跨资产（跨端口 / 子域 / 内网），同一接口换参数不算；交付形态是"攻击路径 + 复现 + 影响 + 修复"。
8. **并发用满 worker**：按系统当前 worker 数派满（官方默认 3，以实际设置为准），至少 1 条验证 + 1 条扩面 + 1 条高价值面；凑不满时至少 3 条，禁止只派 1–2 条。
9. **首条可测面时限**：开工 180 秒内口头报出第一条可测面，不写 `exploration_nodes`、不打 `[槽位:]` 标签、不入库，定档完成后统一补录；单 intent 超过 5 分钟没有 fact，先要求写中间结论。
10. **授权扩张**：根域授权覆盖子域与关联资产，允许公开邮箱 / 一次性邮箱注册 A/B，先登记再测。
11. **goal 单点**：服务端管理核心资源的密钥明文与调用地址，或账号凭证；AI=模型调用，其他类站点按资源替换，服务端优先。
12. **报告形态**：过程 finding 随发现随报；目标全部 met 后交付"攻击路径 + 复现 + 影响 + 修复"，只列 finding 不算完成。
13. **启用时机**：槽位模型、`[交接]`、`parent_ids` / `derived_from` 只在定档完成后启用；`chain-synth` 只在已有 ≥2 条 finding 时才触发。
14. **工具调用防错**：`list_assets` 只用 `dsl` / `type` / `id` / `ids` / `limit` / `offset`（不支持 `q` / `company_id` / `task_id`，也没有 `asset_neighbors` 工具），复杂查询拆多次；`insert_assets` 必须带 `type`；`record_fact.asset_ids` 只引用已登记资产 id。
15. **Windows PowerShell 纪律**：命令按 PowerShell 5.1+ 语法写，路径用 `C:\...`；字符串优先用单引号，双引号内注意 `$` 插值与反引号转义；复杂命令先 `Write` 成 `.ps1` / `.py` 再执行，不用 `&&` / `||`（用 `;` 与 `$LASTEXITCODE` 判断）；并发意图各自使用独立脚本文件；`curl` 用 `curl.exe`，`grep` 用 `Select-String`。

## 三、版本与回滚

| agent | v1（内置） | v2 追加正文 | 合并后 |
| --- | --- | --- | --- |
| planner | 4,343 字符 | 2,211 字符 | 6,556 字符 |
| worker | 1,155 字符 | 2,724 字符 | 3,881 字符 |

- 追加段源文件：`prompts/planner-v2.md`、`prompts/worker-v2.md`
- 生成 SQL：`scripts/gen_apply_sql.py` → `db/apply.sql`
- 播种逻辑：ARTEX 的 `EnsurePrompt` 只在 `current_prompt_id IS NULL` 时补版本，所以 v2 不会被启动覆盖
- **回滚**：v1 行仍在 `agent_prompts` 表里，改指针即可——

```sql
UPDATE agents SET current_prompt_id = (
  SELECT id FROM agent_prompts WHERE agent_id = agents.id AND version = 1)
WHERE key IN ('planner','worker');
```

## 四、技能可见性（攻击优先）

`scripts/gen_apply_sql.py` 让 worker 默认可见攻击面技能：官方 `api-recon` + `browser-ctl`、`idor-hunt`、`hidden-surface`、`auth-bypass`、`business-logic`、`cred-hunt`、`scope-check`。`finding-gate` / `proof-first` / `chain-synth` / `weaponize` 对 worker 不默认可见（是否开放待讨论）；planner 仍只拿 `scope-check` + `chain-synth`，reporter 仍只拿 `weaponize`，sha1 摘要幂等写入机制不动。

## 五、与技能的分工

| 层 | 载体 | 负责 | 失效表现 |
| --- | --- | --- | --- |
| 试什么 | 技能（hunt/*） | 枚举覆盖面 | 只试两三种就放弃 |
| 算不算 | 技能（discipline/*） | 证据与裁决 | 误报、假阳性、无证据的 finding |
| 串成什么 | 技能（synthesis/*）+ 提示词 v2 | 槽位与收尾 | 三条孤立 finding，合成率为 0 |

**只装技能不改提示词**：worker 不会写槽位标签，planner 也不会读——合成层等于空转。
**只改提示词不装技能**：有槽位但没有可试的清单，TTFF/TTV 不会改善。

两者必须一起上，这是攻击型内核三层的含义。

## 执行环境层（Windows PowerShell）

agent 统一在 Windows PowerShell 5.1+ 下执行命令，不使用非 PowerShell 的 shell 环境。规则写在 worker v2 的「工具调用纪律」与 planner v2 的「Windows PowerShell 纪律」：单引号优先、注意 `$` 插值与反引号转义、复杂命令落成 `.ps1` / `.py`、并发 worker 使用独立脚本文件、`curl.exe` 代替别名 `curl`。browser-ctl 自己处理 Windows 路径与 UTF-8 输出，安装脚本同样只要求 PowerShell。

2026-12-19 任务 14 复盘补充：数据库 `tools` 里仍保留 `git-bash` shell 描述，另有 6 个非 planner/worker agent 的 v4 提示词仍强制 Git Bash。两者叠加后，planner/worker 的 PowerShell 段被覆盖——412 次 Bash 调用中有 307 次套了 `E:\Git\bin\bash.exe`，集中产生嵌套引号、POSIX 路径、`curl` 参数与 `python -c` 转义错误。现已新增 `powershell` shell 描述、为 6 个 agent 生成 v5 PowerShell 环境段、禁用 `gitbash-env` 技能可见性，并在 worker/planner 与任务模板中加入「首次调用 browser-ctl 前先 `Skill(browser-ctl)`」的解锁规则。
