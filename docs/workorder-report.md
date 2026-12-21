# 工单记录：攻击型武装「会说话 + 起点近」改造

> 本文是当前口径的工单摘要，已合并早期过程记录并去掉过时数字。当前技能数、提示词字符数与模板长度以 `README.md`、`docs/catalog.md` 和 `db/` 生成物为准。

## 一、基线（改动前）

- 本机没有 DVWA / Juice Shop 靶场，也没有可自动发起并跑完任务的 ARTEX 会话；工单要求的「带登录口靶场新跑一轮」未能在本环境执行。
- 使用改动前库中已有真实运行作为基线（ARTEX 0.3.15，`tasks.id = 6`，目标 `https://use.ai`，模板 `ful-ai-cloud`，当时提示词 v7，`mcp_tools_cache = 42`）：
  - `findings = 2`（均为 low）> 0
  - 首条 fact（不含 origin）= **1272 s**
  - 首个 `report_finding` = **4069 s**
  - 参考：首个 intent 56 s，首次 `mcp__browser-ctl__` 调用 82 s
- 偏差：该靶场不是 DVWA / Juice Shop，且运行在早期的 shell 环境提示词 v7 上；该记录只作改动前参考，不冒充工单规定的带登录口靶场基线。

## 二、A/B 对照

未执行（阻塞）：本机没有 DVWA / Juice Shop、没有「最远古原版三个技能」的对照包，也没有可自动发起并跑完任务的 ARTEX 会话。B 侧静态验收已通过；A/B 三个数（第一句人话秒数、首个 TTW-C 实证秒数、`findings > 0`）待环境具备后补跑。

## 三、静态校验（当前）

- `python scripts/artex_arm.py verify` → 通过，12 个技能，listing 1,772 / 8,000（22%）
- `PYTHONDONTWRITEBYTECODE=1 python -m pytest skills/recon/browser-ctl/tests -q -p no:cacheprovider` → 182 passed
- `prompts/planner-v2.md` 注入正文 2,211 字符，摘要 `[ded80d9b]`；`prompts/worker-v2.md` 注入正文 2,724 字符，摘要 `[0267f8a3]`；`db/apply.sql` 与摘要一致
- `scripts/gen_task_templates.py` ↔ `db/task-templates.sql` 逐字节一致；四套模板长度 3943 / 3459 / 3468 / 3443
- 已回写本机 ARTEX 数据库：planner v12（合并 6,556 字符）、worker v13（合并 3,881 字符）；`mcp_tools_cache` 已清空（0），ARTEX 重启/重连后应重新发现 44 个工具

## 四、改动清单

- **2.1** `docs/armament-model.md`：TTW-C 默认目标 + TTW 交付模式指标。
- **2.2** `prompts/planner-v2.md`：定档先行、第四档收尾例外、槽位 / 交接 / 父链启用时机、首条可测面 ≤180 秒口头报出、Windows PowerShell 纪律。
- **2.3** `prompts/worker-v2.md`：最高优先级「播报与漏洞提交」；确认漏洞立即 `report_finding`；槽位标签与 `[交接]`；Windows PowerShell 工具调用纪律（单引号优先、转义、`.ps1` / `.py`、独立脚本、`curl.exe`）。
- **2.4** `scripts/gen_apply_sql.py`：worker 当前满血可见 12 个技能（8 个攻击面 + `finding-gate` / `proof-first` / `chain-synth` / `weaponize`）；早期曾只开 8 个，2026-12-20 已调整；提示词基于内置 v1 重建干净版本。
- **2.5** 槽位、`[交接]`、`parent_ids` / `derived_from` 改为定档完成后启用；`chain-synth` 改为已有 ≥2 条 finding 时触发。
- **2.6** `scripts/gen_task_templates.py`：四套满血模板共用 CORE；rule 1 改为按面选择 + 四问自检；rule 4 要求确认漏洞立即 `report_finding`；rule 15 改为 Windows PowerShell 纪律。
- **2.7** 移除 `auto-task-dispatch` 技能与对应演示文档：技能数 12 → 11；`apply.sql` 清理其历史可见性行。
- **生成物**：`db/apply.sql`、`db/task-templates.sql` 已由脚本重新生成，并通过 `psql` 应用到本机 ARTEX 数据库。
- **一致性顺手项**：`docs/catalog.md` 可见性矩阵与技能尺寸；`docs/prompt-hardening.md` 规则与字符口径；`README.md` 技能数、listing 与 PowerShell 安装示例；`docs/install.md` PowerShell 安装 / 卸载；`docs/effectiveness-audit.md` 规则号与统计口径说明；`browser-ctl` 文档的指纹链、工具数与 profile 路径。

## 五、确认与未动

- 未新增运行时检查器、钩子、状态表、门禁、验收表或运行时状态机。
- 未以安全合规为由给攻击主线增加审批、弹窗、沙箱或二次校验。
- `browser-ctl` 的 44 个工具与现有配置未改；仅把 `browser_http_*` 附带的等价 curl 输出从多行续行改为 PowerShell 可直接执行的 `curl.exe` 单行。
- 未改动可见性开放策略，`finding-gate` / `proof-first` / `chain-synth` / `weaponize` 是否对 worker 开放待讨论。
- 未修 `db/audit-queries.sql` 的 `a.id % 2 = 0` 旧口径；该问题已在 `docs/daily-analysis-2026-12-19.md` 标注。
- 未开启流量捕获与 `pentest` 的 traffic 工具绑定；属于可选增强项。
