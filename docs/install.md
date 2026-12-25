# 安装与验证

## 前置

| 项 | 要求 | 说明 |
| --- | --- | --- |
| ARTEX | 0.3.x（Go 单二进制） | 技能目录为 `<ARTEX>/skills/`，提示词表为 `agent_prompts` |
| Python | 3.10+，带 PyYAML | 安装脚本用它 |
| psql | PostgreSQL 16 客户端 | `db` 子命令需要；找不到时用 `--psql` 指定 |
| Chrome | 本机已安装 | patchright-cli 驱动本机真实 Chrome（ARTEX 自带，无需 `patchright install chromium`） |
| 数据库 | PostgreSQL 11+（推荐 16） | ARTEX 只支持 PG，不退回 SQLite |

## 两步安装

全部命令在 **Windows PowerShell 5.1+** 下执行。

```powershell
# ① 技能（摊平到 <ARTEX>/skills，保留目标端已有文件）
python scripts/artex_arm.py install --artex-dir "C:\path\to\ARTEX"

# ② 数据库：提示词 + 技能可见性 + patchright-cli MCP 注册与直接绑定
python scripts/artex_arm.py db --artex-dir "C:\path\to\ARTEX"
```

> 浏览器执行层使用 ARTEX 自带的 `patchright-cli`（`<ARTEX>/skills/patchright-cli`，MCP 名 `patchright-cli`，工具前缀 `mcp__patchright-cli__`）。ARTEX 源码 `db/db.go` 只 seed 了 `browser` MCP（disabled），不 seed `patchright-cli`；且该技能 `SKILL.md` 当前 front matter 只有 `name`/`description`，没有 `mcps:` 字段。因此 `db/apply.sql` 会注册 `patchright-cli` MCP（stdio：`patchright-cli mcp`）并直接绑定给 worker / auto / pentest / mainagent / retester——直接绑定且未被技能 gating 的 MCP 工具是全局工具（session 开始即解锁），**工具全局可用、无需解锁**；首次使用前 `Skill({"name":"patchright-cli"})` 加载用法（若技能声明了 `mcps:` 则同时解锁工具）。完整用法按该技能。浏览器只在遇到挑战时用（硬规则）：只有协议直连被人机验证挑战挡住（Turnstile / CAPTCHA / 滑块 / 整页挑战盾）或页面内容必须 JS 渲染且协议拿不到时才开浏览器；纯 HTTP/API、静态页、JS bundle/sourcemap 下载、接口枚举一律 `curl.exe` / Python 直连（协议优先）；过挑战后立即 `patchright-cli state-save` 导出登录态转协议直连，用完立即 `patchright-cli close`，不常驻，同一 worker 同时只开 1 个浏览器会话、不跨 intent 常驻。`playwright-cli` 属重复浏览器技能，已从本包可见性移除；`db/apply.sql` 会清除旧版写入的 `playwright-cli` 可见性行。
>
> 若想改为 Skill 解锁：在 `<ARTEX>/skills/patchright-cli/SKILL.md` front matter 加 `mcps: patchright-cli`（不改 ARTEX 程序目录，只写说明）；此时该 server 进入 gated（deferred + locked），`Skill({"name":"patchright-cli"})` 调用时解锁工具。
>
> 提示词版本：`planner` 为完整替换（v3）；`worker` 为内置 v1 + `prompts/worker-v2.md` 追加段（含技能/MCP 契约、技能加载检查点与 shell 硬规则）；`auto` / `pentest` / `mainagent` / `reporter` / `retester` 为内置 v1 + `prompts/powershell-env.md` + `prompts/skills-mcp.md`（单条目按顺序合并写入同一版本）；`goals` 仅追加 `prompts/powershell-env.md`。触发、加载、分配与主动性规则见 [prompt-hardening.md](prompt-hardening.md) 第六节。

`db` 默认从 `<ARTEX>/config.json` 读数据库连接；没有该文件时显式给：

```powershell
python scripts/artex_arm.py db --artex-dir "C:\path\to\ARTEX" `
  --dsn "postgres://artex:pass@127.0.0.1:5432/artex?sslmode=disable" `
  --psql "C:\Program Files\PostgreSQL\16\bin\psql.exe"
```

想先看会做什么，加 `--dry-run`：`install` 只打印文件映射（仍会创建目标 `skills` 目录），`db` 只打印命令，不连库。

## 验证

```powershell
python scripts/artex_arm.py verify --artex-dir "C:\path\to\ARTEX"
```

输出会列出每个技能的描述长度、正文字符、`mcps` 声明，以及：

- `name` 与目录名是否一致（不一致会在 ARTEX 里静默失效）
- 26/26 技能正文含「激活条件」；social-eng 人工授权门槛完整（`仅人工授权批准后执行` + `默认视为未批准`）；`web-search` / `cve-lookup` 技能正文与随附脚本（`websearch.py` / `cve_lookup.py`）存在且含触发词（`cve-lookup` 另含 `--origin-mode` / `origin_vulns` / `balanced`，脚本含 `discover_origin` / `detect_edge` / `--origin-mode`）；`scripts/win_exec.py` 与 `skills/discipline/win-exec/run.py` md5 一致
- 提示词规则检查：`prompts/planner.md` 含 `在途上限` / `不 add_intent` / `补位派单` / `单意图单闭环` / `20–35 分钟` / `不降低并行度` / `priority 9–10` / `重派查重` / `浏览器只在遇到挑战时用` / `减少 LLM 往返` / `二进制` / `NUL` / `只提取文本` / `上次因二进制输出污染上下文`；`prompts/worker-v2.md` 与 `prompts/skills-mcp.md` 含 `浏览器只在遇到挑战时用` / `state-save` / `patchright-cli close` / `批量执行` / `减少 LLM 往返` / `禁止二进制进上下文` / `NUL` / `不打印 body`；`skills/discipline/win-exec/SKILL.md` 含 `批量执行` / `减少 LLM 往返` / `禁止二进制进上下文` / `NUL` / `只落盘不读原文`；`prompts/planner.md` / `prompts/worker-v2.md` / `prompts/skills-mcp.md` 含 `web-search` / `cve-lookup` / `InternetDB` / `--origin-mode` / `origin_vulns`（`skills-mcp.md` 另含 `单上下文` / `websearch.py` / `cve_lookup.py`）；旧宽泛浏览器措辞与旧 `15–20 分钟` 为 0
- 全部技能可见时的 listing 占 8,000 字符预算的比例（本包为 52%，listing 4,203 / 8,000）
- 模板检查：5 套描述无 `{{` / 无 `169.254.169.254` / 无域名样式 token / 以「满血攻击运行：」开头 / 含【附件】/ 含「不阻塞探测派单」；5 套目标各 1 个 `{{目标URL}}`、前缀正确、含「不算达成」口径
- 目标目录已安装 / 未安装清单

`db/apply.sql` 末尾的 `VERIFY_SQL` 会在应用时硬断言：7 个 agent（planner / worker / auto / pentest / mainagent / retester / reporter）当前提示词含技能/MCP 契约词（`Skill({` / `Available` / `Read` / `/skills/` / `SearchExtraTools` / `ExecuteExtraTool` / `available-deferred-tools` / `激活条件` / `按需加载` / `不等` / `兜底` / `降级` / `not unlocked` / `unknown skill` / `params` / `arguments` / `仅人工授权批准后执行` / `account-register` / `技能提示：` / `win-exec` / `py_compile`）、goals 与 5 个执行类 agent 的 PowerShell/合并段存在、提示词无写死运营上限、social-eng 门槛保留、`playwright-cli` 无启用可见性行、worker/执行类 agent 可见性覆盖（含 `account-register` 对 5 个执行类 agent 可见、`web-search` / `cve-lookup` 对 5 个执行类 agent 可见共 10 行）与提示词触发词（`web-search` / `cve-lookup` / `InternetDB` / `--origin-mode` / `origin_vulns`）、5 个执行类 agent 含 `单上下文` / `websearch.py` / `cve_lookup.py`、`tools.powershell` 描述含 Windows 执行硬规则、patchright-cli MCP 注册且直接绑定、planner 第四档/定档/矩阵即触发器新措辞（`不是放弃档` / `面已穷尽 + 证据` / `不空耗在同一挑战上` / `定档只约束第一条 fact 的顺序` / `矩阵即触发器` / `信号命中即派`）且旧削弱措辞为 0（`允许直接收尾` / `只做低成本探测` / `不硬刚` / `禁止全量枚举` / `是合格结论` / `定档完成前`）、worker 含 `分类 intent 只落分类 fact` 且 `定档完成后` 为 0；调度硬规则、浏览器仅挑战时用与批量执行：planner 含 `在途上限` / `不 add_intent` / `补位派单` / `单意图单闭环` / `20–35 分钟` / `不降低并行度` / `priority 9–10` / `重派查重` / `浏览器只在遇到挑战时用` / `减少 LLM 往返`，worker 与 5 个执行类 agent 含 `浏览器只在遇到挑战时用` / `state-save` / `patchright-cli close` / `批量执行` / `减少 LLM 往返`，旧宽泛浏览器措辞（`需要 JS 渲染、人机验证、登录态、抓包/前端逆向细节、浏览器专属流程时用` / `浏览器只用于 JS 渲染细节与人机验证`）与旧 `15–20 分钟` 为 0；禁止二进制进上下文（防 NUL 400）：planner 含 `二进制` / `NUL` / `只提取文本` / `上次因二进制输出污染上下文`，worker 与 5 个执行类 agent 含 `禁止二进制进上下文` / `NUL` / `不打印 body`。任何一项失败都会让 `db/apply.sql` 事务回滚并报错。

再启动一次 ARTEX，日志里应出现 `[mcp] patchright-cli 发现 N 个工具并已缓存`（`db/apply.sql` 已清空其 `mcp_tools_cache`，启动自动发现会重新缓存）。可用下面的 SQL 核对 MCP 注册与直接绑定：

```sql
SELECT name, transport, command, args, enabled
  FROM mcp_servers WHERE name = 'patchright-cli';

SELECT a.key
  FROM agent_visibility v
  JOIN agents a ON a.id = v.agent_id
  JOIN mcp_servers m ON m.id = v.resource_id
 WHERE v.resource_kind = 'mcp' AND v.enabled AND v.mcp_tool_name = ''
   AND m.name = 'patchright-cli'
 ORDER BY a.key;
```

## 联网搜索与 CVE 批量查询（最近改动）

- `web-search`：免费多引擎检索（Bing / 360 / DuckDuckGo / Brave / Mojeek / Startpage / Ecosia / Yahoo / Baidu / Sogou / Qwant / Marginalia / Wikipedia / GitHub / SearXNG）+ 网页正文抓取（HTML→文本/标题/链接）+ 免费数据源（Wayback / crt.sh / urlscan / NVD / CVE.org / EPSS / KEV）；用户提及联网 / 搜索 / 查一下 / 上网 / 最新 / 资料 / 抓取时自动加载。脚本：`<ARTEX>/skills/web-search/websearch.py`（stdlib only）。
- `cve-lookup`：红队小白入口——用户给出域名 / URL / IP / 网段或要求查 CVE / 漏洞时自动加载；解析完整 IP（URL 提取 / DNS / CIDR 展开）→ 调 InternetDB 免费匿名接口 `https://internetdb.shodan.io/<ip>` → 读取 `ports` / `hostnames` / `cpes` / `tags` / `vulns`（CVE 列表）并转回；命中 CDN / WAF / 云负载均衡 / SaaS / 虚拟主机 / 共享主机时先识别边缘（InternetDB tags/cpes + 响应头 + SaaS 头 + 共享主机 hostnames），默认 `--origin-mode balanced`（被动源 hackertarget / urlscan / OTX / crt.sh / rapiddns + MX/TXT/CNAME + 34 个小字典子域 → InternetDB 预过滤 → Host/SNI 校验 title/hash/len/status，不端口扫描）定位可验证源站再查源站 InternetDB，输出 `edge` / `origin` / `edge_vulns` / `origin_vulns`；`--origin-mode off` 关闭、`deep` 扩大候选；可选 EPSS / KEV / CVE.org / NVD 补全，与 `web-search` 搭配查 CVE 详情与利用线索。脚本：`<ARTEX>/skills/cve-lookup/cve_lookup.py`（stdlib only）。
- 两个技能对 worker / auto / pentest / mainagent / retester 可见（`db/apply.sql` 写入 10 行可见性）；planner 通过覆盖矩阵「联网搜索与公开信息」「CVE 批量查询」两行派单（意图 summary 末尾写「技能提示：web-search」/「技能提示：cve-lookup」）。
- 单上下文对话直通：`prompts/skills-mcp.md` 第八节（随 `powershell-env` 合并写入 auto / pentest / mainagent / reporter / retester）给出触发即加载、`websearch.py` / `cve_lookup.py` 直接调用命令、搭配使用与单上下文收口规则；用户直接对 auto / pentest / mainagent 说话时也会自动加载并执行这两个技能。

## 生效时机

- **技能**：每次 agent 运行时从磁盘读取，装完即生效，不必重启
- **可见性 / 提示词**：每次运行从数据库读取，同样不必重启
- **MCP 注册表**：`wireAgentAugment` 每次 agent 运行都会重新读 `mcp_servers`（`pg.ListMCP()`）并连接，理论上不必重启；重启可避免与运行中的连接状态混淆，属保守建议。`db/apply.sql` 会清空 patchright-cli 的 `mcp_tools_cache`，重启后启动自动发现会重新缓存工具。
- **ARTEX 升级后**：若内置 v1 提示词变化，需重跑 `db/apply.sql` 并核对 base——追加段的 note 已包含 `base_text` 的 md5 前 8 位（单段 `[正文摘要-base摘要]`，合并段 `[合并摘要:段1摘要+段2摘要-base摘要]`），重跑会自动基于新 v1 生成新版本；也可改 `scripts/gen_apply_sql.py` 里的 note 版本号触发重建。
- **提示词合并**：`scripts/gen_apply_sql.py` 的 `prompt_block` 支持 `files` 列表；auto / pentest / mainagent / reporter / retester 的 `prompt_block` 把 `powershell-env` 与 `skills-mcp` 正文按顺序拼进同一版本（幂等，不会在两个非 full 条目间互相顶掉）。`worker`（v1 + worker-v2）与 `planner`（full）行为不变。

## ARTEX 运行时可调项（本机已配置）

以下为 ARTEX 运行时预算 / 超时 / 模型 failover 项（2026-12-24 本机核对；任务 #2 实测后由 Captain 配置）：

| 项 | 本机值 | 说明 |
| --- | --- | --- |
| `agents.run_seconds` | worker 2400 秒（40 分钟）；planner / mainagent / goals / auto / reporter / retester 1200；pentest 0（不限） | 单次运行预算；worker 原 1200 秒（20 分钟），任务 #2 中 25/56 意图撞 20 分钟超时，已改为 2400 秒 |
| `settings.workers` | 5 | worker 并发数；planner 在途上限 = worker 并发数 + 2（本机 5 → 7），达到上限不 `add_intent`，有空闲 worker 才补位派单；改并发数后上限随之变化 |
| `agents.max_turns` | 0（不限） | 单次运行最大轮次；0 表示不限制 |
| `agents.wrapup_prompt` | worker 已设预算耗尽收尾提示 | 预算即将耗尽时注入，要求立即停止新探测、把结论写回 `record_fact`（含 `[交接]`）后结束 |
| `agents.wrapup_max_turns` | 按 Agents 配置 | 收尾提示注入后的最大轮次 |
| `tasks.timeout_seconds` | 0（无任务超时） | 任务级超时；0 表示不设任务超时 |
| `tasks.plan_heartbeat_seconds` | 600 | planner 心跳间隔（秒） |
| `task_llm_profiles` | 任务 #2 为空（只有 1 个 profile） | 按任务的有序 LLM failover 链；profile `status` 为 `ready` / `quota_exhausted`，耗尽自动跳过。任务 #2 在 10:14 Qwen 429 后无自动切换，靠人工切到 deepseek；可加第二个 profile 并在任务上配置链 |

修改方式：DB `UPDATE agents SET run_seconds=2400 WHERE key='worker';`（或 UI「Agents」配置页）；任务级项在新建任务「高级设置」或任务配置里改；`task_llm_profiles` 在任务「LLM 配置链」里按顺序配置（第一项为当前配置，仅在明确额度不足时切换下一项）。提示词 / 模板侧已写入预算意识（worker 单次运行预算 2400 秒、预算过半先落 fact + `[交接]`、后半段不启动长阻塞任务、收到预算耗尽提示立即收尾）、批量执行（减少 LLM 往返：同质探测写进一个脚本一次跑完）与禁止二进制进上下文（防 NUL 400：二进制文件/响应不读原文、Python 读字节只输出文本摘要、`curl.exe` 一律 `-o` 落盘、压缩/非文本响应只记状态码/长度/类型/前 16 字节 hex、NUL 400 不重试同一调用），见 `prompts/worker-v2.md`「预算意识」「批量执行」「禁止二进制进上下文」、`prompts/skills-mcp.md` 第六节、`skills/discipline/win-exec/SKILL.md` 硬规则第 11–12 条与 `scripts/gen_task_templates.py` 的 `CORE`。

## 建任务时怎么填

ARTEX 新建任务表单里，**选择项决定「怎么打、带什么上下文」**，**描述回答「测什么」**，**目标回答「打成什么样算完成」**，**上传文件只是给描述补附件路径**。五类模板（AI 多模型 / 云构建、VPN / 代理、手机号 / 邮箱接码、卡网 / 号池、网络安全渗透通用）已经把描述与目标的正文写好：描述不含占位符、无开头声明段（直接以「满血攻击运行：」开头）、不含任何域名样式 token（种子安全）、以【附件】行结尾；唯一占位符 `{{目标URL}}` 在目标字段的「目标对象 {{目标URL}}：」里：**选模板 → 在「目标」字段把 `{{目标URL}}` 改成真实地址/域名 → 需要时上传附件（确认文件非空）→ 提交；占位符没改完不要提交。**

### 选择项（选什么）

| 字段 | 选什么 | ARTEX 实际行为 |
| --- | --- | --- |
| 任务模板 | 五类模板之一：AI 多模型 / 云构建、VPN / 代理、手机号 / 邮箱接码、卡网 / 号池、网络安全渗透通用（见下方模板列表） | 选中后自动填入：**描述 ← 模板.description、目标 ← 模板.goal、任务分类 ← 模板.category_id、任务级拦截规则 ← 模板.intercept_rules**；填入后可继续编辑，不与模板保持关联（已填写的描述 / 目标会被覆盖，选中前会确认） |
| 任务分类 | 可选，单选 | 仅用于任务列表筛选与归档，不影响 Agent 执行 |
| 关联任务 | 可选，最多 8 个 | 只读继承所选任务的持久化黑板、资产范围与相关流量；新任务写入独立黑板 |
| 关联企业资产范围 | 可选 | 把所选企业当前已有资产加入「测试资产」，并把域名、IP、CIDR、ICP 与企业关键词作为范围上下文给 Agent；不自动生成意图，不强制改变执行目标 |
| 任务级资产拦截 / 允许规则 | 可选 | 仅对本任务生效，不写入全局规则；模板的 `intercept_rules` 会预填到这里 |
| LLM 配置链 | 可选 | 按列表顺序故障转移；第一项为当前配置，仅在明确额度不足时切换下一项 |
| 名称 | 可选 | 便于识别的任务名；描述留空时服务端把描述记为「未命名任务」 |

高级设置（默认折叠）：任务超时（到点优雅收尾）、planner 心跳（默认 10 分钟，下限 10 分钟）、直接下发首个意图（把「描述 + 目标」作为种子意图立即派给 worker，CTF 等一个 work 能解决的场景推荐开）、资产覆盖度（默认开）。

### 模板列表（5 套）

| 模板 | 任务分类 | 适用 |
| --- | --- | --- |
| AI 多模型对话 / 云构建 · 满血标准 | AI 多模型 / 云构建 | 对话、多模型聚合网关、云构建、多租户 SaaS |
| VPN / 代理 · 满血标准 | VPN / 代理 | 订阅制机场、节点面板、白牌分站、节点池 |
| 手机号 / 邮箱接码 · 满血标准 | 手机号 / 邮箱接码 | 接码池、号池、邮箱池、通道 API |
| 卡网 / 号池 · 满血标准 | 卡网 / 号池 | 卡密售卖、供应商聚合、分销分站 |
| 网络安全渗透通用 · 满血标准 | 网络安全渗透通用 | 单站 Web / API、多租户 SaaS、管理面与边界设备、内网可达 |

五套模板的 `description` 不含占位符、无开头声明段（直接以「满血攻击运行：」开头）、不含任何域名样式 token、以【附件】行结尾，`goal` 都以「目标对象 {{目标URL}}：」开头且只含 1 个 `{{目标URL}}`；选模板后只需在「目标」字段把 `{{目标URL}}` 改成真实地址 / 域名，占位符没改完不要提交。**替换时只替换占位符本身，不要保留花括号**（如写成 `{https://...}` 会让目标解析异常）。描述长度：AI 2,190 / VPN 1,541 / 手机号·邮箱接码 1,546 / 卡网·号池 1,489 / 通用 2,110 字符（原 4,299–5,000；通用规则细节已归 planner / worker 提示词与技能正文）。

### 模板描述与种子（种子安全）

ARTEX 的种子从任务描述解析目标 host/IP（正则 `(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}`），描述里第一个 `xxx.yyy` 会被当成目标站点——任务 #3 就曾把描述里的 `SKILL.md` 误判成 `https://skill.md`。因此：

- **描述必须 0 域名样式 token**（`[A-Za-z0-9][A-Za-z0-9-]*\.[A-Za-z]{2,}`）：不写 `SKILL.md`、`curl.exe`、`run.py`、临时邮箱域名、字面 IP 等；目标只写在 goal 的 `{{目标URL}}`。
- 生成时断言（`scripts/gen_task_templates.py` 写 SQL 前检查无 `{{` / 无 `169.254.169.254` / 无域名样式 token / 以「满血攻击运行：」开头 / 以【附件】行结尾；goal 各 1 个 `{{目标URL}}`）+ `scripts/artex_arm.py verify` 模板检查双重把关；手改描述后跑 `verify`。
- 附件块格式：UI 上传后把 `【上传文件（绝对路径）】 worker 可用 Read/Bash 按路径打开：` + 每行 `- <绝对路径>（大小）` 追加到描述末尾；服务端另有 `【用户上传的附件】(绝对路径，需要时用 Read/Bash 查看)：` 格式。planner 能看到描述，开局第一件事用 Bash 读附件并把路径与「先 Read 附件」写进第一个意图 summary；worker 看不到描述，但意图 summary / fact 里出现路径时开工第一步先 Read 该文件并把结论写进 fact。0 字节文件读不出内容（任务 #3 的草稿附件就是 0 字节），上传前确认文件非空；0 字节或读不到写 fact 说明，不臆造。

### 描述（description）= 测试对象与背景

写「测什么、从哪入手」：目标地址 / 域名。模板的「描述」正文（精简满血口径 + 本类站点高价值面 + 交付 + 附件指针，不含占位符、无开头声明段、无域名样式 token）就落在这一栏；描述无需改写：

| 占位符 | 改成什么 |
| --- | --- |
| `{{目标URL}}` | 真实目标地址 / 域名（只在「目标」字段，改这一处即可） |

流程：选模板 → 在「目标」字段把 `{{目标URL}}` 改成真实地址/域名 → 需要时上传附件 → 提交；**占位符没改完不要提交**。不要把 goal 当描述写。如需让 Agent 执行社工钓鱼类测试（`social-eng`），必须在任务描述 / 任务约束 / 人类提示（hint）中明确写出人工授权批准（例如「已获人工授权，批准进行社工钓鱼测试」）或经 ARTEX 审批确认；未写明默认视为未批准，Agent 只在 fact / `[交接]` 记录「需要人工授权批准」而不执行任何社工动作，`social-recon`（公开面 / 社会心理侦察）不受影响。

### 目标（goal）= 要达成什么（验收口径）

写「打成什么样算完成」：如拿到根源（上游模型 provider）密钥明文与调用地址并实测调通、平台侧管理 / 计费凭据按高价值成果上报并作为跳板、0 支付拿到套餐、读到他人验证码、拿到卡密订单、控制节点、拿到控制权证据。模板的「目标」正文就落在这一栏，以「目标对象 {{目标URL}}：」开头——把 `{{目标URL}}` 改成真实地址（唯一需要改的占位符，只替换占位符本身，不要保留花括号）。goal 是唯一验收口径；goal 要求什么就以什么为最终目标（goal 原文为准）；分类 / 模板只用于选攻击面，不改变 goal；目标以 goal 字段为准，描述里的示例 IP / 域名不是目标。

### 附件上传（上传文件）= 给描述补附件路径

建任务表单描述下方的「上传文件」按钮（可多选）。文件暂存到 `drafts/<draftId>/uploads/`，上传后 UI 把附件块追加到描述末尾（可编辑）：

```
【上传文件（绝对路径）】 worker 可用 Read/Bash 按路径打开：
- <绝对路径>（大小）
```

服务端另有 `【用户上传的附件】(绝对路径，需要时用 Read/Bash 查看)：` 格式。planner 能看到描述，开局第一件事用 Bash 读这些文件（大文件先看大小 / 目录 / 前若干行；压缩包先列目录），把文件名、类型、关键结论写进第一个意图 summary 并带上绝对路径与「先 Read 附件」；worker 看不到描述，但意图 summary / fact 里出现路径时开工第一步先 Read 该文件并把结论写进 fact。**0 字节文件读不出内容**（任务 #3 的草稿附件就是 0 字节），上传前确认文件非空；0 字节或读不到写 fact 说明，不臆造。适合源码、资产清单、凭据清单、抓包、文档等。它不是独立字段，随描述一起给 agent；不要用它代替描述 / 目标。

### 模板字段 → 任务字段映射

| 模板字段（`task_templates`） | 任务字段 | 含义 |
| --- | --- | --- |
| `description` | 描述 | 测试对象与背景 + 精简满血口径 + 本类站点高价值面 + 交付 + 附件指针 |
| `goal` | 目标 | 验收口径（要达成什么） |
| `category_id` | 任务分类 | 仅筛选 / 归档，不影响执行 |
| `intercept_rules` | 任务级拦截 / 允许规则 | 仅本任务生效 |

## 卸载与回滚

```sql
-- 提示词回到内置 v1
UPDATE agents SET current_prompt_id = (
  SELECT id FROM agent_prompts WHERE agent_id = agents.id AND version = 1)
WHERE key IN ('planner','worker','auto','pentest','mainagent','reporter','retester','goals');

-- 移除技能可见性（保留技能文件时可随时再开）
DELETE FROM agent_skill_visibility
 WHERE skill_name IN ('finding-gate','proof-first','win-exec','idor-hunt','hidden-surface',
                      'auth-bypass','business-logic','account-register','cred-hunt','rce-hunt','ssrf-hunt','upload-hunt',
                      'inject-hunt','external-surface','web-protocol','internal-recon','ad-attack',
                      'privesc','tunnel-pivot','internal-service','social-recon','social-eng',
                      'chain-synth','weaponize');

-- 移除 patchright-cli MCP 直接绑定（保留 MCP 注册时可只删绑定）
DELETE FROM agent_visibility
 WHERE resource_kind = 'mcp'
   AND resource_id IN (SELECT id FROM mcp_servers WHERE name = 'patchright-cli');
-- 如需连 MCP 注册一起移除（mcp_tools_cache 随外键级联删除）：
-- DELETE FROM mcp_servers WHERE name = 'patchright-cli';
```

技能文件本身直接删 `<ARTEX>/skills/<name>/` 即可，下次 agent 运行时不再加载。

## 常见问题

**`psql` 找不到** → `--psql "C:\Program Files\PostgreSQL\16\bin\psql.exe"`。

**路径含中文报 encoding 错** → 用 `scripts/artex_arm.py db`（它把 SQL 写成 UTF-8 文件再交给 psql）；手工执行时先 `$env:PGCLIENTENCODING = "UTF8"`，且不要把中文路径放在命令行参数里。PowerShell 字符串优先用单引号，双引号里的 `$` 会被插值。

**目标端已有技能文件被覆盖** → 不会：安装器默认跳过已存在的文件，只有 `--force` 才覆盖。

**技能装了但 agent 用不到** → 检查三件事：目录名与 front matter 的 `name` 一致、`agent_skill_visibility` 有对应行、技能总数没把 listing 挤爆（跑 `verify` 看预算）。没有任何可见技能命中的 agent 不会拿到 `Skill` 工具；有可见技能时 `Skill` 工具描述会逐条列出 `- <目录名>: <description>`。

**报 unknown skill / 技能不在列表 / 工具未解锁** → 技能加载契约与兜底：name 用目录名（不是显示名），报 `unknown skill` 用报错 `Available:` 列表里的名字重试；失败或不在列表直接 `Read <ARTEX>/skills/<name>/SKILL.md`（path 见 invoked-skill 消息）后照做；报 `not unlocked` 加载提供该工具的技能。不要把「技能未加载 / 工具未解锁 / 技能不在列表」写成结论、否定证据或 fact；规则见 [prompt-hardening.md](prompt-hardening.md) 第六节。

**patchright-cli 工具不存在 / 报 not unlocked** → 确认 `db/apply.sql` 已执行（`mcp_servers` 有 `patchright-cli` 且 enabled、`agent_visibility` 有对应 agent 的直接绑定），重启 ARTEX 让启动自动发现重新缓存工具；若手工给 `<ARTEX>/skills/patchright-cli/SKILL.md` 加了 `mcps: patchright-cli`，则工具改为 Skill 解锁，先 `Skill({"name":"patchright-cli"})` 再调用；MCP 连接/调用失败可降级 CLI（`patchright-cli open/goto/snapshot/click/fill/press/screenshot/close` 等，或绝对路径 `E:\Python\Scripts\patchright-cli.exe`）。

**改了提示词没生效** → 确认 `agents.current_prompt_id` 指向的是带 `armament` 标记的新版本：

```sql
SELECT a.key, p.version, p.note, a.current_prompt_id = p.id AS current
  FROM agents a JOIN agent_prompts p ON p.agent_id = a.id
 WHERE a.key IN ('planner','worker','auto','pentest','mainagent','reporter','retester','goals')
 ORDER BY a.key, p.version;
```
