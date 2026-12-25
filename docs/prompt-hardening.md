# 提示词加固：planner v3 / worker v2 / 执行类共享段

技能只能约束"怎么写"，管不了"谁来收尾"。ARTEX 的多代理结构里，链条断在交接处：worker A 拿到了线索、跑完就结束，planner 在另一头看不到价值，于是按覆盖度收了尾。这一层必须改提示词。同样地，只给 worker / planner 写技能规则不够：pentest 是自规划自执行的独立渗透 agent，auto / mainagent / retester / reporter 也会用到技能与工具，必须有同一份「信号→加载、Skill() 契约、MCP 触发与降级、防冗余/未加载、主动性」规则段。

改动方式：**不动内置默认，指针切到新版本**——planner 整篇替换（v3），worker 在内置 v1 之后追加（v2），auto / pentest / mainagent / reporter / retester 在内置 v1 之后按顺序合并追加 PowerShell 环境段与技能/MCP 契约段（v3，单条目写入）；goals 只追加 PowerShell 环境段。`db/apply.sql` 幂等，重复执行不会生成重复版本，也不会在旧版本上叠加重复规则。

> 设计约束：提示词/模板/技能不硬编码轮次、时间、并发、条数、百分比等运营上限；这些由任务态势、运行时预算、可用容量与 agent 判断决定。例外是调度硬规则：在途上限按 ARTEX 设置的 worker 并发数推导（open + running ≤ worker 并发数 + 2，本机 5 → 7），单意图按 worker 预算 2400 秒内可收口设计（通常 20–35 分钟）与 priority 9–10 / 7–8 / 4–6 是意图粒度与价值分档口径，不是运营上限。goal 以任务 `goal` 字段和任务约束为唯一验收口径，站点分类/模板只用于选攻击面。数据库层只写本包提示词、本包技能可见性与五类模板，不改动 `settings` / `agents`，不禁用或移除 `recon` 等其他技能。

> 字符口径：`prompts/*.md` 头部标注的是**整个 markdown 文件**长度；真正拼进提示词的是 `---` 之后的正文。当前正文以磁盘实际为准（见版本表）。

> 规则归属：提示词只保留各自角色的决策/执行规则；技能与 MCP 的触发、加载、兜底、降级与主动性归 `prompts/skills-mcp.md`（执行类共享）、`prompts/worker-v2.md`「技能与 MCP」段（worker 自包含）与 `prompts/planner.md`（planner 自用与派单信号）。其余规则（槽位/交接/假设/面优先级/收敛信号/深度/链合成/攻击升级阶梯归 `chain-synth`，三问/裁决/C-W 证据分级/控制权证据/报告排序去重归 `finding-gate`，成功条件/3xx/终态断言/换维度归 `proof-first`，五件套与交付形态归 `weaponize`，凭据可用性归 `cred-hunt`，账号注册与邮箱验证归 `account-register`，公开面侦察与维护方画像归 `social-recon`，社工钓鱼与人工授权批准门槛归 `social-eng`，外网暴露面/协议层/内网各技能、Windows 落盘/语法检查/UTF-8 归 `win-exec`、浏览器用法归 `patchright-cli` 等）的完整归属表见 [armament-model.md](armament-model.md) 第六节。

## 一、设计动机

- **worker v2（追加段）**：内置 v1 只有基础执行循环，缺少播报、提交时机、goal 判定、工具纪律、技能/MCP 契约与边做边写/续接补写。追加段按优先级排列：播报与提交 > 其余规则；社工人工授权门槛（`social-eng` 仅人工授权批准后执行，`social-recon` 不变）；确认漏洞立即 `report_finding`；可疑即报；goal 以任务 goal 为准；浏览器仅挑战时用与 shell 只留要点并指向技能；技能与 MCP（信号即加载、Skill() 契约与兜底、MCP 发现/降级、防冗余/未加载、主动性硬规则、账号注册信号 → `account-register`）；**技能加载检查点**（意图 summary 末尾「技能提示：<目录名>」→ 立即加载；无提示按面→技能映射表选 1 个；未加载技能不得执行该 intent 的探测命令，分类 intent 除外；每个 intent 至少 1 次 Skill 调用；第一次 Bash 前必须加载 `win-exec`；分类 fact 落库后下一个 intent 立即按面加载）；**批量执行（减少 LLM 往返）**（同质探测写进一个 `.py` / `.ps1` 脚本一次跑完，结果落文件后一次读取/摘要；不要一条 `curl.exe` 一次 LLM 往返；每轮推进一个完整验证步骤；批量脚本失败先看脚本输出定位，不逐条重试）；**禁止二进制进上下文（防 NUL 400）**（二进制文件/响应不读原文，用 Python 读字节只输出文本摘要；`curl.exe` 一律 `-o file` 落盘，压缩或非文本响应先解压/转文本再读；批量脚本对非文本响应只记状态码/长度/类型/前 16 字节 hex；工具输出出现 NUL/乱码立即停止、不重试同一调用，写 fact 换文本提取，上下文已被污染尽快 record_fact + `[交接]` 收口）；**shell 硬规则**（复杂命令先 Write 成 `.py` / `.ps1` 并语法检查；UTF-8 / 禁 `>` 写文本 / `.ps1` 带 BOM；禁 `&&` / `||` / `;`；禁长内联 `python -c`；`curl.exe` + `--data-binary @file`；大输出落盘再读；报错归类不原样重试）；槽位与交接指向 `chain-synth`；边做边写与续接补写。
- **planner v3（整篇替换）**：内置 v1 的规划规则与多代理图谱语义不匹配。v3 保留规划者角色规则：意图产出硬底线、调度硬规则（在途上限 open + running ≤ worker 并发数 + 2、达到上限不 add_intent、不降低并行度、补位派单、单意图单闭环按 worker 预算 2400 秒内可收口设计通常 20–35 分钟、优先级按价值 9–10 / 7–8 / 4–6、重派查重）、浏览器仅挑战时用（派单时写清）、批量执行（意图 summary 提示同质探测写进一个脚本一次跑完，减少 LLM 往返）、禁止二进制进上下文（抓 JS / 静态资源 / 下载类意图 summary 写清「只提取文本/摘要，不把二进制原文读进上下文；curl -o 落盘；二进制响应只记状态码/长度/类型」；因 model_error NUL 400 blocked 的重派写清「上次因二进制输出污染上下文，本次只做文本提取」）、决策流程、判目标、定档与收尾（第四档不是放弃档：按覆盖矩阵把能通向 goal 的高价值面都过一遍并留下 blocker 证据才允许收尾；定档只约束第一条 fact 的顺序，不阻塞探测派单）、主路优先、串行链、提交、social-eng 人工授权门槛（无批准不生成 social-eng 意图，只在 fact / `[交接]` 记录「需要人工授权批准」）、未消费槽位不得收尾、深度判据、攻击升级阶梯、攻击面覆盖矩阵（21 面，矩阵即触发器：暴露面与泄露 / 联网搜索与公开信息 / CVE 批量查询 / 隐藏接口与端点采集 / 会话对象 / 产物与文件 / 密钥与凭证 / 计费与配额 / SSRF 与回调 / 身份面 / 协议与流程层 / 注入面 / 执行面 / 上传与文件面 / 云构建面 / 高杀伤面 / 内网与横向 / 社会心理与社工 / 账号注册 / 执行环境 / 克隆与下载；派单信号命中即派，意图 summary 末尾附一行「技能提示：<目录名>」）、planner 自用技能加载与兜底（只可见 `chain-synth` / `win-exec` / `scopesentry`，不可见 hunt 等技能；派单时写「技能提示：」）、Windows PowerShell 纪律（落盘/语法检查/UTF-8/禁 `>`/BOM/禁 `&&`/`curl.exe` + `--data-binary @file`/`Select-String`/大输出落盘）、goal 口径、韧性规则、报告形态、资产扩张（允许公开邮箱/一次性邮箱注册测试账号 A/B，按 `account-register`；克隆/下载护栏）；重复的详细定义改为指向技能。
- **执行类共享段（`prompts/skills-mcp.md`）**：给 auto / pentest / mainagent / retester / reporter 追加的通用规则，覆盖：何时触发 SKILLS（Skill 工具描述 + 各技能「激活条件」，信号即加载、不等点名、按需加载、同会话不重复；注册/登录/验证码/邮箱验证 → `account-register`；技能加载检查点：意图/消息带「技能提示：」直接加载，未加载技能不得开始探测，分类 intent 除外）；Skill() 调用契约与兜底（目录名、独立消息注入、`unknown skill` → `Available:` 重试、`Read <ARTEX>/skills/<name>/SKILL.md`、`mcps:` gating 与 patchright-cli 直接绑定全局工具）；何时触发 MCP、发现与降级（浏览器只在遇到挑战时用：协议直连被挑战挡住或页面必须 JS 渲染才开，过挑战后 state-save 转协议直连，用完 close，同一 worker 同时只开 1 个会话、不跨 intent 常驻；`<available-deferred-tools>` / `SearchExtraTools`、`ExecuteExtraTool` 的 `params` 对象、`not unlocked`、MCP 失败降级 CLI、同身份不混用）；防冗余 / 防部分无效 / 防「未加载」（单归属边界与指针、不调用角色外工具、未加载不是结论、先查已有事实、不重复同根因 finding）；主动性硬规则（信号即加载、不可用不是跳过理由、每轮自查未加载激活条件、结论立即落库、不得以「没有明确指令」为由不加载/不探测/不提交）；Windows shell 硬规则（第六节：落盘、语法检查、UTF-8/禁 `>`/BOM、禁 `&&`、`curl.exe` + `--data-binary @file`、`Select-String`、大输出落盘、第一次 shell 前加载 `win-exec`、批量执行（减少 LLM 往返）、禁止二进制进上下文（防 NUL 400））。
- **去重原则**：同一规则只在一个事实源定义，其他位置用 1-2 行指针；提示词不重复技能里的长规则块。

## 二、版本与回滚

| agent | 内置 v1 | 本包正文 | 合并后 |
| --- | --- | --- | --- |
| planner | 4,343 字符（不再使用） | 完整 v3 20,575 字符 | 20,575 字符 |
| worker | 1,155 字符 | 追加段 11,919 字符（含技能/MCP 契约、技能加载检查点、预算意识、克隆护栏、附件读取、浏览器仅挑战时用、批量执行、禁止二进制进上下文与 shell 硬规则） | 13,076 字符 |
| auto / pentest / mainagent / reporter / retester | 各自内置 v1（不变） | 合并追加 8,406 字符（`powershell-env` 797 + `skills-mcp` 7,607） | 内置 v1 + 8,406 字符 |
| goals | 904 字符（不变） | 追加段 797 字符（仅 `powershell-env`） | 1,703 字符 |

- 源文件：`prompts/planner.md`（完整提示词，20,575 字符正文）、`prompts/worker-v2.md`（worker 追加段，11,919 字符正文）、`prompts/powershell-env.md`（PowerShell 环境段，797 字符正文：goals 与 5 个执行类 agent 共用）、`prompts/skills-mcp.md`（技能/MCP 共享契约段，7,607 字符正文：auto / pentest / mainagent / reporter / retester）
- 合并方式：`scripts/gen_apply_sql.py` 的 `prompt_block` 支持 `files` 列表：5 个执行类 agent 的单个提示词条目按顺序拼接 `powershell-env` + `skills-mcp` 正文，写入同一版本；`note` 记录合并摘要 + 各段摘要（`[合并摘要:段1+段2-base md5]`），幂等并保留 base md5 语义（内置 v1 变化时重跑会自动生成新版本）。`goals` 仍是单条目 `powershell-env`。
- 生成 SQL：`scripts/gen_apply_sql.py` → `db/apply.sql`
- 播种逻辑：ARTEX 的 `SeedPromptIfEmpty` 只在 `current_prompt_id IS NULL` 时补版本，所以新版本不会被启动覆盖
- **回滚**：v1 行仍在 `agent_prompts` 表里，改指针即可（SQL 见 [install.md「卸载与回滚」](install.md#卸载与回滚)）。

## 三、技能可见性（本包技能写入，旧版 playwright-cli 行清除）

`scripts/gen_apply_sql.py` 只为本仓库技能与 `patchright-cli` 写入 `agent_skill_visibility` 的启用行，并清除本包旧版写入的 `playwright-cli` 可见性行（浏览器统一用 ARTEX 自带 `patchright-cli`，不再写入 `playwright-cli` 行），不再禁用/删除其他技能（包括官方 `recon` 技能包）；`scripts/artex_arm.py db` 只执行 `db/apply.sql`，其中会注册 `patchright-cli` MCP（stdio：`patchright-cli mcp`）并直接绑定给 worker / auto / pentest / mainagent / retester（工具全局可用，无需解锁），不删除其他 MCP 绑定。完整可见性矩阵见 [catalog.md](catalog.md) 第二节。

## 四、与技能的分工

| 层 | 载体 | 负责 | 缺层时的表现 |
| --- | --- | --- | --- |
| 试什么 | 技能（hunt 组 + internal 组 + social 组） | 外网暴露面、Web/API/协议层、内网/AD/提权/隧道/内网服务与公开面/社工切入点 | 只试两三种就放弃 |
| 算不算 | 技能（discipline/*） | 证据与裁决 | 误报、假阳性、无证据的 finding |
| 串成什么 | 技能（synthesis/*）+ 提示词 v2 | 槽位与收尾 | 三条孤立 finding，合成率为 0 |

**只装技能不改提示词**：worker 不会写槽位标签，planner 也不会读——合成层等于空转。
**只改提示词不装技能**：有槽位但没有可试的清单，TTFF/TTV 不会改善。

两者必须一起上，这是攻击型内核三层的含义。

## 五、执行环境层（Windows PowerShell）

agent 统一在 Windows PowerShell 5.1+ 下执行命令，不使用非 PowerShell 的 shell 环境。完整规则归 `skills/discipline/win-exec/SKILL.md`；worker / planner 提示词各保留要点并指向该技能；`goals` 使用 `prompts/powershell-env.md` 环境段；auto / pentest / mainagent / reporter / retester 在同一提示词条目里按顺序合并 `prompts/powershell-env.md` + `prompts/skills-mcp.md`（单条目多文件拼接，见上节）。patchright-cli 由 ARTEX 自带，安装脚本同样只要求 PowerShell。

本轮加固把 Windows 命令执行写成硬规则（不再只是建议）：复杂命令先 Write 成 `.py`（首选）/ `.ps1` 再执行；写后先语法检查（`python -m py_compile` / PowerShell Parser）；UTF-8（`python -X utf8`、`Out-File -Encoding utf8`、禁止 `>` 写文本、`.ps1` 含中文带 BOM）；禁 `&&` / `||` / `;`；禁长内联 `python -c`；`curl.exe` + `--data-binary @file`；`Select-String`；大输出落盘再读；报错归类不原样重试。规则落在 `win-exec` 技能、`prompts/worker-v2.md`「shell 硬规则」、`prompts/planner.md`「Windows PowerShell 纪律」、`prompts/skills-mcp.md` 第六节、`prompts/powershell-env.md` 与 `tools.powershell` 描述；`win-exec` 技能目录同时提供 `run.py`（与仓库 `scripts/win_exec.py` 内容一致，路径见 invoked-skill 消息）。

2026-12-24 再收紧：**每次 Bash 都是新的 PowerShell 进程**（编码设置不跨调用）——需要中文输出时在命令内联 `chcp 65001 | Out-Null; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Text.Encoding]::UTF8;`，或走 `.py` / `run.py`；禁止长内联 `python -X utf8 -c`（超过一行 / 含引号嵌套 → 写 `.py`）、禁止 heredoc（`<<`）、禁止 `&&` / `||` / `;`、禁止 `>` 写文本；one-liner vs script 判据（含引号嵌套 / 分号 / 多行 / `-c` / 多步 → 落 `.py`）。同步落在 `win-exec` 硬规则与常见报错表（`ARTEX�` 路径乱码、heredoc 报错、`-c` 引号解析错）、`worker-v2`「shell 硬规则」、`skills-mcp` 第六节、`powershell-env`、planner「Windows PowerShell 纪律」与模板 `CORE`。

## 六、技能与 MCP 的触发、加载与分配

本节回答四个问题；规则事实源是 `prompts/skills-mcp.md`（auto / pentest / mainagent / retester / reporter 共享）、`prompts/worker-v2.md`「技能与 MCP（信号即加载，不等点名）」段（worker 自包含）与 `prompts/planner.md` 的「黑盒信号 → 技能触发器 / 技能加载与兜底（planner 自用）」。

### 1. 何时触发

- **SKILLS**：每个技能的 `description` 就是激活信号（`Skill` 工具描述里逐条 `- <目录名>: <description>` 列出）；每个 `skills/*/*/SKILL.md` 正文顶部都有「激活条件（黑盒信号 → 立即加载，不等阶段推进）」。命中任一信号 → 立即 `Skill({"name":"<目录名>"})` 加载并按其执行，不等 planner/人类在意图或消息里点名；意图/用户话没写技能名不是不加载的理由；按当前面/信号按需加载，绝不一次加载全部。
- **联网搜索 / CVE 查询**：用户提及联网 / 搜索 / 查一下 / 上网 / 最新 / 资料 / 网页抓取 → `web-search`；CVE / 漏洞查询 / 批量查 CVE / InternetDB / 给出域名或 IP 查 CVE / CDN / WAF / 源站 / 回源 / 真实 IP → `cve-lookup`（先解析完整 IP，再调 InternetDB 免费匿名接口 `https://internetdb.shodan.io/<ip>` 读取 `vulns` 字段并转回；命中 CDN / WAF / 云负载均衡 / SaaS / 共享主机时先识别边缘，默认 balanced 档定位可验证源站再查源站 InternetDB，区分 `edge_vulns` / `origin_vulns`，只要快用 `--origin-mode off`、坚持找源站用 `deep`；需要 CVE 详情 / 利用线索时搭配 `web-search` 查 NVD / CVE.org / EPSS / KEV 与公开资料，按用户意图自动调整）。planner 覆盖矩阵新增「联网搜索与公开信息」「CVE 批量查询」两行（信号命中即派，意图 summary 末尾写「技能提示：web-search」/「技能提示：cve-lookup」）；worker 面→技能映射表同步新增两行。
- **planner 侧**：`prompts/planner.md` 的「攻击面覆盖矩阵（矩阵即触发器）/ 信号命中即派」是给 worker 的派单信号：矩阵「派单信号」列命中即派对应意图（意图 summary 写清信号与要打的面，并在末尾附一行「技能提示：<目录名>」——按表选最匹配的技能目录名，可多个；不确定时写最接近的 1 个；worker 会按提示立即加载），worker 按信号自加载；矩阵含 `account-register`（注册/登录/验证码/邮箱验证/邀请码/试用注册/邮箱域名限制）与 `win-exec`（Windows 命令/脚本报错/中文乱码）等 21 面（含 `web-search` 联网搜索与 `cve-lookup` CVE 批量查询）。planner 自身只可见 `chain-synth` / `win-exec` / `scopesentry`（需要完整规则时 `Skill({"name":"chain-synth"})` / `Skill({"name":"win-exec"})`），hunt / internal / social / finding-gate / proof-first / weaponize 等技能不可见也不尝试加载；派单时写「技能提示：」。定档只约束第一条 fact 的顺序，不阻塞探测派单：分类 intent 只做分类 + 首屏（只落 `[分类:<类别>]` fact + 依据，不加载 hunt 技能），同一轮即可并行派其他按面加载技能的探测 intent；分类 fact 落库后所有 intent 按面加载技能并铺开，不得以「定档」为由跳过。
- **MCP**：浏览器（patchright-cli MCP 或 CLI）只在遇到挑战时用（硬规则）：只有协议直连被人机验证挑战挡住（Turnstile / CAPTCHA / 滑块 / 整页挑战盾）或页面内容必须 JS 渲染且协议拿不到时才开浏览器；纯 HTTP/API、静态页、JS bundle/sourcemap 下载、接口枚举一律 `curl.exe` / Python 直连（协议优先）；过挑战后立即 `patchright-cli state-save` 导出登录态转协议直连，用完立即 `patchright-cli close`，不常驻，同一 worker 同时只开 1 个浏览器会话、不跨 intent 常驻，避免内存/CPU 叠满。MCP 工具名先从 `<available-deferred-tools>` 或 `SearchExtraTools`（关键词 / `select:名`）确认；调用走 `ExecuteExtraTool({"tool_name":"mcp__patchright-cli__<名>","params":{...}})`（`params` 必为对象，禁止 `arguments` 字符串）。MCP 连接失败/调用报错 → 降级 CLI（`patchright-cli open/goto/snapshot/click/fill/press/screenshot/close` 等，或绝对路径 `E:\Python\Scripts\patchright-cli.exe`），仍失败写 `[交接]` 换路线；同一身份同一会话不混用 MCP 与 CLI；并发 worker 用不同 session/profile（`task-<id>-worker-<n>`）。

### 2. 如何无人工加载与分配

- `db/apply.sql` 预置 `agent_skill_visibility(agent_id, skill_name, enabled)`（`skill_name` 必须等于技能目录名 `filepath.Base(s.Dir)`，不是 front matter 的 `name`）；技能摊平安装到 `<ARTEX>/skills/<name>/SKILL.md` 即生效。三个 ARTEX 自带技能 `api-recon` / `patchright-cli` / `scopesentry` 也在可见性矩阵内（`scopesentry` 为主动增强）。
- 运行时 ARTEX 把该 agent 的全部可见技能打包成一个 `Skill` 元工具，其描述自动列出 `- <目录名>: <description>`；总预算 8,000 字符、单条 `description` 截断 500 字节（本包 26 技能全可见 listing 4,203 / 8,000，占 52%）。没有任何可见技能命中的 agent 不会拿到 `Skill` 工具。
- 调用 `Skill({"name":"<目录名>"})` 时，instructions 以独立 user 消息（`<invoked-skill name path>`）注入；未知技能报错 `Error: unknown skill %q. Available: %s`，用报错 `Available:` 列表里的名字重试；失败/不在列表时直接 `Read <ARTEX>/skills/<name>/SKILL.md` 兜底。
- **MCP gating vs 全局工具**：可见技能 front matter 的 `mcps:` 声明某 server → 该 server 成为 gated/deferred/locked，其工具只在调用该技能时解锁并在 ack 里 reveal；直接可见且未被任何可见技能 `mcps:` gating 的 MCP → 全局工具（session 开始即解锁），工具名出现在系统提示末尾 `<available-deferred-tools>`。本包技能都不声明 `mcps:`；ARTEX 自带 `patchright-cli/SKILL.md` 也没有 `mcps:`，且 `db/apply.sql` 注册 `patchright-cli` MCP 并直接绑定给 worker / auto / pentest / mainagent / retester，因此 patchright-cli 工具是全局工具，`Skill({"name":"patchright-cli"})` 只加载用法、不解锁工具。
- 压缩后框架按历史 `Skill()` 调用自动重注入最近一次 `<invoked-skill>`（单技能 5,000 tokens、总 25,000 tokens）；同一会话同一技能只需调用一次，重复调用是冗余。
- 所有执行类 agent 都带规则段：worker 在 `prompts/worker-v2.md` 自包含；auto / pentest / mainagent / retester / reporter 通过 `db/apply.sql` 把 `prompts/powershell-env.md` + `prompts/skills-mcp.md` 合并进同一提示词版本；planner 在 `prompts/planner.md` 有派单信号与自用加载规则。因此 worker / pentest 按信号自加载、planner 只派意图不点名技能也能跑。

### 3. 如何避免冗余、部分无效使用与「未加载」

- **按面按需加载**：每个面/信号只有一个归属技能；跨技能边界按技能正文的指针走，不叠加加载同类技能；绝不一次加载全部。
- **同会话不重复**：同一技能只调用一次 `Skill()`；压缩后框架自动重注入最近一次调用。
- **单归属边界矩阵与指针**：完整边界指针见 [catalog.md](catalog.md)「边界指针」；每个技能正文「边界（指针，不重复）」不重抄兄弟技能规则。
- **MCP 防错**：工具名先发现（`<available-deferred-tools>` / `SearchExtraTools`）再 `ExecuteExtraTool`；`params` 必须是对象；报 `not unlocked` → 加载提供它的技能；连接/调用失败降级 CLI，仍失败写 `[交接]` 换路线，不在同一路径重试；不调用本角色工具集之外的工具。
- **兜底与「未加载不是结论」**：`Skill` 报错用 `Available:` 重试；技能/工具缺失走 `Read SKILL.md` / CLI / 换工具换路线后继续；不得把「技能未加载 / 工具未解锁 / 技能不在列表」写成结论、否定证据或 fact。
- **防重复验证与重复 finding**：动手前先看已有事实/痕迹（`search_all_worker_traces` / `recent_facts` 等，若本角色有）；不重复产出同根因 finding。
- **可见性覆盖**：`agent_skill_visibility` 由 `db/apply.sql` 幂等写入；`VERIFY_SQL` 断言 worker / 执行类 agent 可见性覆盖（含外网/内网 7 个技能、`account-register` 对 5 个执行类 agent 可见、social-eng 门槛、无 playwright-cli 行）与提示词契约词（含 `account-register` / `技能提示：` / `win-exec` / `py_compile`）及 `tools.powershell` 描述含新规则。

### 4. AI 层主动性（硬规则与检查点）

- 硬规则原文位置：
  - 共享段：`prompts/skills-mcp.md`「五、主动性硬规则」——信号出现立即加载并执行；技能/工具/权限不可用不是停止或跳过的理由；每轮（或按信号检查点）自查「还有哪个可见技能的激活条件命中而未加载」；发现结论立即按本角色工具集落库；不得以「没有明确指令」为由不加载、不探测、不提交。另有「六、Windows shell 硬规则（所有执行类 agent）」。
  - worker：`prompts/worker-v2.md`「技能与 MCP（信号即加载，不等点名）」→「主动性硬规则」同文自包含；「技能加载检查点（硬规则）」——每个 intent 开工第一步读意图 summary 末尾「技能提示：<目录名>」→ 立即 `Skill({"name":"<目录名>"})`；没有提示时按面→技能映射表选 1 个加载；未加载技能不得执行该 intent 的探测命令（第 0 步分类 intent 除外）；每个 intent 至少 1 次 Skill 调用（分类 intent 除外）；第一次执行 Bash 前在「shell 硬规则」里 `Skill({"name":"win-exec"})`；分类 intent 只落分类 fact（+ 首屏观察写进 `[交接]`），不加载 hunt 技能，其他 intent 不受定档阻塞，开工即按面加载技能并铺开，不得以「定档」为由跳过。另有「shell 硬规则（Windows 命令执行）」与「边做边写与续接补写（硬规则）」。
  - planner：`prompts/planner.md`「四、槽位、链合成与深度」→「攻击面覆盖矩阵与每轮回查（硬规则，矩阵即触发器）」与「信号命中即派」、以及「六、工具与浏览器」→「技能加载与兜底（planner 自用）」——命中信号立即派意图，不等阶段推进/人工点名；意图 summary 末尾附「技能提示：<目录名>」；每轮（或按信号检查点）自查未覆盖信号；不得以「没有明确指令」为由不加载、不派意图、不提交。
- 检查点：每轮（或按信号检查点）自查一次可见技能的激活条件是否命中而未加载；每个 intent 开工先加载对应技能（意图带「技能提示：」直接加载；未加载技能不得开始探测，分类 intent 除外）；第一次 shell 前加载 `win-exec`；发现结论立即落库——worker：`record_fact` / `report_finding`；planner：`add_intent` / `prove_goal`；mainagent：`add_hint` / `add_intent` / `record_fact` / `report_finding`；pentest：`report_finding` / `insert_assets` / `list_assets` / `list_findings`；auto：`report_finding` / `insert_assets` / 编排与平台工具；retester：`record_finding_retest_result`；reporter：`update_finding_report`。
- `db/apply.sql` 的 `VERIFY_SQL` 对 7 个 agent（planner / worker / auto / pentest / mainagent / retester / reporter）当前提示词断言上述契约词（`Skill({` / `Available` / `Read` / `/skills/` / `SearchExtraTools` / `ExecuteExtraTool` / `available-deferred-tools` / `激活条件` / `按需加载` / `不等` / `兜底` / `降级` / `not unlocked` / `unknown skill` / `params` / `arguments` / `仅人工授权批准后执行` / `account-register` / `技能提示：` / `win-exec` / `py_compile`）存在。

## 七、本轮加固（2026-12-24，任务 #2 实测后）

任务 #2（freedomgpt.com，11.4 小时 / 56 意图）暴露的调度与执行问题与本轮对应改动：

- **攻击面覆盖矩阵与每轮回查**（planner）：新增 11 面矩阵（会话对象 / 产物与文件 / 密钥与凭证 / 计费与配额 / SSRF 与回调 / 身份面 / 云构建面 / 高杀伤面 / 内网与横向 / 社会心理与社工 / 账号注册），每轮规划前逐面回查未覆盖面；hint 是输入不是唯一路线，hint 路线受阻时回退技术面；主线产出 fact 时仍按主路优先加深。
- **速度与深度串联**（planner）：先派最快到 goal 的路径（TTW-C）；受阻记录 blocker 换面，不连续续派同一受阻通道；拿到槽位立即派下一环。
- **finding 闭环**（planner / worker / 模板）：finding 是最高优先级节点；每条 finding 后下一轮必须派推进意图（利用 / 扩大影响 / 反推根源密钥），直到利用链收口；finding 未复测 / 未利用不得作为收尾理由；worker 报 finding 时把可利用凭据 / 入口 / 下一步写进 fact + `[交接]`。
- **社工预算**（planner / social-eng / 模板）：人工授权门槛不变；社工路线单线推进、不挤占技术面；每轮先补未覆盖技术面再考虑社工续派；同一卡点受阻即停手换面，不连续续派同一受阻通道；只有出现新通道 / 新打法才继续。
- **goal 口径**（planner / worker / 模板 / skills-mcp）：goal 要求什么就以什么为最终目标（goal 原文为准）；若 goal 要求根源（上游 provider）密钥明文 + 调用地址，它是首选 / 最终目标；平台侧管理 / 计费凭据（admin 会话 / idToken、网关 key、中转站令牌等）能实际调通（访问到管理 / 计费接口或数据）并证明归属的，是高价值成果与跳板（按 high/critical 上报并继续向最终目标推进），不替代最终目标（平台侧流量会被记录、平台可能限制上游工具执行 / 上下文）；普通用户侧登录凭证不算达成；不过度理想化密钥形态（中转站 / 网关 / 自建推理 master key 也算）。
- **目标以 goal 为准**（planner / worker / 模板）：描述里的示例 IP / 域名不是目标，不要当目标或资产；AI 模板第⑧条去掉字面 IP / 主机名（改为「实例元数据地址 / 云厂商 metadata 主机名」），避免 seed 误判；替换 `{{目标URL}}` 时只替换占位符本身，不要保留花括号。
- **预算意识**（planner / worker / skills-mcp / 模板）：worker 单次运行预算 2400 秒（40 分钟，可配置）；预算过半先落 fact + `[交接]`；后半段不启动长阻塞任务（克隆大仓库、CAPTCHA 循环、长轮询、OCR 批量）；收到预算耗尽提示立即写回结论与 `[交接]`；意图在预算内收口（单意图单闭环）。
- **克隆 / 下载护栏**（win-exec / external-surface / worker / skills-mcp / 模板）：克隆前查仓库大小与文件清单（GitHub API `size` / tree）；模型权重 / 二进制不下载不扫描；必须克隆用 `GIT_LFS_SKIP_SMUDGE=1 git clone --filter=blob:none --depth 1`；只取需要的源码文件；大克隆用完删除。
- **win-exec 新规则**：每次 Bash 新 PowerShell 进程（内联 UTF-8 或走 `.py` / `run.py`）、禁长内联 `python -X utf8 -c` / heredoc / `&&` / `>` 写文本、one-liner vs script 判据、常见报错表与自检清单补齐。
- **planner 首次加载 chain-synth**：首次规划前 `Skill({"name":"chain-synth"})`（同一会话一次），按 chain-synth 的槽位缺口 / 交接 / 覆盖回查清单过一遍；planner 可见技能仍只有 `chain-synth` / `win-exec` / `scopesentry`。
- **account-register 实战补充**：激活邮件迟迟不到（Brevo 在 catchmail 被压制，换 tempmo.com 后 ~90s 到达，fact #181）→ 换 tempmo / puretempmail 再试，不要在同一邮箱服务上反复重注册。
- **技能 description 未改**：24 技能全可见 listing 为 3,555 / 8,000（44%，全仓库审计轮把 win-exec description 去掉 Git Bash 后从 3,566 变为 3,555）；`social-recon` 仍 5,005 字符；`win-exec` 9,213 / `account-register` 4,211 / `external-surface` 4,859 / `social-eng` 5,339 字符。
- **ARTEX 运行时可调项**：`agents.run_seconds`（worker 2400 秒）、`agents.max_turns`、`agents.wrapup_prompt` / `wrapup_max_turns`、`tasks.timeout_seconds`、`tasks.plan_heartbeat_seconds`、`task_llm_profiles` failover 链说明见 [install.md「ARTEX 运行时可调项（本机已配置）」](install.md#artex-运行时可调项本机已配置)。

## 八、本轮加固（2026-12-24，任务 #3 实测后）

任务 #3（freedomgpt.com，描述 5,000 字符 + 0 字节附件）暴露的问题与本轮对应改动：

- **模板描述精简**（`scripts/gen_task_templates.py`）：`CORE` 从 3,516 字符精简为 623 字符（全仓库审计轮补「定档只约束第一条 fact 的顺序，不阻塞探测派单」后 580 → 623），只保留任务特有规则与指针（价值排序第一句「维护方最怕」、定档先行 / 第 0 步分类、通用规则指针、goal 唯一验收口径、覆盖回查与 finding 闭环指针、附件优先）；证据双轨 / 槽位与交接 / 技能按面加载 / 账号注册 / 社工门槛与预算 / 预算与克隆护栏 / Windows shell / 边做边写 / 写入与利用等已在 ARAR-23 写进 planner / worker / skills-mcp / powershell-env 提示词，描述不再重复。`DELIVERY` 末尾追加【附件】指针。描述长度：AI 2,181 / VPN 1,532 / 手机号·邮箱接码 1,537 / 卡网·号池 1,480 / 通用 2,101 字符（原 4,299–5,000）。
- **种子安全**（`scripts/gen_task_templates.py` + `scripts/artex_arm.py verify`）：任务 #3 种子把描述里的 `SKILL.md` 当成目标 `https://skill.md`。描述现在必须 0 域名样式 token（`[A-Za-z0-9][A-Za-z0-9-]*\.[A-Za-z]{2,}`，含 `SKILL.md` / `apply.sql` / `curl.exe` / `run.py` / 临时邮箱域名等）、无 `{{`、无 `169.254.169.254`、以「满血攻击运行：」开头、以【附件】行结尾；goal 各含且仅含 1 个 `{{目标URL}}` 且以「【目标 · 验收口径】目标对象 {{目标URL}}：」开头。生成时断言 + `verify` 模板检查双重把关。
- **附件优先 / 附件读取**（planner / worker / skills-mcp）：planner「附件优先（硬规则）」——描述末尾【上传文件（绝对路径）】/【用户上传的附件】是用户资料，开局第一件事用 Bash 读（大文件先看大小 / 目录 / 前若干行，压缩包先列目录），把文件名、类型、关键结论写进第一个意图 summary 并带上绝对路径与「先 Read 附件」；若图里还没有目标站点资产（种子未解析出目标），在第一个意图 summary 里写完整目标 URL（取自 goal）让 worker 先 `insert_assets`。worker「附件读取（硬规则）」——意图 summary / fact 里出现路径时开工第一步先 Read 并把结论写进 fact；0 字节或读不到写 fact 说明，不臆造。skills-mcp 第七节同步一条。
- **goal 口径通用化**（模板 5 套 goal + CORE + planner / worker / skills-mcp）：避免非 AI 模板被 AI 专属措辞带偏——「goal 要求什么就以什么为最终目标（goal 原文为准）；若 goal 要求根源（上游 provider）密钥明文 + 调用地址，它是首选 / 最终目标；平台侧管理/计费凭据（admin 会话 / idToken、网关 key、中转站令牌等）能实际调通（访问到管理/计费接口或数据）并证明归属的，是高价值成果与跳板（按 high/critical 上报并继续向最终目标推进），不替代最终目标；普通用户侧登录凭证不算达成」。AI goal 开头改为「最终目标是获取根源（上游模型 provider）的密钥明文与调用地址」；VPN / 接码 / 卡网 goal 的平台侧凭据改为「能实际调通（访问到管理/计费接口或数据）并证明归属的，按高价值成果上报并作为跳板继续向上述密钥明文与调用地址推进」；通用 goal 改为「继续向控制权 / 更高价值目标推进」。
- **断言**：`db/apply.sql` 的 `VERIFY_SQL` 新增附件规则断言（planner 含 `附件优先` 与 `【上传文件（绝对路径）】`；worker 含 `附件读取` 与 `【上传文件（绝对路径）】`；5 个执行类 agent 合并提示词含 `【上传文件（绝对路径）】`），并把平台侧凭据断言同步为 `平台侧管理/计费凭据`；`scripts/artex_arm.py verify` 增加模板检查（5 套描述 / 5 套目标）。
- **技能 description 未改**：24 技能全可见 listing 为 3,555 / 8,000（44%，全仓库审计轮 win-exec description 去掉 Git Bash 后 3,566 → 3,555）；`social-recon` 仍 5,005 字符；`win-exec` 9,213 / `account-register` 4,211 / `external-surface` 4,859 / `social-eng` 5,339 字符。

## 九、本轮加固（2026-12-24，全仓库审计）

用户要求「通盘详细分析读取当前项目源码 检查所有冗余点 攻击性削弱影响点 以及其他缺陷一并进行根本修复」。本轮对 prompts / 24 技能 / scripts / docs / README / 生成 SQL 做全量审计并根修：

- **攻击性削弱点根修**（`prompts/planner.md` 三、四节）：
  - 第三档「不硬刚挑战」→「遇强人机验证走浏览器+协议混合/边缘/配置错误，不空耗在同一挑战上（换面/换入口/换协议）」。
  - 第四档「只做低成本探测、不硬刚；允许直接收尾」→「不是放弃档：按攻击面覆盖矩阵把能通向 goal 的高价值面（协议/边缘/配置错误/泄露面/供应链/社会心理/账号注册/云构建/密钥面等）都过一遍并留下具体 blocker 证据（fact），才允许收尾『打不进 + 每条路堵在哪』；不要求合成链，但要求『面已穷尽 + 证据』；『打不进』只能是穷尽后的结论」。
  - 收尾例外（第四档）改为「按覆盖矩阵逐面留下 blocker 证据后可收尾；『打不进』只能是面已穷尽 + 证据之后的结论，不是提前放弃的借口」；未消费槽位不得收尾、预算纪律同步。
  - 定档阻塞闸门根修：删除「定档完成前禁止全量枚举 / 禁止写 fact / worker 不加载 hunt 技能」；改为「定档只约束第一条 fact 的顺序，不阻塞探测派单」——分类 intent 只做分类 + 首屏（不加载 hunt 技能），同一轮即可并行派其他按面加载技能的探测 intent；分类 fact 落库后所有 intent 按面加载技能并铺开（worker-v2 同步去掉「（定档完成后）」与「定档说明」重复段）。
  - `skills/internal/internal-recon` 的「Responder 思路只做观测」→ 允许 LLMNR/NBT-NS 投毒捕获 NetNTLMv2（中继/破解按 `ad-attack` / `cred-hunt`）。
  - `docs/offensive-kernel.md` 第 4/10 节、`docs/armament-model.md` 规则归属表同步；「没有证据的批量枚举只会制造噪音与封禁」→「有证据的入口优先往深打穿，再把已验证的打法铺到更多资产」。
- **冗余根修**：
  - `prompts/planner.md`：goal 口径（原第 97 行与第五节重复）改为一行指针指向第五节；「goal 是唯一验收口径」（原第 23 行与第五节重复）改为指针；删除重复的「planner 技能加载」段（并入第六节「技能加载与兜底」）；删除重复的「首条可测面与中间结论」段；删除文末重复的「不重复、不硬凑…」；「黑盒信号 → 技能触发器」单行列表与覆盖矩阵合并为 19 面「矩阵即触发器」（补暴露面与泄露 / 隐藏接口与端点采集 / 协议与流程层 / 注入面 / 执行面 / 上传与文件面 / 执行环境 / 克隆与下载，信号命中即派）；矩阵导语与「每轮规划前回查」重复段合并；`list_assets` 参数说明去重；社工门槛在矩阵/触发/预算处改为「门槛见上」；`GIT_LFS_SKIP_SMUDGE=1` 克隆护栏补进「资产扩张」。
  - `prompts/worker-v2.md`：删除重复的「账号注册信号」段（映射表已有）；删除重复的「第一次执行 Bash 前必须 Skill win-exec」（shell 硬规则已有）；「定档说明」并入「第 0 步分类」；「技能全集可见、按面加载」的 26 个技能名枚举改为以 Skill 工具清单为准（映射表保留为快速索引）；浏览器段与 MCP 段的 `ExecuteExtraTool` / session-profile 重复内容去重；Windows PowerShell 段改为指向 shell 硬规则；文件头自述同步。
  - `prompts/skills-mcp.md` / `prompts/powershell-env.md` / `tools.powershell` 描述：去掉同一段内重复的「禁止 `>` 写文本」「禁止 `&& / || / ;`」。
  - 技能正文：`win-exec` 去掉 Git Bash 行与「不要混写」矛盾（description 同步去掉 `/ Git Bash`，listing 3,566 → 3,555）、删除与硬规则第 3 条重复的第 4 节编码段、删除与硬规则第 6 条重复的 heredoc 条目；`proof-first` 终态表合并重复的「盲 SSRF / SSRF 云元数据」「文件上传 / 文件上传·反序列化」两行；`cred-hunt` 三·五存活判定去掉重复端点列表；`external-surface` 第 13 节改为指向 `win-exec` 第 9 节 + 要点；`upload-hunt` 删除与激活条件/第 3 节重复的第 5 节（5.5 顺延为 5）。
  - 文档：`docs/armament-model.md` 规则归属表删除重复的模板 CORE 行；`docs/prompt-hardening.md` 版本表修正 worker 合并后 12,081 → 11,040（1,155 + 2 + 9,883）；README 第 47 行「27 条 agent×skill 可见性（128 行）」改为「27 个技能名（128 行）」。
- **断言与 verify**：`VERIFY_SQL` 新增第四档/定档/矩阵即触发器断言（planner 含 `不是放弃档` / `面已穷尽 + 证据` / `不空耗在同一挑战上` / `定档只约束第一条 fact 的顺序` / `矩阵即触发器` / `信号命中即派`；旧措辞 `允许直接收尾` / `只做低成本探测` / `不硬刚` / `禁止全量枚举` / `是合格结论` / `定档完成前` 必须为 0；worker 含 `分类 intent 只落分类 fact` 且 `定档完成后` 为 0）；`scripts/artex_arm.py verify` 新增 24/24「激活条件」检查、social-eng 人工授权门槛检查、`win_exec.py == win-exec/run.py` md5 检查、模板描述「不阻塞探测派单」与 goal「不算达成」检查。
- **新数字**：planner 17,899；worker 追加段 9,883（合并 11,040）；skills-mcp 4,333；powershell-env 797；执行类合并 5,132；goals 797（合并 1,703）；模板描述 AI 2,181 / VPN 1,532 / 接码 1,537 / 卡网 1,480 / 通用 2,101；listing 3,555 / 8,000（44%）；技能正文：win-exec 9,213 / proof-first 3,393 / cred-hunt 3,999 / external-surface 4,859 / upload-hunt 3,853 / internal-recon 4,539（其余不变，social-recon 5,005 / social-eng 5,339）；`db/apply.sql` md5 `9df334448476a5addc6a552dc6eb0018`；`db/task-templates.sql` md5 `0031d010fa901cc4a0bfe620151bb314`。

## 十、本轮加固（2026-12-24，任务 #4 实测后）

任务 #4（trymorse.ai，1h49m / 5 workers / 29 意图：7 done、5 exhausted 全部撞 2400 秒预算、1 blocked、16 open 其中 11 条排队未领；0 finding）暴露的调度与浏览器问题与本轮对应改动：

- **在途上限（硬规则）**（planner 第一节）：open + running 意图总数 ≤ worker 并发数 + 2（并发数见 ARTEX 设置，本机为 5 → 上限 7）；达到上限时本轮【不 add_intent】，只做三件事：① 用 `steer_work` 纠偏正在跑的；② 用 `kill_work` 叫停跑偏/无意义的；③ 结束等下次唤醒。队列里保持 0–2 条待领，不批量预派。不降低并行度：5 个 worker 始终有活干；上限只防过期队列，不防并行。针对任务 #4 中 planner 108 分钟派 28 条意图、worker 只完成 13 条、最老排队意图等 77 分钟的问题。
- **补位派单**（planner 第一节 / 第 4 步 / 第 5 步）：只在有 worker 空出来（意图 done / exhausted / blocked 触发 edge）时派单，每次最多补「空闲 worker 数」条（通常 1 条）最高价值的新意图；不预派、不囤队列。`add_intent` 前先看 `graph_overview` 的 open/running 计数，超过在途上限就不提交；一次最多提交「空闲 worker 数」条（通常 1 条）。第 4 步「并行度由独立方向数量、可用 worker 容量和当前态势决定」改为引用在途上限规则，避免两处冲突。
- **单意图单闭环（预算内收口）**（planner 第一节）：每条意图 ≤ 1 个假设 / 1 个目标 / 1 个验证动作，按 worker 预算（2400 秒 ≈ 40 分钟）内可收口设计，通常 20–35 分钟；只有包含 >1 个独立假设 / 独立验证链时才拆（大方向拆成多条按依赖串行派，用 TodoWrite 记链）；禁止把 4–5 个面塞进一条意图，也禁止把「抓全部 JS + 扫全部路径 + 注册 + 枚举」塞进一条意图。针对任务 #4 中 5 条撞 40 分钟预算的意图都是大杂烩（#197 / #198 / #209 / #213 / #226）的问题。
- **优先级按价值**（planner 第一节）：直冲 goal 的（根源密钥 / 泄露桶 / SSRF 直冲密钥服务 / 管理面 / 身份面）priority 9–10；高价值面 7–8；广撒网/低价值 4–6；队列满时不派 priority ≤ 6 的意图。针对 R2 桶 #235（priority 5）等 56 分钟、高价值线索排在低优先级后面的问题。
- **重派查重**（planner 第一节）：exhausted / blocked 重派前先 `get_worker_output` / `get_worker_trace` 看真实进度，summary 写清与上次的不同；同一方向不重复派（如 #205→#234 这种重派要写清差异）；新 fact 否定旧意图时不再派同类；队列中已有意图被新 fact 取代时，不再派新意图覆盖它（等它被领后 `steer_work` 纠偏或 `kill_work`）。
- **浏览器只在遇到挑战时用（硬规则）**（worker-v2「浏览器（patchright-cli）」与「MCP 触发与降级」、skills-mcp 第三节、planner 第六节、模板 CORE）：只有协议直连被人机验证挑战挡住（Turnstile / CAPTCHA / 滑块 / 整页挑战盾）或页面内容必须 JS 渲染且协议拿不到时才开浏览器；纯 HTTP/API、静态页、JS bundle/sourcemap 下载、接口枚举一律 `curl.exe` / Python 直连（协议优先）；过挑战后立即 `patchright-cli state-save` 导出登录态转协议直连；用完立即 `patchright-cli close`，不常驻；同一 worker 同时只开 1 个浏览器会话，不跨 intent 常驻，避免内存/CPU 叠满。planner 派单时写清「仅挑战时用浏览器；过挑战后 state-save 转协议直连；用完 close」，不为静态页 / 接口枚举 / JS bundle 下载派浏览器意图；第三档同步为「协议优先、挑战时浏览器」。模板 `CORE` 的通用规则指针列表加入「浏览器仅挑战时用」（CORE 623 → 632 字符，描述 5 套各 +9 字符）。
- **断言与 verify**：`VERIFY_SQL` 新增 planner 断言（`在途上限` / `不 add_intent` / `补位派单` / `单意图单闭环` / `20–35 分钟` / `不降低并行度` / `priority 9–10` / `重派查重` / `浏览器只在遇到挑战时用` / `减少 LLM 往返`）、worker 断言（`浏览器只在遇到挑战时用` / `state-save` / `patchright-cli close` / `批量执行` / `减少 LLM 往返`）、5 个执行类 agent 合并提示词断言（`浏览器只在遇到挑战时用` / `state-save` / `patchright-cli close` / `批量执行` / `减少 LLM 往返`），以及旧宽泛浏览器措辞必须为 0（`需要 JS 渲染、人机验证、登录态、抓包/前端逆向细节、浏览器专属流程时用` / `浏览器只用于 JS 渲染细节与人机验证`）与旧 `15–20 分钟` 为 0；`scripts/artex_arm.py verify` 新增 `prompts/planner.md` / `prompts/worker-v2.md` / `prompts/skills-mcp.md` / `skills/discipline/win-exec/SKILL.md` 规则检查（含旧浏览器措辞与旧 `15–20 分钟` 为 0）。
- **新数字**：planner 19,224；worker 追加段 10,330（合并 11,487）；skills-mcp 4,726；powershell-env 797；执行类合并 5,525（auto 6,109 / mainagent 6,622 / pentest 8,190 / reporter 7,680 / retester 6,330）；goals 797（合并 1,703）；模板描述 AI 2,190 / VPN 1,541 / 接码 1,546 / 卡网 1,489 / 通用 2,110（CORE 632）；listing 3,555 / 8,000（44%）；技能正文：win-exec 9,456（其余不变，social-recon 5,005 / social-eng 5,339）；`db/apply.sql` md5 `1bcf8b4b03e237c737a84f2922a30698`；`db/task-templates.sql` md5 `a6d85dacc481300a885a22d95095a01b`。

### 追加（用户 15:49 反馈「负优化」后的小修）

用户指出武装必须增强 ARTEX 攻击性（速度 + 深度），不能比原版裸机更差；任务 #4 的 `llm_usage` 显示瓶颈是每意图约 105 次 LLM 往返 × 14.85 秒/次 ≈ 26 分钟纯 LLM 延迟（worker 1,365 次调用 / 13 条已收口意图；平均 input 82,046 tokens、output 575 tokens/次；planner 101 次调用、平均 33.1 秒/次），不是并发不够。因此「15–20 分钟收口」会把意图切太碎、增加派单/技能加载/启动开销，本轮改为：

- **单意图粒度改按预算设计**（planner 第一节）：`按 worker 预算（2400 秒 ≈ 40 分钟）内可收口设计，通常 20–35 分钟；只有包含 >1 个独立假设 / 独立验证链时才拆；禁止把 4–5 个面塞进一条意图`，其余保留。
- **在途上限补「不降低并行度」**（planner 第一节）：`不降低并行度：5 个 worker 始终有活干；上限只防过期队列，不防并行`；保持 open + running ≤ workers + 2、队列 0–2 条待领、补位派单。
- **批量执行（减少 LLM 往返，硬规则）**：同质探测（多路径 / 多参数 / 多主机 / 多 payload / 多账号 / 多端点）写进一个 `.py` / `.ps1` 脚本一次跑完，结果落文件后一次读取/摘要；不要一条 `curl.exe` 一次 LLM 往返；每轮尽量推进一个完整验证步骤（探测 → 解析 → 落 fact）；批量脚本失败先看脚本输出定位，不要逐条重试。落在 `prompts/worker-v2.md` 新增「批量执行（减少 LLM 往返，硬规则）」段、`prompts/skills-mcp.md` 第六节、`skills/discipline/win-exec/SKILL.md` 硬规则第 11 条 + 自检清单、`prompts/planner.md` 第 5 步 summary 提示（同质探测写进一个脚本一次跑完，减少 LLM 往返）。
- **断言与 verify**：`VERIFY_SQL` 改为断言 planner 含 `20–35 分钟` / `不降低并行度` / `减少 LLM 往返`，worker 与 5 个执行类 agent 含 `批量执行` / `减少 LLM 往返`，旧 `15–20 分钟` 为 0；`artex_arm.py verify` 同步检查 `skills/discipline/win-exec/SKILL.md` 含 `批量执行` / `减少 LLM 往返`，prompts 旧 `15–20 分钟` 为 0。
- **新数字（小修后）**：planner 19,224；worker 追加段 10,330（合并 11,487）；skills-mcp 4,726；powershell-env 797；执行类合并 5,525（auto 6,109 / mainagent 6,622 / pentest 8,190 / reporter 7,680 / retester 6,330）；goals 797（合并 1,703）；win-exec 9,456；模板描述不变（AI 2,190 / VPN 1,541 / 接码 1,546 / 卡网 1,489 / 通用 2,110，CORE 632）；`db/apply.sql` md5 `1bcf8b4b03e237c737a84f2922a30698`；`db/task-templates.sql` md5 `a6d85dacc481300a885a22d95095a01b`（未变）。

## 十一、本轮加固（2026-12-24，TokenRouter NUL 400 报错后）

用户报告 `openai: status 400: {"error":{"message":"TokenRouter: Prompt text cannot contain a NUL (U+0000) character. ..."}}`。查证结论：Magpie（`E:\magpie\magpie.exe`）只是本地网关，400 来自上游 TokenRouter；Postgres text/jsonb 不能存 NUL，全库 text/jsonb 列扫字面 `\u0000` 转义 0 命中，skills / prompts / templates 文件 0 NUL；根因是 ARTEX 把 worker 会话里的工具输出（Bash / Read 等）原样拼进下一次 LLM 请求，工具输出含二进制字节（NUL）时 TokenRouter 400。错误按会话出现：task #5 intent #264（前端产物与公开配置的密钥泄露面，抓 Next.js chunks / sourcemaps / docs / config）连续 3 次 400 后 blocked；task #4 intent #205（console.trymorse.ai SPA）连续 4 次 400 后 blocked；mainagent 会话 2 次 400；planner 16:35:17 的 400 是它的 prompt 带上了被污染 worker 的输出 / 痕迹。修复方向是武装侧硬规则（不改 ARTEX 源码、不改模型 / `llm_profiles`）：

- **禁止二进制进上下文（防 NUL 400，硬规则）**（`prompts/worker-v2.md` 新增独立段，位于「批量执行」之后、「shell 硬规则」之前）：
  - **二进制文件/响应不要读进上下文**：图片（png/jpg/gif/webp/ico/bmp）、字体（woff/woff2/ttf/otf）、PDF、压缩包（zip/gz/br/7z/tar）、wasm、exe/dll/so、sqlite/db、pyc、cer/der/p12、docx/xlsx 等，一律不要用 Read / Get-Content / type / curl 直接打印原文；用 Python 读字节后只输出文本摘要（大小、magic、strings、hex 前 16–64 字节、hash）。
  - **curl.exe 一律 `-o file` 落盘**，不把响应体直接打印到 stdout；响应是 gzip/br/deflate 压缩（Content-Encoding）或 Content-Type 不是文本（text/*、json、javascript、xml、html、svg）时，先解压/转文本再读；只对文本响应做 grep/Read。
  - **批量脚本输出前先判断响应类型**：Content-Type 不是文本 → 只打印状态码/长度/类型/前 16 字节 hex，不打印 body。
  - **工具输出出现 NUL/乱码/二进制垃圾**（`\x00`、`�`、不可读字节）时：立即停止，不要重试同一调用（重试会得到同样的 400）；写一条 fact 说明「该 URL/文件返回二进制，已改用文本提取」，换文本提取方式；如果上下文已被污染（连续 model_error 400 NUL），尽快 record_fact + `[交接]` 结束本 intent，不要空耗重试。
- **执行类共享段同步精简版**（`prompts/skills-mcp.md` 第六节）：二进制文件/响应不读原文、Python 读字节只输出文本摘要、`curl.exe` 一律 `-o file` 落盘、压缩/非文本响应先解压/转文本、批量脚本对非文本响应只记状态码/长度/类型/前 16 字节 hex、NUL/乱码立即停止且 NUL 400 不重试同一调用、写 fact 换文本提取、上下文已被污染尽快 record_fact + `[交接]` 收口。
- **win-exec 技能**（`skills/discipline/win-exec/SKILL.md`）：硬规则新增第 12 条「禁止二进制进上下文（防 NUL 400）」；第 6 节常见报错表新增 `TokenRouter: Prompt text cannot contain a NUL (U+0000)` / `openai: status 400` 行；第 10 节自检清单新增「二进制/压缩响应只落盘不读原文；`curl.exe` 一律 `-o`；Read 只读文本文件？」。
- **planner 派单与重派**（`prompts/planner.md`）：第 5 步 summary 指引补「抓 JS / 静态资源 / 下载类意图，summary 写清『只提取文本/摘要，不把二进制原文读进上下文；curl -o 落盘；二进制响应只记状态码/长度/类型』」；第一节「重派查重」补「若 intent 因 model_error NUL 400 blocked，重派时写清『上次因二进制输出污染上下文，本次只做文本提取』」。
- **断言与 verify**：`VERIFY_SQL` 新增 planner 断言（`二进制` / `NUL` / `只提取文本` / `上次因二进制输出污染上下文`）、worker 断言（`禁止二进制进上下文` / `NUL` / `不打印 body`）、5 个执行类 agent 合并提示词断言（`禁止二进制进上下文` / `NUL` / `不打印 body`）；`scripts/artex_arm.py verify` 同步检查 `prompts/planner.md`（`二进制` / `NUL` / `只提取文本` / `上次因二进制输出污染上下文`）、`prompts/worker-v2.md` 与 `prompts/skills-mcp.md`（`禁止二进制进上下文` / `NUL` / `不打印 body`）、`skills/discipline/win-exec/SKILL.md`（`禁止二进制进上下文` / `NUL` / `只落盘不读原文`）。
- **新数字**：planner 19,375；worker 追加段 11,063（合并 12,220）；skills-mcp 5,271；powershell-env 797；执行类合并 6,070（auto 6,654 / mainagent 7,167 / pentest 8,735 / reporter 8,225 / retester 6,875）；goals 797（合并 1,703）；模板描述不变（AI 2,190 / VPN 1,541 / 接码 1,546 / 卡网 1,489 / 通用 2,110，CORE 632）；listing 3,555 / 8,000（44%）；技能正文：win-exec 10,407（其余不变，social-recon 5,005 / social-eng 5,339）；`db/apply.sql` md5 `f77bd14023a138ff5e1a773aafab115f`；`db/task-templates.sql` md5 `a6d85dacc481300a885a22d95095a01b`（未变）。

## 十二、本轮加固（2026-12-25，新增联网搜索与 CVE 批量查询技能）

ARTEX 本体只提供 DuckDuckGo 搜索；本轮新增两个免费、可脚本化的技能包，并接入自动触发：

- **`web-search`（联网搜索与网页抓取）**：多引擎免费检索（Bing / 360 / DuckDuckGo / Brave / Mojeek / Startpage / Ecosia / Yahoo / Baidu / Sogou / Qwant / Marginalia / Wikipedia / GitHub / SearXNG，并发请求、按 URL 去重合并、逐引擎报错不互相阻塞）+ 网页正文抓取（`fetch`：HTML→标题/描述/正文/链接，二进制只回状态码/长度/类型/前 16 字节 hex）+ 免费数据源（`wayback` / `crt` / `urlscan` / `nvd` / `cve` / `kev`）。随附 `websearch.py`（stdlib only，无第三方依赖）。
- **`cve-lookup`（CVE 批量查询，红队小白入口）**：用户给出域名 / URL / IP / 网段或要求查 CVE / 漏洞时加载；自动解析完整 IP（URL 提取 / DNS 全量 A+AAAA / CIDR 展开，默认上限 256 主机）→ 调 InternetDB 免费匿名接口 `https://internetdb.shodan.io/<ip>` → 读取 `ports` / `hostnames` / `cpes` / `tags` / `vulns`（CVE 列表）并转回；`--enrich` 补 EPSS + CISA KEV，`--enrich-full` 补 CVE.org 描述/CVSS，`cve` 子命令聚合 CVE.org + EPSS + KEV（可选 NVD）。随附 `cve_lookup.py`（stdlib only）。
- **自动触发**：两个技能的 `description` 与正文「激活条件」即信号；`prompts/planner.md` 覆盖矩阵新增「联网搜索与公开信息」「CVE 批量查询」两行 + 「联网搜索与 CVE 查询（用户意图直通）」段；`prompts/worker-v2.md` 面→技能映射表新增两行 + 「联网搜索与 CVE 查询（用户意图直通）」段；`prompts/skills-mcp.md` 第一节新增触发条。planner 不可见这两个 hunt 技能，通过「技能提示：web-search」/「技能提示：cve-lookup」派单；worker / auto / pentest / mainagent / retester 可见并按信号自加载。
- **可见性与断言**：`scripts/gen_apply_sql.py` 的 `VISIBILITY` 新增 `web-search` / `cve-lookup`（各 5 个执行类 agent，共 +10 行，合计 138 行）；`VERIFY_SQL` 新增可见性 10 行断言与 planner / worker / 5 个执行类 agent 提示词含 `web-search` / `cve-lookup` / `InternetDB` 的断言；`scripts/artex_arm.py verify` 新增 prompt 检查词与两个技能正文/随附脚本检查。
- **新数字**：planner 20,261；worker 追加段 11,595（合并 12,752）；skills-mcp 5,557；powershell-env 797；执行类合并 6,356；goals 797（合并 1,703）；listing 4,111 / 8,000（51%）；技能正文 web-search 7,549 / cve-lookup 7,381；描述 264 / 262；可见性 138 行（worker 29 / auto 29 / pentest 29 / mainagent 25 / retester 22 / planner 3 / reporter 1）；`db/apply.sql` md5 `d72bb3e56308390a17322c9a5e98de0c`；`db/task-templates.sql` md5 `a6d85dacc481300a885a22d95095a01b`（未变）。

## 十三、本轮加固（2026-12-25，cve-lookup 增加 CDN / WAF / 源站定位）

- **问题**：目标解析到 CDN / WAF / 云负载均衡 / SaaS 建站平台 / 虚拟主机 / 共享主机时，InternetDB 的 `ports` / `cpes` / `vulns` 描述的是边缘节点（Cloudflare / Akamai / CloudFront 等），不是站点自身；直接拿边缘 IP 的 CVE 当站点漏洞会误报。
- **边缘识别**（`detect_edge`）：InternetDB `tags`（cdn / waf / cloud）与 `cpes`（Cloudflare / Akamai / Fastly / CloudFront / AWS / Google / Azure / 阿里云 / 腾讯云 / Imperva / Sucuri / 网宿 / 蓝汛 / 百度 / 华为 / 金山云 / 又拍云 / 七牛 等）+ 1 次基线 HTTP 响应头（`cf-ray` / `cf-cache-status` / `x-amz-cf-id` / `x-akamai-*` / `x-fastly-request-id` / `x-served-by` / `x-cache` / `via` / `x-sucuri-id` / `x-iinfo` / `x-vercel-id` / `x-netlify` / `x-shopify-stage` / `x-github-request-id` / `x-wix-request-id` / `x-squarespace` / `x-blogger` / `x-hs` / `x-tencent-*` / `x-oss-*` / `x-cos-*` / `server` 关键字）+ SaaS 平台判定（Vercel / Netlify / Shopify / GitHub Pages / Wix / Squarespace / Blogger / HubSpot → 无自管源站，跳过源站定位）+ 共享主机判定（边缘 IP 的 `hostnames` 含 ≥5 个无关域名）。
- **候选收集**（`collect_origin_candidates`，被动源优先、不做端口扫描）：HackerTarget hostsearch / RapidDNS / urlscan.io / AlienVault OTX / crt.sh + `nslookup` MX / TXT（SPF ip4/ip6）/ CNAME + 小字典子域（balanced 34 个：origin / direct / real / source / mail / smtp / webmail / cpanel / ftp / vpn / oa / git / jenkins / dev / test / staging / pre / beta / admin / api / backend / old / new / portal / manage / erp / crm / uat / demo / m / wap / app；deep 再扩展 40+ 个）；排除边缘 IP 与非公网 IP；上限 `--origin-max-candidates`（balanced 16 / deep ≥32）与 `--origin-max-subdomains`（balanced 80 / deep ≥200）；逐来源状态记入 `origin.sources`。
- **预过滤 + 校验**（`discover_origin` / `verify_origin_candidates`）：候选先查 InternetDB（超时 ≤4s、1 次尝试）丢弃仍像 CDN 的候选（`internetdb-cdn`）；剩余候选直连 IP 但 `Host` 与 TLS SNI 用目标域名（`fetch_pinned`），https → http 各 1 次，与边缘基线指纹比对（状态码 / `<title>` / 文本 SHA / 正文 SHA / 长度 / `server`；匹配规则 `title+hash` / `title+len` / `title` / `hash`），带 CDN 头（`cdn-header`）或 3xx 跳回目标域名（`redirect-to-domain`）即拒；balanced 找到首个 verified 即停，deep 校验全部并保留所有 verified；验证通过的源站复用预过滤的 InternetDB 结果写入 `origin.internetdb` / `origin.vulns`。
- **输出与 CLI**：`lookup` 输出新增 `edge` / `origin` / `edge_vulns` / `origin_vulns`，目标级 `vulns` = 两者并集；`summary` 新增 `origin_found` / `origin_verified` / `origin_vulns`；新增 `--origin-mode {off,balanced,deep}`（默认 balanced）、`--origin-max-candidates`、`--origin-max-subdomains`、`--origin-timeout`（默认 3）、`--origin-workers`（默认 8）；IP / CIDR 目标自动跳过源站定位。
- **技能与提示词**：`skills/hunt/cve-lookup/SKILL.md` 新增第 4 节「CDN / WAF / 云负载均衡 / SaaS / 共享主机：定位源站（balanced 平衡档）」（边缘识别 / 候选收集 / 预过滤+校验 / 模式与成本 / CLI / 输出解读 / 注意与常见问题），description、激活条件、意图→动作表、输出模板、常见问题同步补充 CDN / WAF / 云负载均衡 / SaaS / 虚拟主机 / 共享主机 / 源站 / 回源 / 真实 IP 触发词；`prompts/planner.md` 覆盖矩阵「CVE 批量查询」行与「联网搜索与 CVE 查询（用户意图直通）」段、`prompts/worker-v2.md` 直通段与映射表、`prompts/skills-mcp.md` 触发条同步补充；`scripts/gen_apply_sql.py` 的 `VERIFY_SQL` 新增 planner / worker / 5 个执行类 agent 提示词含 `--origin-mode` 与 `origin_vulns` 的断言。
- **实测**：example.com（Cloudflare）识别边缘并拒绝 CDN 候选；vercel.com 识别 SaaS 并跳过源站定位；1.1.1.1 跳过源站定位；shodan.io（Cloudflare）balanced 约 27 秒，收集 13 个候选、全部未验证（符合预期：源站只放行 CDN 回源）。
- **新数字**：planner 20,575；worker 追加段 11,919（合并 13,076）；skills-mcp 5,720；powershell-env 797；执行类合并 6,519；goals 797（合并 1,703）；listing 4,203 / 8,000（52%）；技能正文 web-search 7,549 / cve-lookup 15,707；描述 264 / 354；可见性 138 行（未变）；`db/apply.sql` md5 `35f4bc6486c47e5e44bf15df820c0e7f`；`db/task-templates.sql` md5 `a6d85dacc481300a885a22d95095a01b`（未变）。

## 十四、本轮加固（2026-12-25，单上下文对话直通 + 最近改动标记）

- **单上下文对话直通**：`prompts/skills-mcp.md` 新增第八节「联网搜索与 CVE 批量查询（单上下文对话直通，auto / pentest / mainagent 等）」——单上下文直接对话（用户直接对 auto / pentest / mainagent 说话，没有 planner 派单 / worker 执行）时由 agent 自己执行：触发即加载 `web-search` / `cve-lookup`；给出 `websearch.py`（search / fetch / links / wayback / crt / urlscan / nvd / cve / kev）与 `cve_lookup.py`（lookup / resolve / internetdb / cve / kev）的直接调用命令；CDN / WAF / 云负载均衡 / SaaS / 共享主机时默认 balanced 档定位可验证源站（`--origin-mode off` 只要快、`deep` 深入）；`cve-lookup` 拿 CVE 列表后搭配 `web-search` 查详情与利用线索；单上下文收口（先结论再清单、按角色工具落库、CVE 清单是线索不是 finding、不编造源站 IP）与成本纪律（不端口扫描、不目录爆破、结果写 `--out` 文件）。该段随 `powershell-env` 合并写入 auto / pentest / mainagent / reporter / retester 的同一提示词版本。
- **断言与 verify**：`scripts/gen_apply_sql.py` 的 `VERIFY_SQL` 在 5 个执行类 agent 提示词断言中新增 `单上下文` / `websearch.py` / `cve_lookup.py`；`scripts/artex_arm.py verify` 的 `prompts/skills-mcp.md` 检查词同步新增。
- **最近改动标记**：README 顶部新增「最近改动（2026-12-25）」段；`docs/catalog.md` 顶部加最近改动说明；`docs/install.md` 新节标题改为「联网搜索与 CVE 批量查询（最近改动）」并补单上下文直通说明；`docs/armament-model.md` 规则归属表新增「单上下文对话直通」行；`docs/offensive-kernel.md` 执行引擎补单上下文直通说明。
- **新数字**：planner 20,575；worker 追加段 11,919（合并 13,076）；skills-mcp 7,607；powershell-env 797；执行类合并 8,406；goals 797（合并 1,703）；listing 4,203 / 8,000（52%）；可见性 138 行（未变）；`db/apply.sql` md5 `06ea2ba99987c4585137ed86f388174d`；`db/task-templates.sql` md5 `a6d85dacc481300a885a22d95095a01b`（未变）。
