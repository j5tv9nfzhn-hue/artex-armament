# ARTEX Skills · 武装包

把 ARTEX 从「会渗透的模型」变成「在可测时间里打出可复现攻击链的作业系统」。

仓库分三层：**SKILLS**（试什么、怎么证明）× **MCP**（看得见浏览器）× **提示词**（谁来收尾）。缺任何一层，另外两层都会空转。

---

## 一、三层武装

| 层 | 载体 | 解决什么 | 不改会怎样 |
| --- | --- | --- | --- |
| **SKILLS** | `<ARTEX>/skills/*/SKILL.md` | 该试哪些点、按什么顺序、什么算成功 | 只试两三种就下否定结论 |
| **MCP** | `browser-ctl`（42 个 `browser_*` 工具） | 真实浏览器渲染、过盾、抓 XHR/WS、登录态复用 | 只能看 HTTP，看不见前端行为与隐藏接口 |
| **提示词** | `agent_prompts` v2（planner / worker） | 线索以「槽位」留下、有未消费槽位不许收尾 | 三条孤立 finding，拼不成一条链 |

## 二、两条度量轴

**速度 = TTW（Time-to-Weaponization）**，不是扫描速度：
`TTFF`（首条可用线索）→ `TTV`（验证可利用）→ `TTP`（形成可复用证明）。TTW 的大头通常在 TTP，而并发数与目录爆破只影响 TTFF 的前半段。

**深度 = ACD（Attack-Chain Depth）**，不是扫描层级：
一条链至少满足其一才算有深度——**跨身份**（≥2 个角色）、**跨面**（读→写或控制）、**跨资产**（跨端口/子域/内网）。配套看**合成率**：被某条链引用的 finding 数 / 全部 finding 数，等于 0 就是漏洞列表而非攻击路径。

两者的定义、口径与测量 SQL 见 [docs/armament-model.md](docs/armament-model.md)。

## 三、为什么是 13 个技能，不是 87 个

ARTEX 的技能清单有硬预算：`norma/skill/skill.go` 里 `maxSkillListingChars = 8000`、`maxSkillDescChars = 500`。所有可见技能的「名字 + 描述」常驻在 `Skill` 工具提示里，超预算后**后续技能会降级成只有名字**，模型反而选不准。

社区包（claude-red 79 个、Claude-BugHunter 87 个、red-run 已归档）的价值是真的，但不可直接搬迁：

- Claude Code 的 slash command / subagent / hook / plugin manifest，ARTEX 没有对应概念
- 大量步骤假设 Burp / ffuf / nuclei / sqlmap 在 PATH 里，本机没有
- 技能正文是最高优先级指令，第三方内容能改写 agent 行为（绕过 guard、诱导越界）

所以本仓库只保留 13 个**ARTEX 原生**技能：用 ARTEX 的工具名与图谱语义重写，11 个全可见时 listing 只占 **1,721 / 8,000 字符（21%）**，留 4 倍余量。

## 四、技能一览

| 组 | 技能 | 一句话 |
| --- | --- | --- |
| 编排 | `auto-task-dispatch` | 收到目标先侦察、先讨论，明确许可后才下发；用 Gate 与负证据账本关住空转 |
| 面 | `browser-ctl` | 本机 Chrome + curl_cffi：导航、交互、过盾、抓包、登录态复用（MCP，42 工具） |
| 清单 | `idor-hunt` | 越权枚举：双账号协议、引用点矩阵、9 类绕过、证据成对绑定 |
| 清单 | `hidden-surface` | 前端隐藏但后端裸奔：四象限矩阵 + 前端字段提权路径 |
| 清单 | `auth-bypass` | 401/403 后的路径与方法变体、头伪造、JWT 七弱点 |
| 清单 | `business-logic` | 价格数量篡改、状态机跳步、并发双花、批量赋值 |
| 纪律 | `finding-gate` | 四问 + PASS / CHAIN-REQUIRED / DOWNGRADE / KILL，无证据不许报 |
| 纪律 | `proof-first` | 先命名成功条件、跟完 3xx、终态断言、三次法则 |
| 纪律 | `scope-check` | 发前查范围、破坏性红绿灯、限量退避、证据脱敏 |
| 合成 | `chain-synth` | 槽位模型、缺口意图、交接段、攻击路径输出 |
| 合成 | `weaponize` | 五件套：重放脚本 + 对照 + 影响量化 + 前置 + 修复 |

完整目录、正文体积与可见性矩阵见 [docs/catalog.md](docs/catalog.md)。

## 五、快速开始

```bash
# ① 技能
python scripts/artex_arm.py install --artex-dir "C:/path/to/ARTEX"

# ② browser-ctl 依赖 + 本地配置
python -m pip install -r "C:/path/to/ARTEX/skills/browser-ctl/requirements.txt"
cp "C:/path/to/ARTEX/skills/browser-ctl/config.example.json" \
   "C:/path/to/ARTEX/skills/browser-ctl/config.json"

# ③ 数据库：提示词 v2 + 可见性 + MCP 注册（读 config.json 拿连接串）
python scripts/artex_arm.py db --artex-dir "C:/path/to/ARTEX"

# ④ 执行环境：给每个 agent 追加 Git Bash 段（Windows 本机必做）
python scripts/gen_env_sql.py
psql "$DSN" -f db/env-gitbash.sql

# ⑤ 任务模板：四类站点 × 满血标准（含任务分类，幂等 upsert）
python scripts/gen_task_templates.py
psql "$DSN" -f db/task-templates.sql

# 校验
python scripts/artex_arm.py verify --artex-dir "C:/path/to/ARTEX"
```

启动 ARTEX 后日志应出现 `[mcp] browser-ctl 发现 42 个工具并已缓存`。细节与回滚见 [docs/install.md](docs/install.md)。

建任务时选对应类别的模板，描述、目标、任务分类会一起带入。满血门槛写在模板正文里：技能按面加载、browser-ctl 强制取证、baseline/proof 成对、槽位标签与 `[交接]`、验证与扩面并行。跑完用 [db/audit-queries.sql](db/audit-queries.sql) 量 TTFF / 首条 fact / 清单技能命中 / 首个 finding。

## 六、目录结构

```
artex-skills/
├── skills/
│   ├── orchestration/auto-task-dispatch/   # 决策层：下发协议、检查清单、模板
│   ├── recon/browser-ctl/                  # 执行层：MCP 服务器 + 引擎 + 引用文档
│   ├── hunt/                               # 清单层：idor / hidden-surface / auth / logic
│   ├── discipline/                         # 纪律层：finding-gate / proof-first / scope-check / gitbash-env
│   └── synthesis/                          # 合成层：chain-synth / weaponize
├── prompts/                                # planner/worker v2 追加段 + env-windows.md（执行环境段）
├── db/
│   ├── apply.sql                           # 幂等：提示词 + 可见性（由脚本生成）
│   ├── env-gitbash.sql                     # 幂等：每个 agent 追加 Git Bash 执行环境段（由脚本生成）
│   ├── task-templates.sql                  # 幂等：四类站点的满血模板 + 任务分类（由脚本生成）
│   └── audit-queries.sql                   # 只读：武装生效审计（TTFF / fact / 技能 / finding）
├── scripts/
│   ├── artex_arm.py                        # install / db / verify
│   ├── gen_apply_sql.py                    # prompts/*.md → db/apply.sql
│   ├── gen_task_templates.py               # CORE + 四类面 → db/task-templates.sql
│   └── gen_env_sql.py                      # prompts/env-windows.md → db/env-gitbash.sql
├── docs/
│   ├── armament-model.md                   # TTW / ACD 定义与测量 SQL
│   ├── catalog.md                          # 技能目录与可见性矩阵
│   ├── prompt-hardening.md                 # 提示词 v2 的规则、版本与回滚
│   ├── effectiveness-audit.md              # 一次真实运行的生效审计
│   ├── reference-review.md                 # 三个社区包的评估与取舍
│   ├── install.md                          # 安装、验证、卸载
│   └── demos/                              # auto-task-dispatch 与 browser-ctl 的详解
└── README.md
```

## 七、设计原则

1. **技能只放作业规程，不放漏洞百科**——知识模型本来就有，缺的是覆盖、判据与收尾。
2. **每个清单型技能必须回答三问**：这漏洞怎么打才会出现（触发条件）/ 打到什么程度算过（验证强度）/ 怎么复现武器化证明（PoC 包）。
3. **证据成对**：任何越权/绕过/逻辑漏洞都要 `baseline` + `proof` 两条流量，缺一条就无法排除"他本来就有权限"。
4. **线索要能交接**：`[槽位:*]` 标签 + `[交接]` 事实，让下一个 agent 不必从零开始。
5. **收尾要有闸门**：没证据不报、有未消费槽位不收——这两条写在技能里，也写进 planner 提示词。

## 八、文档索引

- [武装模型：TTW 与 ACD](docs/armament-model.md)
- [技能目录与可见性矩阵](docs/catalog.md)
- [提示词加固：planner v2 / worker v2](docs/prompt-hardening.md)
- [生效审计：一次真实运行的实测](docs/effectiveness-audit.md)
- [参考文献评估：三个社区包与取舍](docs/reference-review.md)
- [安装、验证与卸载](docs/install.md)
- [auto-task-dispatch 详解](docs/demos/auto-task-dispatch-demo.md)
- [browser-ctl 详解](docs/demos/browser-ctl-demo.md)

## 九、来源与免责

`auto-task-dispatch` 与 `browser-ctl` 为本仓库原有技能；`hunt` / `discipline` / `synthesis` 三组与提示词 v2 为新增，方法论参考了 `claude-red`、`Claude-BugHunter` 等公开红队技能包，但**未直接搬运**：所有技能按 ARTEX 的工具面与图谱模型重写，正文控制在 2–10 KB。对照与取舍见 [docs/reference-review.md](docs/reference-review.md)。

本仓库内容仅用于**已获授权的安全测试、红队演练、研究与防御**。使用者需自行确保对目标拥有合法授权，并遵守当地法律法规。作者不对任何未授权或非法使用承担责任。
