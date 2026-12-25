# ARTEX 红队攻击武装 · 攻击型内核

> **红队攻击 · 渗透测试 · 攻击链合成**  
> ARTEX RedTeam / Offensive Kernel

![ARTEX 红队攻击武装架构逻辑图](../assets/artex-redteam-architecture.svg)

ARTEX 红队攻击武装（完全体满血攻击性武装）不是“把扫描器包一层 Agent”，也不是“按清单打勾的清单型工具”。它的内核以**攻击链**为单位：先测绘攻击面，再进入攻击；先证明控制权，再谈影响；把单点漏洞串成可复现的路径，最后交付能重放的武器化证明。

---

## 1. 攻击，不是清单

| 清单型工具 | ARTEX 攻击型内核 |
| --- | --- |
| 按漏洞清单逐项检查 | 按攻击价值排序，先打能形成控制权的面 |
| 报告“可能存在” | 要求 baseline + proof 成对证据 |
| 单点漏洞即终点 | 单点只是槽位，目标是跨身份 / 跨面 / 跨资产的攻击链 |
| 以覆盖率为主指标 | 以 TTW-C（可证明控制权时间）与 ACD（攻击链深度）为主指标 |
| 人工判断是否可利用 | Finding Gate 三问 + 可复现脚本 + 影响量化 |

一句话：**攻击性 = 打网站维护方最怕失去的东西**——价值按「维护方最怕的后果是否成立」定，不按漏洞名或扫描覆盖定。完整定义、各站点类型的「最怕」与作业方式见 [README「攻击性定义」](../README.md#攻击性定义)；本文与其余文档只引用，不复述。

---

## 2. 内核分层

| 层 | 组件 | 职责 |
| --- | --- | --- |
| **攻击面** | 资产图谱 / 根域 / 子域 / 端口 / 关联资产 / 内网资产 | 外网暴露面与内网资产测绘、资产图谱（攻击性定义见 README） |
| **攻击编排** | planner / goals / scheduler / LLM router | 目标拆解、攻击图、意图排序、意图派发、停止条件 |
| **攻击执行** | worker swarm / skills / MCP / PowerShell | 并行侦察、利用、验证、取证、脚本化复放 |
| **证据引擎** | patchright-cli / traffic / evidence store | 真实浏览器、协议指纹、XHR/WS、截图、请求响应留痕 |
| **战果裁决** | finding-gate / proof-first / chain-synth | 三问、成功条件、终态断言、槽位、父链、攻击链 |
| **武器化交付** | weaponize / reporter / retester | 重放脚本、影响量化、前置条件、复测；修复建议附注 |

内核的数据模型只有三类主节点：**goal（目标）→ intent（攻击意图）→ fact（事实 / 证据）**。finding 是从 fact 中裁决出的可复现战果；`parent_ids`（指向 fact/finding 节点）/ `derived_from` 把它们连成攻击链。

---

## 3. 攻击循环

```text
攻击面测绘 → 意图派发 → 利用执行 → 证据回传
   ↑                                   ↓
   └──────────── 重规划 ← 槽位 / 交接 / Finding Gate
```

1. **攻击面测绘（Recon）**  
   按 README「攻击性定义」测绘根域、子域、端口、关联资产与攻击面（外网暴露面按 `external-surface`，内网可达后按 `internal-recon`）；允许公开邮箱 / 一次性邮箱注册 A/B 测试账号（注册流程与邮箱选择按 `account-register` 技能）。需要外部资料 / 公开信息 / 网页抓取时按 `web-search`（多引擎检索 + 正文提取 + Wayback / crt.sh / urlscan / NVD / CVE.org / EPSS / KEV）；用户给出域名 / URL / IP / 网段或要求查 CVE / 漏洞时按 `cve-lookup`（解析完整 IP → InternetDB 免费匿名接口 → `vulns` CVE 列表；可搭配 `web-search` 查详情与利用线索）。  
   被动优先：前端 bundle、sourcemap、路由、API 文档、历史流量。  
   主动枚举：子域、端口、服务、TLS/指纹、端点、参数、身份边界。  
   协议面用 `curl.exe` / Python 带 `patchright-cli state-save` 导出的登录态复用会话；浏览器只在遇到挑战时用（Turnstile / CAPTCHA / 滑块 / 整页挑战盾，或页面必须 JS 渲染且协议拿不到），过挑战后 `state-save` 转协议直连，用完 `close`，同一 worker 同时只开 1 个会话、不跨 intent 常驻。抓 JS / 静态资源 / 下载类资源时只提取文本/摘要，不把二进制原文读进上下文（`curl.exe -o` 落盘，二进制响应只记状态码/长度/类型）。

2. **意图派发（Intent Dispatch）**  
   planner 把高价值面拆成 intent，按攻击价值与依赖排序。每个 intent 有明确的成功条件、工具预算、停止条件，不允许“再扫一遍看看”。调度硬规则：在途上限 open + running ≤ worker 并发数 + 2（本机 5 → 7），达到上限不 `add_intent`（只 `steer_work` / `kill_work` / 等下次唤醒），不降低并行度（5 个 worker 始终有活干；上限只防过期队列，不防并行）；补位派单（有 worker 空出来才补，每次最多「空闲 worker 数」条，通常 1 条，不预派不囤队列）；单意图单闭环（≤ 1 个假设 / 1 个目标 / 1 个验证动作，按 worker 预算 2400 秒内可收口设计，通常 20–35 分钟；只有 >1 个独立假设 / 独立验证链才拆；禁止 4–5 个面塞一条）；优先级按价值（直冲 goal 9–10 / 高价值面 7–8 / 广撒网 4–6，队列满时不派 ≤ 6）；重派查重（exhausted / blocked 先看 `get_worker_output` / `get_worker_trace`，summary 写清差异；因 model_error NUL 400 blocked 的重派写清「上次因二进制输出污染上下文，本次只做文本提取」）；批量执行（减少 LLM 往返：同质探测写进一个脚本一次跑完，结果落文件后一次读取/摘要）；禁止二进制进上下文（抓 JS / 静态资源 / 下载类意图 summary 写清「只提取文本/摘要，不把二进制原文读进上下文；curl -o 落盘；二进制响应只记状态码/长度/类型」）。

3. **利用执行（Exploit）**
   worker / pentest 等执行类 agent 按信号自加载技能：外网暴露面（external-surface）、Web 协议与流程层（web-protocol）、越权（idor-hunt）、认证绕过（auth-bypass）、业务逻辑（business-logic）、账号注册与邮箱验证（account-register）、凭证泄露（cred-hunt）、隐藏接口验证（hidden-surface）、命令执行（rce-hunt）、SSRF/云元数据（ssrf-hunt）、上传与文件包含（upload-hunt）、注入类（inject-hunt，含 XXE）、内网侦察与横向（internal-recon）、域渗透（ad-attack）、提权（privesc）、隧道/代理/端口转发（tunnel-pivot）、内网服务与中间件（internal-service）、社会心理/公开面（social-recon）、社工/钓鱼冒充（social-eng，仅人工授权批准后执行，social-recon 不变）。触发、加载、兜底、MCP 降级与主动性规则见 `prompts/skills-mcp.md` / `prompts/worker-v2.md` / `prompts/planner.md` 与 [prompt-hardening.md](prompt-hardening.md) 第六节。复杂命令先落 `.py` / `.ps1` 并语法检查，UTF-8 / 禁 `>` / `.ps1` BOM / 禁 `&&` / `curl.exe`；每次 Bash 是新 PowerShell 进程（编码设置不跨调用，中文输出命令内联 `chcp 65001` + `OutputEncoding` 或走 `.py` / `run.py`）；禁长内联 `python -X utf8 -c` / heredoc / `>` 写文本；克隆前查仓库大小与文件清单，模型权重 / 二进制不下载不扫描；禁止二进制进上下文（防 NUL 400）：二进制文件/响应不读原文（用 Python 读字节只输出文本摘要），`curl.exe` 一律 `-o` 落盘，压缩/非文本响应只记状态码/长度/类型/前 16 字节 hex，工具输出出现 NUL/乱码立即停止、不重试同一调用。

4. **证据回传（Evidence）**  
   每条结论带 baseline + proof：请求 / 响应、状态码、关键字段、截图或复放脚本。  
   没有证据的“看起来像”只能写 fact，不能报 finding；有证据的确认漏洞立即 `report_finding`，不等收尾。

5. **重规划（Replan）**  
   planner 读取 recent facts、槽位、交接段与 finding，判断下一步：继续打、换面、补链、收尾。  
   每轮对照攻击面覆盖矩阵回查未覆盖面（暴露面与泄露 / 隐藏接口与端点采集 / 会话对象 / 产物与文件 / 密钥与凭证 / 计费与配额 / SSRF 与回调 / 身份面 / 协议与流程层 / 注入面 / 执行面 / 上传与文件面 / 云构建面 / 高杀伤面 / 内网与横向 / 社会心理与社工 / 账号注册 / 执行环境 / 克隆与下载；矩阵即触发器，派单信号命中即派）；hint 是输入不是唯一路线，hint 路线受阻时回退技术面；finding 是最高优先级节点，每条 finding 后下一轮必须派推进意图（利用 / 扩大影响 / 反推根源密钥）直到收口；社工路线单线推进、不挤占技术面、同一卡点受阻即换面；在途上限内补位派单（open + running ≤ worker 并发数 + 2，达到上限不 add_intent，不降低并行度），单意图单闭环（20–35 分钟）、优先级按价值、重派查重、批量执行（减少 LLM 往返）、禁止二进制进上下文（防 NUL 400）。  
   未被消费的 `[槽位:credential|identity|endpoint|data|write|network|exec]` 是继续攻击的弹药，不允许以“覆盖够了”为由提前收尾。

6. **武器化交付（Weaponize）**  
   攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明 + 前置条件；修复建议附注。  
   只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。

---

## 4. 攻击规划器（Planner）

planner 不亲自扫站，它负责“打哪里、为什么打、什么时候停”：

- 维护 goal / intent / fact 攻击图；
- 读取 recent facts、槽位与交接段，识别高价值面；
- 按攻击价值排序，而不是按扫描器清单；
- 调度硬规则：在途上限（open + running ≤ worker 并发数 + 2，达到上限不 `add_intent`，只 `steer_work` / `kill_work` / 等下次唤醒；不降低并行度：5 个 worker 始终有活干，上限只防过期队列，不防并行）、补位派单（有空闲 worker 才补，每次最多「空闲 worker 数」条，通常 1 条，不预派不囤队列）、单意图单闭环（≤ 1 个假设 / 1 个目标 / 1 个验证动作，按 worker 预算 2400 秒内可收口设计，通常 20–35 分钟；只有 >1 个独立假设 / 独立验证链才拆；禁止 4–5 个面塞一条）、优先级按价值（直冲 goal 9–10 / 高价值面 7–8 / 广撒网 4–6，队列满时不派 ≤ 6）、重派查重（exhausted / blocked 先看 `get_worker_output` / `get_worker_trace`，summary 写清差异；因 model_error NUL 400 blocked 的重派写清「上次因二进制输出污染上下文，本次只做文本提取」）、批量执行（减少 LLM 往返：同质探测写进一个脚本一次跑完）、禁止二进制进上下文（抓 JS / 静态资源 / 下载类意图 summary 写清「只提取文本/摘要，不把二进制原文读进上下文；curl -o 落盘；二进制响应只记状态码/长度/类型」）；
- 浏览器只在遇到挑战时用，派单时写清「仅挑战时用浏览器；过挑战后 `state-save` 转协议直连；用完 `close`」，不为静态页 / 接口枚举 / JS bundle 下载派浏览器意图；
- 判断 goal 是否 met，调用 `prove_goal` 前核对未消费槽位；
- goal 口径按 planner 提示词第五节（唯一验收口径、凭据实测、控制证据、量化核对；goal 要求什么就以什么为最终目标，若 goal 要求根源上游 provider 密钥明文 + 调用地址则为首选 / 最终目标，平台侧管理 / 计费凭据为高价值成果与跳板、不替代最终目标，普通用户侧登录凭证不算达成，不过度理想化密钥形态）；目标以 goal 字段为准，描述里的示例 IP / 域名不是目标；
- 附件优先：任务描述末尾的【上传文件（绝对路径）】/【用户上传的附件】是用户资料，开局先用 Bash 读附件并把路径与「先 Read 附件」写进第一个意图 summary；模板描述只留精简满血口径 + 本类站点 + 交付 + 附件指针，不含域名样式 token（种子安全），目标只在 goal；
- 覆盖矩阵的派单信号（矩阵即触发器）是给 worker 的派单信号：planner 派意图并在 summary 末尾附一行「技能提示：<目录名>」，worker 按提示/信号自加载；planner 自身只可见 `chain-synth` / `win-exec` / `scopesentry`，不可见 hunt 等技能也不尝试加载；
- 攻击升级阶梯按 `chain-synth`（入口 → 身份 → 执行/控制 → 凭据/数据），拿到 foothold 后继续升级到控制权；
- 发现 worker 卡住时，先 `get_worker_output` 看实际进度，再决定续派、换打法或收尾；
- 第四档硬化目标不是放弃档：按攻击面覆盖矩阵把能通向 goal 的高价值面都过一遍并留下具体 blocker 证据（fact）后才允许收尾，输出“打不进 + 每条路堵在哪”；不要求合成链，但要求「面已穷尽 + 证据」；「打不进」只能是穷尽后的结论。

planner 的输出不是“下一步扫什么”，而是“下一条攻击意图要拿到什么结果”。

---

## 5. 攻击工人集群（Worker Swarm）

worker 是攻击执行单元，不是聊天机器人：

- 每个 worker 领取一条 intent，独立写脚本、独立取证、独立回传；
- 技能清单来自 `Skill` 工具描述（`- 目录名: description` 即激活信号）：命中激活条件立即 `Skill({"name":"<目录名>"})` 加载并执行，不等 planner/人类点名；每个 intent 开工先加载对应技能（意图带「技能提示：」直接加载；未加载技能不得开始探测，分类 intent 除外）；第一次 shell 前加载 `win-exec`；按面按需加载、同会话不重复调用；Skill 报错按 `Available:` 重试、失败 `Read <ARTEX>/skills/<name>/SKILL.md` 兜底；不把「技能未加载 / 工具未解锁 / 技能不在列表」写成结论；
- 每个 worker 有工具预算与时间预算（单次运行预算 2400 秒 = 40 分钟，可配置；预算过半先落 fact + `[交接]`；后半段不启动长阻塞任务；收到预算耗尽提示立即写回结论与 `[交接]`）；没有新增 fact/槽位且无新可判定信息时先写中间结论或交接，不静默空转；
- 批量执行（减少 LLM 往返）：同质探测（多路径 / 多参数 / 多主机 / 多 payload / 多账号 / 多端点）写进一个 `.py` / `.ps1` 脚本一次跑完，结果落文件后一次读取/摘要；不要一条 `curl.exe` 一次 LLM 往返；每轮尽量推进一个完整验证步骤（探测 → 解析 → 落 fact）；批量脚本失败先看脚本输出定位，不要逐条重试；
- 禁止二进制进上下文（防 NUL 400）：图片 / 字体 / PDF / 压缩包 / wasm / exe·dll·so / sqlite·db / pyc / 证书 / docx·xlsx 等二进制文件与响应不读原文，用 Python 读字节只输出文本摘要（大小、magic、strings、hex 前 16–64 字节、hash）；`curl.exe` 一律 `-o file` 落盘，压缩（Content-Encoding）或非文本 Content-Type 先解压/转文本再读；批量脚本对非文本响应只记状态码/长度/类型/前 16 字节 hex，不打印 body；工具输出出现 NUL/乱码/二进制垃圾立即停止、不重试同一调用（重试还是 400），写 fact 说明「该 URL/文件返回二进制，已改用文本提取」，上下文已被污染（连续 model_error 400 NUL）尽快 record_fact + `[交接]` 收口；
- 附件读取：意图 summary / fact 里出现【上传文件（绝对路径）】/【用户上传的附件】/绝对路径时，开工第一步先 Read 该文件并把结论写进 fact；0 字节或读不到写 fact 说明，不臆造；
- 结论以 `[槽位:*]` 开头、跨意图线索写 `[交接]`（完整规则按 `chain-synth`）；
- 确认漏洞立即 `report_finding`（门槛按 `finding-gate`），不把 finding 攒到任务结束。

worker 的目标是“拿到可复现的控制权证据”，不是“把清单跑完”。

---

## 6. 攻击技能矩阵（Skills）

技能分五组共 26 个：hunt（14：idor-hunt / hidden-surface / auth-bypass / business-logic / account-register / cred-hunt / rce-hunt / ssrf-hunt / upload-hunt / inject-hunt / external-surface / web-protocol / web-search / cve-lookup）、internal（5：internal-recon / ad-attack / privesc / tunnel-pivot / internal-service）、social（2：social-recon / social-eng）、discipline（3：finding-gate / proof-first / win-exec）、synthesis（2：chain-synth / weaponize）。

- **hunt** 覆盖外网 Web/API 清单（含账号注册与邮箱验证）、外网暴露面测绘（子域/端口/TLS/接管/泄露/边界设备/版本线索）与 Web 协议层（走私/缓存/Host/CORS/WebSocket/HTTP2/OAuth/SAML）；`hidden-surface` 只做隐藏接口验证，端点采集按官方 `api-recon`。
- **hunt** 另含联网搜索与 CVE 批量查询：`web-search`（多引擎免费检索、网页正文抓取、Wayback / crt.sh / urlscan / NVD / CVE.org / EPSS / KEV）与 `cve-lookup`（域名 / URL / IP / 网段 → 解析完整 IP → InternetDB 免费匿名接口 → `vulns` CVE 列表；命中 CDN / WAF / 云负载均衡 / SaaS / 共享主机时识别边缘并以 balanced 档定位可验证源站再查源站 InternetDB；红队小白入口，可与 `web-search` 搭配）。
- **internal** 覆盖拿到内网可达点后的侦察与横向（internal-recon）、AD 域渗透（ad-attack）、提权（privesc，含容器/K8s/云 IAM）、隧道/代理/端口转发（tunnel-pivot）、内网服务与中间件（internal-service）；与 ssrf-hunt / rce-hunt / cred-hunt / privesc / ad-attack / tunnel-pivot 用边界指针分工。
- **social** 组负责公开面侦察 + 维护方换位思考（social-recon）与钓鱼/冒充（social-eng），把人员与公开线索变成身份/凭据槽位；其中 social-eng 社工钓鱼类行为仅在人工授权批准后执行（任务描述 / 任务约束 / 人类提示中明确授权社工钓鱼测试或经 ARTEX 审批确认，默认视为未批准；无批准不派发也不执行相关意图），社工路线单线推进、不挤占技术面、同一卡点受阻即停手换面、不连续续派同一受阻通道，social-recon 不变。

完整技能表、正文体积、描述长度与可见性矩阵见 [catalog.md](catalog.md)。

技能只放作业规程，不放漏洞百科；模型本来就有知识，缺的是覆盖、判据与收尾。

---

## 7. 执行与证据引擎

- **浏览器**：`patchright-cli`（ARTEX 自带）驱动本机真实 Chrome；**只在遇到挑战时用（硬规则）**——只有协议直连被人机验证挑战挡住（Turnstile / CAPTCHA / 滑块 / 整页挑战盾）或页面内容必须 JS 渲染且协议拿不到时才开浏览器；纯 HTTP/API、静态页、JS bundle/sourcemap 下载、接口枚举一律 `curl.exe` / Python 直连（协议优先）；过挑战后立即 `patchright-cli state-save` 导出登录态转协议直连，用完立即 `patchright-cli close`，不常驻，同一 worker 同时只开 1 个浏览器会话、不跨 intent 常驻，避免内存/CPU 叠满；工具名先从 `<available-deferred-tools>` 或 `SearchExtraTools` 确认，再 `ExecuteExtraTool({"tool_name":"mcp__patchright-cli__<名>","params":{...}})`（`params` 对象）；MCP 失败降级 CLI 或写 `[交接]` 换路线。完整用法按该技能。
- **协议**：`curl.exe` / Python（requests / httpx / curl_cffi）带 `patchright-cli state-save` 导出的 Cookie/Authorization 直连源站，适合批量 API 复放。
- **Shell**：Windows PowerShell 5.1+；完整规则按 `win-exec` 技能；复杂命令先落 `.py` / `.ps1` 并语法检查，UTF-8 / 禁 `>` / `.ps1` BOM / 禁 `&&` / `curl.exe`；每次 Bash 是新 PowerShell 进程（编码设置不跨调用，中文输出命令内联 `chcp 65001` + `OutputEncoding` 或走 `.py` / `run.py`）；禁长内联 `python -X utf8 -c` / heredoc / `>` 写文本；克隆前查仓库大小与文件清单，模型权重 / 二进制不下载不扫描，必须克隆用 `GIT_LFS_SKIP_SMUDGE=1 git clone --filter=blob:none --depth 1`，用完删除。
- **联网搜索 / CVE 查询**：`web-search`（`websearch.py`，stdlib only：多引擎检索 / fetch / links / wayback / crt / urlscan / nvd / cve / kev）与 `cve-lookup`（`cve_lookup.py`，stdlib only：目标解析 → InternetDB → `vulns`；CDN/WAF/SaaS 边缘识别 + `--origin-mode off|balanced|deep` 源站定位（被动源 + 小字典子域 + DNS 记录 + Host/SNI 校验，不端口扫描）→ 源站 InternetDB；`--enrich` 补 EPSS / KEV）；免费匿名接口，结果落文件再摘要。单上下文直接对话（auto / pentest / mainagent）由 agent 自己按 `prompts/skills-mcp.md` 第八节直接调用脚本，不等 planner/worker。
- **流量**：XHR / WS / 请求响应留痕；finding 必须绑定 baseline 与 proof 两条流量，或可复现的命令输出。
- **证据仓**：截图、HTML、JSON、脚本、日志；证据保留原文，凭据可直接引用。

执行层的原则：**先证明，再扩大**——有证据的入口优先往深打穿，再把已验证的打法铺到更多资产。

---

## 8. 战果裁决（Finding Gate）

确认漏洞前必须过三问：

1. **现在能打出来吗？** 不是“理论上存在”，是本次真实触发。
2. **影响成立吗？** 能读到 / 改到 / 控制到本不该访问的资源。
3. **能证明吗？** baseline + proof 成对，或可复现的命令输出。

三问全过 → 立即 `report_finding`；任何一问“不能” → KILL / CHAIN-REQUIRED / DOWNGRADE，不许“看起来像”。完整三问、四选一裁决、C/W 证据分级、控制权证据与报告排序去重见 `skills/discipline/finding-gate/SKILL.md`。

严重级别按影响定，不按漏洞名定：读他人数据、越权写、未付费获得付费能力、拿到服务端密钥，都是高价值战果。

---

## 9. 度量：TTW-C 与 ACD

- **TTW-C（Time-to-Weaponized-Control）**：从任务开始到产出“可证明控制权”的证据。默认目标，强调攻击结果，不是扫描覆盖率。
- **TTW（Time-to-Weaponization）**：交付模式指标，TTFF → TTV → TTP。
- **ACD（Attack-Chain Depth）**：跨身份 / 跨面 / 跨资产，至少满足其一才算有深度；配套看合成率。

定义、口径与测量 SQL 见 [armament-model.md](armament-model.md)。

---

## 10. 作业风险与对策

| 风险 | 表现 | 内核对策 |
| --- | --- | --- |
| 扫描器化 | 只跑清单，不形成攻击链 | 按攻击价值排序；ACD / 合成率考核 |
| 证据缺失 | “可能存在”直接报 finding | Finding Gate 三问；baseline + proof |
| 脚本冲突 | 多 worker 共用一个脚本 / 端口 | 独立脚本、独立临时目录、端口分配 |
| 提前收尾 | 有未消费槽位却结束 / 第四档未穷尽就收尾 | 未消费槽位不得收尾；第四档须按覆盖矩阵留下 blocker 证据（面已穷尽 + 证据）才可收尾 |
| 队列积压 / 过期意图 | planner 批量预派，意图排队 1 小时以上、高价值线索排在低优先级后面、重复重派 | 在途上限（open + running ≤ worker 并发数 + 2，达到上限不 add_intent，不降低并行度）+ 补位派单 + 单意图单闭环（按 2400 秒预算设计，通常 20–35 分钟）+ 优先级按价值（9–10 / 7–8 / 4–6）+ 重派查重 |
| LLM 往返过多 | 一条 curl 一次 LLM 往返（任务 #4 约 105 次/意图 × 14.85 秒 ≈ 26 分钟纯延迟） | 批量执行（减少 LLM 往返）：同质探测写进一个脚本一次跑完，结果落文件后一次读取/摘要；每轮推进一个完整验证步骤 |
| 浏览器常驻叠满内存/CPU | 为静态页 / 接口枚举 / JS bundle 下载开浏览器，会话跨 intent 常驻 | 浏览器只在遇到挑战时用（挑战挡住 / 必须 JS 渲染才开）；过挑战后 state-save 转协议直连；用完 close；同一 worker 同时只开 1 个会话、不跨 intent 常驻 |
| 二进制进上下文（NUL 400） | 工具输出把二进制字节（NUL）带进下一次 LLM 请求，TokenRouter 返回 400，会话连续 400 后 blocked（任务 #4 intent #205、任务 #5 intent #264） | 禁止二进制进上下文：二进制文件/响应不读原文、Python 读字节只输出文本摘要、`curl.exe` 一律 `-o` 落盘、压缩/非文本响应只记状态码/长度/类型/前 16 字节 hex、NUL/乱码立即停止且不重试同一调用、写 fact 换文本提取、上下文已被污染尽快 record_fact + `[交接]` 收口 |
| 环境漂移 | 提示词与工具描述的 shell 口径不一致 | 统一 shell 描述；技能与提示词同源 |

---

## 11. 一句话

**ARTEX 攻击型武装 = 攻击规划 + 利用执行 + 证据裁决 + 链合成 + 武器化交付。**

它要交付的不是“扫到了什么”，而是“怎么打进去、怎么证明、怎么复现、怎么修”。
