# ARTEX 攻击型武装 · 技能目录

> 最近改动（2026-12-25）：新增 `web-search` / `cve-lookup` 两个技能（含 CDN / WAF / 云负载均衡 / SaaS / 虚拟主机 / 共享主机源站定位）；`prompts/skills-mcp.md` 新增「八、联网搜索与 CVE 批量查询（单上下文对话直通）」，同步覆盖 auto / pentest / mainagent / retester / reporter。

26 个技能，按「清单 / 内网 / 社会心理与社工 / 纪律 / 合成」分组。仓库内按目录分组只为可读性；安装时全部**摊平**到 `<ARTEX>/skills/<name>/`，因为 ARTEX 只扫描一层子目录，且用目录名匹配可见性。

## 一、技能清单

| 组 | 技能 | 正文 | 描述 | 负责 | 一句话 |
| --- | --- | --- | --- | --- | --- |
| hunt | `idor-hunt` | 5,200 | 141 | TTV | 越权枚举：双账号协议、引用点矩阵、9 类绕过、证据成对绑定 |
| hunt | `hidden-surface` | 3,284 | 121 | TTV + 深度 | 隐藏接口验证：端点采集按 `api-recon`，本技能只做「前端可见性 × 后端鉴权」四象限、管理员对照组与常见漏法；角色字段提权交 business-logic |
| hunt | `auth-bypass` | 2,996 | 116 | TTV | 401/403 后的路径与方法变体、头伪造、JWT 七弱点、会话类；Host/缓存/走私/流程层归 web-protocol |
| hunt | `business-logic` | 2,565 | 96 | TTV | 价格数量篡改、状态机跳步、并发双花、批量赋值与角色字段提权 |
| hunt | `account-register` | 4,211 | 211 | 身份入口 | 网站账号注册与邮箱验证：临时邮箱选择（catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz；只收 Microsoft/Google 后缀用 temp.tf / emailmux.com；mail.tm 已弃用）、验证码提取、登录态落库与 A/B 双账号；激活邮件迟迟不到换 tempmo / puretempmail |
| hunt | `cred-hunt` | 3,999 | 99 | 高风险 | 服务端密钥与凭证泄露：sk-/AKIA/base_url、云凭证，含最小成本验证、凭据可用性判定与计费影响证明 |
| hunt | `rce-hunt` | 5,465 | 128 | TTV→控制 | 命令注入、SSTI、表达式注入与反序列化：注入点、分隔符/编码绕过、盲注时间/带外、反序列化指纹与 gadget、命令回显取证 |
| hunt | `ssrf-hunt` | 4,475 | 104 | TTV→控制 | SSRF 与云元数据：URL 抓取/图片代理/webhook 入口、内网与 AWS/GCP/Azure/K8s 元数据、协议走私、IP 编码绕过、盲 SSRF；凭据判定交 cred-hunt |
| hunt | `upload-hunt` | 3,853 | 101 | TTV→控制 | 文件上传、路径穿越、文件包含（LFI/RFI）与任意文件读写：扩展名/MIME/魔术字节/解析漏洞/竞争上传、独立取回与执行验证、上传型序列化文件入口（反序列化归 rce-hunt） |
| hunt | `inject-hunt` | 4,784 | 96 | TTV→控制 | 注入类：SQLi/NoSQLi/LDAP/XPath/XXE/CRLF/头注入/参数污染，报错/布尔/时间/带外判定、数据提取与认证绕过 |
| hunt | `external-surface` | 4,859 | 126 | 暴露面测绘 | 外网暴露面：子域枚举（字典/证书透明/被动 DNS/JS 引用/快照/暴力）、端口与服务扫描、TLS/证书、指纹、子域接管、云存储桶/OSS、备份与源码泄露、管理面与边界设备、版本→CVE 线索、SPF/DKIM/DMARC；GitHub 仓库扫描护栏（按 win-exec 第 9 节：先查 size/tree、模型权重/二进制不下载不扫描、GIT_LFS_SKIP_SMUDGE=1 + --filter=blob:none --depth 1、用完删除） |
| hunt | `web-protocol` | 4,666 | 153 | TTV→控制 | Web 协议与流程层：HTTP 请求走私（CL.TE/TE.CL/H2.CL）、缓存投毒/欺骗、Host 头攻击、CORS 误配、WebSocket 跨站劫持、HTTP/2 降级、OAuth/OIDC/SAML 流程问题 |
| hunt | `web-search` | 7,549 | 264 | 联网检索 + 抓取 | 联网搜索与网页抓取：多引擎免费检索（Bing / 360 / DuckDuckGo / Brave / Mojeek / Startpage / Ecosia / Yahoo / Baidu / Sogou / Qwant / Marginalia / Wikipedia / GitHub / SearXNG）+ HTML→文本/标题/链接 + Wayback / crt.sh / urlscan / NVD / CVE.org / EPSS / KEV；用户提及联网 / 搜索 / 查一下 / 上网 / 最新 / 资料 / 抓取时自动加载 |
| hunt | `cve-lookup` | 15,707 | 354 | CVE 批量（InternetDB） | CVE 批量查询（红队小白）：域名 / URL / IP / 网段 → 解析完整 IP → InternetDB 免费匿名接口 `https://internetdb.shodan.io/<ip>` → 读取 `vulns` CVE 列表并转回；命中 CDN / WAF / 云负载均衡 / SaaS / 虚拟主机 / 共享主机时先识别边缘，默认 balanced 档（被动源 + 小字典子域 + DNS 记录 + Host/SNI 校验，不端口扫描）定位可验证源站再查源站 InternetDB，区分 `edge_vulns` / `origin_vulns`；可补 EPSS / KEV / CVE.org / NVD，与 `web-search` 搭配查详情与利用线索 |
| internal | `internal-recon` | 4,539 | 139 | TTV→内网 | 内网侦察与横向：拿到内网可达点/`[槽位:network]` 后的主机发现、端口服务识别、SMB/LDAP/WinRM/RDP/SSH/WMI/SNMP 枚举、域控与 DNS 发现、凭据复用与横向手段 |
| internal | `ad-attack` | 5,035 | 150 | 域→控制 | Active Directory：AS-REP roasting / Kerberoasting / 票据 / 委派、NTLM relay 与 coerce、LDAP/BloodHound、ADCS ESC1–ESC8、DCSync、ACL 滥用、Exchange 与域控接管 |
| internal | `privesc` | 5,298 | 152 | 控制 | 提权：Linux（SUID/sudo/capabilities/cron/内核/Docker 逃逸）、Windows（token 权限/服务路径/计划任务/AlwaysInstallElevated/UAC）、容器/K8s、云 IAM 提权 |
| internal | `tunnel-pivot` | 3,693 | 153 | 内网通道 | 隧道/代理/端口转发：SSH -L/-R/-D、socat、chisel、frp、ligolo-ng、DNS/ICMP 隧道、reGeorg 类脚本代理、SOCKS 与多层代理链、与 patchright-cli/curl.exe 代理参数配合 |
| internal | `internal-service` | 4,805 | 158 | TTV→控制 | 内网服务与中间件：Redis/MySQL/MSSQL/PostgreSQL/MongoDB/etcd/Consul/Nacos/Zookeeper/RabbitMQ/Elasticsearch/Docker API/K8s API/Jenkins 等未授权、弱口令、配置泄露、已知 CVE 与写文件→RCE |
| social | `social-recon` | 5,005 | 129 | 公开面 + 画像 | 公开渠道收集与抓取（dorks / 代码仓库 / 招聘 / 备案 / 证书透明 / 历史快照 / 供应链 / 人员）+ 维护方换位思考（成本与反思成本）→ 攻击面清单、维护方画像、切入点优先级 |
| social | `social-eng` | 5,339 | 131 | 身份/凭据 | 社工与钓鱼冒充（仅人工授权批准后执行）：钓鱼邮件/短信/IM、pretexting、凭证收集页、OAuth 同意钓鱼、MFA 疲劳/中间人、帮助台/密码重置、供应链/招聘诱饵、水坑/二维码/电话社工；以凭据/会话/权限到手为判据；预算与节奏（单线推进、不挤占技术面、受阻换面、不连续续派同一受阻通道） |
| discipline | `finding-gate` | 4,459 | 163 | 裁决 | 三问 + PASS/CHAIN-REQUIRED/DOWNGRADE/KILL，C/W 证据分级、控制权证据、报告排序去重 |
| discipline | `proof-first` | 3,393 | 114 | TTV→TTP | 先命名成功条件、跟完 3xx、终态断言、失败分类、无新信息就换维度 |
| discipline | `win-exec` | 10,407 | 145 | 执行 | Windows 执行层：复杂命令落 .py/.ps1 + 语法检查、每次 Bash 新 PowerShell 进程（内联 chcp 65001 + OutputEncoding 或走 .py/run.py）、UTF-8/禁 `>`/BOM、禁长内联 python -X utf8 -c / heredoc / && / > 写文本、Linux→PowerShell/Python 命令映射、引号/路径规则、常见报错修复、克隆/下载护栏（先查仓库大小、模型权重不下载、GIT_LFS_SKIP_SMUDGE=1）、批量执行（减少 LLM 往返：同质探测写进一个脚本一次跑完）、禁止二进制进上下文（防 NUL 400：二进制文件/响应不读原文、Python 读字节只输出文本摘要、curl.exe 一律 -o 落盘、压缩/非文本响应只记状态码/长度/类型/前 16 字节 hex、NUL 400 不重试） |
| synthesis | `chain-synth` | 5,071 | 140 | ACD | 槽位模型（含 exec）、缺口意图、交接段、假设/面优先级/收敛信号、深度判据、攻击升级阶梯、攻击路径输出 |
| synthesis | `weaponize` | 4,087 | 98 | TTP | 五件套：重放脚本 + 对照 + 影响量化 + 前置 + 修复；交付形态 |

正文 2.5–15.7 KB，描述 96–354 字符（上限 500）。**26 个全部可见时 listing 4,203 / 8,000 字符（52%）**，留约 1.9 倍余量（win-exec description 去掉 Git Bash 后 145 字符，listing 4,203）。任务模板描述（`db/task-templates.sql`）为 1,489–2,190 字符且 0 域名样式 token（种子安全），见 [install.md](install.md)「模板描述与种子」。

**分组说明**：`hunt` 是清单层（试什么）——Web/API 清单（idor / hidden-surface / auth / logic / account-register / cred / rce / ssrf / upload / inject）+ 外网暴露面测绘（`external-surface`：子域、端口、TLS、指纹、接管、云存储/源码泄露、边界设备、版本 CVE 线索、邮件安全）+ Web 协议与流程层专项（`web-protocol`：请求走私、缓存投毒/欺骗、Host 头、CORS、WebSocket、HTTP/2 降级、OAuth/OIDC/SAML）+ 联网搜索与 CVE 批量查询（`web-search`：多引擎检索 / 网页抓取 / Wayback / crt.sh / urlscan / NVD / CVE.org / EPSS / KEV；`cve-lookup`：域名 / URL / IP / 网段 → 解析完整 IP → InternetDB 免费匿名接口 → `vulns` CVE 列表）；`internal` 是内网层（拿到内网可达点后）——内网侦察与横向（`internal-recon`）、AD 域渗透（`ad-attack`）、提权（`privesc`，含容器/K8s/云 IAM）、隧道/代理/端口转发（`tunnel-pivot`）、内网服务与中间件（`internal-service`）；`social` 是社会心理与社工层——`social-recon` 从公开渠道收集网站背景、动向、人员与供应链线索，按维护方画像（个人 / 小团队 / 外包 / 大厂 / 黑产团伙）做成本与反思成本换位思考，排出切入点优先级；`social-eng` 在技术面受阻或需要身份/凭据时，用钓鱼 / 冒充 / pretexting / 凭证收集页 / OAuth / MFA / 帮助台 / 供应链 / 招聘诱饵等把人员线索变成凭据或会话；**社工钓鱼类行为仅人工授权批准后执行**（任务描述 / 任务约束 / 人类提示（hint）中明确授权社工钓鱼测试或经 ARTEX 审批确认，默认视为未批准；无批准不派发也不执行相关意图，只在 fact / `[交接]` 记「需要人工授权批准」），`social-recon`（公开面 / 社会心理侦察）不变。所有技能产出按 `chain-synth` 打槽位、按 `finding-gate` 裁决（公开信息与「发了邮件」本身不是 finding）。

**边界指针（避免重复）**：`ssrf-hunt`（SSRF 入口/云元数据）vs `internal-recon`（拿到内网可达后的侦察/横向）；`rce-hunt`（注入→RCE）vs `internal-service`（内网服务写文件→RCE）；`cred-hunt`（泄露凭据验证）vs `internal-recon`（凭据复用/横向）；`account-register`（注册 / 邮箱验证 / 临时邮箱）vs `cred-hunt`（凭据可用性判定）vs `social-recon`（公开面 OSINT）；`privesc`（本地/容器/云 IAM 提权）vs `ad-attack`（域内 ADCS/ACL/DCSync 等）；`tunnel-pivot`（建通道）vs `internal-recon`（通道内横向）；`hidden-surface`（隐藏接口验证）vs `api-recon`（端点采集）；`social-recon`（公开渠道 OSINT）vs `external-surface`（技术暴露面测绘，含 GitHub 仓库扫描护栏：先查 size/tree、模型权重/二进制不下载不扫描）vs `hidden-surface`/`api-recon`（前端接口）；`inject-hunt`（SQLi/NoSQLi/LDAP/XPath/XXE/CRLF/头注入）vs `web-protocol`（走私/缓存/Host/CORS/WS/H2/OAuth/SAML）；`win-exec`（Windows 执行层、克隆/下载护栏与禁止二进制进上下文防 NUL 400）vs `external-surface`（仓库内容测绘与泄露面）；`web-search`（通用联网检索 / 网页抓取 / 公开数据源）vs `cve-lookup`（目标 → 解析 IP → InternetDB → CVE 列表）vs `external-surface`（目标技术暴露面测绘）vs `social-recon`（人员 / 组织 OSINT）。

## 二、可见性矩阵（`agent_skill_visibility`）

| 技能 | planner | mainagent | worker | auto | pentest | reporter | retester |
| --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| api-recon（官方自带） | | | ✓ | ✓ | ✓ | | |
| patchright-cli（ARTEX 自带） | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| idor-hunt | | | ✓ | ✓ | ✓ | | ✓ |
| hidden-surface | | ✓ | ✓ | ✓ | ✓ | | |
| auth-bypass | | ✓ | ✓ | ✓ | ✓ | | |
| business-logic | | ✓ | ✓ | ✓ | ✓ | | |
| account-register | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| cred-hunt | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| rce-hunt | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| ssrf-hunt | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| upload-hunt | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| inject-hunt | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| external-surface | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| web-protocol | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| web-search | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| cve-lookup | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| internal-recon | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| ad-attack | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| privesc | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| tunnel-pivot | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| internal-service | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| social-recon | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| social-eng | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| finding-gate | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| proof-first | | | ✓ | ✓ | ✓ | | ✓ |
| win-exec | ✓ | ✓ | ✓ | ✓ | ✓ | | |
| chain-synth | ✓ | ✓ | ✓ | ✓ | ✓ | | |
| weaponize | | | ✓ | ✓ | ✓ | ✓ | ✓ |
| scopesentry（原版自带，主动增强） | ✓ | ✓ | ✓ | ✓ | ✓ | | |

设计依据：

- **planner** 拿 `win-exec` 与 `chain-synth`——它要判收尾、给 Windows 命令定调，不需要漏洞清单
- **worker** 技能全集可见、按面加载：官方 `api-recon` + `patchright-cli`、hunt 清单层（`idor-hunt`、`hidden-surface`、`auth-bypass`、`business-logic`、`account-register`、`cred-hunt`、`rce-hunt`、`ssrf-hunt`、`upload-hunt`、`inject-hunt`、`external-surface`、`web-protocol`）、internal 内网层（`internal-recon`、`ad-attack`、`privesc`、`tunnel-pivot`、`internal-service`）、`social-recon`、`social-eng`、`win-exec`，以及 `finding-gate`、`proof-first`、`chain-synth`、`weaponize`；攻击面技能负责找面，四个闭环技能负责裁决、收口、串链和出重放证明。
- **高杀伤技能**（`rce-hunt` / `ssrf-hunt` / `upload-hunt` / `inject-hunt`）对 worker / auto / pentest / mainagent / retester 可见；planner 只派单不执行、reporter 只写报告，均不可见。
- **内网层 / 外网暴露面 / 协议层**（`internal-recon` / `ad-attack` / `privesc` / `tunnel-pivot` / `internal-service` / `external-surface` / `web-protocol`）对 worker / auto / pentest / mainagent / retester 可见；planner 只通过「黑盒信号 → 技能触发器」派单，reporter 只写报告，均不可见。
- **联网搜索 / CVE 批量查询**（`web-search` / `cve-lookup`）对 worker / auto / pentest / mainagent / retester 可见；planner 只通过「黑盒信号 → 技能触发器」派单，reporter 只写报告，均不可见。
- **社会心理 / 社工技能**（`social-recon` / `social-eng`）对 worker / auto / pentest / mainagent / retester 可见；planner 只通过「黑盒信号 → 技能触发器」派单，reporter 只写报告，均不可见。`social-eng` 的社工钓鱼类行为仅在人工授权批准后执行：planner 无批准时不生成 social-eng 意图，只在 fact / `[交接]` 记录「需要人工授权批准」；`social-recon` 不受影响。
- **pentest / auto** 拿清单层、内网层与执行层
- **retester** 拿「怎么证明成立/不成立」相关的 `finding-gate` + `proof-first` + `idor-hunt`，以及复核修复需要的 `weaponize` 与新增的外网/内网/协议/社工技能
- **reporter** 只拿 `weaponize`（它写报告，需要证明包结构）
- **hidden-surface ↔ api-recon 去重**：端点采集（JS bundle / sourcemap / 路由表 / UI 触发点 / Swagger / OpenAPI / GraphQL introspection）由 ARTEX 官方 `api-recon` 负责；`hidden-surface` 只保留隐藏接口验证（前端可见性 × 后端鉴权四象限、管理员对照组、常见漏法、前端字段提权指针）。
- **主动增强（原版默认不可见）**：ARTEX 源码 `db/db.go` 的 `builtinSkillVisibility` 默认只把 `api-recon` 给 auto/pentest/worker；`scopesentry` 默认不可见。本包为 `scopesentry`（planner/mainagent/worker/auto/pentest）写入可见性，属武装主动增强（平台管理技能，与本包技能不重叠）。`playwright-cli` 已从本包可见性移除：浏览器层统一用 ARTEX 自带 `patchright-cli`，`db/apply.sql` 不再写入 `playwright-cli` 行，并会清除旧版已写入的 `playwright-cli` 可见性行。

## 三、与 MCP 的关系

`patchright-cli` 由 ARTEX 自带（`<ARTEX>/skills/patchright-cli`），同时是技能和 MCP 服务器：技能目录内是 patchright-cli 实现，暴露 119 个 `patchright_*` 工具（调用前缀 `mcp__patchright-cli__`，CLI 命令 `patchright-cli`）。`db/apply.sql` 负责注册 `patchright-cli` MCP（stdio：`patchright-cli mcp`）并直接绑定给 worker / auto / pentest / mainagent / retester——直接绑定且未被技能 gating 的 MCP 工具是全局工具（session 开始即解锁），**工具全局可用、无需解锁**；`Skill({"name":"patchright-cli"})` 只加载用法（若该技能声明了 `mcps:` 则同时解锁工具）。浏览器只在遇到挑战时用（协议直连被 Turnstile / CAPTCHA / 滑块 / 整页挑战盾挡住，或页面必须 JS 渲染且协议拿不到才开；过挑战后 `patchright-cli state-save` 转协议直连；用完 `patchright-cli close`；同一 worker 同时只开 1 个会话、不跨 intent 常驻）。注册/绑定、清空 `mcp_tools_cache`、`playwright-cli` 旧行清除与 Skill 解锁改法的细节见 [install.md「两步安装」](install.md#两步安装)。

### 技能触发、加载与分配（摘要，完整规则见提示词与文档）

`Skill` 工具描述逐条列出 `- <目录名>: <description>`，`description` 与技能正文顶部「激活条件」就是信号，命中即 `Skill({"name":"<目录名>"})` 按面加载、不等点名；`agent_skill_visibility` 按目录名匹配（不是 front matter `name`），26 技能全可见 listing 4,203 / 8,000，调用失败/不在列表用 `Available:` 重试或 `Read <ARTEX>/skills/<name>/SKILL.md` 兜底。MCP 触发、降级、防冗余/未加载与主动性硬规则的完整说明、原文位置与检查点见 [prompt-hardening.md](prompt-hardening.md) 第六节；规则事实源为 `prompts/skills-mcp.md`（auto / pentest / mainagent / reporter / retester）、`prompts/worker-v2.md`「技能与 MCP」段与 `prompts/planner.md`。

| agent | patchright-cli 技能可见性 | MCP 直接绑定 |
| --- | :-: | :-: |
| worker / auto / pentest / mainagent / retester | ✓ | ✓ |
| planner | ✗（提示词明确禁止 planner 自行探测，探测由 worker 执行） | ✗ |
| goals / reporter | ✗（不需要） | ✗ |

`db/apply.sql` 会写入 `patchright-cli` 的技能可见性行与 MCP 直接绑定，不改动其他 agent 的绑定。

## 四、安装映射

```
skills/hunt/idor-hunt/SKILL.md          →  <ARTEX>/skills/idor-hunt/SKILL.md
skills/hunt/account-register/SKILL.md   →  <ARTEX>/skills/account-register/SKILL.md
skills/hunt/external-surface/SKILL.md   →  <ARTEX>/skills/external-surface/SKILL.md
skills/hunt/web-protocol/SKILL.md       →  <ARTEX>/skills/web-protocol/SKILL.md
skills/internal/internal-recon/SKILL.md →  <ARTEX>/skills/internal-recon/SKILL.md
skills/social/social-recon/SKILL.md     →  <ARTEX>/skills/social-recon/SKILL.md
skills/discipline/finding-gate/SKILL.md →  <ARTEX>/skills/finding-gate/SKILL.md
skills/hunt/web-search/SKILL.md          →  <ARTEX>/skills/web-search/SKILL.md（+ websearch.py）
skills/hunt/cve-lookup/SKILL.md          →  <ARTEX>/skills/cve-lookup/SKILL.md（+ cve_lookup.py）
```

`scripts/artex_arm.py install` 负责摊平，并保留目标端已有文件。
