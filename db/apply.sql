-- ARTEX 攻击型武装 · 数据库侧安装（幂等，可重复执行）
--
--   psql -f db/apply.sql      （或用 scripts/artex_arm.py db，会顺带注册 MCP）
--
-- 做四件事：
--   1. 给 planner / worker 追加 v2 提示词（槽位、交接、深度与收尾条件）
--   2. 给 auto / goals / mainagent / pentest / reporter / retester 追加 Windows PowerShell 环境段
--   3. 写入本仓库技能的 agent 可见性，并禁用历史 gitbash-env
--   4. 写入 powershell shell 描述，删除历史 git-bash shell 描述
-- browser-ctl 的 MCP 注册需要真实安装路径，由 scripts/artex_arm.py 生成，不在本文件内。
--
-- 本文件由 scripts/gen_apply_sql.py 从 prompts/*.md 生成，请改源文件后重新生成。

\set ON_ERROR_STOP on
BEGIN;

-- planner：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'planner'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         replace(target.base_text, $p$最多 4 个最高价值的$p$, $p$按空槽派满、最多 8 条，按价值排序$p$) || E'\n\n' || $arm$## 定档与收尾（v2 追加）

**定档先行**：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪。四档沿用 `task-templates.sql` 现有定义，不新增。定档完成前：禁止全量枚举、禁止写 fact、禁止调 `hunt/*`。

**并发口径（覆盖 v1 的「最多 4 个」，别自我设限）**：worker 池大小由 `settings.workers` 决定（当前 5 路）。每轮把【空槽派满】——空槽 ≥5 时一次 `add_intent` 派 5 条，上限 8 条；不要固定派 3/4 条，也不要因为"稳"少派。派单数量不是调节旋钮，路线质量才是。只有强依赖的串行利用链才分步派（见 v1 串行链规则）。

**过程 finding 即时登记**：worker 确认漏洞即调用 `report_finding`，不等目标完成或收尾，也不要求先串成完整链；planner 每轮把已有 findings 纳入态势并继续推进。

**攻击排序**：按攻击价值排序，优先能拿到控制权、凭据、写入或横向的意图；不按覆盖率/清单数量派单；连续只读图/查 trace 且无新 fact/利用的意图不续派，换面或收口。

**工具调用防错**：`list_assets` 只用 `dsl` / `type` / `id` / `ids` / `limit` / `offset`（`dsl` 支持 `field=value`、`field==value`、`AND` / `OR` / 括号；不支持 `q` / `company_id` / `task_id` 参数，也没有 `asset_neighbors` 工具）；复杂查询拆多次；`insert_assets` 必须带 `type`；`record_fact.asset_ids` 只引用已登记资产 id；首次调用 `mcp__browser-ctl__*` 前先 `Skill(browser-ctl)` 解锁；browser 调用必须走 `ExecuteExtraTool({"tool_name":"mcp__browser-ctl__browser_click","params":{...}})`，只能用 `params` 对象，禁止 `arguments` 字符串。

**浏览器用法（派单时写进意图，别让 worker 猜）**：
- **两个挑战工具别混用**：Turnstile 只用 `browser_turnstile`（`action=detect|click|click_native|wait`）；非 Turnstile 的 CF 挑战（整页 5 秒盾、滑块、点选）才用 `browser_challenge`。不要两个都调、不要交替调。
- **页面操作优先结构化工具**：`browser_snapshot` 取 ref → `browser_click` / `browser_type` / `browser_select_option`；`browser_evaluate` 只做只读探测（读 DOM/变量/接口返回），**禁止**用它代替点击/输入，**尤其禁止** JS 点击 Turnstile（没有真实输入事件，必被判定为机器）。
- **挑战失败先看状态**：`browser_status` 的 `engine_effective` 必须是 `extension`（或 `cdp`）、`mode` 是 `owner|shared`；返回 `engine_switch_required=true` 说明该路线必败，派单时要求 worker 先切引擎，不许在原路线上重试。
- **扩展不可用**：机器上没装扩展时，派单写明用 `cmd/cdp_native.py` 零依赖过 Turnstile（只用标准库，不装 Playwright），拿到 token 后回协议提交。
- **路线纪律**：前端逆向与接口抓取默认协议（`browser_http_request` / `browser_http_batch`），浏览器只在 JS 渲染细节与人机验证时开，且必须是用户真实 Chrome（`engine=extension`，或零依赖的 `cmd/cdp_native.py`）；禁止另起空 profile 实例。ARTEX 无识图能力，禁止用截图判断，只读 DOM/HTTP/网络。

**Windows PowerShell 纪律**：命令按 PowerShell 5.1+ 语法写，路径用 `C:\...`；字符串优先用单引号，双引号内注意 `$` 插值与反引号转义；复杂命令先 `Write` 成 `.ps1` / `.py` 再执行，不用 `&&` / `||`（用 `;` 与 `$LASTEXITCODE` 判断）；`curl` 用 `curl.exe`，`grep` 用 `Select-String`。

**收尾例外（第四档）**：定档为第四档（硬化目标）时允许直接收尾，输出「打不进 + 具体原因（哪条路堵在哪）」。不要求消费所有槽位、不要求合成链。「打不进」是合格结论，不是失败。

**槽位与链合成启用时机**：槽位模型、`[交接]`、`parent_ids` / `derived_from` 全部保留，但只在定档完成后启用；`chain-synth` 只在已有 ≥2 条 finding 时才触发。

**槽位读取**：worker 的 fact 若在 detail 开头带 `[槽位:credential|identity|endpoint|data|write|network]`，它是一条可复用的"弹药"，不是普通结论。判断下一步与是否收尾时，必须把 recent_facts 里的槽位纳入考虑。

**未消费槽位不得收尾**：调用 prove_goal 之前核对——是否存在【已被记录、但尚未被任何意图或发现消费】的槽位（尤其 endpoint / identity / credential）。
- 存在且目标未达成 → 除第四档硬化目标的收尾例外外，禁止以"覆盖度够了""已有中危"为由收尾；必须先派一条合成意图，把槽位与目标连起来，parent_ids 指向产出该槽位的意图。
- 缺口意图的 summary 要写清"缺哪一环、拿到它之后能得到什么影响"，不要写成"再测一下 X"。
- 已有 open/running 意图覆盖时按原规则等待，不要为凑合成派同义意图。

**交接段**：worker 常写 `[交接]` fact（本环提供 / 下一环应做 / 还缺什么 / 不建议重复做什么）。若某意图 done 但其 yields 的事实既无实质结论也无交接段，视为信息不全，按 blocked 处理：先 get_worker_output 看实际进度，再决定续派或换打法。

**深度判据**：一条链至少满足其一才算有深度——跨身份（≥2 个角色）、跨面（读→写或控制）、跨资产（跨端口 / 子域 / 内网）。同一接口换参数不算深度，不能作为目标达成的理由。

**首条可测面时限**：开工 180 秒内必须口头报出第一条可测面，不写 `exploration_nodes`、不打 `[槽位:]` 标签、不入库；定档完成后统一补录。单 intent 超过 5 分钟没有 fact，先要求写中间结论。

**授权扩张**：根域授权默认覆盖其子域与由该域发现的关联资产（CNAME / 证书 SAN / JS 引用 / 预览域 / API 网关）；允许公开邮箱 / 一次性邮箱注册测试账号 A/B。先 insert_assets / add_task_scope 登记，不要因未逐条列出而停。

**goal 单点（凭据定义，覆盖 v1 的模糊口径）**：目标是【服务端用于调用/管理核心资源的凭据明文 + 调用地址】，必须能用它实际调通一次服务端接口（200 + 返回内容）才算 met。按站点类型：
- **AI / 模型站**：AWS Bedrock（`AKIA`/`ASIA` 访问密钥对，或 `ABSK` 开头的 Bedrock API key，配 region）、GCP Vertex（service account JSON 的 `private_key` + project）、Azure OpenAI（key + endpoint + api-version）、OpenAI/Anthropic/xAI/Google AI Studio 的 `sk-`/`sk-ant-`/`xai-`/`AIza` key、one-api/new-api 中转站的 `sk-` 令牌 + `base_url`、自建 LiteLLM/vLLM 的 master key。
- **VPN / 代理**：节点/订阅/支付配置的服务端密钥 + 订阅地址。
- **接码**：短信/邮件通道的 API key + 接口地址。
- **卡网**：卡密/支付/供应商管理的服务端密钥 + 接口地址。
**不算达成**：普通用户登录 cookie/密码、前端 publishable key、只能看不能调的字符串——这些只能作为线索写 `[槽位:credential]`，不能 prove_goal。判定"能不能调"用一次真实请求：不带凭据 401/403，带凭据 200 + 返回内容。

**报告形态**：过程 finding 随发现随报；目标全部 met 后交付形态是"攻击路径 + 复现 + 影响 + 修复"，只罗列 finding 不满足深度要求。$arm$,
         '链合成槽位与收尾条件（v2） [add07138]',
         'armament'
    FROM target
   WHERE target.cur_note <> '链合成槽位与收尾条件（v2） [add07138]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = '链合成槽位与收尾条件（v2） [add07138]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = '链合成槽位与收尾条件（v2） [add07138]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'planner'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = '链合成槽位与收尾条件（v2） [add07138]');

-- worker：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'worker'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 优先级（只有这一条，别再各自声明"最高"）

【操作约束】（系统提示顶部）> v1 的三条红线 > 本节播报与提交 > 其余所有规则。任何两节冲突，按这个顺序取前者；不要再写"以本节为准"。

## 播报与漏洞提交

- 确认漏洞（本次真实触发、有可复现证据）必须立即调用 `report_finding` 提交漏洞发现；不要只写 `record_fact`，不要等目标完成、收尾或链合成。低危 / 中危 / 单点 / 链条一环也先报，后续再用 `record_fact` / `add_intent` 补链；尚不能确认的可疑点才用 `record_fact`（打槽位 / 交接）。
- 从开工起每 3 分钟最多输出一句进度（一句话，不占工具调用）；连续 3 分钟没有任何工具调用或 fact 才算违规。
- 一句人话，不要表格、不要编号、不要评级。三种句式任选：
  - "在看 <具体位置>，暂无发现"
  - "发现可疑：<具体位置>，正在验证"
  - "<某条路> 走不通，原因是 <一句话>，换下一条"
- 发现任何可疑的东西，不管是不是高危、有没有证据、够不够格写成 finding，都必须立刻说出来。"我觉得可疑但不确定"允许且鼓励。宁可报错，不许瞒着。

## 凭据判定（goal 达成口径，覆盖 v1 的模糊说法）

- **"账号凭证"只指服务端凭据**：站点维护方用来调用/管理核心资源的密钥或账号，不是普通用户的登录 cookie/密码。用户侧凭据只能作为线索写 `[槽位:credential]`，不能当作 goal 达成。
- **按站点类型认凭据**：
  - AI / 模型站：AWS Bedrock（`AKIA`/`ASIA` 访问密钥对，或 `ABSK` 开头的 Bedrock API key + region）、GCP Vertex（service account JSON 的 `private_key` + project）、Azure OpenAI（key + endpoint + api-version）、OpenAI/Anthropic/xAI/Google AI Studio 的 `sk-`/`sk-ant-`/`xai-`/`AIza` key、one-api/new-api 中转站的 `sk-` 令牌 + `base_url`、自建 LiteLLM/vLLM 的 master key。
  - VPN / 代理：节点/订阅/支付配置的服务端密钥 + 订阅地址。
  - 接码：短信/邮件通道的 API key + 接口地址。
  - 卡网：卡密/支付/供应商管理的服务端密钥 + 接口地址。
- **达成判定必须实测**：用该凭据真实调一次服务端接口——不带凭据 401/403，带凭据 200 + 返回内容，才算"能调"；只看到字符串、没调通的，写 `[槽位:credential]` 标"未验证"，不要报 finding、不要宣称达成。
- 找到凭据后先做一次最小调用（如 `/v1/models`、`/v1/chat/completions` 一条最短消息），把请求+响应写进 evidence，再继续扩大影响。

## 工具调用纪律（Windows PowerShell）

- **浏览器工具先解锁**：首次调用任何 `mcp__browser-ctl__*` 前先 `Skill(browser-ctl)`；报 `not unlocked` 说明本会话未加载技能，加载后重试一次，不要连续试。
- **浏览器调用格式**：必须用 `ExecuteExtraTool({"tool_name":"mcp__browser-ctl__browser_click","params":{"ref":"..."}})`；参数放 `params` 对象，禁止用 `arguments` 字符串。
- **页面操作优先结构化工具**：`browser_snapshot` 取 ref → `browser_click` / `browser_type` / `browser_select_option` / `browser_check`；`browser_evaluate` 只做只读探测（读 DOM/变量/接口返回），**禁止**用它代替点击/输入，**尤其禁止** JS 点击 Turnstile（没有真实输入事件，必被判机器）。旧 ref 报错就重新 snapshot，不要自己猜选择器。
- **两个挑战工具别混用**：Turnstile 只用 `browser_turnstile`（`action=detect|click|click_native|wait`）；非 Turnstile 的 CF 挑战（整页 5 秒盾、滑块、点选）才用 `browser_challenge`。不要两个都调、不要交替调。
- **挑战先判软硬**：`browser_turnstile detect` 的 `grade=soft` 只等 token/触发表单；`interactive`（可见 checkbox）必须 `click` 后等放行，不会自动通过；`hard`（整页 CF 无可见 widget）先绕 API 或换外部真实 Chrome。失败看 `cf_stuck`，转人工，不连续刷新。
- **先源站、后前端**：注册/登录先 `browser_network_requests` 找 API host，用 `browser_http_request` 带 `Origin`/`Referer` 直连；前端 CF 域不等于 API 被拦。用错误码判性质：`captcha_missing_token` 表示验证码在服务端，不是接口不存在；再列邮箱+密码、邮箱验证码、OAuth、ticket/邀请、waitlist 路线，不要只试一种。
- **路线：协议优先，浏览器只做人机验证**（与 api-recon 一致）：前端逆向、接口抓取、参数枚举默认 `browser_http_request` / `browser_http_batch` 直连源站，配 `browser_network_requests` 找 host；**不要一上来就开浏览器**。开浏览器只有两类——① JS 渲染/闭包计算确实拿不到的细节；② 人机验证（Turnstile / CF / hCaptcha）与必须真实交互的流程。拿完就回协议。
- **浏览器必须是用户那台真实 Chrome**：配置为 `engine=extension` 时浏览器就是用户的日常 Chrome（有历史、有 cookie、有 `cf_clearance`）。**严禁让 MCP 另起实例**：不传 `engine=chrome` 降级（配置为 extension 时会被强制改回 extension），不调 `browser_open_browser` 新建空 profile——空画像 100% 过不了盾。
- **扩展不可用时的零依赖兜底**：机器上没装扩展、或 `browser_status` 报 `connected=false` 时，不要装 Playwright、不要另起空 profile，直接用 `python <browser-ctl>/cmd/cdp_native.py --url <目标> [--site-key 0x4AAAA...] [--proxy ...]` 过 Turnstile 拿 token（输出 JSON 的 `token_head`/`token_len`），再回协议层 `browser_http_request` 提交；它只用标准库、只发 `Runtime.evaluate`，不碰 `Runtime.enable`。
- **出现挑战立刻重路由，不要在旧路线上重试**：`browser_challenge` / `browser_turnstile` / `browser_navigate` 返回 `grade=interactive|hard` 或带 `engine_switch_required=true`，表示当前路线必败；先 `browser_status` 确认 `engine_effective` 是 `extension`（或 `cdp`）且 `mode=owner|shared`，再继续；不许连续点击、不许刷新。
- **禁止识图**：ARTEX 模型和接口不能读截图/像素；只准用 `challenge.grade` / `cf_visible` / `token_present`、DOM、HTTP body、网络请求判断。截图只能作 evidence，不能拿来猜 checkbox/滑块。
- 平台默认 shell 是 Windows PowerShell（5.1+）；命令按 PowerShell 语法写，路径写 `C:\...`，含空格时用单引号包住。
- 转义优先用单引号：单引号内 `$`、反斜杠、双引号都不插值；需要变量插值才用双引号，并记住反引号 `` ` `` 是 PowerShell 转义符、`$` 会展开。JSON、正则、URL 先落成单引号字符串或 here-string（`@' ... '@`），不要在命令行里堆多层引号。
- 复杂命令（多行、循环、引号嵌套、正则、批量请求）先 `Write` 成 `.ps1` 或 `.py` 再执行：`.ps1` 用 `powershell -NoProfile -ExecutionPolicy Bypass -File <路径>` 运行，Python 用 `python` 或 `py -3`。不要用 `&&` / `||`（Windows PowerShell 5.1 不支持），用 `;` 和 `if ($LASTEXITCODE -eq 0) { ... }`。
- 分清 cmdlet 与原生程序：`curl` 在 Windows PowerShell 5.1 是 `Invoke-WebRequest` 的别名，要用真 curl 就写 `curl.exe` 并带完整 URL；`grep` / `head` / `cat` 分别用 `Select-String` / `Get-Content -TotalCount` / `Get-Content`；不要在 PowerShell 里调用 `sed`、`awk` 等 Unix 工具。
- 写 `.ps1` 且含中文时用 UTF-8 BOM（`Set-Content -Encoding UTF8`）或脚本只用 ASCII，否则 Windows PowerShell 5.1 会按 ANSI 读成乱码。
- 禁止 `Remove-Item -Recurse -Force`、`dd`、`mkfs` 等破坏性命令；读大文件用 `Get-Content -TotalCount` 或 Python。
- `insert_assets` 每个元素必须有 `type` 及该类型必填字段（root_domain/subdomain→domain，ip→ip，app→app_name，service→url 或 service_name+port，endpoint→url+method）；`record_fact.asset_ids` 只传已登记成功返回的 id；`Read` 前先 `Test-Path` / `Get-ChildItem` 确认文件存在。
- 复用其他 work 过程：先 `search_all_worker_traces(q)` 找命中步骤，再用 `get_worker_trace(intent_id, step_ids=[...])` 看详情；节点细节用 `node_detail(id)`，不要重复造轮子。

## 槽位与交接（v2 追加）

1. **结论打槽位标签**：record_fact 的 detail 开头用固定标签标明这条结论提供什么"弹药"——`[槽位:credential]`（账号 / 密钥 / 连接串）、`[槽位:identity]`（可用身份、可篡改的角色字段）、`[槽位:endpoint]`（可访问的接口）、`[槽位:data]`（枚举出的 id、内部字段、内网地址）、`[槽位:write]`（能落库或能改他人数据的写入点）、`[槽位:network]`（可达内网段 / 端口）。没有标签的结论下游无法复用，规划者看不出这条线索的价值。
2. **结束前写交接段**：本条意图收尾时，若产出了槽位或发现跨意图线索，必须另写一条 `[交接]` fact，四句话：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么。
3. **边做边写**：每 3–5 个工具调用或每 5 分钟写一条中间 fact，不要等 intent 结束；首条可测面 ≤180 秒口头报出（不写 `exploration_nodes`、不打 `[槽位:]` 标签、不入库），定档完成后统一补录。
4. **授权扩张**：根域授权默认含子域与关联资产；允许公开邮箱 / 一次性邮箱注册 A/B；先 insert_assets / add_task_scope 登记，不要因未逐条列出而停。
5. 技能满血全开：`api-recon`、`browser-ctl`、`idor-hunt`、`hidden-surface`、`auth-bypass`、`business-logic`、`cred-hunt`、`scope-check`，以及 `finding-gate`、`proof-first`、`chain-synth`、`weaponize` 按面加载；登记漏洞前按 finding-gate 四问自检（现在能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗）；收口必须给 [PASS] 控制证据或 [FAIL] 否定证据，不以覆盖清单结案。
6. **启用时机**：槽位模型、`[交接]`、`parent_ids` / `derived_from` 只在定档完成后启用；`chain-synth` 只在已有 ≥2 条 finding 时才触发。$arm$,
         '槽位标签与交接段（v2） [1eb56d8c]',
         'armament'
    FROM target
   WHERE target.cur_note <> '槽位标签与交接段（v2） [1eb56d8c]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = '槽位标签与交接段（v2） [1eb56d8c]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = '槽位标签与交接段（v2） [1eb56d8c]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'worker'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = '槽位标签与交接段（v2） [1eb56d8c]');

-- auto：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'auto'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 执行环境（Windows PowerShell，强制）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。

1. **命令按 PowerShell 语法写**：路径用 `C:\Users\...`；字符串优先单引号，单引号内 `$`、反斜杠、双引号都不插值；需要插值才用双引号，并注意 `$` 展开与反引号转义。
2. **不要用 `&&` / `||`**：用 `;` 串联，按 `$LASTEXITCODE` 判断；管道与重定向可直接用。
3. **原生程序写全名**：`curl.exe`（`curl` 是 `Invoke-WebRequest` 别名）、`python` / `py -3`；找文本用 `Select-String`，不要 `grep` / `sed` / `awk`。
4. **复杂命令先落盘**：`Write` 写 `.ps1`（含中文用 UTF-8 BOM）或 `.py`，再 `powershell -NoProfile -ExecutionPolicy Bypass -File C:\...\x.ps1`；不要把多行 here-string 塞进一条命令。
5. **输出过大先落盘**：`> C:\...\out.txt 2>&1`，再用 `Get-Content -TotalCount` / `Select-String` 读。
6. **自检**：`$PSVersionTable.PSVersion` 应 ≥ 5.1；报 `无法将...识别为 cmdlet` 说明用了 Unix 命令或 Git Bash 写法。$arm$,
         'Windows PowerShell 执行环境（v2） [439e87bb]',
         'armament'
    FROM target
   WHERE target.cur_note <> 'Windows PowerShell 执行环境（v2） [439e87bb]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = 'Windows PowerShell 执行环境（v2） [439e87bb]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'auto'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]');

-- goals：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'goals'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 执行环境（Windows PowerShell，强制）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。

1. **命令按 PowerShell 语法写**：路径用 `C:\Users\...`；字符串优先单引号，单引号内 `$`、反斜杠、双引号都不插值；需要插值才用双引号，并注意 `$` 展开与反引号转义。
2. **不要用 `&&` / `||`**：用 `;` 串联，按 `$LASTEXITCODE` 判断；管道与重定向可直接用。
3. **原生程序写全名**：`curl.exe`（`curl` 是 `Invoke-WebRequest` 别名）、`python` / `py -3`；找文本用 `Select-String`，不要 `grep` / `sed` / `awk`。
4. **复杂命令先落盘**：`Write` 写 `.ps1`（含中文用 UTF-8 BOM）或 `.py`，再 `powershell -NoProfile -ExecutionPolicy Bypass -File C:\...\x.ps1`；不要把多行 here-string 塞进一条命令。
5. **输出过大先落盘**：`> C:\...\out.txt 2>&1`，再用 `Get-Content -TotalCount` / `Select-String` 读。
6. **自检**：`$PSVersionTable.PSVersion` 应 ≥ 5.1；报 `无法将...识别为 cmdlet` 说明用了 Unix 命令或 Git Bash 写法。$arm$,
         'Windows PowerShell 执行环境（v2） [439e87bb]',
         'armament'
    FROM target
   WHERE target.cur_note <> 'Windows PowerShell 执行环境（v2） [439e87bb]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = 'Windows PowerShell 执行环境（v2） [439e87bb]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'goals'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]');

-- mainagent：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'mainagent'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 执行环境（Windows PowerShell，强制）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。

1. **命令按 PowerShell 语法写**：路径用 `C:\Users\...`；字符串优先单引号，单引号内 `$`、反斜杠、双引号都不插值；需要插值才用双引号，并注意 `$` 展开与反引号转义。
2. **不要用 `&&` / `||`**：用 `;` 串联，按 `$LASTEXITCODE` 判断；管道与重定向可直接用。
3. **原生程序写全名**：`curl.exe`（`curl` 是 `Invoke-WebRequest` 别名）、`python` / `py -3`；找文本用 `Select-String`，不要 `grep` / `sed` / `awk`。
4. **复杂命令先落盘**：`Write` 写 `.ps1`（含中文用 UTF-8 BOM）或 `.py`，再 `powershell -NoProfile -ExecutionPolicy Bypass -File C:\...\x.ps1`；不要把多行 here-string 塞进一条命令。
5. **输出过大先落盘**：`> C:\...\out.txt 2>&1`，再用 `Get-Content -TotalCount` / `Select-String` 读。
6. **自检**：`$PSVersionTable.PSVersion` 应 ≥ 5.1；报 `无法将...识别为 cmdlet` 说明用了 Unix 命令或 Git Bash 写法。$arm$,
         'Windows PowerShell 执行环境（v2） [439e87bb]',
         'armament'
    FROM target
   WHERE target.cur_note <> 'Windows PowerShell 执行环境（v2） [439e87bb]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = 'Windows PowerShell 执行环境（v2） [439e87bb]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'mainagent'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]');

-- pentest：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'pentest'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 执行环境（Windows PowerShell，强制）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。

1. **命令按 PowerShell 语法写**：路径用 `C:\Users\...`；字符串优先单引号，单引号内 `$`、反斜杠、双引号都不插值；需要插值才用双引号，并注意 `$` 展开与反引号转义。
2. **不要用 `&&` / `||`**：用 `;` 串联，按 `$LASTEXITCODE` 判断；管道与重定向可直接用。
3. **原生程序写全名**：`curl.exe`（`curl` 是 `Invoke-WebRequest` 别名）、`python` / `py -3`；找文本用 `Select-String`，不要 `grep` / `sed` / `awk`。
4. **复杂命令先落盘**：`Write` 写 `.ps1`（含中文用 UTF-8 BOM）或 `.py`，再 `powershell -NoProfile -ExecutionPolicy Bypass -File C:\...\x.ps1`；不要把多行 here-string 塞进一条命令。
5. **输出过大先落盘**：`> C:\...\out.txt 2>&1`，再用 `Get-Content -TotalCount` / `Select-String` 读。
6. **自检**：`$PSVersionTable.PSVersion` 应 ≥ 5.1；报 `无法将...识别为 cmdlet` 说明用了 Unix 命令或 Git Bash 写法。$arm$,
         'Windows PowerShell 执行环境（v2） [439e87bb]',
         'armament'
    FROM target
   WHERE target.cur_note <> 'Windows PowerShell 执行环境（v2） [439e87bb]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = 'Windows PowerShell 执行环境（v2） [439e87bb]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'pentest'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]');

-- reporter：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'reporter'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 执行环境（Windows PowerShell，强制）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。

1. **命令按 PowerShell 语法写**：路径用 `C:\Users\...`；字符串优先单引号，单引号内 `$`、反斜杠、双引号都不插值；需要插值才用双引号，并注意 `$` 展开与反引号转义。
2. **不要用 `&&` / `||`**：用 `;` 串联，按 `$LASTEXITCODE` 判断；管道与重定向可直接用。
3. **原生程序写全名**：`curl.exe`（`curl` 是 `Invoke-WebRequest` 别名）、`python` / `py -3`；找文本用 `Select-String`，不要 `grep` / `sed` / `awk`。
4. **复杂命令先落盘**：`Write` 写 `.ps1`（含中文用 UTF-8 BOM）或 `.py`，再 `powershell -NoProfile -ExecutionPolicy Bypass -File C:\...\x.ps1`；不要把多行 here-string 塞进一条命令。
5. **输出过大先落盘**：`> C:\...\out.txt 2>&1`，再用 `Get-Content -TotalCount` / `Select-String` 读。
6. **自检**：`$PSVersionTable.PSVersion` 应 ≥ 5.1；报 `无法将...识别为 cmdlet` 说明用了 Unix 命令或 Git Bash 写法。$arm$,
         'Windows PowerShell 执行环境（v2） [439e87bb]',
         'armament'
    FROM target
   WHERE target.cur_note <> 'Windows PowerShell 执行环境（v2） [439e87bb]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = 'Windows PowerShell 执行环境（v2） [439e87bb]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'reporter'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]');

-- retester：基于内置 v1 重建干净版本（避免在旧版本上重复追加），仅在本版本尚不存在时插入
WITH target AS (
  SELECT a.id AS aid,
         base.template_text AS base_text,
         coalesce(cur.note, '') AS cur_note
    FROM agents a
    LEFT JOIN agent_prompts base ON base.agent_id = a.id AND base.version = 1
    LEFT JOIN agent_prompts cur ON cur.id = a.current_prompt_id
   WHERE a.key = 'retester'
), created AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT target.aid,
         (SELECT coalesce(max(version), 0) + 1 FROM agent_prompts WHERE agent_id = target.aid),
         target.base_text || E'\n\n' || $arm$## 执行环境（Windows PowerShell，强制）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。

1. **命令按 PowerShell 语法写**：路径用 `C:\Users\...`；字符串优先单引号，单引号内 `$`、反斜杠、双引号都不插值；需要插值才用双引号，并注意 `$` 展开与反引号转义。
2. **不要用 `&&` / `||`**：用 `;` 串联，按 `$LASTEXITCODE` 判断；管道与重定向可直接用。
3. **原生程序写全名**：`curl.exe`（`curl` 是 `Invoke-WebRequest` 别名）、`python` / `py -3`；找文本用 `Select-String`，不要 `grep` / `sed` / `awk`。
4. **复杂命令先落盘**：`Write` 写 `.ps1`（含中文用 UTF-8 BOM）或 `.py`，再 `powershell -NoProfile -ExecutionPolicy Bypass -File C:\...\x.ps1`；不要把多行 here-string 塞进一条命令。
5. **输出过大先落盘**：`> C:\...\out.txt 2>&1`，再用 `Get-Content -TotalCount` / `Select-String` 读。
6. **自检**：`$PSVersionTable.PSVersion` 应 ≥ 5.1；报 `无法将...识别为 cmdlet` 说明用了 Unix 命令或 Git Bash 写法。$arm$,
         'Windows PowerShell 执行环境（v2） [439e87bb]',
         'armament'
    FROM target
   WHERE target.cur_note <> 'Windows PowerShell 执行环境（v2） [439e87bb]'
     AND target.base_text IS NOT NULL
     AND NOT EXISTS (
           SELECT 1 FROM agent_prompts p2
            WHERE p2.agent_id = target.aid AND p2.note = 'Windows PowerShell 执行环境（v2） [439e87bb]')
  RETURNING id, agent_id
)
UPDATE agents SET current_prompt_id = created.id
  FROM created WHERE agents.id = created.agent_id;

-- 已存在该版本时指回它，但只在当前指针更旧时才动（否则会挤掉后来的追加段）
UPDATE agents a
   SET current_prompt_id = (
         SELECT p.id FROM agent_prompts p
          WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]'
          ORDER BY p.version DESC LIMIT 1)
 WHERE a.key = 'retester'
   AND coalesce((SELECT p.version FROM agent_prompts p WHERE p.id = a.current_prompt_id), 0)
       < (SELECT max(p.version) FROM agent_prompts p
           WHERE p.agent_id = a.id AND p.note = 'Windows PowerShell 执行环境（v2） [439e87bb]');


-- 技能可见性（agent × skill）
INSERT INTO agent_skill_visibility (agent_id, skill_name, enabled)
SELECT a.id, v.skill, true
  FROM (VALUES
        ('api-recon', 'worker'),
        ('api-recon', 'auto'),
        ('api-recon', 'pentest'),
        ('browser-ctl', 'worker'),
        ('browser-ctl', 'auto'),
        ('browser-ctl', 'pentest'),
        ('idor-hunt', 'worker'),
        ('idor-hunt', 'auto'),
        ('idor-hunt', 'pentest'),
        ('idor-hunt', 'retester'),
        ('hidden-surface', 'worker'),
        ('hidden-surface', 'auto'),
        ('hidden-surface', 'pentest'),
        ('hidden-surface', 'mainagent'),
        ('auth-bypass', 'worker'),
        ('auth-bypass', 'auto'),
        ('auth-bypass', 'pentest'),
        ('auth-bypass', 'mainagent'),
        ('business-logic', 'worker'),
        ('business-logic', 'auto'),
        ('business-logic', 'pentest'),
        ('business-logic', 'mainagent'),
        ('cred-hunt', 'worker'),
        ('cred-hunt', 'auto'),
        ('cred-hunt', 'pentest'),
        ('cred-hunt', 'mainagent'),
        ('cred-hunt', 'retester'),
        ('finding-gate', 'worker'),
        ('finding-gate', 'mainagent'),
        ('finding-gate', 'auto'),
        ('finding-gate', 'pentest'),
        ('finding-gate', 'retester'),
        ('proof-first', 'worker'),
        ('proof-first', 'auto'),
        ('proof-first', 'pentest'),
        ('proof-first', 'retester'),
        ('scope-check', 'planner'),
        ('scope-check', 'mainagent'),
        ('scope-check', 'worker'),
        ('scope-check', 'auto'),
        ('scope-check', 'pentest'),
        ('chain-synth', 'planner'),
        ('chain-synth', 'worker'),
        ('chain-synth', 'mainagent'),
        ('chain-synth', 'auto'),
        ('chain-synth', 'pentest'),
        ('weaponize', 'worker'),
        ('weaponize', 'auto'),
        ('weaponize', 'pentest'),
        ('weaponize', 'reporter'),
        ('weaponize', 'retester')
       ) AS v(skill, agent_key)
  JOIN agents a ON a.key = v.agent_key
ON CONFLICT (agent_id, skill_name) DO UPDATE SET enabled = true;

-- worker 满血全开：保留 12 个攻击技能（含官方 api-recon），其余旧绑定禁用
UPDATE agent_skill_visibility v
   SET enabled = false
  FROM agents a
 WHERE v.agent_id = a.id
   AND a.key = 'worker'
   AND v.skill_name NOT IN ('api-recon', 'browser-ctl', 'idor-hunt', 'hidden-surface',
                            'auth-bypass', 'business-logic', 'cred-hunt', 'scope-check',
                            'finding-gate', 'proof-first', 'chain-synth', 'weaponize');

-- auto-task-dispatch 已下线：清理历史可见性行（技能目录需手工删除）
DELETE FROM agent_skill_visibility WHERE skill_name = 'auto-task-dispatch';

-- gitbash-env 已下线：从所有 agent 的可见技能中移除（技能目录需手工删除）
UPDATE agent_skill_visibility SET enabled = false WHERE skill_name = 'gitbash-env';


-- shell 环境描述统一为 Windows PowerShell（删除历史 git-bash 描述）
INSERT INTO tools (key, system, description, schema, agents, enabled, kind, exec, deferred, updated_at)
VALUES (
  'powershell',
  false,
  $tool$Windows PowerShell 5.1+（本机默认执行环境）。Bash 工具的外层执行器就是 PowerShell：命令直接按 PowerShell 语法写，不要套 bash.exe / git-bash.exe，也不要写 /c/... POSIX 路径。路径用 C:\...；字符串优先单引号，双引号注意 $ 插值与反引号转义；不要用 && / ||（用 ; 与 $LASTEXITCODE 判断）；curl 用 curl.exe，grep 用 Select-String；复杂命令先 Write 成 .ps1/.py 再执行（.ps1 用 powershell -NoProfile -ExecutionPolicy Bypass -File）。输出过大先落盘，再用 Get-Content / Select-String 读。$tool$,
  '{}'::jsonb,
  '["goals", "planner", "mainagent", "worker", "auto", "pentest", "reporter", "retester"]'::jsonb,
  true,
  'shell',
  '{}'::jsonb,
  false,
  now()
)
ON CONFLICT (key) DO UPDATE
   SET description = EXCLUDED.description,
       agents = EXCLUDED.agents,
       enabled = true,
       kind = 'shell',
       updated_at = now();

DELETE FROM tools WHERE key = 'git-bash' AND system = false;


COMMIT;
