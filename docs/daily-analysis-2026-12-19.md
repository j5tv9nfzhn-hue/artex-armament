# 2026-12-19 分析与总结

本文汇总当日对 ARTEX 外部攻击型武装（现仓库 `artex-armament`，当时名 `artex-skills`）与本机 ARTEX 0.3.15 的只读分析、实测问题定位、修复记录、官方版本对比和数据库核对结论。文中不包含数据库口令、API Key 或实测目标域名。

> 快照说明：本文保留当日分析过程；仓库后续已移除 `auto-task-dispatch`、统一为 Windows PowerShell 执行环境，2026-12-21 新增 `win-exec` 后技能数为 12。当前技能数、listing、提示词字符数与模板长度以 README、`docs/catalog.md` 和 `db/` 生成物为准。

## 一、项目定位与结构

- **外部攻击型武装**分三层：SKILLS（当时 11 个仓库技能，安装时摊平；2026-12-21 新增 `win-exec` 后为 12 个）× browser-ctl MCP（44 个工具，现为 47 个）× planner/worker v2 提示词与四套任务模板。
- **度量模型**：速度 TTW（默认目标改为 TTW-C：操作者可见的控制权证据；原 TTW 保留为交付模式指标），深度 ACD（跨身份 / 跨面 / 跨资产 + 合成率）。
- **安装与校验**：`scripts/artex_arm.py` 的 `install / db / verify`；生成物 `db/apply.sql`、`db/task-templates.sql` 必须由脚本重新生成，禁止手改。

## 二、今日定位的问题与修复

### 1. 漏洞发现只写 fact，不提交 finding

- 现象：本机实测任务（`tasks.id = 8`）执行中记录了多条 `record_fact`（未认证端点、前端密钥线索、COS 面等），`report_finding` 调用为 0，用户只能看到事实记录而看不到漏洞进度。
- 修复：
  - `prompts/worker-v2.md` 最高优先级规则：确认漏洞（真实触发、有可复现证据）必须立即调用 `report_finding`；不要只写 `record_fact`，不要等目标完成、收尾或链合成；低危 / 中危 / 单点 / 链条一环也先报；未确认可疑点才用 `record_fact`。
  - `prompts/planner-v2.md` 增加「过程 finding 即时登记」，并调整报告形态为过程 finding 随发现随报、目标 met 后再交完整攻击路径报告。
  - `scripts/gen_task_templates.py` 四套模板 rule 4/5/7：确认漏洞立即 `report_finding`；finding-gate 四问改为自检（不再依赖 worker 默认不可见的技能）；去掉「可测面标 CHAIN-REQUIRED」导致的只记 fact 倾向。

### 2. 工具调用失败率偏高

`activity` 表实际结构为 `tool_use` / `tool_result` 成对行（共用 `tool_use_id`），不是 `audit-queries.sql` 假设的“奇偶成对重复”。正确统计口径是 `kind = 'tool_result'` 的 `is_error`。任务 8 的一次快照：

| 工具 | tool_result 数 | 失败数 | 失败率 |
| --- | ---: | ---: | ---: |
| 命令执行 | 225 | 48 | 21.3% |
| insert_assets | 9 | 2 | 22.2% |
| Write | 101 | 1 | 1.0% |
| record_fact | 20 | 1 | 5.0% |
| list_assets | 10 | 1 | 10.0% |
| Read | 7 | 1 | 14.3% |

失败主因：shell 引号/语法错误、`curl` 缺 URL、cmdlet 与 shell 混用、Windows 路径/编码问题；`insert_assets` 缺必填 `type`；`record_fact` 的 `asset_ids` 触发外键约束；`list_assets` DSL 语法错误；`Read` 文件不存在；`Write` 被破坏性命令 hook 拦截。

- 修复：
  - `prompts/worker-v2.md` 增加「工具调用纪律（Windows PowerShell）」：按 PowerShell 语法写命令、路径用 `C:\...`；单引号优先，注意 `$` 插值与反引号转义；复杂命令先 Write 成 `.ps1` / `.py` 再执行；`curl.exe` 代替 `curl`，`grep` 用 `Select-String`；`insert_assets` 必须带 `type` 及类型必填字段；`record_fact.asset_ids` 只传已登记 id；`Read` 前确认文件存在；补充 `search_all_worker_traces` / `get_worker_trace` / `node_detail` 过程复用。
  - `prompts/planner-v2.md` 增加「工具调用防错」：`list_assets` 只用 `dsl/type/id/ids/limit/offset`，明确不支持 `q/company_id/task_id`，也没有 `asset_neighbors` 工具。
  - 四套模板 rule 15 同步上述纪律。

### 3. 对照官方 ARTEX 0.3.15 后的攻击型纠偏

- 官方仓库：`https://github.com/j5tv9nfzhn-hue/ARTEX`，AGPL-3.0，0.3.15，601 个文件；GitHub issues/PR 为空。
- 官方强项：双图、worker 过程检索、planner 共享 todolist、`steer_work`/`kill_work`、流量录制、guard/intercept、报告与复测、资产覆盖图。
- 官方缺陷：
  1. `agent/planner.go:313` 引用 `list_assets` 的 `q/company_id/task_id` 参数和 `asset_neighbors` 工具，但 `agent/tools_insert.go:530` 的实际 schema 只有 `dsl/type/id/ids/limit/offset`，源码中不存在 `asset_neighbors`。
  2. `skills/scopesentry/SKILL.md:1-4` front matter 损坏（`---` 后是 `## name:` 而非合法 YAML）。
  3. 浏览器 MCP 默认禁用（`npx @playwright/mcp --headless`，`db/db.go:261`），`playwright-cli` 默认不可见，裸机 Windows 依赖 Node/Playwright。
  4. 官方 `api-recon` 强但偏 Linux：命令写 `python3`（本机裸机只有 `python`），运行时依赖 `puppeteer-core` 需 `npm install`。
  5. worker 默认提示词未提及已绑定的 `search_all_worker_traces` / `get_worker_trace` / `node_detail`。
  6. 独立 `pentest` agent 提示词提到 `traffic_search/traffic_get`，但 traffic 工具默认只绑定 `worker`（以及 `reporter`）。
  7. 官方默认 `workers = 3`、planner 提示词写“最多 4 个”，本机实际 `workers = 5`；外部提示词此前写死 5。
  8. 官方缺少 Windows PowerShell 执行纪律，实测 shell 工具失败率 21.3%。
  9. 官方已有 `guard`/`intercept`/审批/资产黑名单等治理层，外部无需继续叠加审计。
- 纠偏：
  - worker 可见技能当时恢复为攻击面 8 个：官方 `api-recon` + `browser-ctl`、`idor-hunt`、`hidden-surface`、`auth-bypass`、`business-logic`、`cred-hunt`、`scope-check`；2026-12-20 已调整为满血全开，另加 `finding-gate` / `proof-first` / `chain-synth` / `weaponize`。
  - `gen_apply_sql.py` 改为基于官方内置 v1 重建干净版本，不再在旧版本上叠加 v2，修复提示词膨胀（此前数据库 v10 已到 planner 11,284 / worker 6,865 字符且含重复规则与旧 shell 环境段）。
  - 提示词补充：worker 执行 `api-recon` 时把 `python3` 改为 `python` 或 `py -3`；补 worker 过程检索说明。
  - 模板 rule 1/8/15 同步攻击技能列表、工具调用口径与 `list_assets` 正确参数。

### 4. 其他顺手修复

- `docs/armament-model.md`：TTW-C 默认目标 + TTW 交付模式指标。
- `docs/catalog.md`：可见性矩阵与官方 `api-recon` 说明。
- `docs/prompt-hardening.md`：规则、字符口径、基于 v1 重建说明。
- `docs/effectiveness-audit.md`、`db/audit-queries.sql:76` 注释、`browser-ctl/README.md` Python 版本统一。
- 补 `LICENSE`（MIT）；初始化 `.git`。
- 说明：`db/audit-queries.sql` 的 `a.id % 2 = 0` 去重口径与当前 `activity` 结构不符（会把 54 次失败误算成 20 次），本文按 `kind='tool_result'` 口径统计；该 SQL 尚未改动。

## 三、本机数据库核对结论（已应用本次变更）

已通过 `psql` 应用 `db/apply.sql` 与 `db/task-templates.sql`：

- 当前提示词：planner v12（摘要 `[ded80d9b]`，合并 6,556 字符）、worker v13（摘要 `[0267f8a3]`，合并 3,881 字符）；无重复 v2、无旧 shell 环境段、无旧「首条 fact ≤180 秒」。
- worker 可见技能当时为 8 个攻击面技能（`api-recon` 已恢复为启用）；现已满血全开 12 个。
- 四套模板长度：`ful-ai-cloud` 3943、`ful-vpn-proxy` 3459、`ful-sms-mail` 3468、`ful-cardpool` 3443。
- `mcp_tools_cache` 已清空（0），ARTEX 重启/重连后重新发现 44 个工具；`browser-ctl` MCP 启用，对 `worker/auto/pentest/mainagent/retester` 可见；旧 `browser`（Playwright）与 `ScopeSentry` MCP 保持禁用。
- 52 个工具全部启用；`workers = 5`；默认 LLM profile 为本地 Magpie；`global_proxy = http://127.0.0.1:7897`。
- 其他 agent（auto/goals/mainagent/pentest/reporter/retester）沿用官方 v1，其环境段由 ARTEX 官方维护，不在本仓库控制范围。

**结论：核心攻击配置无需再改。** 仅有两个可选增强项：

1. `traffic_capture` 与 `agent_traffic_binding` 未设置（默认关闭）；如需 `traffic_refs` / 流量证据链，可在 UI 或数据库开启。
2. 独立 `pentest` agent 未绑定 `traffic_search/get/blob`；若使用独立渗透 agent，可将其绑定给 `pentest` 并开启流量捕获。

保留的边界：20 条内置 intercept 规则（19 条启用，主要拦截 DELETE/删除类路径和破坏性命令）与 `.gov/.gov.cn/.edu/.edu.cn` 资产黑名单；不阻挡 IDOR、越权、认证绕过、SSRF、上传、业务逻辑、API 侦察等核心攻击面。

## 四、验证与提交记录

- `python scripts/artex_arm.py verify` 通过：当时 11 个技能，listing 1,603 / 8,000（20%）；2026-12-21 新增 `win-exec` 后为 12 个技能、listing 1,772 / 8,000（22%）。
- `PYTHONDONTWRITEBYTECODE=1 python -m pytest skills/recon/browser-ctl/tests -q -p no:cacheprovider`：当时 80 passed；2026-12-21 为 182 passed。
- 生成物摘要与 `db/apply.sql` 一致；`gen_task_templates.py` 与 `db/task-templates.sql` 逐字节一致。
- 当日提交 5 个（`git log --oneline` 可查）；本次后续改动尚未提交。

## 五、后续可选事项

- 按需开启流量捕获与 `pentest` 的 traffic 工具绑定（见第三节）。
- 修正 `db/audit-queries.sql` 中 `a.id % 2 = 0` 的旧统计口径为 `kind='tool_result'`。
- 官方 `scopesentry` 技能 front matter 缺陷、planner 提示词旧参数等属于上游源码问题；按约定不修改 ARTEX 源仓库，可在外部提示词/配置层规避。
- 若在外部仓库复用官方 `api-recon` 等 AGPL-3.0 内容，需注意许可兼容；当前仅通过 ARTEX 安装目录自带技能启用可见性。
