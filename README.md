<p align="center">
  <img src="assets/artex-offensive-armament-icon.svg" width="148" alt="ARTEX 攻击型武装图标">
</p>

# ARTEX 攻击型武装

**ARTEX Offensive Armament** · 红队攻击 · 渗透测试 · 攻击链合成

把 ARTEX 从「会渗透的模型」变成「在可测时间里打出可复现攻击链的攻击型作业系统」。

> 不是审计清单，也不是扫描器拼盘。它按红队攻击的方式工作：进入攻击面、验证控制权、把单点漏洞串成可复现的攻击链，最后交付能重放的武器化证明。

攻击型武装分三层：**SKILLS / 攻击技能**（试什么、怎么证明）× **MCP / 攻击执行**（看得见浏览器与协议）× **提示词 / 攻击编排**（谁来规划、谁来收尾）。缺任何一层，另外两层都会空转。

**与原版的区别**：原版 ARTEX 是「会渗透的模型」；本仓库补的是「攻击技能 × 攻击执行 × 攻击编排」三层，把一次渗透从覆盖清单变成可复现攻击链。

| | 原版 ARTEX | 攻击型武装 |
| --- | --- | --- |
| 定位 | 会渗透的模型 | 攻击型作业系统：可测时间里打出可复现攻击链 |
| 浏览器 | 内置 headless，Turnstile / CF 挑战易卡死 | 真实 Chrome + 扩展桥 + 零依赖 CDP + patchright，Turnstile 三场景 3/3 |
| 收口 | 覆盖清单式结案 | 槽位 / 交接 / 父链 + finding-gate / proof-first / weaponize，每条 finding 可重放 |
| 目标 | 覆盖资产、找漏洞 | 服务端模型调用凭据，必须实测调通一次模型接口才算达成 |

逐项对比与红队核心要素见 [docs/differentiation.md](docs/differentiation.md)。

**核心要素**：攻击链（槽位 / 交接 / 父链）× 证据优先（proof-first / finding-gate / weaponize）× 真实浏览器过盾（Turnstile 三场景 3/3）× 服务端凭据口径（必须实测调通一次模型接口）× 派单纪律（主路优先 / 最多 4 条）× 范围纪律（scope-check）× Windows 执行层（win-exec）。

---

## 今日核心更新（2026-12-20 ~ 12-21）：扩展桥接管真实 Chrome 过 Cloudflare

Cloudflare 不再靠「换外部浏览器」绕过——控制面直接切到本机那台真实 Chrome，用扩展桥供电。

| 改动 | 内容 |
| --- | --- |
| **扩展桥** | `skills/recon/browser-ctl/extension/`（MV3 扩展）+ `skills/recon/browser-ctl/cmd/extension_bridge.py`（纯标准库 WebSocket 服务）+ `skills/recon/browser-ctl/engines/extension.py`，`config.json` 里 `"engine": "extension"` 即接管真实 Chrome，持完整 Cookie 与登录态；不引入任何第三方依赖，不启 Playwright/Selenium/无头内核 |
| **工具 45 → 47** | 新增 `browser_live_view`（`http://127.0.0.1:<port>/live.mjpg` 实时画面，走 HTTP 取帧，不建第二个 CDP 会话）与 `browser_click_at`（按画面像素坐标点击，控制台点哪儿就点哪儿） |
| **不切标签页** | 挑战流程不新建、不切换标签页；实测后台 tab `visibility=hidden` 时点击 / 截图 / token 全部有效，ARTEX 控制台正在看的 tab 不受影响 |
| **实测结论** | Turnstile 三场景各 3/3：`interactive` 3/3、`visible` 3/3、`invisible` 3/3（`clicked=0`）；OS 原生点击 3/3 且光标自动还原；CDP 点击默认不移动鼠标 |
| **验证** | `pytest` 182 passed；`artex_arm.py verify` 12 技能 · listing 1,772 / 8,000 |
| **数据库** | 已同步本机 PostgreSQL：planner / worker 当前提示词（以 `db/apply.sql` 为准）、`mcp_tools_cache` 清空待重发现 47 工具、`gitbash-env` 全量关闭、四套满血模板就位 |
| **故障修复** | 扩展引擎上线后连不上的四条根因已修：①`extension_ports` 与扩展硬编码端口错位 → 默认端口永远监听、config 只作追加；②长驻进程不重读 config → 每个请求前热加载并切引擎；③`extension_auto_launch` 默认 `true` 会悄悄另起浏览器 → 默认 `false` 并显式回报；④`browser_navigate.engine` 枚举吞掉 `extension` → 补齐且单次覆盖真的切引擎。线上验收 selgpt.app：`grade=none`、正文 7,890 字、未新建浏览器；另加本地 `/rpc`（token 公告文件）让多个 `mcp_server` 子进程共用同一条扩展桥，`browser_status` 报 `mode: owner/shared` |
| **路线纪律** | 提示词与技能都改成「协议优先，浏览器只做人机验证」：前端逆向/接口抓取走 `browser_http_request`，浏览器只在 JS 渲染细节与挑战时开；`engine=extension` 下 `browser_navigate` 传 `engine=chrome` 会被强制改回 extension（空 profile 过盾必败），挑战结果带 `engine_switch_required` 标记，`browser_status.routing` 报 `self_launch: forbidden` |
| **后台标签也能过盾（不抢前台）** | 首次操控某标签页时补 `Emulation.setFocusEmulationEnabled` + `Page.setWebLifecycleState(active)`，再开一个 16px 的保活 screencast（逐帧 ack）让渲染器持续出帧：实测后台标签 rAF 从 `1 帧/3 秒` 恢复到 `≈52 Hz`，而用户首页标签始终 `active=true`、URL 不变。`browser_tabs new` 默认后台建页（`activate=true` 才切前台），只有 `browser_show` / `tabs switch` / 滑块类自动还原 / `click_native` 会动前台窗口 |
| **表单填写不再落空** | `browser_type` / `browser_click` 先按 `element_wait_s`（默认 8s）等元素出现，填完回读 `value_len` / `verified`；受控输入吃掉 `Input.insertText` 时自动用原生 setter 写入并补 `input`/`change` 事件。实测 selgpt 注册：`qatik6eewq@outlook.com` + 20 位密码，两项 `verified=true`，提交后 2 秒 `grade=none` 直接进邮箱验证码页 |
| **攻击提速（实质）** | `browser_http_batch` 改为**线程池并发 + 连接复用**，**并发不设自带上限**（默认按请求条数开满，显式 `concurrency` 给多少就多少，节奏交给 ARTEX 的 worker 并发与 planner 派单；实测 16 条 8.6s → 1.1s，7.7×；`stop_on_error` 时退回串行）；`browser_network_requests` / `browser_network_request` / `browser_cookies` / `browser_http_request` 的 `curl` 增加 `reveal=true`：**默认仍脱敏**（结论里不泄露 token），显式要求时给原文，让「偷到凭据 → 直接复放」这条链不再断在脱敏上 |
| **engine=patchright（推荐）** | 新增 `engines/patchright.py`：Patchright（打过补丁的 Playwright）驱动本机 Chrome，`channel=chrome` 不下载内核、自带 node、`launch_persistent_context` 一 profile 一实例；协议层修掉 `Runtime.enable` 泄漏等自动化痕迹。**实测**：`/register` 填表 + Enter 提交，12s 到 `verify-email-address`，挑战直接过。配置项 `patchright_profile_dir` / `patchright_proxy` / `patchright_channel` / `patchright_headless` |
| **engine=cdp（新增）** | `cdp_native` 已接成 MCP 引擎：`config.json` 的 `engine` 可设 `cdp`（或 `ARTEX_BROWSER_ENGINE=cdp`），47 个 `browser_*` 工具全部走零依赖 CDP（标准库 WebSocket + CDP，只发 `Runtime.evaluate`）；支持 navigate/snapshot/click/type/cookies/tabs/challenge/turnstile/storage，抓包与 console 明确报不支持；`cdp_proxy` / `cdp_profile_dir` / `cdp_headless` 三个配置项 |
| **口径修正（实质）** | planner 派单维持 v1 的「最多 4 个最高价值的」（`db/apply.sql` 硬断言保证，不按空槽凑数），worker 池 5 由 `settings.workers` 决定；路线质量优先，主路未出 fact 前不增派侧路，理想 2–3 条、最多 4 条；goal 口径改为**服务端模型调用凭据**（AWS Bedrock `AKIA`/`ASIA`/`ABSK`、GCP Vertex service account JSON、Azure OpenAI key+endpoint、OpenAI/Anthropic/xAI/Google 的 `sk-`/`sk-ant-`/`xai-`/`AIza`、one-api/new-api 中转站 `sk-`+`base_url`、LiteLLM/vLLM master key），**必须实测调通一次模型接口才算达成**，用户侧登录凭证只作线索；worker 提示词统一优先级（操作约束 > 红线 > 播报 > 其余），浏览器操作优先 `browser_snapshot`+`browser_click`，禁止 JS 点 Turnstile；`extension_wait_s` 30→8，避免 Chrome 没开时把工具调用拖到超时 |
| **零依赖过盾（新增）** | `skills/recon/browser-ctl/cmd/cdp_native.py`：**只用标准库**（socket/base64/struct/json）手写 WebSocket + CDP，接管本机真实 Chrome 过 Turnstile，**不装扩展、不装 Playwright**；全程只发 `Runtime.evaluate`、从不 `Runtime.enable`（避开 console 序列化泄漏）。实测：注入 widget → 5 次点击 → 14.2s 出 773 字符 token，服务端接受（伪造 token 则返回 `[WKE=anti-abuse:token-invalid]`） |
| **文档** | 新增 [`docs/browser-bridge.md`](docs/browser-bridge.md)（扩展桥怎么开、怎么调）、[`docs/cdp-ownership.md`](docs/cdp-ownership.md)（一个浏览器只能有一个调试器，实时可见与过盾不再互斥） |
| **Windows 执行层（新增）** | `skills/discipline/win-exec` + [`docs/windows-execution.md`](docs/windows-execution.md) + `scripts/win_exec.py`：Linux→PowerShell/Git Bash/Python 命令映射、引号/UTF-8/路径规则、原版 62 次 Bash 报错的逐条修复；`win_exec.py run` 统一 UTF-8 + 超时 + JSON 输出 |

> 启用：Chrome 打开 `chrome://extensions` → 加载已解压的扩展程序 → 选 `skills/recon/browser-ctl/extension`，再把 `config.json` 的 `"engine"` 改成 `extension`；保持 `chrome` 则沿用原 CDP 路径，两条路互不干扰。

---

## 一、攻击型内核的三层结构

| 层 | 载体 | 解决什么 | 不改会怎样 |
| --- | --- | --- | --- |
| **SKILLS / 攻击技能** | `<ARTEX>/skills/*/SKILL.md` | 该打哪些点、按什么顺序、什么算成功 | 只试两三种就下否定结论 |
| **MCP / 攻击执行** | `browser-ctl`（47 个 `browser_*` 工具） | 真实浏览器渲染、过盾、抓 XHR/WS、登录态复用 | 只能看 HTTP，看不见前端行为与隐藏接口 |
| **提示词 / 攻击编排** | `agent_prompts`（planner / worker） | 线索以「槽位」留下、有未消费槽位不许收尾 | 三条孤立 finding，拼不成一条链 |

### 红队路线优先级（别把前端挑战当终点）

1. **先源站、后前端（默认不开浏览器）**：前端逆向、接口抓取、参数枚举先 `browser_network_requests` 找 API host，`browser_http_request` 带 `Origin` 直连。前端 CF 域被拦不等于 API 被拦；API 返回 `captcha_missing_token` 说明验证码在服务端，前端盾只是外层。浏览器只在「JS 渲染细节」与「人机验证」两类场景开，且必须是用户真实 Chrome。
2. **先判软硬**：`browser_turnstile detect` 的 `grade=soft` 可等 token/触发表单；`interactive`（可见 checkbox）必须 click 后等放行，不会自动通过；`hard`（整页 CF 无可见 widget）先绕 API，或把 `engine` 切到 `extension` 让真实 Chrome 自己过（见[扩展桥](docs/browser-bridge.md)）。
3. **注册多路线**：邮箱+密码、邮箱验证码、OAuth、ticket/邀请、waitlist 都要探测；不要只试一种就判“注册不可用”。
4. **不靠识图**：ARTEX 模型与接口不能读截图；判断只准用 DOM、HTTP body、网络请求和挑战字段。截图只作 evidence。

## 二、核心内核

![ARTEX 攻击型武装架构逻辑图](assets/artex-offensive-armament-architecture.svg)

> 图标与架构图由 [`scripts/gen_brand_assets.py`](scripts/gen_brand_assets.py) 代码生成，均为 1:1。仓库展示用 SVG；社交预览与上传用 PNG：[图标 1024×1024](assets/artex-offensive-armament-icon.png) · [架构图 1600×1600](assets/artex-offensive-armament-architecture.png)。

ARTEX 攻击型武装的内核是一个以「攻击链」为单位的闭环，而不是一次性的漏洞扫描：

1. **交战线（Scope & ROE）**：根域、子域、关联资产、allow/deny 约束、OPSEC 与证据脱敏。先定义能打哪里、不能打哪里，再进入攻击面。
2. **攻击规划器（Planner）**：把目标拆成 goal / intent / fact，维护攻击图、槽位与父链；按攻击价值排序，而不是按扫描器清单排序。
3. **攻击工人集群（Worker Swarm）**：worker 按意图执行；每个 worker 有自己的脚本、工具预算和证据回传，不共享临时文件，避免脚本污染。
4. **攻击技能矩阵（Skills）**：侦察（browser-ctl / api-recon / hidden-surface）、利用（idor-hunt / auth-bypass / business-logic / cred-hunt）、链合成（chain-synth / weaponize）、裁决（scope-check / proof-first / finding-gate）。
5. **执行与证据引擎（Execution & Evidence）**：真实 Chrome/CDP、curl_cffi 指纹链、Windows PowerShell、XHR/WS 流量捕获；每条结论都要有 baseline + proof 成对证据。
6. **战果裁决（Finding Gate）**：四问（现在能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗），把「看起来像」挡在 finding 之外；确认后立即上报，不等收尾。
7. **武器化交付（Weaponization）**：重放脚本、影响量化、前置条件、复测结果；修复建议只作附注。目标是可复现的攻击链，不是漏洞清单。

完整的内核分层、攻击循环、worker 模型、证据模型与失效模式见 [docs/offensive-kernel.md](docs/offensive-kernel.md)。

## 三、两条度量轴

**速度 = TTW-C（默认目标）**：从任务开始到产出「可证明控制权」的证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，满足任一即可，只要求操作者自己能看到结果）。原 **TTW（Time-to-Weaponization）** 保留为交付模式指标：
`TTFF`（首条可用线索）→ `TTV`（验证可利用）→ `TTP`（形成可复用证明）。TTW 的大头通常在 TTP，而目录爆破与工具效率只影响 TTFF 的前半段。

**深度 = ACD（Attack-Chain Depth）**，不是扫描层级：
一条链至少满足其一才算有深度——**跨身份**（≥2 个角色）、**跨面**（读→写或控制）、**跨资产**（跨端口/子域/内网）。配套看**合成率**：被某条链引用的 finding 数 / 全部 finding 数，等于 0 就是漏洞列表而非攻击路径。

两者的定义、口径与测量 SQL 见 [docs/armament-model.md](docs/armament-model.md)。

## 四、为什么是 12 个技能，不是 87 个

ARTEX 的技能清单有硬预算：`norma/skill/skill.go` 里 `maxSkillListingChars = 8000`、`maxSkillDescChars = 500`。所有可见技能的「名字 + 描述」常驻在 `Skill` 工具提示里，超预算后**后续技能会降级成只有名字**，模型反而选不准。

社区包（claude-red 79 个、Claude-BugHunter 87 个、red-run 已归档）的价值是真的，但不可直接搬迁：

- Claude Code 的 slash command / subagent / hook / plugin manifest，ARTEX 没有对应概念
- 大量步骤假设 Burp / ffuf / nuclei / sqlmap 在 PATH 里，本机没有
- 技能正文是最高优先级指令，第三方内容能改写 agent 行为（绕过 guard、诱导越界）

所以本仓库只保留 12 个**ARTEX 原生**技能：用 ARTEX 的工具名与图谱语义重写，全部 12 个可见时 listing 占 **1,772 / 8,000 字符（22%）**，留 4 倍余量。

## 五、技能一览

| 组 | 技能 | 一句话 |
| --- | --- | --- |
| 面 | `browser-ctl` | 本机 Chrome + curl_cffi：导航、交互、过盾、抓包、登录态复用（MCP，47 工具） |
| 清单 | `idor-hunt` | 越权枚举：双账号协议、引用点矩阵、9 类绕过、证据成对绑定 |
| 清单 | `hidden-surface` | 前端隐藏但后端裸奔：四象限矩阵 + 前端字段提权路径 |
| 清单 | `auth-bypass` | 401/403 后的路径与方法变体、头伪造、JWT 七弱点 |
| 清单 | `business-logic` | 价格数量篡改、状态机跳步、并发双花、批量赋值 |
| 清单 | `cred-hunt` | 服务端密钥与凭证泄露：sk-/AKIA/base_url、云凭证，含最小成本验证与计费影响证明 |
| 纪律 | `finding-gate` | 四问 + PASS / CHAIN-REQUIRED / DOWNGRADE / KILL，无证据不许报 |
| 纪律 | `proof-first` | 先命名成功条件、跟完 3xx、终态断言、三次法则 |
| 纪律 | `scope-check` | 发前查范围、破坏性红绿灯、限量退避、证据脱敏 |
| 纪律 | `win-exec` | Windows 执行层：Linux→PowerShell/Git Bash/Python 映射、引号/UTF-8/路径、常见报错修复 |
| 合成 | `chain-synth` | 槽位模型、缺口意图、交接段、攻击路径输出 |
| 合成 | `weaponize` | 五件套：重放脚本 + 对照 + 影响量化 + 前置 + 修复 |

完整目录、正文体积与可见性矩阵见 [docs/catalog.md](docs/catalog.md)。

## 六、快速开始

```powershell
# ① 技能
python scripts/artex_arm.py install --artex-dir "C:\path\to\ARTEX"

# ② browser-ctl 依赖 + 本地配置
python -m pip install -r "C:\path\to\ARTEX\skills\browser-ctl\requirements.txt"
Copy-Item "C:\path\to\ARTEX\skills\browser-ctl\config.example.json" `
          "C:\path\to\ARTEX\skills\browser-ctl\config.json"

# ③ 数据库：提示词 v2 + 可见性 + MCP 注册（读 config.json 拿连接串）
python scripts/artex_arm.py db --artex-dir "C:\path\to\ARTEX"

# ④ 任务模板：四类站点 × 满血标准（含任务分类，幂等 upsert）
python scripts/gen_task_templates.py
$env:DSN = "postgres://user:pass@127.0.0.1:5432/artex?sslmode=disable"
psql $env:DSN -f db/task-templates.sql

# ⑤ 品牌资产：重新生成 1:1 图标与架构逻辑图
python scripts/gen_brand_assets.py

# 校验
python scripts/artex_arm.py verify --artex-dir "C:\path\to\ARTEX"
```

启动 ARTEX 后日志应出现 `[mcp] browser-ctl 发现 47 个工具并已缓存`。细节与回滚见 [docs/install.md](docs/install.md)。

建任务时选对应类别的模板，描述、目标、任务分类会一起带入。满血门槛写在模板正文里：技能按面加载、browser-ctl 强制取证、baseline/proof 成对、槽位标签与 `[交接]`、授权面按根域扩张、goal 单点。跑完用 [db/audit-queries.sql](db/audit-queries.sql) 量 TTFF / 首条 fact / 清单技能命中 / 首个 finding。

## 七、目录结构

```
artex-armament/
├── assets/
│   ├── artex-offensive-armament-icon.svg        # 1:1 攻击型武装图标（矢量）
│   ├── artex-offensive-armament-icon.png        # 1:1 图标（1024×1024）
│   ├── artex-offensive-armament-architecture.svg # 1:1 架构逻辑图（矢量）
│   └── artex-offensive-armament-architecture.png # 1:1 架构图（1600×1600）
├── skills/
│   ├── recon/browser-ctl/                  # 执行层：MCP 服务器 + 引擎 + 引用文档
│   ├── hunt/                               # 清单层：idor / hidden-surface / auth / logic / cred
│   ├── discipline/                         # 纪律层：finding-gate / proof-first / scope-check
│   └── synthesis/                          # 合成层：chain-synth / weaponize
├── prompts/                                # 攻击编排：planner / worker + PowerShell 环境段
├── db/
│   ├── apply.sql                           # 幂等：提示词 + 可见性（由脚本生成）
│   ├── task-templates.sql                  # 幂等：四类站点的满血模板 + 任务分类（由脚本生成）
│   └── audit-queries.sql                   # 只读：攻击型武装实战效果评估（TTFF / fact / 技能 / finding）
├── scripts/
│   ├── artex_arm.py                        # install / db / verify
│   ├── gen_apply_sql.py                    # prompts/*.md → db/apply.sql
│   ├── gen_task_templates.py               # CORE + 四类面 → db/task-templates.sql
│   └── gen_brand_assets.py                 # 1:1 图标 + 架构逻辑图（SVG / PNG）
├── docs/
│   ├── offensive-kernel.md                 # 攻击型内核：分层、循环、证据与失效模式
│   ├── armament-model.md                   # TTW / ACD 定义与测量 SQL
│   ├── catalog.md                          # 技能目录与可见性矩阵
│   ├── prompt-hardening.md                 # 提示词 v2 的规则、版本与回滚
│   ├── effectiveness-audit.md              # 一次真实运行的实战效果评估
│   ├── reference-review.md                 # 三个社区包的评估与取舍
│   ├── workorder-report.md                 # 历史工单记录（含当前口径说明）
│   ├── install.md                          # 安装、验证、卸载
│   ├── browser-bridge.md                   # 扩展桥：真实 profile 过盾（无调试端口、零依赖）
│   ├── cdp-ownership.md                    # 控制面归属：控制台可见性 vs 过盾
│   └── demos/browser-ctl-demo.md           # browser-ctl 详解
└── README.md
```

## 八、设计原则

1. **技能只放作业规程，不放漏洞百科**——知识模型本来就有，缺的是覆盖、判据与收尾。
2. **每个清单型技能必须回答三问**：这漏洞怎么打才会出现（触发条件）/ 打到什么程度算过（验证强度）/ 怎么复现武器化证明（PoC 包）。
3. **证据成对**：任何越权/绕过/逻辑漏洞都要 `baseline` + `proof` 两条流量，缺一条就无法排除"他本来就有权限"。
4. **线索要能交接**：`[槽位:*]` 标签 + `[交接]` 事实，让下一个 agent 不必从零开始。
5. **收尾要有闸门**：没证据不报、有未消费槽位不收——这两条写在技能里，也写进 planner 提示词。

## 九、文档索引

- [攻击型内核：分层、循环、证据与失效模式](docs/offensive-kernel.md)
- [攻击型武装模型：TTW-C / TTW 与 ACD](docs/armament-model.md)
- [技能目录与可见性矩阵](docs/catalog.md)
- [提示词加固：planner v2 / worker v2](docs/prompt-hardening.md)
- [攻击型武装实战效果评估：一次真实运行的实测](docs/effectiveness-audit.md)
- [参考文献评估：三个社区包与取舍](docs/reference-review.md)
- [安装、验证与卸载](docs/install.md)
- [浏览器接管：扩展桥（真实 profile 过盾）](docs/browser-bridge.md)
- [控制面归属：控制台可见性与过盾的冲突与解法](docs/cdp-ownership.md)
- [browser-ctl 详解](docs/demos/browser-ctl-demo.md)
- [历史工单记录](docs/workorder-report.md)
- [2026-12-19 分析与总结](docs/daily-analysis-2026-12-19.md)

## 十、来源与免责

`browser-ctl` 为本仓库原有技能；`hunt` / `discipline` / `synthesis` 三组与提示词 v2 为新增，方法论参考了 `claude-red`、`Claude-BugHunter` 等公开红队技能包，但**未直接搬运**：所有技能按 ARTEX 的工具面与图谱模型重写，正文控制在 2–8 KB。对照与取舍见 [docs/reference-review.md](docs/reference-review.md)。

本仓库内容仅用于**已获授权的安全测试、红队演练、研究与防御**。使用者需自行确保对目标拥有合法授权，并遵守当地法律法规。作者不对任何未授权或非法使用承担责任。
