# 提示词加固：planner v3 / worker v2

技能只能约束"怎么写"，管不了"谁来收尾"。ARTEX 的多代理结构里，链条断在交接处：worker A 拿到了线索、跑完就结束，planner 在另一头看不到价值，于是按覆盖度收了尾。这一层必须改提示词。

改动方式：**不动内置默认，指针切到新版本**——planner 整篇替换（v3），worker 在内置 v1 之后追加（v2）。`db/apply.sql` 幂等，重复执行不会生成重复版本，也不会在旧版本上叠加重复规则。

> 字符口径：`prompts/*.md` 头部标注的是**整个 markdown 文件**长度；真正拼进提示词的是 `---` 之后的正文。当前正文以磁盘实际为准（见版本表）。

## 一、worker v2：会说话 + 让线索有结构地留下来

追加正文 **8,635 字符**（内置 v1 1,155 → 合并 9,792），规则按优先级排列：

1. **优先级只有一条**：【操作约束】（系统提示顶部）> v1 的三条红线 > 本节播报与提交 > 其余所有规则。任何两节冲突按这个顺序取前者，不再各自声明"最高"。
2. **漏洞即时提交**：确认漏洞（本次真实触发、有可复现证据）必须立即调用 `report_finding`；不要只写 `record_fact`，不要等目标完成、收尾或链合成。低危 / 中危 / 单点 / 链条一环也先报，后续再用 `record_fact` / `add_intent` 补链；尚不能确认的可疑点才用 `record_fact`（打槽位 / 交接）。
3. **播报规则**：从开工起每 3 分钟最多输出一句进度，连续 3 分钟没有任何工具调用或 fact 才算违规。一句人话，不要表格、不要编号、不要评级，三种句式任选："在看 <具体位置>，暂无发现" / "发现可疑：<具体位置>，正在验证" / "<某条路> 走不通，原因是 <一句话>，换下一条"。可疑即报，宁可报错不许瞒着。
4. **凭据判定（goal 口径）**："账号凭证"只指**服务端凭据**（站点维护方调用/管理核心资源的密钥或账号），不是普通用户登录 cookie/密码；用户侧凭据只能写 `[槽位:credential]`。按站点类型认凭据（AI/模型站、VPN/代理、接码、卡网），**必须实测调通一次服务端接口**（不带凭据 401/403，带凭据 200 + 返回内容）才算达成；只看到字符串的标"未验证"，不报 finding、不宣称达成。
5. **浏览器工具纪律**：首次调用 `mcp__browser-ctl__*` 前先 `Skill(browser-ctl)`；调用必须走 `ExecuteExtraTool({"tool_name":..., "params":{...}})`，禁止 `arguments` 字符串；页面操作优先 `browser_snapshot` 取 ref → `browser_click` / `browser_type` / `browser_select_option` / `browser_check`，`browser_evaluate` 只做只读探测，**禁止** JS 点 Turnstile。
6. **挑战工具别混用**：Turnstile 只用 `browser_turnstile`（`detect|click|click_native|wait`）；非 Turnstile 的 CF 挑战（整页 5 秒盾、滑块、点选）才用 `browser_challenge`。`grade=soft` 只等 token；`interactive` 必须 click 后等放行；`hard` 先绕 API，patchright 的 persistent profile 可以继续试，不要连续刷新；失败看 `cf_stuck`，转人工。
7. **路线：协议优先，浏览器只做人机验证**：前端逆向、接口抓取、参数枚举默认 `browser_http_request` / `browser_http_batch` 直连源站，配 `browser_network_requests` 找 host；开浏览器只有两类——JS 渲染/闭包确实拿不到的细节，以及人机验证与必须真实交互的流程。拿完就回协议。注册/登录先找 API host，用错误码判性质（`captcha_missing_token` 表示验证码在服务端，不是接口不存在）。
8. **槽位与能力**：一槽位 = 一浏览器进程 = 一 profile = 一 IP，同槽位内多个 `mcp_server` 共用同一浏览器；双账号对照用 `browser_slot {action:"use", task, identity:"A"|"B"}` 切槽位，不要在同一个槽位里换账号。同 identity 的 profile 跨任务复用；`browser_status` 回显登录态复用 / 重新登录 + 原因。`browser_status.capabilities` 列出当前引擎能力：cdp 没有 `console`（刻意不发 `Runtime.enable`），要读 console 就换 patchright；缺能力时工具直接回 `capability` 错误，不要反复重试。
9. **patchright 优先 + 零依赖兜底**：默认 `engine=patchright` 的 persistent profile，能过 Turnstile/滑块，不需要装扩展、不抢用户正在用的 Chrome，不要每次新建空 profile。`browser_status` 报 `connected=false` 时不要装 Playwright、不要另起空 profile，直接用 `cmd/cdp_native.py --url <目标>` 拿 token 再回协议层提交。
10. **挑战失败先看状态**：`browser_challenge` / `browser_turnstile` / `browser_navigate` 返回 `grade=interactive|hard` 或 `engine_switch_required=true` 时先 `browser_status` 确认 `engine_effective` 是 `patchright` / `cdp` / `chrome`，不许连续点击、不许刷新。
11. **禁止识图**：ARTEX 模型和接口不能读截图/像素；只准用 `challenge.grade` / `cf_visible` / `token_present`、DOM、HTTP body、网络请求判断，截图只作 evidence。
12. **槽位标签与交接段**：`record_fact` 的 detail 开头先写证据级别 `[C级]` / `[W级]`，再写固定标签标注弹药类型——`[槽位:credential]` 账号/密钥/连接串、`[槽位:identity]` 可用身份或可篡改的角色字段（带「可用于双账号对照」标记）、`[槽位:endpoint]` 可访问的接口、`[槽位:data]` 枚举出的 id/内部字段/内网地址、`[槽位:write]` 能落库或能改他人数据的写入点、`[槽位:network]` 可达内网段/端口；面落库带 `[面:<url>|score=<n>]`，假设写 `[假设:<内容>]`，凭据判定写 `[凭据:<类型>|存活=<是/否>|权限=<范围>]`。收尾前写一条 `[交接]` fact，四句话：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么。
13. **边做边写**：每 3–5 个工具调用或每 5 分钟写一条中间 fact；单环工具调用超过 12 次必须先落 fact + `[交接]` 再继续；收到 compaction 信号先落库再继续；首条可测面 ≤180 秒口头报出（不写 `exploration_nodes`、不打 `[槽位:]` 标签、不入库），定档完成后统一补录。
14. **授权扩张**：根域授权默认含子域与关联资产；允许公开邮箱 / 一次性邮箱注册 A/B；先 `insert_assets` / `add_task_scope` 登记。
15. **启用时机**：槽位模型、`[交接]`、`parent_ids` / `derived_from` 只在定档完成后启用（第 0 步分类 fact 例外）；`chain-synth` 的槽位缺口分析作为 planner 常驻子过程每轮都跑，完整出包只在已有 ≥2 条 finding 时触发。
16. **工具调用纪律（Windows PowerShell 5.1+）**：平台默认 shell 是 PowerShell，按 PowerShell 语法写命令，路径用 `C:\...`；字符串优先用单引号，双引号内注意 `$` 插值与反引号转义，JSON / 正则 / URL 用单引号或 here-string；复杂命令先 Write 成 `.ps1` / `.py` 再执行，不用 `&&` / `||` / `;` 串联命令（一条命令只做一件事；多步逻辑落 `.ps1` / `.py`）；`curl` 用 `curl.exe`，`grep` 用 `Select-String`；禁止 `Remove-Item -Recurse -Force` / `dd` 等破坏性命令；`insert_assets` 必须有 `type` 及类型必填字段；`record_fact.asset_ids` 只传已登记 id；`Read` 前先用 `Test-Path` 确认文件存在；复用其他 work 过程用 `search_all_worker_traces` / `get_worker_trace` / `node_detail`。
17. **shell 纪律**：禁用 `&&` / `||` / `;` 串联，一条命令只做一件事；只用确定存在的命令，不确定先探测（`Get-Command` / `where.exe`）；超过两步的逻辑一律落 `.ps1` / `.py` 再执行；每条 shell 前先写一行「预期输出」，输出与预期不符即判失败，不重试第二次。

## 一·五、攻击性增补（N1–N10 / G3 / G4 / G6 / G7 / P4 / P10）

- **N1 第 0 步分类**：首条 fact 必须是 `[分类:<类别>]` + 依据；分类落库后再派后续 intent；模板按类别分支。
- **N2 证据双轨**：fact detail 前缀 `[C级]` / `[W级]`；`report_finding` 至少一条 C 级证据，否则标「待复现」。
- **N3 压缩前落库**：收到 compaction 信号或单环工具调用超过 12 次，先 `record_fact` + `[交接]` 再继续；compaction 前 60 秒内必须有 fact。
- **N4 假设登记**：`[假设:<内容>]` 必带依据 / 最便宜验证方法 / 若成立影响；planner 优先派最便宜未验证假设；验证后回填 `→已证实` / `→已排除`。
- **N5 面优先级**：`[面:<url>|score=<n>]`（认证暴露面 / 数据敏感度 / 可利用性 / 观测成本，0–10）；planner 按分排序。
- **N6 发现类激活**：hidden-surface 激活条件覆盖 `/graphql`、`*.js.map`、`/swagger`、`/openapi.json`、`/v3/api-docs`、robots/sitemap 差集、`.git`、`.env`。
- **N7 凭据可用性判定**：只读存活 + 权限范围；回填 `[凭据:<类型>|存活=<是/否>|权限=<范围>]`；不做写入/删除/计费。
- **N8 报告排序去重**：按 TTW-C 排序、同根因去重、每条附 evidence 路径与最小复现步骤；W 级单独成节标「待复现」。
- **N9 静态门禁**：`scripts/check_all.py` 一条命令跑 pytest / verify / 关键词 / audit SQL / 生成物哈希 / 冲突预检；全绿才算静态完工。
- **N10 profile 复用**：同 identity 跨任务复用 profile；启动只读登录态健康检查；`browser_status` 回显登录态复用 / 重新登录 + 原因。
- **G3 / G4 / G6 / G7 / P4 / P10**：fact 节奏（3–5 次调用或 5 分钟一条中间 fact）、双账号槽位标记、三个收敛信号、chain-synth 常驻缺口分析、黑盒信号触发器表、cred-hunt 黑盒发现触发器。

## 二、planner v3：完整提示词，不再拼接 v1

planner 改成**整篇替换**（`gen_apply_sql.py` 里 `full: True`），正文 **11,511 字符**，八节（含第 0 步分类、证据双轨、假设登记、面优先级、收敛信号、链合成、触发器表、压缩前落库与报告排序）：

1. **本轮该产出几个意图**：硬底线是「目标未达成且没有任何 open/running 意图」时必须产出至少一个推进意图；其余情况产出 0 个意图要有正当理由（已覆盖 / 等待依赖），不是"少派更稳"的默认。
2. **每次唤醒的决策流程**：读态势 → 判目标 → 只在确有未被覆盖的新方向时补意图；最多 4 条最高价值的，不按空槽凑数。
3. **定档与收尾**：开工第一个动作是定档（第几档 + 突破口候选），档位定义自带在提示词里；定档完成前禁止全量枚举、禁止写除 `[分类:<类别>]` 以外的 fact、禁止调 `hunt/*`。第四档（硬化目标）允许直接收尾，输出「打不进 + 具体原因」；非第四档、目标未 met、预算耗尽时交付「已排除的路 + 还缺什么 + 下一步建议」，不要硬编"已达成"。
4. **槽位、链合成与深度**：`[槽位:*]` 是可复用弹药；`prove_goal` 前核对未消费槽位，存在且目标未达成时禁止以"覆盖度够了"收尾，必须先派合成意图并把 `parent_ids` 指向产出该槽位的意图；意图 `done` 但既无结论也无交接段按 `blocked` 处理；深度判据是跨身份 / 跨面 / 跨资产。
5. **goal 口径**：服务端用于调用/管理核心资源的凭据明文 + 调用地址，必须实测调通一次（200 + 返回内容）才算 met；普通用户 cookie、前端 publishable key、只能看不能调的字符串只作线索。
6. **工具与浏览器**：`list_assets` 参数限制、`insert_assets` 必填字段、`record_fact.asset_ids` 只引用已登记 id；派单时把浏览器用法写进意图——Turnstile 只用 `browser_turnstile`、页面操作优先结构化工具、`engine_effective` 是 `patchright`/`cdp`/`chrome` 都行、`slot` 报当前槽位、只有 `engine_switch_required=true` 才要求换引擎；默认 `engine=patchright` 的 persistent profile，不装扩展、不抢用户 Chrome；同 identity 的 profile 跨任务复用，`browser_status` 回显登录态复用 / 重新登录 + 原因；双账号对照要求 worker 用 `browser_slot` 切 identity；派单前看 `browser_status.capabilities`（cdp 没有 console）。
7. **百战不疲**：连续失败要换面而不是重复同一路径。
8. **报告形态**：过程 finding 随发现随报；目标全部 met 后交付「攻击路径 + 复现 + 影响 + 修复」，只列 finding 不算完成。

## 三、版本与回滚

| agent | 内置 v1 | 本包正文 | 合并后 |
| --- | --- | --- | --- |
| planner | 4,343 字符（不再使用） | 完整 v3 11,511 字符 | 11,511 字符 |
| worker | 1,155 字符 | 追加段 8,635 字符 | 9,792 字符 |

- 源文件：`prompts/planner.md`（完整提示词）、`prompts/worker-v2.md`（追加段）、`prompts/powershell-env.md`（6 个非 planner/worker agent 的 PowerShell 环境段）
- 生成 SQL：`scripts/gen_apply_sql.py` → `db/apply.sql`
- 播种逻辑：ARTEX 的 `EnsurePrompt` 只在 `current_prompt_id IS NULL` 时补版本，所以新版本不会被启动覆盖
- **回滚**：v1 行仍在 `agent_prompts` 表里，改指针即可——

```sql
UPDATE agents SET current_prompt_id = (
  SELECT id FROM agent_prompts WHERE agent_id = agents.id AND version = 1)
WHERE key IN ('planner','worker');
```

## 四、技能可见性（攻击优先）

`scripts/gen_apply_sql.py` 让 worker 满血可见：官方 `api-recon` + `browser-ctl`、`idor-hunt`、`hidden-surface`、`auth-bypass`、`business-logic`、`cred-hunt`、`scope-check`，以及 `finding-gate`、`proof-first`、`chain-synth`、`weaponize`。worker 不只找面，还要裁决、收口、串链和出重放证明；planner 仍拿 `scope-check` + `chain-synth`，reporter 仍拿 `weaponize`，sha1 摘要幂等写入机制不动。

## 五、与技能的分工

| 层 | 载体 | 负责 | 缺层时的表现 |
| --- | --- | --- | --- |
| 试什么 | 技能（hunt/*） | 枚举覆盖面 | 只试两三种就放弃 |
| 算不算 | 技能（discipline/*） | 证据与裁决 | 误报、假阳性、无证据的 finding |
| 串成什么 | 技能（synthesis/*）+ 提示词 v2 | 槽位与收尾 | 三条孤立 finding，合成率为 0 |

**只装技能不改提示词**：worker 不会写槽位标签，planner 也不会读——合成层等于空转。
**只改提示词不装技能**：有槽位但没有可试的清单，TTFF/TTV 不会改善。

两者必须一起上，这是攻击型内核三层的含义。

## 执行环境层（Windows PowerShell）

agent 统一在 Windows PowerShell 5.1+ 下执行命令，不使用非 PowerShell 的 shell 环境。规则写在 worker v2 的「工具调用纪律」与 planner v3 的「Windows PowerShell 纪律」：单引号优先、注意 `$` 插值与反引号转义、复杂命令落成 `.ps1` / `.py`、`curl.exe` 代替别名 `curl`。browser-ctl 自己处理 Windows 路径与 UTF-8 输出，安装脚本同样只要求 PowerShell。

当前执行环境统一为 Windows PowerShell 5.1+：数据库 `tools` 使用 `powershell` shell 描述，6 个非 planner/worker agent 使用 v5 PowerShell 环境段，`gitbash-env` 技能可见性已禁用；worker / planner 与任务模板均包含「首次调用 browser-ctl 前先 `Skill(browser-ctl)`」的解锁规则。
