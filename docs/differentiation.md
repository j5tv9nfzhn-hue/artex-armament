# 与原版 ARTEX 的区别：从「会渗透的模型」到「攻击型作业系统」

原版 ARTEX 已经是一个完整的渗透平台：planner / worker 分工、知识图谱、技能加载、MCP 工具、任务 / 资产 / 漏洞表。
本仓库不重写平台，只补它缺的三层：**攻击技能、攻击执行、攻击编排**。区别不在「多几个工具」，而在
**把一次渗透从「覆盖清单」变成「可复现攻击链」**。

## 一、一句话对比

| | 原版 ARTEX | 攻击型武装 |
| --- | --- | --- |
| 定位 | 会渗透的模型：能规划、能调工具、能写回图谱 | 攻击型作业系统：在可测时间里打出可复现攻击链 |
| 浏览器 | 内置 headless 浏览器；Turnstile / CF 挑战容易卡死 | `browser-ctl`：真实 Chrome / 扩展桥 / 零依赖 CDP / patchright；Turnstile 三场景 3/3 |
| 技能 | 内置 3 个（`api-recon` / `playwright-cli` / `scopesentry`）；加装 137 个 recon 知识库技能也只补了「试什么」，没补执行与编排 | 12 个：hunt（5）+ discipline（4）+ synthesis（2）+ `browser-ctl`，与 MCP、提示词三层咬合 |
| 提示词 | 内置 v1：派单保守、目标口径模糊 | planner 完整提示词 / worker v2：goal=服务端模型凭据、必须实测调通、槽位 / 交接 / 父链、主路优先 |
| 执行环境 | 假设 Git Bash / Linux 工具链 | Windows 执行层：`win-exec` + `win_exec.py`，Linux→PowerShell/Git Bash/Python 映射 |
| 收口 | 覆盖清单式结案 | `finding-gate` / `proof-first` / `chain-synth` / `weaponize`：四问、终态断言、槽位、重放证明 |
| 实测（同一目标） | 51 分钟：3 个 low/medium、0 密钥；CF 挑战 21 分钟 exhausted；Turnstile 8 分钟卡死 | 上一轮 20–35 分钟：Azure IP、直接注册、绕过挑战、客户端→服务端边缘→服务端范围、拿到密钥/权限 |

> 实测口径：原版数据来自 E: 库 2026-12-21 的 task 1（51m02s，2301 条 activity，62 次 Bash 报错，15 次 Read 报错，3 个 finding，0 密钥）；武装包数据来自上一轮同目标实测（用户记录）。单目标 / 单轮，结果会有波动；武装包 task 21 那轮是 0 凭证 / 1 low，说明它不是每轮都更好——但它把「能不能打出链」从偶然变成可复现的流程。

## 二、红队专业性与攻击性的核心要素

### 1. 攻击链，不是清单

- **槽位模型**：`[槽位:credential]` / `[槽位:identity]` / `[槽位:endpoint]` / `[槽位:data]` / `[槽位:write]` / `[槽位:network]`
- **交接段**：本环提供什么 / 下一环做什么 / 还缺什么 / 不建议重复什么
- **父链**：`parent_ids` + `derived_from`，让 planner 沿着上一环的产出继续派单
- **结果**：单点漏洞不再孤立，能串成「入口 → 身份 → 边缘 → 服务端 → 密钥」的链

### 2. 证据优先，不靠「看起来像」

- **proof-first**：先命名成功条件、跟完 3xx、终态断言、三次法则
- **finding-gate**：四问（现在能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗）+ PASS / CHAIN-REQUIRED / DOWNGRADE / KILL
- **weaponize**：重放脚本 + 对照 + 影响量化 + 前置 + 修复
- **结果**：每条 finding 都能重放，报告不是「疑似」

### 3. 真实浏览器，过盾是能力不是运气

- 真实 Chrome + 扩展桥（MV3）+ 零依赖 CDP（`cmd/cdp_native.py`）+ patchright
- Turnstile 三场景各 3/3（interactive / visible / invisible）；OS 原生点击 3/3
- **协议优先**：前端逆向 / 接口抓取走 `browser_http_request`，浏览器只做人机验证
- **结果**：原版卡 21 分钟的 CF 挑战，武装包有可复现的过盾路径

### 4. 目标口径：服务端模型凭据，不是「扫到东西」

- goal 改为：AWS Bedrock `AKIA`/`ASIA`/`ABSK`、GCP Vertex service account JSON、Azure OpenAI key+endpoint、OpenAI/Anthropic/xAI/Google 的 `sk-`/`sk-ant-`/`xai-`/`AIza`、one-api/new-api 中转站 `sk-`+`base_url`、LiteLLM/vLLM master key
- **必须实测调通一次模型接口才算达成**；用户侧登录凭证只作线索
- **结果**：目标从「覆盖了多少资产」变成「拿到没拿到能用的凭据」

### 5. 派单纪律：主路优先、深度优先

- 主路未出 fact 前不增派侧路；理想 2–3 条机理不同的路线，最多 4 条
- 同义意图不派；无进展检测（连续 3 个意图无 fact 换面）；重试纪律（同一命令失败 2 次换路线）；预算纪律（80% 预算无凭据就集中）
- **结果**：不铺量、不空转，把时间花在能打穿的路线上

### 6. 范围与破坏性：先查再打

- **scope-check**：发前查 `task_scope` / `company_scope` / 资产归属；破坏性红绿灯；限量退避；脱敏
- **intercept 规则**：删除类接口、越界操作会被拦；被拦后换只读验证而不是绕过
- **结果**：红队作业不越界、不误伤、可交付

### 7. Windows 执行层：不在环境上翻车

- **win-exec**：Linux→PowerShell/Git Bash/Python 命令映射、引号 / UTF-8 / 路径规则、8 类报错修复
- **win_exec.py**：统一 UTF-8 + 超时 + JSON 输出
- **结果**：原版 62 次 Bash 报错（PowerShell 语法、字符串未闭合、路径错）有统一解法

## 三、边界

- 单目标 / 单轮结果有波动；武装包不是每轮都更好（task 21：0 凭证 / 1 low）。
- 过盾依赖本机真实 Chrome 与正确注册 `browser-ctl`；没装 / 没注册会退回原版路径。
- 技能是 Linux 工具链写的，Windows 上按 `win-exec` 转换；个别工具缺失时按技能里的替代方案走。
- 不承诺「99% 成功」；承诺的是流程可复现、证据可重放、失败可归因。
