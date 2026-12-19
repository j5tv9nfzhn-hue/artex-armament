# 参考文献评估：三个社区红队技能包，以及我们从中拿走什么

本仓库的 `hunt` / `discipline` / `synthesis` 三组技能与 planner v2 / worker v2 提示词，方法论参考了三个公开红队技能包。**没有搬运它们的代码或正文**——全部按 ARTEX 的工具面（技能加载、MCP 采集、图谱节点）重写。本文记录当时看到的内容、量级结论，以及为什么最终是 12 个技能而不是 79 个或 87 个。

## 一、三个包的量级

| 包 | 技能数 | 其他 | 可直接搬迁吗 |
|---|---|---|---|
| `claude-red` | 79 | 单文件最大 554 KB | 否 |
| `Claude-BugHunter` | 87 | 含 17 个 Claude Code slash command | 否 |
| `red-run` | — | 已归档，依赖 Linux + tmux + ChromaDB | 否 |

`claude-red` 的子技能按攻击面分目录，典型条目包括 `web/offensive-auth-bypass`、`api/offensive-api-security`、`web/offensive-ssrf`、`auth/offensive-jwt`、`cloud/offensive-cloud`，报告侧有一套固定的证据与复现格式；`Claude-BugHunter` 走的是 slash command 入口，把"先枚举面，再按面取技能"这一步做成了命令。这两个设计是对的，问题在**载体不同**：

- 单文件最大 554 KB，等于把一本手册塞进上下文，几轮之后就被挤出窗口；
- 依赖 tmux、ChromaDB、常驻 shell 的编排在 ARTEX 里不存在（ARTEX 是 planner + worker 的图谱模型，靠 `record_fact` / `add_intent` / `report_finding` 传递状态）；
- 它们的报告格式假设"模型自己写报告"，而 ARTEX 要求 finding 必须带 `traffic_refs`（baseline + proof 成对），证据由采集层产生。

## 二、关键结论：不是"模型不懂"，是"模型没被提醒"

一开始的判断是"这些知识模型本来就有，不需要技能"。一次同站对照推翻了这个判断：

- 有 `claude-red` 参考时，同一站点 **13 分钟**打到 IDOR；
- 没有参考时，**4 小时**没有结果。

同样的模型、同样的站点。差的是**召回（recall）**：越权测试的触发条件、要抓哪两条流量、什么算"打出来"——这些知识在权重里，但不会在没人提醒时自发进入工作记忆。所以技能该放的是**作业规程**，不是漏洞百科：

1. 这漏洞怎么打才会出现（触发条件）；
2. 打到什么程度算过（验证强度）；
3. 怎么复现成可交付的证明（PoC 包）。

## 三、从三个包映射到本仓库的技能

| 借鉴的关注点 | 本仓库技能 | 落点差异 |
|---|---|---|
| 越权 / 对象归属（api、web 两组最重的面） | `hunt/idor-hunt` | 加"双身份对照矩阵"，要求 baseline + proof 成对采集 |
| 隐藏路由、调试开关、前端 bundle 里的管理面 | `hunt/hidden-surface` | 改成"从 bundle 与流量里取面"，不允许凭猜列目录 |
| 401/403、JWT、权限模型 | `hunt/auth-bypass` | 与 `finding-gate` 的四问绑定，避免"绕过了一个 403 但影响不成立" |
| 价格、库存、限额、次数这类业务判断 | `hunt/business-logic` | 明确"状态持久变化才算过，200/302/500 都不算" |
| 证据门槛与报告纪律 | `discipline/finding-gate`、`discipline/proof-first` | 与本仓库的 `report_finding` 参数（`traffic_refs`）对齐 |
| 范围与拦截纪律 | `discipline/scope-check` | 接入 ARTEX 的 intercept rules |
| 串链与武器化 | `synthesis/chain-synth`、`synthesis/weaponize` | 按 ARTEX 图谱的 `derived_from` 边设计，缺口意图挂回产出它的事实 |

## 四、为什么不直接整包安装

社区包的价值是真的，但整包安装的代价也是真的：

- **上下文预算**：79 个 / 87 个技能意味着每次决策都要在几十份文档里选，模型选错的概率比不选还高；
- **口径冲突**：它们假设的报告格式、证据格式、范围声明与 ARTEX 的图谱节点、`traffic_refs`、intercept rules 都不一致，接上就要写适配层；
- **维护成本**：上游一改，适配层全塌。

所以取的是**结构**（按攻击面组织技能、先枚举面再取技能、证据成对、收尾有闸门），不是正文。技能正文全部控制在 2–10 KB，且每一条都写 ARTEX 的调用名（`record_fact` / `add_intent` / `report_finding` / `mcp__browser-ctl__*`）。

## 五、出处与许可

- 本文只做方法论层面的对照，未复制上述仓库的代码、提示词或文档正文；如需引用原文，请回到各自仓库并遵守其许可。
- 本仓库同名的技能与提示词均为原创重写，可自由用于已获授权的安全测试与研究（见 README 末节）。
