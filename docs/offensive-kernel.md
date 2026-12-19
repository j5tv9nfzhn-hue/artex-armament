# ARTEX 攻击型内核

> **红队攻击 · 渗透测试 · 攻击链合成**  
> ARTEX Offensive Armament / Offensive Kernel

![ARTEX 攻击型武装架构逻辑图](../assets/artex-offensive-armament-architecture.svg)

ARTEX 攻击型武装不是“把扫描器包一层 Agent”，也不是“按清单打勾的审计工具”。它的内核以**攻击链**为单位：先定义交战线，再进入攻击面；先证明控制权，再谈影响；把单点漏洞串成可复现的路径，最后交付能重放的武器化证明。

---

## 1. 攻击，不是审计

| 审计型工具 | ARTEX 攻击型内核 |
| --- | --- |
| 按漏洞清单逐项检查 | 按攻击价值排序，先打能形成控制权的面 |
| 报告“可能存在” | 要求 baseline + proof 成对证据 |
| 单点漏洞即终点 | 单点只是槽位，目标是跨身份 / 跨面 / 跨资产的攻击链 |
| 以覆盖率为主指标 | 以 TTW-C（可证明控制权时间）与 ACD（攻击链深度）为主指标 |
| 人工判断是否可利用 | Finding Gate 四问 + 可复现脚本 + 影响量化 |

“攻击型”不意味着无边界。相反，交战线、约束、OPSEC 与证据脱敏是内核的第一层；只在已授权目标上执行红队攻击与渗透测试。

---

## 2. 内核分层

| 层 | 组件 | 职责 |
| --- | --- | --- |
| **交战线** | `company_scope` / `task_scope` / `task_constraints` | 根域、子域、关联资产、allow / deny、只读优先、限量退避 |
| **攻击编排** | planner / goals / scheduler / LLM router | 目标拆解、攻击图、意图排序、并发派发、停止条件 |
| **攻击执行** | worker swarm / skills / MCP / PowerShell | 并行侦察、利用、验证、取证、脚本化复放 |
| **证据引擎** | browser-ctl / traffic / evidence store | 真实浏览器、协议指纹、XHR/WS、截图、请求响应留痕 |
| **战果裁决** | finding-gate / proof-first / chain-synth | 四问、成功条件、终态断言、槽位、父链、攻击链 |
| **武器化交付** | weaponize / reporter / retester | 重放脚本、影响量化、前置条件、修复建议、复测 |

内核的数据模型只有三类主节点：**goal（目标）→ intent（攻击意图）→ fact（事实 / 证据）**。finding 是从 fact 中裁决出的可复现战果；`parent_ids` / `derived_from` 把它们连成攻击链。

---

## 3. 攻击循环

```text
交战线 → 攻击面测绘 → 意图派发 → 并发利用 → 证据回传
   ↑                                              ↓
   └──────────── 重规划 ← 槽位 / 交接 / Finding Gate
```

1. **交战线（Scope & ROE）**  
   确认根域、子域、关联资产与约束；不在 scope 内的资产不碰。允许公开邮箱 / 一次性邮箱注册 A/B 测试账号，但第三方 SaaS、CDN、云控制台仍默认不测。

2. **攻击面测绘（Recon）**  
   被动优先：前端 bundle、sourcemap、路由、API 文档、历史流量。  
   主动枚举：子域、端口、服务、端点、参数、身份边界。  
   浏览器面用 `browser-ctl` 真实渲染，协议面用 `browser_http_request` / `browser_http_batch` 复用登录态与 TLS 指纹。

3. **意图派发（Intent Dispatch）**  
   planner 把高价值面拆成 intent，按攻击价值与依赖排序；并发 worker 派满。每个 intent 有明确的成功条件、工具预算、停止条件，不允许“再扫一遍看看”。

4. **并发利用（Exploit）**  
   worker 按面加载技能：越权（idor-hunt）、认证绕过（auth-bypass）、业务逻辑（business-logic）、凭证泄露（cred-hunt）、隐藏面（hidden-surface）。复杂命令落 `.ps1` / `.py`，并发 worker 各用独立脚本，避免互相覆盖。

5. **证据回传（Evidence）**  
   每条结论带 baseline + proof：请求 / 响应、状态码、关键字段、截图或复放脚本。  
   没有证据的“看起来像”只能写 fact，不能报 finding；有证据的确认漏洞立即 `report_finding`，不等收尾。

6. **重规划（Replan）**  
   planner 读取 recent facts、槽位、交接段与 finding，判断下一步：继续打、换面、补链、收尾。  
   未被消费的 `[槽位:credential|identity|endpoint|data|write|network]` 是继续攻击的弹药，不允许以“覆盖够了”为由提前收尾。

7. **武器化交付（Weaponize）**  
   攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明 + 前置条件 + 修复建议。  
   只罗列漏洞清单不算完成；没有 finding 时交付覆盖清单、否定证据与未覆盖原因。

---

## 4. 攻击规划器（Planner）

planner 不亲自扫站，它负责“打哪里、为什么打、什么时候停”：

- 维护 goal / intent / fact 攻击图；
- 读取 recent facts、槽位与交接段，识别高价值面；
- 按攻击价值排序，而不是按扫描器清单；
- 判断 goal 是否 met，调用 `prove_goal` 前核对未消费槽位；
- 发现 worker 卡住时，先 `get_worker_output` 看实际进度，再决定续派、换打法或收尾；
- 第四档硬化目标允许直接收尾，输出“打不进 + 具体原因”，不要求消费所有槽位。

planner 的输出不是“下一步扫什么”，而是“下一条攻击意图要拿到什么结果”。

---

## 5. 攻击工人集群（Worker Swarm）

worker 是攻击执行单元，不是聊天机器人：

- 每个 worker 领取一条 intent，独立写脚本、独立取证、独立回传；
- 每个 worker 有工具预算与时间预算，超过 5 分钟没有 fact 必须先写中间结论；
- 并发 worker 不共享同一个 `.ps1` / `.py`，文件名带 worker / intent 标识；
- 发现跨意图线索时写 `[交接]`：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么；
- 结论以 `[槽位:*]` 开头，让 planner 与下游 worker 能复用；
- 确认漏洞立即 `report_finding`，不把 finding 攒到任务结束。

worker 的目标是“拿到可复现的控制权证据”，不是“把清单跑完”。

---

## 6. 攻击技能矩阵（Skills）

| 组 | 技能 | 攻击用途 |
| --- | --- | --- |
| 侦察 | `browser-ctl` | 真实 Chrome / CDP、过盾、XHR/WS 抓取、登录态复用、协议指纹复放 |
| 侦察 | `api-recon` | 前端 bundle、路由、API 面、参数与身份边界 |
| 侦察 | `hidden-surface` | 前端隐藏但后端裸奔的接口、调试开关、管理路由 |
| 利用 | `idor-hunt` | 越权枚举、双账号对照、引用点矩阵、绕过变体 |
| 利用 | `auth-bypass` | 401/403 后的路径 / 方法 / 头伪造 / JWT 弱点 |
| 利用 | `business-logic` | 价格、数量、状态机、并发双花、批量赋值 |
| 利用 | `cred-hunt` | 服务端密钥、云凭证、`sk-` / `AKIA` / `base_url` 与最小成本验证 |
| 合成 | `chain-synth` | 槽位、缺口意图、交接段、攻击路径 |
| 合成 | `weaponize` | 重放脚本 + baseline/proof + 影响量化 + 前置 + 修复 |
| 裁决 | `finding-gate` | 四问：能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗 |
| 裁决 | `proof-first` | 先命名成功条件、跟完 3xx、终态断言、三次法则 |
| 裁决 | `scope-check` | 发前查范围、破坏性红绿灯、限量退避、证据脱敏 |

技能只放作业规程，不放漏洞百科；模型本来就有知识，缺的是覆盖、判据与收尾。

---

## 7. 执行与证据引擎

- **浏览器**：`browser-ctl` 跑在本机 Chrome 上，CDP 接管；需要真实渲染、登录态、人机盾时优先用它。
- **协议**：`curl_cffi` 指纹链（chrome142 → chrome → chrome136 → chrome133a → safari18_0 → edge101），复用 `storage_state`，适合批量 API 复放。
- **Shell**：Windows PowerShell 5.1+；复杂命令落 `.ps1` / `.py`；`curl.exe`、`Select-String`，不用 `&&` / `||`。
- **流量**：XHR / WS / 请求响应留痕；finding 必须绑定 baseline 与 proof 两条流量，或可复现的命令输出。
- **证据仓**：截图、HTML、JSON、脚本、日志；证据脱敏，凭据不抄进上下文。

执行层的原则：**先证明，再扩大**。没有证据的批量枚举只会制造噪音与封禁。

---

## 8. 战果裁决（Finding Gate）

确认漏洞前必须过四问：

1. **现在能打出来吗？** 不是“理论上存在”，是本次真实触发。
2. **在范围内吗？** 资产、身份、操作都在授权 scope 内。
3. **影响成立吗？** 能读到 / 改到 / 控制到本不该访问的资源。
4. **能证明吗？** baseline + proof 成对，或可复现的命令输出。

四问全过 → 立即 `report_finding`；任何一问“不能” → KILL / CHAIN-REQUIRED / DOWNGRADE，不许“看起来像”。

严重级别按影响定，不按漏洞名定：读他人数据、越权写、未付费获得付费能力、拿到服务端密钥，都是高价值战果。

---

## 9. 度量：TTW-C 与 ACD

- **TTW-C（Time-to-Weaponized-Control）**：从任务开始到产出“可证明控制权”的证据。默认目标，强调攻击结果，不是扫描覆盖率。
- **TTFF**：首条可用线索。
- **TTV**：验证可利用。
- **TTP**：形成可复用证明。
- **ACD（Attack-Chain Depth）**：跨身份（≥2 个角色）/ 跨面（读→写或控制）/ 跨资产（跨端口、子域、内网），至少满足其一才算有深度。
- **合成率**：被攻击链引用的 finding 数 / 全部 finding 数；等于 0 就是漏洞列表，不是攻击路径。

度量口径与 SQL 见 [armament-model.md](armament-model.md)。

---

## 10. 失效模式与 OPSEC

| 失效模式 | 表现 | 内核对策 |
| --- | --- | --- |
| 扫描器化 | 只跑清单，不形成攻击链 | 按攻击价值排序；ACD / 合成率考核 |
| 证据缺失 | “可能存在”直接报 finding | Finding Gate 四问；baseline + proof |
| 并发污染 | 多 worker 共用一个脚本 / 端口 | 独立脚本、独立临时目录、端口分配 |
| 提前收尾 | 有未消费槽位却结束 | 未消费槽位不得收尾；第四档例外 |
| 环境漂移 | 提示词说 PowerShell，工具描述说 Git Bash | 统一 shell 描述；技能与提示词同源 |
| 越界 | 打到未授权资产 | scope-check + allow/deny；证据脱敏 |

红队攻击与渗透测试只在**已获授权**的目标上进行。发现凭据、PII、令牌时先脱敏，再写证据；不把真实密钥抄进对话或报告正文。

---

## 11. 一句话

**ARTEX 攻击型武装 = 攻击规划 + 并发利用 + 证据裁决 + 链合成 + 武器化交付。**

它要交付的不是“扫到了什么”，而是“怎么打进去、怎么证明、怎么复现、怎么修”。
