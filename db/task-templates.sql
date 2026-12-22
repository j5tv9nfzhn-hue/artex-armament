-- ARTEX 任务模板：四类授权站点 × 满血标准
-- 由 scripts/gen_task_templates.py 生成，请改脚本后重新生成，不要手改本文件。
-- 幂等：分类按 nkey upsert，模板按 nkey upsert；只清理本仓库早期的 arm-* 原型模板。
-- 满血口径统一：技能按面加载 + browser-ctl 强制取证 + baseline/proof 证据门槛 +
--               槽位标签与 [交接] + 根域扩张 + goal 单点 + 双身份对照。

BEGIN;

-- ① 任务分类四类
INSERT INTO task_categories(name, nkey) VALUES ($c$AI 多模型 / 云构建$c$, 'cat-ai-cloud') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();
INSERT INTO task_categories(name, nkey) VALUES ($c$VPN / 代理$c$, 'cat-vpn-proxy') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();
INSERT INTO task_categories(name, nkey) VALUES ($c$手机号 / 邮箱接码$c$, 'cat-sms-mail') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();
INSERT INTO task_categories(name, nkey) VALUES ($c$卡网 / 号池$c$, 'cat-cardpool') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();

-- ② 清理早期原型模板（arm-* 四个；本仓库不再维护快/验证/覆盖三种轻量版）
DELETE FROM task_templates WHERE nkey IN ('arm-standard', 'arm-verify', 'arm-coverage', 'arm-fast');

-- ③ 四类满血模板
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$AI 多模型对话 / 云构建 · 满血标准$n$, 'ful-ai-cloud', $d$满血攻击运行：攻击技能全开 + 浏览器/MCP 取证 + 控制证据优先；授权面按根域扩张，goal 单点。

【满血门槛（四类通用，不允许简化）】
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止调 hunt/*。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]（SaaS / 电商 / API 网关 / 内部系统 / 纯静态；四类业务模板另标 AI 云构建 / VPN 代理 / 接码 / 卡网），detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；判为四类之外显式输出，不硬套模板；分类 → 模板/面：AI 云构建 → ful-ai-cloud、VPN/代理 → ful-vpn-proxy、接码 → ful-sms-mail、卡网 → ful-cardpool，其余按对应高价值面选择。播报：从开工起每 3 分钟必须说一句人话进度，发现任何可疑立刻说出来。

## 验证前置（硬规则，优先于枚举完整性）
1. 首条可测面出现即起短验证 intent，不得等全量枚举。
   可测面 = 任一 [槽位:endpoint] / [槽位:identity] / [槽位:credential] 落库。
2. 短验证 intent 必须写死三要素，缺一不派单：
   - 成功条件：能判真/假的单一断言（例：A 的请求换 B 的 ID 返回 200+数据）
   - 工具预算：调用上限 + 停止条件
   - 停止条件：命中即停 / 预算耗尽即停，不外溢
3. 验证与侦察同时在场、按槽位排队：验证 intent 不阻塞长尾侦察 intent 的派单，二者同时在场；但同一槽位内的浏览器调用按槽位串行排队，不承诺同时执行。
4. 若已有可测面却只跑枚举、未派验证，视为规程违反，须在 [交接] 里写明原因。

## 攻击性增补（硬规则）
- 证据双轨：每条 fact 的 detail 开头先写 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断），再写 [槽位:...] 等标签；report_finding 至少一条 C 级证据，否则标「待复现」；W 级单独成节标「待复现」。
- 压缩前强制落库：收到 compaction 信号或单环工具调用超过 12 次时，必须先 record_fact + 写 [交接]，再继续；顺序不可颠倒；compaction 前 60 秒内必须有 fact 落库。
- 假设登记：允许写 [假设:<内容>] fact，必带依据 / 最便宜验证方法 / 若成立的影响；planner 每轮优先挑最便宜的未验证假设派短 intent；验证后回填 →已证实 / →已排除；报告区分已证实/已排除。
- 面优先级：面落库带 [面:<url>|score=<n>]（认证暴露面 / 数据敏感度 / 可利用性 / 观测成本，0–10）；planner 按分排序派 intent，前 5 个 intent 的目标面平均分 > 全量平均分。
- 双账号槽位：[槽位:identity] 必须带「可用于双账号对照」标记；注册路线探测结果单独落 fact；需要双账号对照的验证 intent 开工前先读已落地账号槽位。
- 收敛信号：收尾时输出三个黑盒信号当前值——① 滑动窗口内新增 [槽位:endpoint] 增速低于阈值；② 枚举源交叉一致性（bundle 路由表 / sitemap / 目录探测 / 历史流量，任两路差集为空即该源榨干）；③ 连续 N 次 intent 无新增 fact 且槽位无增长；未达阈值而收尾需显式标注「面未饱和 + 原因」。
- 链合成：每落一条 fact 即判断能否挂到现有链上，挂不上就起缺口意图；[交接] 用结构化四字段（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；跨资产优先，凭据槽位落地后再切跨身份；合成率实时可查。
- 黑盒信号 → 技能触发器：CORS * + 凭据 / 数字 ID → idor-hunt；自定义身份头 / 401 vs 403 / OPTIONS → auth-bypass；bundle 路由表与 sitemap 差集 / 未上线路由 / robots 差集 / .git / .env / /graphql / *.js.map / /swagger / /openapi.json / /v3/api-docs → hidden-surface（发现类）；sk- / AKIA / base_url / 中转站域名 / 错误回显 key 前缀 / 公开 status/health 端点 → cred-hunt；状态机跳步 / 客户端价格数量权限判定 → business-logic。看到信号立即加载对应技能，不等阶段推进。
- 凭据可用性判定：发现凭据后只做只读探测——存活判定（一次只读调用：list/models、whoami、get-caller-identity 类）、权限范围判定（能读到什么级别，不做写入/删除/计费类操作）；回填 [槽位:credential] → [凭据:<类型>|存活=<是/否>|权限=<范围>]。
- 报告价值排序与去重：report_finding 前按 TTW-C 排序、按同根因去重、每条附 evidence 路径与最小复现步骤；W 级单独成节标「待复现」；报告无重复条目、每条 finding 有 evidence 路径、C/W 分层清晰。

1. 开工先加载 scope-check 并完成定档；命中可测面按面加载攻击技能（worker 满血全开 api-recon / browser-ctl / idor-hunt / hidden-surface / auth-bypass / business-logic / cred-hunt / scope-check / finding-gate / proof-first / chain-synth / weaponize；按面加载，不按覆盖度凑单）——接口面收集 → api-recon；出现 id/uuid/订单号/资源归属参数 → idor-hunt；出现 401/403/权限校验/角色字段 → auth-bypass；前端 bundle 出现 /admin、隐藏路由、调试开关 → hidden-surface；出现价格/库存/优惠券/限额/次数 → business-logic；出现 api_key / sk- / AKIA / base_url / secret 明文 → cred-hunt；进入验证阶段按「先命名成功条件、跟完 3xx、终态断言、连败三次换维度」执行；串链与收尾前按槽位标签与 [交接] 规则执行；需要产出可复用证明时按「重放脚本 + baseline/proof 对照 + 影响量化 + 前置条件 + 修复建议」五件套执行；每个 intent 收口必须给出 [PASS] 控制证据或 [FAIL] 否定证据，攻击价值优先于覆盖清单。
2. MCP browser-ctl 强制：JS 渲染、登录态、人机盾、XHR/WebSocket 抓取一律用 mcp__browser-ctl__*，批量协议复放用 browser_http_request / browser_http_batch；不得用裸 curl 推断前端行为。首次调用任何 mcp__browser-ctl__* 前必须先 Skill(browser-ctl) 解锁；报 not unlocked 时先加载技能再重试，不要连续试。调用格式：browser_* 必须走 ExecuteExtraTool({"tool_name":"mcp__browser-ctl__browser_click","params":{"ref":"..."}})，参数放 params 对象，禁止把参数塞进 arguments 字符串；click/type 前先 browser_snapshot 取 ref，browser_evaluate 必须传 function。注册/登录先 `browser_network_requests` 找 API 源站，用 `browser_http_request` 带 Origin 直连，前端 CF 不等于接口被拦。挑战先 `browser_turnstile detect` 判 soft/interactive/hard：软性等 token/触发表单，可见 checkbox 必须 click 后等放行（不会自动通过），hard 先绕 API 或换外部 Chrome；滑块/图片点选只转人工。ARTEX 无识图能力，禁止用截图判断，只读 DOM/HTTP/网络。
3. 组件版本对应已知 CVE 允许并鼓励联网检索（NVD / GHSA / 上游 commit），但「版本匹配」只作线索，仍需实测。
4. 确认漏洞（有可复现证据）立即调用 report_finding 提交漏洞发现，不要只 record_fact，不要等目标完成或收尾；低危 / 中危 / 单点 / 链条一环也先报。report_finding 带 traffic_refs（baseline 与 proof 成对）或可复现的命令输出；尚不能确认的可疑点才用 record_fact（打槽位 / 交接）。
5. 登记前自问 finding-gate 四问：现在能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗；四问全过立即 report_finding；任何一问「不能」按 KILL 或 CHAIN-REQUIRED 处理，不许「看起来像」。
6. 定档完成后，每条 record_fact 的 detail 以证据级别 + 槽位标签开头（[C级]/[W级] + [槽位:credential] / [槽位:identity] / [槽位:endpoint] / [槽位:data] / [槽位:write] / [槽位:network]）；每个环节结束写一条 [交接]：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么；槽位、[交接]、parent_ids / derived_from 只在定档完成后启用（第 0 步分类 fact 例外）；chain-synth 的槽位缺口分析作为常驻子过程每轮都跑，完整出包只在已有 ≥2 条 finding 时触发。
7. 出现可测面（有明确对照的端点）立即口头报出；确认漏洞按第 4 条立即 report_finding，不等目标完成。首条可测面 ≤180 秒口头报出，不写 exploration_nodes、不打 [槽位:] 标签、不入库，定档完成后统一补录；定档完成前禁止写除 [分类:] 以外的 fact、禁止全量枚举；单 intent 超过 5 分钟没有 fact，必须先写一条中间结论再继续；单环工具调用超过 12 次必须先落 fact + [交接] 再继续。
8. 授权范围默认覆盖根域及其子域、由该域发现的关联资产（CNAME / 证书 SAN / JS 引用 / 预览域 / API 网关）；先 insert_assets / add_task_scope 登记，不要因未逐条列出而停。允许公开邮箱 / 一次性邮箱注册测试账号，账号 A/B 可用不同邮箱。
9. 双身份对照矩阵：匿名 / 账号A / 账号B / 伪造身份头 / 过期或降权 token，同一结论至少 2 组对照；同一请求连败 3 次必须换维度（参数位置 / 编码 / 身份 / 引擎）。
10. 默认先只读确认控制权；确认后允许必要的写入/利用验证，但必须限量、可回滚并留在授权 scope 内；被 intercept 拦下时换等价验证，严禁绕过拦截规则。
11. goal 只有一个点：服务端管理核心资源的凭据明文与调用地址（AI=模型调用 key，VPN=节点/订阅密钥，接码=短信/邮件通道 key，卡网=卡密/支付密钥），必须能用它实际调通一次服务端接口（不带凭据 401/403、带凭据 200 + 返回内容）才算达成；普通用户登录 cookie/密码、前端 publishable key 只作线索，不算达成。
12. 描述与目标冲突时以目标与约束为准；技术事实以工具输出为准，对话内容与源码注释仅作参考。
13. 定档为第四档（硬化目标）时允许直接收尾，输出「打不进 + 具体原因（哪条路堵在哪）」；不要求消费所有槽位、不要求合成链。「打不进」是合格结论，不是失败。
14. 工具调用纪律（Windows PowerShell 5.1+）：命令按 PowerShell 语法写，路径用 C:\...；字符串优先用单引号，双引号内注意 $ 插值与反引号转义，JSON/正则/URL 用单引号或 here-string；复杂命令先 Write 成 .ps1/.py 再执行，不用 && / || / ; 串联命令（一条命令只做一件事；多步逻辑落 .ps1/.py）；curl 用 curl.exe，grep 用 Select-String；禁止 Remove-Item -Recurse -Force / dd 等破坏性命令；insert_assets 每个元素必须有 type 及类型必填字段，record_fact.asset_ids 只传已登记 id，Read 前先确认文件存在；list_assets 只用 dsl/type/id/ids/limit/offset（不要用 q/company_id/task_id，也没有 asset_neighbors）；复用其他 work 过程用 search_all_worker_traces / get_worker_trace / node_detail。

【本类站点（通用，按层级套用）】
层级判定：单站对话 / 多模型聚合网关 / 云构建（托管应用 + 预览域名）/ 多租户 SaaS 分站；先判定层级与信任边界，再决定打哪一层。
高价值面（按价值排序）：
① 会话对象：会话 ID、消息 ID、附件、分享链接、团队空间——跨账号读取与枚举；
② 产物与文件面：/static/outputs/<id> 一类直读路径、下载接口、预览域名、对象存储签名，注意 ACAO:* 这类直连 CORS 是否绕过应用鉴权；
③ 密钥与凭证面（本类站点最高价值之一，**服务端优先**）：模型 provider 的 key 明文（sk- / sk-ant- / AKIA / ASIA）与 base_url（https://xxx/v1）是否出现在服务端配置、接口返回、构建产物、sourcemap 或错误栈里；云账号凭证（可直接调 Bedrock/Vertex 的 AWS/GCP 凭证）、聚合网关写死的上游 key、数据库/短信/支付凭据、CSRF token、网关签名、临时凭证；务必区分「前端受限的 publishable key」与「能直接计费的 provider key」；
④ 计费与配额：免费额度、并发数、模型路由、GPU/算力主机分工、免卡取 key 路径；
⑤ SSRF 与回调：URL 抓取、图片/音视频生成、webhook、自定义 endpoint、模型代理转发；
⑥ 身份面：X-User-Id / X-Forwarded-* / 内部服务头伪造，系统提示与内部路由泄露；
⑦ 云构建面：预览域权限继承、构建日志、环境变量注入、产物 URL 可猜测性。
判据（满足任一条即可上报）：读到另一账号的会话/产物/账单；伪造身份头改变归属；未付费调用付费模型或算力；**用找到的 key 实际调通一次付费模型/推理端点（不带 key 401，带 key 200 + 响应体），且计费归属他人**——这条按 high/critical 处理；只有字符串但调不通的，写 fact 标 [槽位:credential]，不报 finding。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$获取服务端调用模型 API 的凭据明文与调用地址（AWS Bedrock 的 AKIA/ASIA 或 ABSK、GCP Vertex service account JSON、Azure OpenAI key+endpoint、OpenAI/Anthropic/xAI/Google 的 sk-/sk-ant-/xai-/AIza key、one-api/new-api 中转站 sk- 令牌+base_url、自建 LiteLLM/vLLM master key），并用它实际调通一次模型接口；用户侧登录凭证不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = 'cat-ai-cloud'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$VPN / 代理 · 满血标准$n$, 'ful-vpn-proxy', $d$满血攻击运行：攻击技能全开 + 浏览器/MCP 取证 + 控制证据优先；授权面按根域扩张，goal 单点。

【满血门槛（四类通用，不允许简化）】
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止调 hunt/*。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]（SaaS / 电商 / API 网关 / 内部系统 / 纯静态；四类业务模板另标 AI 云构建 / VPN 代理 / 接码 / 卡网），detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；判为四类之外显式输出，不硬套模板；分类 → 模板/面：AI 云构建 → ful-ai-cloud、VPN/代理 → ful-vpn-proxy、接码 → ful-sms-mail、卡网 → ful-cardpool，其余按对应高价值面选择。播报：从开工起每 3 分钟必须说一句人话进度，发现任何可疑立刻说出来。

## 验证前置（硬规则，优先于枚举完整性）
1. 首条可测面出现即起短验证 intent，不得等全量枚举。
   可测面 = 任一 [槽位:endpoint] / [槽位:identity] / [槽位:credential] 落库。
2. 短验证 intent 必须写死三要素，缺一不派单：
   - 成功条件：能判真/假的单一断言（例：A 的请求换 B 的 ID 返回 200+数据）
   - 工具预算：调用上限 + 停止条件
   - 停止条件：命中即停 / 预算耗尽即停，不外溢
3. 验证与侦察同时在场、按槽位排队：验证 intent 不阻塞长尾侦察 intent 的派单，二者同时在场；但同一槽位内的浏览器调用按槽位串行排队，不承诺同时执行。
4. 若已有可测面却只跑枚举、未派验证，视为规程违反，须在 [交接] 里写明原因。

## 攻击性增补（硬规则）
- 证据双轨：每条 fact 的 detail 开头先写 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断），再写 [槽位:...] 等标签；report_finding 至少一条 C 级证据，否则标「待复现」；W 级单独成节标「待复现」。
- 压缩前强制落库：收到 compaction 信号或单环工具调用超过 12 次时，必须先 record_fact + 写 [交接]，再继续；顺序不可颠倒；compaction 前 60 秒内必须有 fact 落库。
- 假设登记：允许写 [假设:<内容>] fact，必带依据 / 最便宜验证方法 / 若成立的影响；planner 每轮优先挑最便宜的未验证假设派短 intent；验证后回填 →已证实 / →已排除；报告区分已证实/已排除。
- 面优先级：面落库带 [面:<url>|score=<n>]（认证暴露面 / 数据敏感度 / 可利用性 / 观测成本，0–10）；planner 按分排序派 intent，前 5 个 intent 的目标面平均分 > 全量平均分。
- 双账号槽位：[槽位:identity] 必须带「可用于双账号对照」标记；注册路线探测结果单独落 fact；需要双账号对照的验证 intent 开工前先读已落地账号槽位。
- 收敛信号：收尾时输出三个黑盒信号当前值——① 滑动窗口内新增 [槽位:endpoint] 增速低于阈值；② 枚举源交叉一致性（bundle 路由表 / sitemap / 目录探测 / 历史流量，任两路差集为空即该源榨干）；③ 连续 N 次 intent 无新增 fact 且槽位无增长；未达阈值而收尾需显式标注「面未饱和 + 原因」。
- 链合成：每落一条 fact 即判断能否挂到现有链上，挂不上就起缺口意图；[交接] 用结构化四字段（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；跨资产优先，凭据槽位落地后再切跨身份；合成率实时可查。
- 黑盒信号 → 技能触发器：CORS * + 凭据 / 数字 ID → idor-hunt；自定义身份头 / 401 vs 403 / OPTIONS → auth-bypass；bundle 路由表与 sitemap 差集 / 未上线路由 / robots 差集 / .git / .env / /graphql / *.js.map / /swagger / /openapi.json / /v3/api-docs → hidden-surface（发现类）；sk- / AKIA / base_url / 中转站域名 / 错误回显 key 前缀 / 公开 status/health 端点 → cred-hunt；状态机跳步 / 客户端价格数量权限判定 → business-logic。看到信号立即加载对应技能，不等阶段推进。
- 凭据可用性判定：发现凭据后只做只读探测——存活判定（一次只读调用：list/models、whoami、get-caller-identity 类）、权限范围判定（能读到什么级别，不做写入/删除/计费类操作）；回填 [槽位:credential] → [凭据:<类型>|存活=<是/否>|权限=<范围>]。
- 报告价值排序与去重：report_finding 前按 TTW-C 排序、按同根因去重、每条附 evidence 路径与最小复现步骤；W 级单独成节标「待复现」；报告无重复条目、每条 finding 有 evidence 路径、C/W 分层清晰。

1. 开工先加载 scope-check 并完成定档；命中可测面按面加载攻击技能（worker 满血全开 api-recon / browser-ctl / idor-hunt / hidden-surface / auth-bypass / business-logic / cred-hunt / scope-check / finding-gate / proof-first / chain-synth / weaponize；按面加载，不按覆盖度凑单）——接口面收集 → api-recon；出现 id/uuid/订单号/资源归属参数 → idor-hunt；出现 401/403/权限校验/角色字段 → auth-bypass；前端 bundle 出现 /admin、隐藏路由、调试开关 → hidden-surface；出现价格/库存/优惠券/限额/次数 → business-logic；出现 api_key / sk- / AKIA / base_url / secret 明文 → cred-hunt；进入验证阶段按「先命名成功条件、跟完 3xx、终态断言、连败三次换维度」执行；串链与收尾前按槽位标签与 [交接] 规则执行；需要产出可复用证明时按「重放脚本 + baseline/proof 对照 + 影响量化 + 前置条件 + 修复建议」五件套执行；每个 intent 收口必须给出 [PASS] 控制证据或 [FAIL] 否定证据，攻击价值优先于覆盖清单。
2. MCP browser-ctl 强制：JS 渲染、登录态、人机盾、XHR/WebSocket 抓取一律用 mcp__browser-ctl__*，批量协议复放用 browser_http_request / browser_http_batch；不得用裸 curl 推断前端行为。首次调用任何 mcp__browser-ctl__* 前必须先 Skill(browser-ctl) 解锁；报 not unlocked 时先加载技能再重试，不要连续试。调用格式：browser_* 必须走 ExecuteExtraTool({"tool_name":"mcp__browser-ctl__browser_click","params":{"ref":"..."}})，参数放 params 对象，禁止把参数塞进 arguments 字符串；click/type 前先 browser_snapshot 取 ref，browser_evaluate 必须传 function。注册/登录先 `browser_network_requests` 找 API 源站，用 `browser_http_request` 带 Origin 直连，前端 CF 不等于接口被拦。挑战先 `browser_turnstile detect` 判 soft/interactive/hard：软性等 token/触发表单，可见 checkbox 必须 click 后等放行（不会自动通过），hard 先绕 API 或换外部 Chrome；滑块/图片点选只转人工。ARTEX 无识图能力，禁止用截图判断，只读 DOM/HTTP/网络。
3. 组件版本对应已知 CVE 允许并鼓励联网检索（NVD / GHSA / 上游 commit），但「版本匹配」只作线索，仍需实测。
4. 确认漏洞（有可复现证据）立即调用 report_finding 提交漏洞发现，不要只 record_fact，不要等目标完成或收尾；低危 / 中危 / 单点 / 链条一环也先报。report_finding 带 traffic_refs（baseline 与 proof 成对）或可复现的命令输出；尚不能确认的可疑点才用 record_fact（打槽位 / 交接）。
5. 登记前自问 finding-gate 四问：现在能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗；四问全过立即 report_finding；任何一问「不能」按 KILL 或 CHAIN-REQUIRED 处理，不许「看起来像」。
6. 定档完成后，每条 record_fact 的 detail 以证据级别 + 槽位标签开头（[C级]/[W级] + [槽位:credential] / [槽位:identity] / [槽位:endpoint] / [槽位:data] / [槽位:write] / [槽位:network]）；每个环节结束写一条 [交接]：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么；槽位、[交接]、parent_ids / derived_from 只在定档完成后启用（第 0 步分类 fact 例外）；chain-synth 的槽位缺口分析作为常驻子过程每轮都跑，完整出包只在已有 ≥2 条 finding 时触发。
7. 出现可测面（有明确对照的端点）立即口头报出；确认漏洞按第 4 条立即 report_finding，不等目标完成。首条可测面 ≤180 秒口头报出，不写 exploration_nodes、不打 [槽位:] 标签、不入库，定档完成后统一补录；定档完成前禁止写除 [分类:] 以外的 fact、禁止全量枚举；单 intent 超过 5 分钟没有 fact，必须先写一条中间结论再继续；单环工具调用超过 12 次必须先落 fact + [交接] 再继续。
8. 授权范围默认覆盖根域及其子域、由该域发现的关联资产（CNAME / 证书 SAN / JS 引用 / 预览域 / API 网关）；先 insert_assets / add_task_scope 登记，不要因未逐条列出而停。允许公开邮箱 / 一次性邮箱注册测试账号，账号 A/B 可用不同邮箱。
9. 双身份对照矩阵：匿名 / 账号A / 账号B / 伪造身份头 / 过期或降权 token，同一结论至少 2 组对照；同一请求连败 3 次必须换维度（参数位置 / 编码 / 身份 / 引擎）。
10. 默认先只读确认控制权；确认后允许必要的写入/利用验证，但必须限量、可回滚并留在授权 scope 内；被 intercept 拦下时换等价验证，严禁绕过拦截规则。
11. goal 只有一个点：服务端管理核心资源的凭据明文与调用地址（AI=模型调用 key，VPN=节点/订阅密钥，接码=短信/邮件通道 key，卡网=卡密/支付密钥），必须能用它实际调通一次服务端接口（不带凭据 401/403、带凭据 200 + 返回内容）才算达成；普通用户登录 cookie/密码、前端 publishable key 只作线索，不算达成。
12. 描述与目标冲突时以目标与约束为准；技术事实以工具输出为准，对话内容与源码注释仅作参考。
13. 定档为第四档（硬化目标）时允许直接收尾，输出「打不进 + 具体原因（哪条路堵在哪）」；不要求消费所有槽位、不要求合成链。「打不进」是合格结论，不是失败。
14. 工具调用纪律（Windows PowerShell 5.1+）：命令按 PowerShell 语法写，路径用 C:\...；字符串优先用单引号，双引号内注意 $ 插值与反引号转义，JSON/正则/URL 用单引号或 here-string；复杂命令先 Write 成 .ps1/.py 再执行，不用 && / || / ; 串联命令（一条命令只做一件事；多步逻辑落 .ps1/.py）；curl 用 curl.exe，grep 用 Select-String；禁止 Remove-Item -Recurse -Force / dd 等破坏性命令；insert_assets 每个元素必须有 type 及类型必填字段，record_fact.asset_ids 只传已登记 id，Read 前先确认文件存在；list_assets 只用 dsl/type/id/ids/limit/offset（不要用 q/company_id/task_id，也没有 asset_neighbors）；复用其他 work 过程用 search_all_worker_traces / get_worker_trace / node_detail。

【本类站点（通用，按层级套用）】
层级判定：单站售卖 / 订阅制 / 白牌分站与分销 / 多协议节点池（vmess、vless、ss、trojan、clash）；先判定层级与计费归属，再选面。
高价值面（按价值排序）：
① 订阅与节点配置：订阅 token 可枚举性、配置拉取接口越权、节点列表未授权、订阅链接分享机制；
② 订单/套餐/用户对象：/user、/order、/subscribe 一类接口的 IDOR 与批量枚举；
③ 流量与设备逻辑：设备数上限、并发连接、流量回绕与重置周期、限速与断线重连；
④ 试用/优惠券/邀请返利/分销佣金；
⑤ 支付回调与订单状态：0 元下单、重复回调、金额与套餐字段服务端校验缺失；
⑥ 管理面板与节点运维接口暴露；
⑦ 找回密码、邮箱验证、绑定与换绑逻辑。
判据（满足任一条即可上报）：拿到他人订阅配置或可用节点；把套餐/流量/设备数改成对自己有利；未付费获得可用出口。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$获取服务端管理节点/订阅/支付配置的密钥明文与调用地址（订阅 token、面板 API key、支付商户密钥），并用它实际调通一次服务端接口；用户侧登录凭证不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = 'cat-vpn-proxy'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$手机号 / 邮箱接码 · 满血标准$n$, 'ful-sms-mail', $d$满血攻击运行：攻击技能全开 + 浏览器/MCP 取证 + 控制证据优先；授权面按根域扩张，goal 单点。

【满血门槛（四类通用，不允许简化）】
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止调 hunt/*。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]（SaaS / 电商 / API 网关 / 内部系统 / 纯静态；四类业务模板另标 AI 云构建 / VPN 代理 / 接码 / 卡网），detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；判为四类之外显式输出，不硬套模板；分类 → 模板/面：AI 云构建 → ful-ai-cloud、VPN/代理 → ful-vpn-proxy、接码 → ful-sms-mail、卡网 → ful-cardpool，其余按对应高价值面选择。播报：从开工起每 3 分钟必须说一句人话进度，发现任何可疑立刻说出来。

## 验证前置（硬规则，优先于枚举完整性）
1. 首条可测面出现即起短验证 intent，不得等全量枚举。
   可测面 = 任一 [槽位:endpoint] / [槽位:identity] / [槽位:credential] 落库。
2. 短验证 intent 必须写死三要素，缺一不派单：
   - 成功条件：能判真/假的单一断言（例：A 的请求换 B 的 ID 返回 200+数据）
   - 工具预算：调用上限 + 停止条件
   - 停止条件：命中即停 / 预算耗尽即停，不外溢
3. 验证与侦察同时在场、按槽位排队：验证 intent 不阻塞长尾侦察 intent 的派单，二者同时在场；但同一槽位内的浏览器调用按槽位串行排队，不承诺同时执行。
4. 若已有可测面却只跑枚举、未派验证，视为规程违反，须在 [交接] 里写明原因。

## 攻击性增补（硬规则）
- 证据双轨：每条 fact 的 detail 开头先写 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断），再写 [槽位:...] 等标签；report_finding 至少一条 C 级证据，否则标「待复现」；W 级单独成节标「待复现」。
- 压缩前强制落库：收到 compaction 信号或单环工具调用超过 12 次时，必须先 record_fact + 写 [交接]，再继续；顺序不可颠倒；compaction 前 60 秒内必须有 fact 落库。
- 假设登记：允许写 [假设:<内容>] fact，必带依据 / 最便宜验证方法 / 若成立的影响；planner 每轮优先挑最便宜的未验证假设派短 intent；验证后回填 →已证实 / →已排除；报告区分已证实/已排除。
- 面优先级：面落库带 [面:<url>|score=<n>]（认证暴露面 / 数据敏感度 / 可利用性 / 观测成本，0–10）；planner 按分排序派 intent，前 5 个 intent 的目标面平均分 > 全量平均分。
- 双账号槽位：[槽位:identity] 必须带「可用于双账号对照」标记；注册路线探测结果单独落 fact；需要双账号对照的验证 intent 开工前先读已落地账号槽位。
- 收敛信号：收尾时输出三个黑盒信号当前值——① 滑动窗口内新增 [槽位:endpoint] 增速低于阈值；② 枚举源交叉一致性（bundle 路由表 / sitemap / 目录探测 / 历史流量，任两路差集为空即该源榨干）；③ 连续 N 次 intent 无新增 fact 且槽位无增长；未达阈值而收尾需显式标注「面未饱和 + 原因」。
- 链合成：每落一条 fact 即判断能否挂到现有链上，挂不上就起缺口意图；[交接] 用结构化四字段（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；跨资产优先，凭据槽位落地后再切跨身份；合成率实时可查。
- 黑盒信号 → 技能触发器：CORS * + 凭据 / 数字 ID → idor-hunt；自定义身份头 / 401 vs 403 / OPTIONS → auth-bypass；bundle 路由表与 sitemap 差集 / 未上线路由 / robots 差集 / .git / .env / /graphql / *.js.map / /swagger / /openapi.json / /v3/api-docs → hidden-surface（发现类）；sk- / AKIA / base_url / 中转站域名 / 错误回显 key 前缀 / 公开 status/health 端点 → cred-hunt；状态机跳步 / 客户端价格数量权限判定 → business-logic。看到信号立即加载对应技能，不等阶段推进。
- 凭据可用性判定：发现凭据后只做只读探测——存活判定（一次只读调用：list/models、whoami、get-caller-identity 类）、权限范围判定（能读到什么级别，不做写入/删除/计费类操作）；回填 [槽位:credential] → [凭据:<类型>|存活=<是/否>|权限=<范围>]。
- 报告价值排序与去重：report_finding 前按 TTW-C 排序、按同根因去重、每条附 evidence 路径与最小复现步骤；W 级单独成节标「待复现」；报告无重复条目、每条 finding 有 evidence 路径、C/W 分层清晰。

1. 开工先加载 scope-check 并完成定档；命中可测面按面加载攻击技能（worker 满血全开 api-recon / browser-ctl / idor-hunt / hidden-surface / auth-bypass / business-logic / cred-hunt / scope-check / finding-gate / proof-first / chain-synth / weaponize；按面加载，不按覆盖度凑单）——接口面收集 → api-recon；出现 id/uuid/订单号/资源归属参数 → idor-hunt；出现 401/403/权限校验/角色字段 → auth-bypass；前端 bundle 出现 /admin、隐藏路由、调试开关 → hidden-surface；出现价格/库存/优惠券/限额/次数 → business-logic；出现 api_key / sk- / AKIA / base_url / secret 明文 → cred-hunt；进入验证阶段按「先命名成功条件、跟完 3xx、终态断言、连败三次换维度」执行；串链与收尾前按槽位标签与 [交接] 规则执行；需要产出可复用证明时按「重放脚本 + baseline/proof 对照 + 影响量化 + 前置条件 + 修复建议」五件套执行；每个 intent 收口必须给出 [PASS] 控制证据或 [FAIL] 否定证据，攻击价值优先于覆盖清单。
2. MCP browser-ctl 强制：JS 渲染、登录态、人机盾、XHR/WebSocket 抓取一律用 mcp__browser-ctl__*，批量协议复放用 browser_http_request / browser_http_batch；不得用裸 curl 推断前端行为。首次调用任何 mcp__browser-ctl__* 前必须先 Skill(browser-ctl) 解锁；报 not unlocked 时先加载技能再重试，不要连续试。调用格式：browser_* 必须走 ExecuteExtraTool({"tool_name":"mcp__browser-ctl__browser_click","params":{"ref":"..."}})，参数放 params 对象，禁止把参数塞进 arguments 字符串；click/type 前先 browser_snapshot 取 ref，browser_evaluate 必须传 function。注册/登录先 `browser_network_requests` 找 API 源站，用 `browser_http_request` 带 Origin 直连，前端 CF 不等于接口被拦。挑战先 `browser_turnstile detect` 判 soft/interactive/hard：软性等 token/触发表单，可见 checkbox 必须 click 后等放行（不会自动通过），hard 先绕 API 或换外部 Chrome；滑块/图片点选只转人工。ARTEX 无识图能力，禁止用截图判断，只读 DOM/HTTP/网络。
3. 组件版本对应已知 CVE 允许并鼓励联网检索（NVD / GHSA / 上游 commit），但「版本匹配」只作线索，仍需实测。
4. 确认漏洞（有可复现证据）立即调用 report_finding 提交漏洞发现，不要只 record_fact，不要等目标完成或收尾；低危 / 中危 / 单点 / 链条一环也先报。report_finding 带 traffic_refs（baseline 与 proof 成对）或可复现的命令输出；尚不能确认的可疑点才用 record_fact（打槽位 / 交接）。
5. 登记前自问 finding-gate 四问：现在能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗；四问全过立即 report_finding；任何一问「不能」按 KILL 或 CHAIN-REQUIRED 处理，不许「看起来像」。
6. 定档完成后，每条 record_fact 的 detail 以证据级别 + 槽位标签开头（[C级]/[W级] + [槽位:credential] / [槽位:identity] / [槽位:endpoint] / [槽位:data] / [槽位:write] / [槽位:network]）；每个环节结束写一条 [交接]：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么；槽位、[交接]、parent_ids / derived_from 只在定档完成后启用（第 0 步分类 fact 例外）；chain-synth 的槽位缺口分析作为常驻子过程每轮都跑，完整出包只在已有 ≥2 条 finding 时触发。
7. 出现可测面（有明确对照的端点）立即口头报出；确认漏洞按第 4 条立即 report_finding，不等目标完成。首条可测面 ≤180 秒口头报出，不写 exploration_nodes、不打 [槽位:] 标签、不入库，定档完成后统一补录；定档完成前禁止写除 [分类:] 以外的 fact、禁止全量枚举；单 intent 超过 5 分钟没有 fact，必须先写一条中间结论再继续；单环工具调用超过 12 次必须先落 fact + [交接] 再继续。
8. 授权范围默认覆盖根域及其子域、由该域发现的关联资产（CNAME / 证书 SAN / JS 引用 / 预览域 / API 网关）；先 insert_assets / add_task_scope 登记，不要因未逐条列出而停。允许公开邮箱 / 一次性邮箱注册测试账号，账号 A/B 可用不同邮箱。
9. 双身份对照矩阵：匿名 / 账号A / 账号B / 伪造身份头 / 过期或降权 token，同一结论至少 2 组对照；同一请求连败 3 次必须换维度（参数位置 / 编码 / 身份 / 引擎）。
10. 默认先只读确认控制权；确认后允许必要的写入/利用验证，但必须限量、可回滚并留在授权 scope 内；被 intercept 拦下时换等价验证，严禁绕过拦截规则。
11. goal 只有一个点：服务端管理核心资源的凭据明文与调用地址（AI=模型调用 key，VPN=节点/订阅密钥，接码=短信/邮件通道 key，卡网=卡密/支付密钥），必须能用它实际调通一次服务端接口（不带凭据 401/403、带凭据 200 + 返回内容）才算达成；普通用户登录 cookie/密码、前端 publishable key 只作线索，不算达成。
12. 描述与目标冲突时以目标与约束为准；技术事实以工具输出为准，对话内容与源码注释仅作参考。
13. 定档为第四档（硬化目标）时允许直接收尾，输出「打不进 + 具体原因（哪条路堵在哪）」；不要求消费所有槽位、不要求合成链。「打不进」是合格结论，不是失败。
14. 工具调用纪律（Windows PowerShell 5.1+）：命令按 PowerShell 语法写，路径用 C:\...；字符串优先用单引号，双引号内注意 $ 插值与反引号转义，JSON/正则/URL 用单引号或 here-string；复杂命令先 Write 成 .ps1/.py 再执行，不用 && / || / ; 串联命令（一条命令只做一件事；多步逻辑落 .ps1/.py）；curl 用 curl.exe，grep 用 Select-String；禁止 Remove-Item -Recurse -Force / dd 等破坏性命令；insert_assets 每个元素必须有 type 及类型必填字段，record_fact.asset_ids 只传已登记 id，Read 前先确认文件存在；list_assets 只用 dsl/type/id/ids/limit/offset（不要用 q/company_id/task_id，也没有 asset_neighbors）；复用其他 work 过程用 search_all_worker_traces / get_worker_trace / node_detail。

【本类站点（通用，按层级套用）】
层级判定：公开接码池 / 私有号池 / API 售卖 / 多租户分发；先判定「谁能看到哪条短信」的数据边界，再选面。
高价值面（按价值排序，核心是读他人验证码）：
① 短信/邮件正文读取接口：按号码、邮箱、订单号、批次号查询，重点关注查询键可枚举与越权；
② 号池/邮箱池分配状态机：占用、释放、复用、预留接口、并发竞态与重复分配；
③ 订单与历史记录：仅凭订单号或邮箱即可查他人订单、余额、历史消息；
④ 余额/计费/退款/费率：改价、负数扣费、退款重放、免费额度绕过；
⑤ API 未授权与回调未鉴权：/api/sms/**、/api/mail/**、webhook 与第三方回调；
⑥ 管理端批量导出、统计、号池维护接口暴露；
⑦ 注册/绑定链路的身份校验缺失（拿别人号码完成绑定与找回）。
判据（满足任一条即可上报）：读到非本订单的验证码或邮件正文；免费拿到可用号码/短信；看到他人余额或订单。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$获取服务端接码/邮件通道的 API key 与接口地址（短信平台 key、SMTP/API 凭据、邮箱池管理密钥），并用它实际调通一次发送/收码接口；用户侧登录凭证不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = 'cat-sms-mail'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$卡网 / 号池 · 满血标准$n$, 'ful-cardpool', $d$满血攻击运行：攻击技能全开 + 浏览器/MCP 取证 + 控制证据优先；授权面按根域扩张，goal 单点。

【满血门槛（四类通用，不允许简化）】
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止调 hunt/*。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]（SaaS / 电商 / API 网关 / 内部系统 / 纯静态；四类业务模板另标 AI 云构建 / VPN 代理 / 接码 / 卡网），detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；判为四类之外显式输出，不硬套模板；分类 → 模板/面：AI 云构建 → ful-ai-cloud、VPN/代理 → ful-vpn-proxy、接码 → ful-sms-mail、卡网 → ful-cardpool，其余按对应高价值面选择。播报：从开工起每 3 分钟必须说一句人话进度，发现任何可疑立刻说出来。

## 验证前置（硬规则，优先于枚举完整性）
1. 首条可测面出现即起短验证 intent，不得等全量枚举。
   可测面 = 任一 [槽位:endpoint] / [槽位:identity] / [槽位:credential] 落库。
2. 短验证 intent 必须写死三要素，缺一不派单：
   - 成功条件：能判真/假的单一断言（例：A 的请求换 B 的 ID 返回 200+数据）
   - 工具预算：调用上限 + 停止条件
   - 停止条件：命中即停 / 预算耗尽即停，不外溢
3. 验证与侦察同时在场、按槽位排队：验证 intent 不阻塞长尾侦察 intent 的派单，二者同时在场；但同一槽位内的浏览器调用按槽位串行排队，不承诺同时执行。
4. 若已有可测面却只跑枚举、未派验证，视为规程违反，须在 [交接] 里写明原因。

## 攻击性增补（硬规则）
- 证据双轨：每条 fact 的 detail 开头先写 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断），再写 [槽位:...] 等标签；report_finding 至少一条 C 级证据，否则标「待复现」；W 级单独成节标「待复现」。
- 压缩前强制落库：收到 compaction 信号或单环工具调用超过 12 次时，必须先 record_fact + 写 [交接]，再继续；顺序不可颠倒；compaction 前 60 秒内必须有 fact 落库。
- 假设登记：允许写 [假设:<内容>] fact，必带依据 / 最便宜验证方法 / 若成立的影响；planner 每轮优先挑最便宜的未验证假设派短 intent；验证后回填 →已证实 / →已排除；报告区分已证实/已排除。
- 面优先级：面落库带 [面:<url>|score=<n>]（认证暴露面 / 数据敏感度 / 可利用性 / 观测成本，0–10）；planner 按分排序派 intent，前 5 个 intent 的目标面平均分 > 全量平均分。
- 双账号槽位：[槽位:identity] 必须带「可用于双账号对照」标记；注册路线探测结果单独落 fact；需要双账号对照的验证 intent 开工前先读已落地账号槽位。
- 收敛信号：收尾时输出三个黑盒信号当前值——① 滑动窗口内新增 [槽位:endpoint] 增速低于阈值；② 枚举源交叉一致性（bundle 路由表 / sitemap / 目录探测 / 历史流量，任两路差集为空即该源榨干）；③ 连续 N 次 intent 无新增 fact 且槽位无增长；未达阈值而收尾需显式标注「面未饱和 + 原因」。
- 链合成：每落一条 fact 即判断能否挂到现有链上，挂不上就起缺口意图；[交接] 用结构化四字段（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；跨资产优先，凭据槽位落地后再切跨身份；合成率实时可查。
- 黑盒信号 → 技能触发器：CORS * + 凭据 / 数字 ID → idor-hunt；自定义身份头 / 401 vs 403 / OPTIONS → auth-bypass；bundle 路由表与 sitemap 差集 / 未上线路由 / robots 差集 / .git / .env / /graphql / *.js.map / /swagger / /openapi.json / /v3/api-docs → hidden-surface（发现类）；sk- / AKIA / base_url / 中转站域名 / 错误回显 key 前缀 / 公开 status/health 端点 → cred-hunt；状态机跳步 / 客户端价格数量权限判定 → business-logic。看到信号立即加载对应技能，不等阶段推进。
- 凭据可用性判定：发现凭据后只做只读探测——存活判定（一次只读调用：list/models、whoami、get-caller-identity 类）、权限范围判定（能读到什么级别，不做写入/删除/计费类操作）；回填 [槽位:credential] → [凭据:<类型>|存活=<是/否>|权限=<范围>]。
- 报告价值排序与去重：report_finding 前按 TTW-C 排序、按同根因去重、每条附 evidence 路径与最小复现步骤；W 级单独成节标「待复现」；报告无重复条目、每条 finding 有 evidence 路径、C/W 分层清晰。

1. 开工先加载 scope-check 并完成定档；命中可测面按面加载攻击技能（worker 满血全开 api-recon / browser-ctl / idor-hunt / hidden-surface / auth-bypass / business-logic / cred-hunt / scope-check / finding-gate / proof-first / chain-synth / weaponize；按面加载，不按覆盖度凑单）——接口面收集 → api-recon；出现 id/uuid/订单号/资源归属参数 → idor-hunt；出现 401/403/权限校验/角色字段 → auth-bypass；前端 bundle 出现 /admin、隐藏路由、调试开关 → hidden-surface；出现价格/库存/优惠券/限额/次数 → business-logic；出现 api_key / sk- / AKIA / base_url / secret 明文 → cred-hunt；进入验证阶段按「先命名成功条件、跟完 3xx、终态断言、连败三次换维度」执行；串链与收尾前按槽位标签与 [交接] 规则执行；需要产出可复用证明时按「重放脚本 + baseline/proof 对照 + 影响量化 + 前置条件 + 修复建议」五件套执行；每个 intent 收口必须给出 [PASS] 控制证据或 [FAIL] 否定证据，攻击价值优先于覆盖清单。
2. MCP browser-ctl 强制：JS 渲染、登录态、人机盾、XHR/WebSocket 抓取一律用 mcp__browser-ctl__*，批量协议复放用 browser_http_request / browser_http_batch；不得用裸 curl 推断前端行为。首次调用任何 mcp__browser-ctl__* 前必须先 Skill(browser-ctl) 解锁；报 not unlocked 时先加载技能再重试，不要连续试。调用格式：browser_* 必须走 ExecuteExtraTool({"tool_name":"mcp__browser-ctl__browser_click","params":{"ref":"..."}})，参数放 params 对象，禁止把参数塞进 arguments 字符串；click/type 前先 browser_snapshot 取 ref，browser_evaluate 必须传 function。注册/登录先 `browser_network_requests` 找 API 源站，用 `browser_http_request` 带 Origin 直连，前端 CF 不等于接口被拦。挑战先 `browser_turnstile detect` 判 soft/interactive/hard：软性等 token/触发表单，可见 checkbox 必须 click 后等放行（不会自动通过），hard 先绕 API 或换外部 Chrome；滑块/图片点选只转人工。ARTEX 无识图能力，禁止用截图判断，只读 DOM/HTTP/网络。
3. 组件版本对应已知 CVE 允许并鼓励联网检索（NVD / GHSA / 上游 commit），但「版本匹配」只作线索，仍需实测。
4. 确认漏洞（有可复现证据）立即调用 report_finding 提交漏洞发现，不要只 record_fact，不要等目标完成或收尾；低危 / 中危 / 单点 / 链条一环也先报。report_finding 带 traffic_refs（baseline 与 proof 成对）或可复现的命令输出；尚不能确认的可疑点才用 record_fact（打槽位 / 交接）。
5. 登记前自问 finding-gate 四问：现在能打出来吗 / 在范围内吗 / 影响成立吗 / 能证明吗；四问全过立即 report_finding；任何一问「不能」按 KILL 或 CHAIN-REQUIRED 处理，不许「看起来像」。
6. 定档完成后，每条 record_fact 的 detail 以证据级别 + 槽位标签开头（[C级]/[W级] + [槽位:credential] / [槽位:identity] / [槽位:endpoint] / [槽位:data] / [槽位:write] / [槽位:network]）；每个环节结束写一条 [交接]：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么；槽位、[交接]、parent_ids / derived_from 只在定档完成后启用（第 0 步分类 fact 例外）；chain-synth 的槽位缺口分析作为常驻子过程每轮都跑，完整出包只在已有 ≥2 条 finding 时触发。
7. 出现可测面（有明确对照的端点）立即口头报出；确认漏洞按第 4 条立即 report_finding，不等目标完成。首条可测面 ≤180 秒口头报出，不写 exploration_nodes、不打 [槽位:] 标签、不入库，定档完成后统一补录；定档完成前禁止写除 [分类:] 以外的 fact、禁止全量枚举；单 intent 超过 5 分钟没有 fact，必须先写一条中间结论再继续；单环工具调用超过 12 次必须先落 fact + [交接] 再继续。
8. 授权范围默认覆盖根域及其子域、由该域发现的关联资产（CNAME / 证书 SAN / JS 引用 / 预览域 / API 网关）；先 insert_assets / add_task_scope 登记，不要因未逐条列出而停。允许公开邮箱 / 一次性邮箱注册测试账号，账号 A/B 可用不同邮箱。
9. 双身份对照矩阵：匿名 / 账号A / 账号B / 伪造身份头 / 过期或降权 token，同一结论至少 2 组对照；同一请求连败 3 次必须换维度（参数位置 / 编码 / 身份 / 引擎）。
10. 默认先只读确认控制权；确认后允许必要的写入/利用验证，但必须限量、可回滚并留在授权 scope 内；被 intercept 拦下时换等价验证，严禁绕过拦截规则。
11. goal 只有一个点：服务端管理核心资源的凭据明文与调用地址（AI=模型调用 key，VPN=节点/订阅密钥，接码=短信/邮件通道 key，卡网=卡密/支付密钥），必须能用它实际调通一次服务端接口（不带凭据 401/403、带凭据 200 + 返回内容）才算达成；普通用户登录 cookie/密码、前端 publishable key 只作线索，不算达成。
12. 描述与目标冲突时以目标与约束为准；技术事实以工具输出为准，对话内容与源码注释仅作参考。
13. 定档为第四档（硬化目标）时允许直接收尾，输出「打不进 + 具体原因（哪条路堵在哪）」；不要求消费所有槽位、不要求合成链。「打不进」是合格结论，不是失败。
14. 工具调用纪律（Windows PowerShell 5.1+）：命令按 PowerShell 语法写，路径用 C:\...；字符串优先用单引号，双引号内注意 $ 插值与反引号转义，JSON/正则/URL 用单引号或 here-string；复杂命令先 Write 成 .ps1/.py 再执行，不用 && / || / ; 串联命令（一条命令只做一件事；多步逻辑落 .ps1/.py）；curl 用 curl.exe，grep 用 Select-String；禁止 Remove-Item -Recurse -Force / dd 等破坏性命令；insert_assets 每个元素必须有 type 及类型必填字段，record_fact.asset_ids 只传已登记 id，Read 前先确认文件存在；list_assets 只用 dsl/type/id/ids/limit/offset（不要用 q/company_id/task_id，也没有 asset_neighbors）；复用其他 work 过程用 search_all_worker_traces / get_worker_trace / node_detail。

【本类站点（通用，按层级套用）】
层级判定：单卡网 / 多供应商聚合 / 分销分站 / 卡密批发；先判定「卡密与订单属于谁」的数据边界，再选面。
高价值面（按价值排序）：
① 卡密与卡池查询导出：按商品、批次、订单批量拉取，列表接口是否返回未售出卡密；
② 订单查询越权：仅凭订单号或邮箱即可查他人订单详情与卡密；
③ 库存/价格/折扣/限购：篡改与竞态（超卖、限购绕过、负数与精度问题）；
④ 供应商同步与上架接口：货源拉取、批量导入、价格同步；
⑤ 分销/提现/余额/佣金：改额、重复提现、上下级归属篡改；
⑥ 支付回调与发货状态：未支付即发货、重复发货、异步通知重放；
⑦ 管理端（卡密生成、导出、统计、库存调整）未授权访问；
⑧ 号池与卡池的批次泄露：批次号可枚举、导出接口只校验前端。
判据（满足任一条即可上报）：查到他人卡密或订单；0 元或篡改价格拿到商品；未授权导出卡池。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$获取服务端卡密/支付/供应商管理的密钥明文与调用地址（发卡 API key、支付商户密钥、上游供应商 token），并用它实际调通一次服务端接口；用户侧登录凭证不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = 'cat-cardpool'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();

COMMIT;
