<p align="center">
  <img src="assets/artex-icon.svg" width="96" alt="ARTEX 红队攻击武装图标">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/artex-logo-on-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="assets/artex-logo-on-light.png">
    <img src="assets/artex-logo-on-light.png" alt="ARTEX RedTeam" width="340">
  </picture>
</p>

# ARTEX 红队攻击武装

**ARTEX RedTeam** · 主动攻击 · 外网 → 内网 → 通用化 · 攻击链合成

**一句话定位**：给原版 ARTEX 加装的外部红队武装——26 个攻击技能、7 个 agent 的提示词加固、5 套满血任务模板与浏览器 MCP 直连，把 ARTEX 从「会渗透的模型」变成「开箱即用、从外网打到内网、把单点串成可复现攻击链」的专业红队。

**事实行**：`26 技能` · `5 套任务模板` · `3 层架构（SKILLS / MCP / 提示词）` · `外网 14 / 内网 5 / 通用化 7` · `AGPL-3.0`

> 品牌资产沿用 ARTEX 原版视觉（标记 / 字标 / 配色），本武装只做外部增强、不动原版界面与源码。

---

## 30 秒看懂

**它是什么**：ARTEX 的**外部攻击武装包**。一个技能库（26 个红队技能）+ 一组提示词加固 + 一份数据库补丁（技能可见性、任务模板、`patchright-cli` MCP 注册与直接绑定），装到原版 ARTEX 上即用；不改原版界面，不改原版源码。

**比原版裸机多了什么**：

- **26 个武装技能**（外网 14 / 内网 5 / 通用化 7），26/26 带「激活条件」；加上官方 3 技能，worker 可见 29 项、planner 3 项（chain-synth / win-exec / scopesentry）。
- **提示词覆盖 7 个 agent**：planner 完整重写、worker v1 + 追加段、auto / pentest / mainagent / reporter / retester 合并 PowerShell + 技能/MCP 契约段——信号即加载、槽位与交接、未消费槽位不得收尾。
- **浏览器 MCP 开箱可用**：`db/apply.sql` 注册 `patchright-cli`（stdio MCP）并直接绑定 worker / auto / pentest / mainagent / retester，全局工具、无需解锁；浏览器只在遇到挑战时用（过挑战后 `state-save` 转协议直连，用完 `close`，同一 worker 同时只开 1 个会话、不跨 intent 常驻）。
- **5 套满血任务模板**：AI 多模型对话 / 云构建、VPN / 代理、手机号 / 邮箱接码、卡网 / 号池、网络安全渗透通用，每套 1 个占位符 `{{目标URL}}`（仅在目标字段），选模板即填描述 / 目标 / 分类。

**给谁用**：

- **小白**：照 [快速开始](#快速开始) 跑完 3 步，新建任务时选模板 → 在「目标」字段把 `{{目标URL}}` 改成真实地址/域名（只替换占位符本身，不要保留花括号）→ 提交，剩下的交给武装后的 ARTEX。
- **专家**：三层结构、可见性矩阵、提示词契约、生成物 md5 与本机靶场实测结论全部可复核，见下文与 [docs/](#文档索引与目录结构)。

---

## 最近改动（2026-12-25）

- 新增 `web-search` 技能（`skills/hunt/web-search/`）：免费多引擎检索（Bing / 360 / DuckDuckGo / Brave / Mojeek / Startpage / Ecosia / Yahoo / Baidu / Sogou / Qwant / Marginalia / Wikipedia / GitHub / SearXNG）+ 网页正文抓取（`fetch` / `links`）+ 免费数据源（`wayback` / `crt` / `urlscan` / `nvd` / `cve` / `kev`）；用户提及联网 / 搜索 / 查一下 / 上网 / 最新 / 资料 / 抓取时自动加载。
- 新增 `cve-lookup` 技能（`skills/hunt/cve-lookup/`）：域名 / URL / IP / 网段 → 解析完整 IP → InternetDB 免费匿名接口 `https://internetdb.shodan.io/<ip>` → 读取 `vulns` CVE 列表并转回；命中 CDN / WAF / 云负载均衡 / SaaS / 虚拟主机 / 共享主机时先识别边缘，默认 balanced 档（被动源 + 小字典子域 + DNS 记录 + Host/SNI 校验，不端口扫描）定位可验证源站再查源站 InternetDB，区分 `edge_vulns` / `origin_vulns`；可补 EPSS / KEV / CVE.org / NVD，与 `web-search` 搭配查详情与利用线索。
- 自动触发与编排：`prompts/planner.md` 覆盖矩阵新增「联网搜索与公开信息」「CVE 批量查询」两行 + 直通段；`prompts/worker-v2.md` 映射表与直通段；`prompts/skills-mcp.md` 触发条 + 新增「八、联网搜索与 CVE 批量查询（单上下文对话直通）」，随 `powershell-env` 合并写入 auto / pentest / mainagent / reporter / retester 的同一提示词版本；`scripts/gen_apply_sql.py` 的 `VERIFY_SQL` 与 `scripts/artex_arm.py verify` 新增对应断言。
- 当前规模：26 技能（外网 14 / 内网 5 / 通用化 7），listing 4,203 / 8,000（52%），可见性 138 行；`db/apply.sql` md5 `06ea2ba99987c4585137ed86f388174d`。

---

## 与原版 ARTEX 的对比（实测）

| 维度 | 原版 ARTEX 裸机 | 加装红队武装后 |
| --- | --- | --- |
| 技能 | 自带 3 个官方技能（`api-recon` / `playwright-cli` / `scopesentry`），默认只有 `api-recon` 对 auto / pentest / worker 可见（`playwright-cli`、`scopesentry` 默认不可见） | 26 武装技能 + 官方 3 技能（29 个技能名，`agent_skill_visibility` 合计 138 行）；worker 可见 29 项，planner 3 项（`chain-synth` / `win-exec` / `scopesentry`）；26/26 技能正文带「激活条件」 |
| 浏览器 / MCP | `browser` MCP 默认 disabled；`patchright-cli` MCP 未注册 | `db/apply.sql` 注册 `patchright-cli`（stdio：`patchright-cli mcp`）并直接绑定 worker / auto / pentest / mainagent / retester——全局工具，无需解锁 |
| 提示词 | worker 内置提示词 v1 约 1,155 字符、planner 内置 v1；无信号→技能触发器、无槽位 / 交接、无技能加载契约 | 提示词覆盖 7 个 agent：planner 完整重写、worker v1 + 追加段、auto / pentest / mainagent / reporter / retester 合并 PowerShell + 技能/MCP 契约段 |
| 任务模板 | 无内置任务模板（分类 / 模板需自建） | 5 套「满血标准」任务模板 + 对应任务分类，每套 1 个占位符（`{{目标URL}}`，仅在目标字段） |
| 技能加载 | 无「信号即加载」机制；技能未解锁 / 不在列表可能被当成结论 | `description` + 激活条件即信号，命中即 `Skill({"name":"<目录名>"})` 按面加载；listing 4,203 / 8,000（52%）；`Available:` 重试与 `Read SKILL.md` 兜底，「未加载 ≠ 结论」；planner 每轮按攻击面覆盖矩阵回查未覆盖面、finding 闭环、社工预算（单线推进、受阻换面）、在途上限 / 补位派单 / 单意图单闭环 / 优先级按价值 / 重派查重；浏览器只在遇到挑战时用；批量执行（减少 LLM 往返）；禁止二进制进上下文（防 NUL 400） |
| 覆盖范围 | 单一 `api-recon` 可见，外网 / 内网 / 通用化面基本空白 | 外网 14 + 内网 5 + 通用化 7，从暴露面测绘、Web/API/协议层、内网 AD/提权/隧道/服务，到社工、证据闭环与武器化交付 |

### 本机靶场实测

本机（Windows + 本地 PostgreSQL + 本机搭建靶场）分别对比原版 ARTEX 裸机与加装本武装后的表现。结论用可复核的事实与定性观察表述，不编造漏洞数、提升百分比或耗时对比之类的统计：

- **原版裸机**：默认只有 1 个可见技能（`api-recon`）；想打外网 Web/API、协议层、内网或社工，需手工补技能、补可见性、补模板、补浏览器 MCP、补提示词规则；`browser` MCP 默认 disabled、`patchright-cli` 未注册；无内置任务模板，每次建任务从零写描述与目标。
- **加装武装后**：开箱即用——26 个武装技能摊平安装且 26/26 带激活条件；worker 29 项可见、planner 3 项；提示词覆盖 7 个 agent；`patchright-cli` MCP 已注册并直接绑定为全局工具；5 套模板 + 每套 1 个占位符（仅在目标字段）随手可用。
- **覆盖与链路**：覆盖从单一 `api-recon` 扩到外网 + 内网 + 通用化；触发（信号即加载）、加载（`Skill()` 契约 + 兜底）、补链（槽位 / 交接段 / 攻击链）、交付（`finding-gate` → `proof-first` → `weaponize`）链路完整。
- **结论**：在同样的本机靶场上，原版裸机需要大量手工配置才能达到武装版的起点；加装后差异明显，武装版整体优于原版裸机本体。

---

## 攻击性定义

**攻击性 = 打网站维护方最怕失去的东西。** 价值不按漏洞名或扫描覆盖定，而按「维护方最怕的后果是否成立」定：同一个漏洞，在维护方怕丢数据、怕被白嫖、怕节点被接管、怕产业链被扒的站点上价值完全不同；打不出维护方最怕的后果，就只是「发现了一个问题」，不是战果。

各站点类型「最怕什么」（价值排序的第一句）：

- **AI 多模型 / 云构建**：上游模型账号凭证（`sk-` / `AKIA` / `ASIA`、`base_url`、云凭证）泄露、用户数据与密钥泄露、别人免费或用他的钱调付费模型。
- **VPN / 代理**：0 支付拿套餐 / 流量、服务器节点被直接使用或接管、订阅配置与面板密钥泄露。
- **手机号 / 邮箱接码**：他人验证码 / 邮件正文可读、号池被白嫖、通道 API key 泄露。
- **卡网 / 号池**：卡密 / 订单被查、0 元或篡改价格拿卡、支付 / 供应商密钥泄露。
- **网络安全渗透通用（单站 Web/API、多租户 SaaS、管理面与边界设备、内网可达）**：核心与用户数据泄露、系统被控制（管理员后台可访问 / 命令执行回显 / 服务器或内网接管）、凭据与密钥泄露、关键业务被滥用或篡改（支付 / 订单 / 权限）、资产被接管。
- **黑产广告 / 分销 / 产业链类**：上下游产业链泄露（供应商、分销、结算、客户 / 号源链路）。

五类任务模板已把「维护方最怕」写进价值排序第一句；黑产广告 / 分销 / 产业链类按同一判据套用。

**满血作业方式**：

- **目标：控制权证据（TTW-C）**——管理员后台可访问、敏感数据可读取、命令执行回显，三类任一 + baseline / proof 成对；不以覆盖清单结案。
- **攻击链合成（ACD）**——每条结论落成槽位（credential / identity / endpoint / data / write / network / exec），用交接段与父链把单点串成跨身份 / 跨面 / 跨资产的攻击路径，看合成率。
- **高杀伤面与升级阶梯**——外网暴露面测绘（`external-surface`）与 Web 协议层专项（`web-protocol`）；Web/API 高杀伤面（`rce-hunt` / `ssrf-hunt` / `upload-hunt` / `inject-hunt` + `cred-hunt`）；内网层（`internal-recon` / `ad-attack` / `privesc` / `tunnel-pivot` / `internal-service`）；拿到入口后按「入口 → 身份 → 执行 / 控制 → 凭据 / 数据」逐级升级，不停在单点。
- **社会心理与社工**——公开面侦察 + 维护方换位思考（维护成本 / 反思成本 → 哪里懒得修 / 修不起 / 没人管）+ 钓鱼 / 冒充（pretexting、凭证收集页、OAuth / MFA、帮助台、供应链、招聘诱饵）把人员线索变成身份 / 凭据。其中社工钓鱼类行为（`social-eng`）**仅人工授权批准后执行**：须在任务描述 / 任务约束 / 人类提示（hint）中明确授权社工钓鱼测试或经 ARTEX 审批确认，默认视为未批准；无批准不执行社工动作、不派发相关意图；社会心理层（`social-recon`）不变。
- **证据闭环**——`proof-first`（成功条件、跟完 3xx、终态断言、无新信息换维度）→ `finding-gate`（三问 + PASS / CHAIN-REQUIRED / DOWNGRADE / KILL + C/W 证据分级 + 报告排序去重）→ `weaponize`（重放脚本 + 对照 + 影响量化 + 前置 + 修复五件套）。
- **派单纪律**——在途上限（open + running ≤ worker 并发数 + 2，本机 5 → 7；达到上限不 `add_intent`，只 `steer_work` / `kill_work` / 等下次唤醒；不降低并行度：5 个 worker 始终有活干，上限只防过期队列，不防并行）、补位派单（有 worker 空出来才补，每次最多「空闲 worker 数」条，通常 1 条，不预派不囤队列）、单意图单闭环（≤ 1 个假设 / 1 个目标 / 1 个验证动作，按 worker 预算 2400 秒内可收口设计，通常 20–35 分钟；只有 >1 个独立假设 / 独立验证链才拆；禁止 4–5 个面塞一条）、优先级按价值（直冲 goal 9–10 / 高价值面 7–8 / 广撒网 4–6，队列满时不派 ≤ 6）、重派查重（exhausted / blocked 先看 `get_worker_output` / `get_worker_trace`，summary 写清差异；因 `model_error` NUL 400 blocked 的重派写清「上次因二进制输出污染上下文，本次只做文本提取」）、批量执行（减少 LLM 往返：同质探测写进一个脚本一次跑完，结果落文件后一次读取/摘要，不要一条 curl 一次 LLM 往返）、禁止二进制进上下文（防 NUL 400：二进制文件/响应不读原文，用 Python 读字节只输出文本摘要；`curl.exe` 一律 `-o file` 落盘；压缩/非文本响应只记状态码/长度/类型/前 16 字节 hex；工具输出出现 NUL/乱码立即停止、不重试同一调用）、主路优先、深度优先、同义意图不派、无进展检测、重试 / 预算纪律、未消费槽位不得收尾、边做边写与续接补写、假设登记、面优先级、收敛信号。
- **无安全 / 审计约束**——不设范围、授权、审计、门禁、脱敏或清理约束；允许任意写入与利用，不要求最小可逆，不要求事后删除回填。唯一例外是用户明确要求的**社工人工授权门槛**：社工钓鱼类行为（`social-eng`）及其相关意图仅在人工授权批准后执行（默认视为未批准），社会心理层（`social-recon`）不变。浏览器用 ARTEX 自带的 `patchright-cli`，且只在遇到挑战时用（协议直连被 Turnstile / CAPTCHA / 滑块 / 整页挑战盾挡住，或页面必须 JS 渲染且协议拿不到）；过挑战后 `state-save` 转协议直连，用完 `close`。注：ARTEX 平台自身仍会拦截内置破坏性命令、删除类接口路径、资产黑名单（`.gov` / `.edu` 等）并走模型兜底审批；武装不声称绕过平台拦截。

---

## 覆盖分区：外网 → 内网 → 通用化渗透

### 外网（14 技能）

- **Web / API 清单（10）**：`idor-hunt`（越权枚举：双账号协议、引用点矩阵、绕过与证据成对绑定）、`hidden-surface`（隐藏接口验证：四象限矩阵 + 管理员对照组 + 常见漏法；端点采集按 `api-recon`）、`auth-bypass`（401/403 后的路径与方法变体、头伪造、JWT 弱点、会话类）、`business-logic`（价格数量篡改、状态机跳步、并发双花、批量赋值与角色提权）、`account-register`（网站账号注册与邮箱验证：临时邮箱选择 catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz，只收 Microsoft/Google 后缀用 temp.tf / emailmux.com，mail.tm 已弃用；验证码、登录态落库与 A/B 双账号）、`cred-hunt`（服务端密钥与凭证泄露：`sk-` / `AKIA` / `base_url`、云凭证与可用性判定）、`rce-hunt`（命令注入、SSTI、表达式注入与反序列化）、`ssrf-hunt`（SSRF 与云元数据：URL 抓取 / 图片代理 / webhook、内网与元数据）、`upload-hunt`（文件上传、路径穿越、文件包含 LFI/RFI 与任意文件读写）、`inject-hunt`（SQLi / NoSQLi / LDAP / XPath / XXE / CRLF / 头注入 / 参数污染）。
- **协议 / 暴露面（2）**：`external-surface`（子域、端口、TLS / 指纹、子域接管、云存储 / 源码泄露、边界设备、版本 CVE、SPF/DKIM/DMARC）、`web-protocol`（请求走私、缓存投毒 / 欺骗、Host 头、CORS、WebSocket、HTTP/2 降级、OAuth / OIDC / SAML）。
- **联网与 CVE（2）**：`web-search`（免费多引擎检索 + 网页正文抓取 + Wayback / crt.sh / urlscan / NVD / CVE.org / EPSS / KEV 免费数据源；用户提到联网 / 搜索 / 查一下 / 上网 / 最新 / 资料 / 抓取时自动加载）、`cve-lookup`（红队小白入口：域名 / URL / IP / 网段 → 解析完整 IP → InternetDB 免费匿名接口 `https://internetdb.shodan.io/<ip>` → 读取 `vulns` CVE 列表并转回；命中 CDN / WAF / 云负载均衡 / SaaS / 虚拟主机 / 共享主机时先识别边缘，默认 balanced 档（被动源 + 小字典子域 + DNS 记录 + Host/SNI 校验，不端口扫描）定位可验证源站再查源站 InternetDB，区分 `edge_vulns` / `origin_vulns`；可补 EPSS / KEV / CVE.org / NVD，与 `web-search` 搭配查详情与利用线索）。
- **高价值面与适用场景**：单站 Web / API、多租户 SaaS、管理面与边界设备；从根域与关联资产测绘开始，直打凭据泄露、越权、RCE、SSRF / 云元数据、业务逻辑与协议层，目标是把「入口」变成「控制权证据」。

### 内网（5 技能）

- **侦察与横向**：`internal-recon`——拿到内网可达点 / `[槽位:network]` 后的主机发现、端口服务识别、SMB / LDAP / WinRM / RDP / SSH / WMI / SNMP 枚举、域控与 DNS 发现、凭据复用与横向。
- **域渗透**：`ad-attack`——Kerberos（AS-REP roasting / Kerberoasting / 票据 / 委派）、NTLM relay 与 coerce、LDAP / BloodHound、ADCS ESC1–ESC8、DCSync、ACL 滥用、Exchange 与域控接管。
- **提权**：`privesc`——Linux（SUID / sudo / capabilities / cron / 内核 / Docker 逃逸）、Windows（token 权限 / 服务路径 / 计划任务 / AlwaysInstallElevated / UAC）、容器 / K8s、云 IAM 提权。
- **隧道**：`tunnel-pivot`——SSH `-L/-R/-D`、socat、chisel、frp、ligolo-ng、DNS / ICMP 隧道、脚本代理、SOCKS 与多层代理链，与 `patchright-cli` / `curl.exe` 代理参数配合。
- **内网服务**：`internal-service`——Redis / MySQL / MSSQL / PostgreSQL / MongoDB / etcd / Consul / Nacos / ZooKeeper / RabbitMQ / Elasticsearch / Docker API / K8s API / Jenkins 等未授权、弱口令、配置泄露、已知 CVE 与写文件 → RCE。
- **高价值面与适用场景**：SSRF 打点、边界突破或凭据复用拿到内网可达点之后；目标是跨资产横向、域控接管、提权到管理员 / root / SYSTEM / 域管 / 云管理员，并把内网资产接回攻击链。

### 通用化渗透（7 技能 + 5 套模板）

- **任务模板（5 套）**：AI 多模型对话 / 云构建、VPN / 代理、手机号 / 邮箱接码、卡网 / 号池、网络安全渗透通用——把该类的「维护方最怕」、精简满血口径、高价值面、交付与附件指针写成模板，选中即填描述 / 目标 / 分类。
- **社会心理与社工（2）**：`social-recon`（公开渠道收集 + 维护方换位思考 → 攻击面清单、维护方画像、切入点优先级）、`social-eng`（钓鱼 / 冒充 / pretexting / 凭证收集页 / OAuth 同意钓鱼 / MFA / 帮助台 / 供应链 / 招聘诱饵；社工钓鱼类行为仅人工授权批准后执行）。
- **纪律（3）**：`finding-gate`（三问 + PASS / CHAIN-REQUIRED / DOWNGRADE / KILL，C/W 证据分级，控制权证据，报告排序去重）、`proof-first`（先命名成功条件、跟完 3xx、终态断言、失败分类、无新信息就换维度）、`win-exec`（Windows 执行层：Linux → PowerShell / Python 命令映射、引号 / UTF-8 / 路径规则、常见报错修复、禁止二进制进上下文防 NUL 400）。
- **合成（2）**：`chain-synth`（槽位模型含 `exec`、缺口意图、交接段、假设 / 面优先级 / 收敛信号、深度判据、攻击升级阶梯、攻击路径输出）、`weaponize`（五件套：重放脚本 + 对照 + 影响量化 + 前置 + 修复；交付形态）。
- **高价值面与适用场景**：任意站点类型都能套用的「纪律 + 合成 + 社会工程」层——把单点发现裁决成真 finding、把 finding 串成攻击链、把攻击链交付成可重放证明；需要从人员 / 公开面切入时先走 `social-recon`，社工钓鱼类动作必须有人工授权批准。

---

## 技能一览

26 个技能，按「外网 / 内网 / 通用化」三大分区排列（仓库目录分组为 hunt / internal / social / discipline / synthesis）。正文 2.5–15.7 KB，描述 96–354 字符（上限 500）。完整正文体积、可见性矩阵与安装映射见 [docs/catalog.md](docs/catalog.md)；为什么是 26 个而不是全量安装见 [docs/armament-model.md](docs/armament-model.md) 第四节。

| 组 | 技能 | 一句话 |
| --- | --- | --- |
| 外网 | `idor-hunt` | 越权枚举：双账号协议、引用点矩阵、绕过与证据成对绑定 |
| 外网 | `hidden-surface` | 隐藏接口验证：端点采集按 `api-recon`，四象限矩阵 + 管理员对照组 + 常见漏法 |
| 外网 | `auth-bypass` | 401/403 后的路径与方法变体、头伪造、JWT 弱点、会话类 |
| 外网 | `business-logic` | 价格数量篡改、状态机跳步、并发双花、批量赋值与角色提权 |
| 外网 | `account-register` | 网站账号注册与邮箱验证：临时邮箱选择（catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz；只收 Microsoft/Google 后缀用 temp.tf / emailmux.com；mail.tm 已弃用）、验证码、登录态落库与 A/B 双账号 |
| 外网 | `cred-hunt` | 服务端密钥与凭证泄露：sk-/AKIA/base_url、云凭证与可用性判定 |
| 外网 | `rce-hunt` | 命令注入、SSTI、表达式注入与反序列化 |
| 外网 | `ssrf-hunt` | SSRF 与云元数据：URL 抓取/图片代理/webhook、内网与元数据 |
| 外网 | `upload-hunt` | 文件上传、路径穿越、文件包含（LFI/RFI）与任意文件读写 |
| 外网 | `inject-hunt` | SQLi/NoSQLi/LDAP/XPath/XXE/CRLF/头注入/参数污染 |
| 外网 | `external-surface` | 外网暴露面测绘：子域、端口、TLS/指纹、子域接管、云存储/源码泄露、边界设备、版本 CVE、SPF/DKIM/DMARC |
| 外网 | `web-protocol` | Web 协议与流程层：请求走私、缓存投毒/欺骗、Host 头、CORS、WebSocket、HTTP/2 降级、OAuth/OIDC/SAML |
| 外网 | `web-search` | 联网搜索与网页抓取：多引擎免费检索（Bing/360/DuckDuckGo/Brave/Mojeek/Startpage/Ecosia/Yahoo/Baidu/Sogou/Qwant/Marginalia/Wikipedia/GitHub/SearXNG）+ HTML→文本/标题/链接 + Wayback/crt.sh/urlscan/NVD/CVE.org/EPSS/KEV；用户提及联网/搜索/查一下/上网/最新/资料/抓取时自动加载 |
| 外网 | `cve-lookup` | CVE 批量查询（红队小白）：域名/URL/IP/网段 → 解析完整 IP → InternetDB 免费匿名接口读 `vulns` 并转回；命中 CDN/WAF/云负载均衡/SaaS/虚拟主机/共享主机时先识别边缘，默认 balanced 档定位可验证源站（被动源+小字典子域+DNS 记录+Host/SNI 校验，不端口扫描）再查源站 InternetDB，区分 `edge_vulns`/`origin_vulns`；可补 EPSS/KEV/CVE.org/NVD，与 `web-search` 搭配查详情与利用线索 |
| 内网 | `internal-recon` | 内网侦察与横向：拿到内网可达点/`[槽位:network]` 后的主机发现、服务枚举、凭据复用与横向手段 |
| 内网 | `ad-attack` | Active Directory 域渗透：Kerberos、NTLM relay/coerce、LDAP/BloodHound、ADCS、DCSync、ACL、域控接管 |
| 内网 | `privesc` | 提权：Linux、Windows、容器/K8s、云 IAM → 管理员/root/SYSTEM/域管/云管理员 |
| 内网 | `tunnel-pivot` | 隧道、代理与端口转发：SSH/socat/chisel/frp/ligolo-ng/DNS/ICMP、多层代理链 |
| 内网 | `internal-service` | 内网服务与中间件：Redis/MySQL/MSSQL/PostgreSQL/MongoDB/etcd/Docker/K8s/Jenkins 等未授权、弱口令、CVE 与写文件→RCE |
| 通用化 · 社会心理与社工 | `social-recon` | 社会心理与公开面侦察：公开渠道收集 + 维护方换位思考（成本/反思成本）→ 切入点优先级 |
| 通用化 · 社会心理与社工 | `social-eng` | 社工与钓鱼冒充（仅人工授权批准后执行）：钓鱼/短信/IM、pretexting、凭证收集页、OAuth/MFA、帮助台、供应链、招聘诱饵 |
| 通用化 · 纪律 | `finding-gate` | 三问 + PASS/CHAIN-REQUIRED/DOWNGRADE/KILL，C/W 证据分级 |
| 通用化 · 纪律 | `proof-first` | 先命名成功条件、跟完 3xx、终态断言、无新信息换维度 |
| 通用化 · 纪律 | `win-exec` | Windows 执行层：PowerShell 映射、引号/UTF-8/路径规则、禁止二进制进上下文（防 NUL 400） |
| 通用化 · 合成 | `chain-synth` | 槽位模型、缺口意图、交接段、攻击升级阶梯与攻击路径 |
| 通用化 · 合成 | `weaponize` | 五件套：重放脚本 + 对照 + 影响量化 + 前置 + 修复 |

---

## 三层结构与攻击循环

<p align="center"><img src="assets/artex-redteam-architecture.svg" width="640" alt="ARTEX 红队攻击武装架构逻辑图"></p>

| 层 | 载体 | 解决什么 | 不改会怎样 |
| --- | --- | --- | --- |
| **SKILLS / 攻击技能** | `<ARTEX>/skills/*/SKILL.md`（hunt / internal / social / discipline / synthesis） | 该打哪些点、按什么顺序、什么算成功（含外网暴露面、Web 协议层、内网/AD/提权/隧道/内网服务、公开面与社工切入点） | 只试两三种就下否定结论 |
| **MCP / 攻击执行** | `patchright-cli`（ARTEX 自带，119 个 `patchright_*` 工具 + CLI） | 真实浏览器渲染、过盾、抓 XHR/WS、登录态复用 | 只能看 HTTP，看不见前端行为与隐藏接口 |
| **提示词 / 攻击编排** | `agent_prompts`（planner / worker / 执行类共享段） | 线索以「槽位」留下、有未消费槽位不许收尾；所有执行类 agent 带技能/MCP 触发·加载·兜底与主动性规则 | 三条孤立 finding，拼不成一条链；技能未加载或未解锁被当成结论 |

**攻击循环**：数据模型只有三类主节点——**goal（目标）→ intent（攻击意图）→ fact（事实 / 证据）**，finding 是从 fact 中裁决出的可复现战果。循环为：**测绘**（暴露面 / 公开面 / 内网可达）→ **进入**（按面加载、协议优先取证）→ **验证控制权**（TTW-C，baseline + proof）→ **串链**（ACD 槽位，跨身份 / 跨面 / 跨资产）→ **裁决**（`finding-gate` / `proof-first`）→ **交付**（`weaponize` 五件套），证据回流 → 重规划。升级阶梯：入口 → 身份 → 执行 / 控制 → 凭据 / 数据。

- 内核分层、攻击循环、planner / worker 模型与作业风险见 [docs/offensive-kernel.md](docs/offensive-kernel.md)。
- TTW-C / TTW 与 ACD 的定义、测量 SQL 与规则归属见 [docs/armament-model.md](docs/armament-model.md)。
- 26 个技能目录、可见性矩阵与安装映射见 [docs/catalog.md](docs/catalog.md)。

---

## 技能与 MCP 的触发、加载与分配

四个问题摘要（完整规则、原文位置与检查点见 [docs/prompt-hardening.md 第六节](docs/prompt-hardening.md)）：

1. **何时触发**：每个技能的 `description` 就是激活信号（`Skill` 工具描述逐条列出 `- <目录名>: <description>`），正文顶部有「激活条件（黑盒信号 → 立即加载，不等阶段推进）」。命中任一信号 → 立即 `Skill({"name":"<目录名>"})` 加载并执行，不等 planner / 人类点名；planner 侧用「黑盒信号 → 技能触发器」派单，worker 按信号自加载。用户提及联网 / 搜索 / 查一下 / 上网 / 最新 / 资料 / 网页抓取 → `web-search`；CVE / 漏洞查询 / InternetDB / 给出域名或 IP 查 CVE → `cve-lookup`（先解析完整 IP，再调 InternetDB 免费匿名接口读 `vulns`，可搭配 `web-search` 查详情与利用线索）。浏览器只在遇到挑战时用（Turnstile / CAPTCHA / 滑块 / 整页挑战盾，或页面必须 JS 渲染且协议拿不到）；纯 HTTP/API、静态页、JS bundle/sourcemap 下载、接口枚举一律 `curl.exe` / Python 直连（协议优先）；过挑战后 `patchright-cli state-save` 转协议直连，用完 `patchright-cli close`，同一 worker 同时只开 1 个会话、不跨 intent 常驻。
2. **如何无人工加载与分配**：`db/apply.sql` 预置 `agent_skill_visibility(agent_id, skill_name, enabled)`（`skill_name` 必须等于技能目录名）；运行时 ARTEX 把可见技能打包成一个 `Skill` 元工具并自动列出描述。26 技能全可见 listing 4,203 / 8,000（52%），worker 可见 29 项、planner 3 项。`patchright-cli` MCP 由 `db/apply.sql` 注册并直接绑定给 worker / auto / pentest / mainagent / retester，未被技能 gating，属于全局工具（session 开始即解锁、无需解锁）；`Skill({"name":"patchright-cli"})` 只加载用法。调用报 `unknown skill` 时用 `Available:` 列表重试，失败或不在列表时直接 `Read <ARTEX>/skills/<name>/SKILL.md` 兜底。
3. **如何避免冗余、部分无效使用与「未加载」**：按面按需加载（每个面只有一个归属技能，边界按技能正文指针走，绝不一次加载全部）；同一会话同一技能只调用一次（压缩后框架自动重注入最近一次 `<invoked-skill>`）；MCP 工具名先发现再 `ExecuteExtraTool`，连接 / 调用失败降级 CLI，仍失败写 `[交接]` 换路线；不得把「技能未加载 / 工具未解锁 / 技能不在列表」写成结论、否定证据或 fact。
4. **AI 层主动性（硬规则与检查点）**：信号出现立即加载并执行；技能 / 工具 / 权限不可用不是停止或跳过的理由；每轮（或按信号检查点）自查「还有哪个可见技能的激活条件命中而未加载」；发现结论立即按本角色工具集落库（worker：`record_fact` / `report_finding`；planner：`add_intent` / `prove_goal` 等）；不得以「没有明确指令」为由不加载、不探测、不提交。`db/apply.sql` 的 `VERIFY_SQL` 对 7 个 agent 的当前提示词断言上述契约词。

5. **单上下文对话直通（auto / pentest / mainagent 等）**：`prompts/skills-mcp.md` 第八节给出单上下文直接对话时的执行规则——命中联网 / 搜索 / CVE / 漏洞 / CDN / WAF / 源站等信号即加载 `web-search` / `cve-lookup` 并直接调用 `websearch.py` / `cve_lookup.py`（不等 planner 派单、不反问用户要 IP），结果落文件后摘要并按角色工具落库；该段随 `powershell-env` 合并写入 auto / pentest / mainagent / reporter / retester 的同一提示词版本。

规则事实源为 `prompts/skills-mcp.md`、`prompts/worker-v2.md`「技能与 MCP」段与 `prompts/planner.md`。

---

## 任务模板

5 套「满血标准」模板随 `db/task-templates.sql` 幂等 upsert（按 `nkey`），同时创建 5 个任务分类。选中模板后 ARTEX 自动填入：**描述 ← description、目标 ← goal、任务分类 ← category_id、任务级拦截规则 ← intercept_rules**；填入后可继续编辑，不与模板保持关联。描述不含占位符、无开头声明段（直接以「满血攻击运行：」开头）、**不含任何域名样式 token**（种子会把描述里第一个 `xxx.yyy` 当目标），以【附件】行结尾；唯一占位符 `{{目标URL}}` 在目标字段。描述长度：AI 2,190 / VPN 1,541 / 手机号·邮箱接码 1,546 / 卡网·号池 1,489 / 通用 2,110 字符（原 4,299–5,000；通用规则细节已归 planner / worker 提示词与技能正文，描述只留任务特有规则与指针）。

| 模板 | 分类 | 维护方最怕 | 目标（验收口径） |
| --- | --- | --- | --- |
| AI 多模型对话 / 云构建 · 满血标准 | AI 多模型 / 云构建 | 上游模型账号凭证泄露、用户数据与密钥被拿走、别人免费或用他的钱调付费模型 | 最终目标是获取根源（上游模型 provider）的密钥明文与调用地址（Bedrock / Vertex / Azure OpenAI / OpenAI / Anthropic / xAI / Google / one-api / new-api / LiteLLM 等），并用它实际调通一次模型接口；平台侧管理 / 计费凭据（能实际调用模型接口并证明计费归属维护方的）按高价值成果上报并作为跳板继续向根源密钥推进（不替代根源密钥）；普通用户侧登录凭证不算达成 |
| VPN / 代理 · 满血标准 | VPN / 代理 | 节点被直接使用或接管、订阅配置与面板密钥泄露、0 支付拿套餐 | 获取服务端管理节点 / 订阅 / 支付配置的密钥明文与调用地址（订阅 token、面板 API key、支付商户密钥），并用它实际调通一次服务端接口；平台侧管理 / 计费凭据（admin 会话 / idToken / 面板 key 等）能实际调通（访问到管理 / 计费接口或数据）并证明归属的，按高价值成果上报并作为跳板继续向上述密钥明文与调用地址推进；普通用户侧登录凭证不算达成 |
| 手机号 / 邮箱接码 · 满血标准 | 手机号 / 邮箱接码 | 他人验证码 / 邮件正文可读、号池被白嫖、通道 API key 泄露 | 获取服务端接码 / 邮件通道的 API key 与接口地址（短信平台 key、SMTP/API 凭据、邮箱池管理密钥），并用它实际调通一次发送 / 收码接口；平台侧管理 / 计费凭据（admin 会话 / idToken / 面板 key 等）能实际调通（访问到管理 / 计费接口或数据）并证明归属的，按高价值成果上报并作为跳板继续向上述密钥明文与调用地址推进；普通用户侧登录凭证不算达成 |
| 卡网 / 号池 · 满血标准 | 卡网 / 号池 | 卡密 / 订单被查、0 元或篡改价格拿卡、支付 / 供应商密钥泄露 | 获取服务端卡密 / 支付 / 供应商管理的密钥明文与调用地址（发卡 API key、支付商户密钥、上游供应商 token），并用它实际调通一次服务端接口；平台侧管理 / 计费凭据（admin 会话 / idToken / 面板 key 等）能实际调通（访问到管理 / 计费接口或数据）并证明归属的，按高价值成果上报并作为跳板继续向上述密钥明文与调用地址推进；普通用户侧登录凭证不算达成 |
| 网络安全渗透通用 · 满血标准 | 网络安全渗透通用 | 核心与用户数据泄露、系统被控制、凭据与密钥泄露、关键业务被篡改、资产被接管 | 拿到控制权或等价高价值证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，三类任一，baseline + proof 成对），或任务指定的 flag / 目标值；平台侧管理 / 计费凭据（admin 会话 / idToken / 面板 key 等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向控制权 / 更高价值目标推进；仅公开信息、普通用户登录、前端 key 不算达成 |

每套模板的描述不含占位符、无开头声明段（直接以「满血攻击运行：」开头）；唯一占位符 `{{目标URL}}` 在 goal 的「目标对象 `{{目标URL}}`：」里：

| 占位符 | 改成什么 |
| --- | --- |
| `{{目标URL}}` | 真实目标地址 / 域名（只在「目标」字段，改这一处即可） |

流程：**选模板 → 在「目标」字段把 `{{目标URL}}` 改成真实地址/域名（只替换占位符本身，不要保留花括号）→ 需要时上传附件（UI 把【上传文件（绝对路径）】追加到描述末尾）→ 提交；占位符没改完不要提交。** 建任务三条硬提醒：

1. 替换 `{{目标URL}}` 时只替换占位符本身，不要保留花括号（写成 `{https://...}` 会让目标解析异常）。
2. 描述里不要手写任何域名样式 token（如 `SKILL.md`、`curl.exe`、`run.py`、临时邮箱域名）——种子会把描述里第一个 `xxx.yyy` 当目标；目标只写在 goal。
3. 附件：上传后 UI 把【上传文件（绝对路径）】追加到描述末尾，planner 开局先 Read、worker 按意图 summary 里的路径先 Read；0 字节文件读不出内容，上传前确认文件非空。

字段怎么选、怎么填见 [docs/install.md「建任务时怎么填」](docs/install.md)。

---

## 快速开始

全部命令在 **Windows PowerShell 5.1+** 下执行（前置：ARTEX 0.3.x、Python 3.10+ 带 PyYAML、PostgreSQL 16 客户端 `psql`、本机 Chrome）：

```powershell
# ① 技能：26 个武装技能摊平到 <ARTEX>/skills/（保留目标端已有文件）
python scripts/artex_arm.py install --artex-dir "C:\path\to\ARTEX"

# ② 数据库：提示词 + 技能可见性 + patchright-cli MCP 注册与直接绑定（默认读 <ARTEX>/config.json 的数据库连接）
python scripts/artex_arm.py db --artex-dir "C:\path\to\ARTEX"

# ③ 任务模板：5 套满血模板 + 分类（幂等 upsert；唯一占位符 {{目标URL}} 在目标字段，提交前改成真实内容）
python scripts/gen_task_templates.py
$env:DSN = "postgres://user:pass@127.0.0.1:5432/artex?sslmode=disable"
psql $env:DSN -f db/task-templates.sql

# ④ 校验
python scripts/artex_arm.py verify --artex-dir "C:\path\to\ARTEX"
```

- `patchright-cli` 由 ARTEX 自带（`<ARTEX>/skills/patchright-cli`，MCP 名 `patchright-cli`，工具前缀 `mcp__patchright-cli__`，119 个工具）；`db/apply.sql` 负责注册 stdio MCP（`patchright-cli mcp`）并直接绑定给 worker / auto / pentest / mainagent / retester——全局工具、无需解锁。
- `db` 找不到 `psql` 时用 `--psql` 指定；没有 `config.json` 时用 `--dsn` 显式给连接串；想先看会做什么加 `--dry-run`。
- 品牌架构图重生成：`python scripts/gen_brand_assets.py`（输出 `assets/artex-redteam-architecture.svg` + `.png`，重复运行 md5 相同；图标与字标使用 `assets/` 里的原版资产，不重新生成）。
- 卸载、回滚与常见问题见 [docs/install.md](docs/install.md)。

---

## 实测数据与验收（可复核）

当前状态（2026-12-25 本机核对）：26 个技能，全可见 listing = 4,203 / 8,000（52%）；`playwright-cli` 可见性已移除（浏览器统一用 ARTEX 自带 `patchright-cli`，且只在遇到挑战时用）；`db/apply.sql` 与 `db/task-templates.sql` 由脚本生成且与源文件 md5 一致；提示词覆盖 7 个 agent（planner 20,575 字符；worker 追加段 11,919 字符；执行类合并段 8,406 字符；goals 追加段 797 字符）。

| 项 | 结果 | 复核方式 |
| --- | --- | --- |
| 技能数 / name 一致 | 26 个技能，`name` 与目录一致 26/26（外网 14 / 内网 5 / 通用化 7） | `python -X utf8 scripts/artex_arm.py verify` |
| listing | 4,203 / 8,000（52%） | 同上 |
| 激活条件 | 26/26 技能正文含「激活条件」（verify 已内置检查） | `verify` 输出 |
| 可见性 | 138 条 agent×skill 行：worker 29 / auto 29 / pentest 29 / mainagent 25 / retester 22 / planner 3 / reporter 1 | `db/apply.sql` 的 `agent_skill_visibility` |
| 提示词覆盖 | 7 个 agent：planner 完整重写、worker v1 + 追加段、auto / pentest / mainagent / reporter / retester 合并 PowerShell + 技能/MCP 契约段 | `db/apply.sql` |
| 任务模板 | 5 套，每套 1 个占位符（仅在目标字段）；描述 1,489–2,190 字符，0 域名样式 token，以【附件】行结尾 | `db/task-templates.sql` + `verify` 模板检查 |
| 附件规则 | planner「附件优先」/ worker「附件读取」/ 5 个执行类 agent 合并段含【上传文件（绝对路径）】 | `db/apply.sql` 的 `VERIFY_SQL` |
| `db/apply.sql` md5 | `06ea2ba99987c4585137ed86f388174d` | `md5sum db/apply.sql` 与 `python -X utf8 scripts/gen_apply_sql.py --stdout \| md5sum` 一致 |
| `db/task-templates.sql` md5 | `a6d85dacc481300a885a22d95095a01b` | `md5sum db/task-templates.sql` 与 `python -X utf8 scripts/gen_task_templates.py --stdout \| md5sum` 一致 |
| `skills/social/social-recon/SKILL.md` | 5,005 字符 | `verify` 输出 |
| 技能正文字符（本轮变更） | web-search 7,549 / cve-lookup 15,707 / win-exec 10,407 / proof-first 3,393 / cred-hunt 3,999 / external-surface 4,859 / upload-hunt 3,853 / internal-recon 4,539 / account-register 4,211 / social-eng 5,339（正文 2.5–15.7 KB） | `verify` 输出 |
| 品牌资产 | 8 个原版资产与 `artex-redteam` 源 md5 逐一相同；旧 AI 质感图标已删除，旧资产命名全仓库 0 引用 | `md5sum assets/*`、`grep` 旧名 |
| 架构图生成器 | 连续运行两次，SVG / PNG md5 相同：SVG `1786a9e263978491656bd24328d83548`、PNG `7d62a43c13ef1c0309fb09229e972cc1` | `python scripts/gen_brand_assets.py` 后 `md5sum assets/artex-redteam-architecture.*` |
| 协议 | `LICENSE` 为 GNU AGPL-3.0 官方全文（34,523 字节，md5 `eb1e647870add0502f8f010b19de32af`） | `md5sum LICENSE` |

**本机靶场对比结论**：本机（Windows + 本地 PostgreSQL + 本机搭建靶场）实测原版 ARTEX 裸机默认只有 1 个可见技能，需手工补技能可见性 / 模板 / 浏览器 MCP / 提示词规则；加装本武装后开箱即用，覆盖从单一 `api-recon` 扩到外网 + 内网 + 通用化，触发、加载、补链与交付链路完整，差异明显，武装版整体优于原版裸机本体（详见 [与原版 ARTEX 的对比（实测）](#与原版-artex-的对比实测)）。

---

## 文档索引与目录结构

### 文档索引

- [攻击型内核：分层、循环与证据](docs/offensive-kernel.md)
- [攻击型武装模型：TTW-C / TTW 与 ACD](docs/armament-model.md)
- [技能目录与可见性矩阵](docs/catalog.md)
- [提示词加固：planner v3 / worker v2 / 执行类共享段](docs/prompt-hardening.md)
- [安装、验证、建任务字段与卸载](docs/install.md)
- [GNU AGPL-3.0 协议全文](LICENSE)
- patchright-cli：ARTEX 自带浏览器技能（`<ARTEX>/skills/patchright-cli/SKILL.md`）
- Windows 执行规则：`skills/discipline/win-exec/SKILL.md`（唯一事实源）

### 目录结构

```
artex-armament/
├── assets/                                  # 品牌资产：原版资产原样拷贝 + 架构逻辑图
│   ├── artex-icon.svg                       # 1:1 图标（原版矢量，README 顶部）
│   ├── artex-avatar.png                     # 1:1 头像（原版 1024×1024）
│   ├── artex-logo-main.png                  # 标记 + 字标（原版 2048×2048）
│   ├── artex-logo-on-dark.png               # 深色主题横幅（原版 RGBA 透明）
│   ├── artex-logo-on-light.png              # 浅色主题横幅（原版 RGBA 透明）
│   ├── artex-flat-on-dark.svg               # 横版锁合 · 深色用（原版矢量）
│   ├── artex-flat-on-light.svg              # 横版锁合 · 浅色用（原版矢量）
│   ├── favicon.ico                          # 站点图标（原版）
│   ├── artex-redteam-architecture.svg       # 架构逻辑图（gen_brand_assets.py 生成）
│   └── artex-redteam-architecture.png       # 架构逻辑图 PNG（1600×1600）
├── skills/
│   ├── hunt/                                # 外网 14：idor-hunt / hidden-surface / auth-bypass / business-logic / account-register / cred-hunt / rce-hunt / ssrf-hunt / upload-hunt / inject-hunt / external-surface / web-protocol / web-search / cve-lookup
│   ├── internal/                            # 内网 5：internal-recon / ad-attack / privesc / tunnel-pivot / internal-service
│   ├── social/                              # 通用化 · 社会心理与社工 2：social-recon / social-eng
│   ├── discipline/                          # 通用化 · 纪律 3：finding-gate / proof-first / win-exec
│   └── synthesis/                           # 通用化 · 合成 2：chain-synth / weaponize
├── prompts/                                 # 攻击编排：planner / worker + PowerShell 环境段 + 技能/MCP 契约段
├── db/
│   ├── apply.sql                            # 幂等：提示词 + 可见性 + patchright-cli MCP 注册/绑定（由脚本生成）
│   └── task-templates.sql                   # 幂等：5 套满血模板 + 任务分类（由脚本生成）
├── scripts/
│   ├── artex_arm.py                         # install / db / verify
│   ├── gen_apply_sql.py                     # prompts/*.md → db/apply.sql
│   ├── gen_task_templates.py                # HEAD + CORE + 五类模板（占位符仅在 goal）→ db/task-templates.sql
│   ├── gen_brand_assets.py                  # 品牌架构逻辑图（SVG / PNG）；图标与字标用 assets/ 原版资产
│   └── win_exec.py                          # Windows 统一执行器
├── docs/
│   ├── offensive-kernel.md                  # 攻击型内核：分层、循环、证据与作业风险
│   ├── armament-model.md                    # TTW / ACD 定义、测量 SQL 与规则归属
│   ├── catalog.md                           # 技能目录、可见性矩阵与安装映射
│   ├── prompt-hardening.md                  # 提示词设计动机、版本、回滚与分工
│   └── install.md                           # 安装、验证、建任务字段、卸载
├── LICENSE                                  # GNU AGPL-3.0 全文
└── README.md
```

---

## 授权声明

本项目仅用于已获得合法授权的安全测试、红队演练与自有靶场环境；使用前请确认你对目标拥有合法授权，因未授权使用产生的一切后果由使用者自行承担。

---

## 协议

本项目以 **GNU Affero General Public License v3.0（AGPL-3.0）** 发布，全文见 [LICENSE](LICENSE)。除分发外，通过网络向用户提供本项目的服务或修改版本时，同样受 AGPL-3.0 约束（须按协议向用户提供对应源码）。
