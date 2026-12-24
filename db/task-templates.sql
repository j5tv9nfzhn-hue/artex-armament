-- ARTEX 任务模板：五类站点 / 通用渗透 × 满血标准
-- 由 scripts/gen_task_templates.py 生成，请改脚本后重新生成，不要手改本文件。
-- 幂等：分类按 nkey upsert，模板按 nkey upsert；不删除其他模板。
-- nkey 与 ARTEX UI 约定一致：分类 nkey = lower(分类名)，模板 nkey = lower(模板名)；
-- 旧版 cat-*/ful-* nkey 若存在且新 nkey 未占用，会先改名为 lower(name)（同一行，引用不断）。
-- 字段口径：description = 描述（满血运行口径 + 满血门槛 + 本类站点高价值面 + 交付，不含占位符、无开头声明段）；
--           goal = 目标（验收口径，以「目标对象 {{目标URL}}：」开头，唯一占位符 {{目标URL}} 在此）；
--           category_id = 任务分类（仅筛选/归档）；intercept_rules = 任务级拦截/允许规则（仅本任务生效）。
-- 占位符：description 不含占位符；goal 含 1 个 {{目标URL}}（「目标对象 {{目标URL}}：」），
--         选模板后只需在「目标」字段改一次（只替换占位符本身，不要保留花括号），提交前不要留未改的占位符。
-- 选中模板后 ARTEX 自动填入：描述 ← description、目标 ← goal、任务分类 ← category_id、
-- 任务级拦截规则 ← intercept_rules；填入后可继续编辑。
-- 满血口径统一：维护方最怕优先 + 定档先行 / 第 0 步分类 + 证据双轨 + 槽位与交接 +
--               goal 唯一验收口径（根源密钥优先、平台侧管理/计费凭据为高价值成果与跳板、普通用户凭证不算达成）+
--               目标以 goal 为准（描述里的示例 IP/域名不是目标）+ 覆盖回查与速度深度串联 + finding 闭环 +
--               社工预算（仅人工授权、单线推进、受阻换面）+ 预算与克隆护栏（2400 秒、先查仓库大小、模型权重不下载）+
--               技能按面加载（信号即触发）+ 账号注册（account-register）+
--               Windows 落盘/语法检查/UTF-8（每次 Bash 新进程、禁长内联 python -c / heredoc / && / > 写文本）+
--               协议优先的浏览器取证 + 写入与利用 + weaponize 交付；细节指向对应技能。

BEGIN;

-- ⓪ 兼容旧版 cat-*/ful-* nkey：旧行若存在且新 nkey 未占用，改名为 lower(name)（保持同一行，任务/模板引用不断）
UPDATE task_categories SET nkey = lower(name), updated_at = now()
 WHERE nkey IN ('cat-ai-cloud', 'cat-vpn-proxy', 'cat-sms-mail', 'cat-cardpool')
   AND NOT EXISTS (SELECT 1 FROM task_categories t WHERE t.nkey = lower(task_categories.name));
UPDATE task_templates SET nkey = lower(name), updated_at = now()
 WHERE nkey IN ('ful-ai-cloud', 'ful-vpn-proxy', 'ful-sms-mail', 'ful-cardpool')
   AND NOT EXISTS (SELECT 1 FROM task_templates t WHERE t.nkey = lower(task_templates.name));

-- ① 任务分类五类（nkey = lower(分类名)，与 ARTEX UI 约定一致）
INSERT INTO task_categories(name, nkey) VALUES ($c$AI 多模型 / 云构建$c$, 'ai 多模型 / 云构建') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();
INSERT INTO task_categories(name, nkey) VALUES ($c$VPN / 代理$c$, 'vpn / 代理') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();
INSERT INTO task_categories(name, nkey) VALUES ($c$手机号 / 邮箱接码$c$, '手机号 / 邮箱接码') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();
INSERT INTO task_categories(name, nkey) VALUES ($c$卡网 / 号池$c$, '卡网 / 号池') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();
INSERT INTO task_categories(name, nkey) VALUES ($c$网络安全渗透通用$c$, '网络安全渗透通用') ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, updated_at = now();

-- ② 五类满血模板（nkey = lower(模板名)，与 ARTEX UI 约定一致）
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$AI 多模型对话 / 云构建 · 满血标准$n$, 'ai 多模型对话 / 云构建 · 满血标准', $d$满血攻击运行：按网站维护方最怕失去什么排序（不看漏洞名或扫描覆盖），技能按面加载、协议优先取证、控制证据优先，攻击面向根域与关联资产扩张。

【满血门槛（五类通用，不允许简化）】
价值排序第一句：先问网站维护方最怕失去什么——维护方最怕的后果是否成立，而不是有没有某类漏洞或扫描覆盖多少；本类站点的「最怕」见下方【本类站点】。
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止加载 hunt 技能（分类 intent 只落 [分类:<类别>] fact，不加载 hunt 技能；分类 fact 落库后，下一个 intent 开工立即按面加载技能，不得以「定档」为由跳过）。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]，类别名与任务模板/分类一致，detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；不硬套模板。

- 证据双轨：fact detail 以 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断）开头；report_finding 只用于已证实且至少有一条 C 级证据的漏洞，只有 W 级写 fact + [交接] 标「待复现」。三问、裁决、证据分级与报告排序去重按 finding-gate 技能。
- 槽位与交接：每条结论按 chain-synth 打 [槽位:credential|identity|endpoint|data|write|network|exec] 标签，结束前写 [交接]（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；槽位缺口、假设登记、面优先级、收敛信号、深度判据、链合成与攻击升级阶梯按 chain-synth 技能——拿到入口后按阶梯逐级升级，不停在单点。
- goal 口径：以任务 goal 字段和任务约束为唯一验收口径；站点分类/模板只用于选攻击面，不改变 goal。根源（上游 provider）密钥明文 + 调用地址优先；平台侧管理/计费调用凭据（admin 会话/idToken、网关 key、中转站令牌等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向根源密钥推进；普通用户侧登录凭证不算达成；不要过度理想化密钥形态（中转站/网关/自建推理 master key 也算）。goal 要求服务端凭据就按凭据实测调通（不带凭据被拒、带凭据成功并返回服务端内容）；要求控制权/管理员/敏感数据/命令执行就按控制证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，baseline + proof 成对）；要求其他可量化结果就按实测值逐项核对。凭据可用性按 cred-hunt、控制证据裁决按 finding-gate。
- 目标以 goal 为准：任务目标以 goal 字段为准；描述里的示例 IP/域名（如云元数据地址、metadata 主机名）不是目标，不要当目标或资产，不要围绕它们派单。
- 覆盖回查与速度深度串联：每轮对照攻击面矩阵回查未覆盖面（哪些面还没有 open/running 意图、也没有 fact/finding 覆盖），按价值排序优先派最高价值的未覆盖面；hint 是输入不是唯一路线，hint 路线受阻时回退技术面；先派最快到 goal 的路径（TTW-C），受阻（CAPTCHA/403/402/域名验证/激活邮件）记录 blocker 换面，不连续续派同一受阻通道；拿到槽位（credential/identity/endpoint/data/write/network/exec）立即派下一环（深度），不停在单点。
- finding 闭环：finding 是最高优先级节点；每条 finding 产出后下一轮必须派至少一条围绕它的推进意图——利用它、扩大影响、或从它反推根源密钥（例如 admin 会话 → 管理后台/配置/上游 key），直到利用链收口（达成 goal 或明确否定并写 fact）；不得只报报告就放着，finding 未复测/未利用不得作为收尾理由。
- 技能按面加载：worker 技能全集可见（清单以 Skill 工具列出的为准），按当前面/信号按需加载，不一次性全部加载；每个 intent 开工先加载对应技能（意图带「技能提示：」时直接加载该技能；未加载技能不得开始探测，分类 intent 除外）；触发信号见各技能 description 与「激活条件」，命中信号立即 Skill({"name":"<目录名>"}) 加载并执行，不等点名；技能/工具缺失走兜底（Available 重试 / Read SKILL.md / CLI / 换路线），不把「技能未加载 / 工具未解锁 / 技能不在列表」当结论或否定证据；发现结论立即 record_fact / report_finding。
- 账号注册：需要注册 / 登录 / 验证码 / 邮箱验证时按 account-register 技能（mail.tm 已弃用；用 catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz；只收 Microsoft / Google 后缀的站点用 temp.tf / emailmux.com）；注册后立刻用账号打高价值面，A/B 双账号分别落 [槽位:identity]。
- 社工人工授权门槛：社工钓鱼类行为（social-eng）仅人工授权批准后执行（任务描述 / 任务约束 / 人类提示（hint）中明确授权社工钓鱼测试或经 ARTEX 审批确认，默认视为未批准；批准依据写 fact `[授权:人工批准|<依据>]`）；无批准不得执行任何社工动作，也不得派发相关意图，只在 fact / [交接] 记录「需要人工授权批准」；社会心理层（social-recon）不变；完整规则按 social-eng 技能。
- 社工预算：社工路线单线推进、不挤占技术面；每轮先补未覆盖技术面再考虑社工续派；同一卡点（CAPTCHA/域名验证/激活邮件/发信通道）受阻即停手换面，不连续续派同一受阻通道；只有出现新通道/新打法才继续社工路线。
- 预算与克隆护栏：worker 单次运行预算 2400 秒（40 分钟，可配置）；意图在预算内收口（单意图单闭环，不把克隆大仓库 + 全量扫描 + OCR + 长轮询塞进一个意图）；预算过半先落 fact + [交接]；克隆前查仓库大小与文件清单（GitHub API size / tree）；模型权重/二进制（.bin/.gguf/.safetensors/.onnx/.pt/.pth/.model/.mlmodelc/.h5/.pb/.ckpt/.tar/.zip/.7z/.iso/.dmg/.exe）不下载不扫描；必须克隆用 GIT_LFS_SKIP_SMUDGE=1 + --filter=blob:none --depth 1；只取需要的源码文件；用完删除。
- 浏览器与 shell：浏览器用 ARTEX 自带的 patchright-cli（MCP 由 apply.sql 注册并直接绑定，工具全局可用、无需解锁；首次使用前 Skill({"name":"patchright-cli"}) 加载用法；并发 worker 用不同 session/profile；协议优先，浏览器只做 JS 渲染与人机验证）；Windows 命令按 win-exec 技能（每次 Bash 是新 PowerShell 进程，编码设置不跨调用；复杂命令先 Write 成 .py/.ps1 并语法检查；UTF-8，python -X utf8、Out-File -Encoding utf8、禁止 > 写文本；禁 && / || / ;；禁止长内联 python -X utf8 -c、heredoc、> 写文本；中文输出命令内联 chcp 65001 + OutputEncoding 或走 .py/run.py；curl.exe；第一次 shell 前先加载 win-exec）。
- 边做边写与续接补写：每条结论立即 record_fact，结束前写 [交接]；看到续接提示/摘要后第一件事是补写未落库结论并重读关键 fact（规则按 worker v2 提示词）。
- 写入与利用：允许任意写入与利用，不要求最小可逆，不要求事后删除回填。
- 交付：按 weaponize 技能出包（五件套按该技能）；硬要求见下方【交付（硬）】。

【本类站点（通用，按层级套用）】
维护方最怕：上游模型账号凭证（sk- / AKIA / ASIA、base_url、云凭证）泄露、用户数据与密钥泄露、别人免费或用他的钱调付费模型。
层级判定：单站对话 / 多模型聚合网关 / 云构建（托管应用 + 预览域名）/ 多租户 SaaS 分站；先判定层级与信任边界，再决定打哪一层。
高价值面（按价值排序）：
① 会话对象：会话 ID、消息 ID、附件、分享链接、团队空间——跨账号读取与枚举；
② 产物与文件面：/static/outputs/<id> 一类直读路径、下载接口、预览域名、对象存储签名，注意 ACAO:* 这类直连 CORS 是否绕过应用鉴权；
③ 密钥与凭证面（本类站点最高价值之一，**服务端优先**）：模型 provider 的 key 明文（sk- / sk-ant- / AKIA / ASIA）与 base_url（形如 <host>/v1）是否出现在服务端配置、接口返回、构建产物、sourcemap 或错误栈里；云账号凭证（可直接调 Bedrock/Vertex 的 AWS/GCP 凭证）、聚合网关写死的上游 key、数据库/短信/支付凭据、CSRF token、网关签名、临时凭证；务必区分「前端受限的 publishable key」与「能直接计费的 provider key」；平台侧管理/计费调用凭据（admin 会话/idToken、网关 key）也是高价值跳板，不要因「用户侧凭证不算达成」而放弃利用；
④ 计费与配额：免费额度、并发数、模型路由、GPU/算力主机分工、免卡取 key 路径；
⑤ SSRF 与回调：URL 抓取、图片/音视频生成、webhook、自定义 endpoint、模型代理转发；
⑥ 身份面：X-User-Id / X-Forwarded-* / 内部服务头伪造，系统提示与内部路由泄露；
⑦ 云构建面：预览域权限继承、构建日志、环境变量注入、产物 URL 可猜测性；
⑧ 高杀伤面：URL 抓取/图片生成/webhook/自定义 endpoint 的 SSRF → 云元数据（实例元数据地址 / 云厂商 metadata 主机名）→ 云凭证；构建日志/环境变量/模板注入 → RCE（[槽位:exec]）；上传/预览域 → 任意文件读写；模型代理转发 → 内网探测。
判据（满足任一条即可上报）：① 上游模型账号凭证泄露（sk- / sk-ant- / AKIA / ASIA、base_url、云凭证）且能用它实际调通一次付费模型/推理端点（不带 key 401，带 key 200 + 响应体），计费归属他人——按 high/critical 处理；只有字符串但调不通的写 fact 标 [槽位:credential]，不报 finding；② 用户数据与密钥泄露：读到另一账号的会话/产物/账单/密钥，或伪造身份头改变归属；③ 别人免费或用他的钱调付费模型/算力（未付费调用付费模型或算力，含用平台侧 admin/管理凭据计费调用）。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$【目标 · 验收口径】目标对象 {{目标URL}}：优先获取根源（上游模型 provider）的密钥明文与调用地址（AWS Bedrock 的 AKIA/ASIA 或 ABSK、GCP Vertex service account JSON、Azure OpenAI key+endpoint、OpenAI/Anthropic/xAI/Google 的 sk-/sk-ant-/xai-/AIza key、one-api/new-api 中转站 sk- 令牌+base_url、自建 LiteLLM/vLLM master key 等），并用它实际调通一次模型接口；平台侧管理/计费调用凭据（admin 会话/idToken、网关 key、中转站令牌等）能实际调通模型接口并证明计费归属维护方的，按高价值成果上报并作为跳板继续向根源密钥推进（平台侧流量会被记录、平台可能限制上游工具执行/上下文，故不替代根源密钥）；普通用户侧登录凭证不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = 'ai 多模型 / 云构建'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$VPN / 代理 · 满血标准$n$, 'vpn / 代理 · 满血标准', $d$满血攻击运行：按网站维护方最怕失去什么排序（不看漏洞名或扫描覆盖），技能按面加载、协议优先取证、控制证据优先，攻击面向根域与关联资产扩张。

【满血门槛（五类通用，不允许简化）】
价值排序第一句：先问网站维护方最怕失去什么——维护方最怕的后果是否成立，而不是有没有某类漏洞或扫描覆盖多少；本类站点的「最怕」见下方【本类站点】。
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止加载 hunt 技能（分类 intent 只落 [分类:<类别>] fact，不加载 hunt 技能；分类 fact 落库后，下一个 intent 开工立即按面加载技能，不得以「定档」为由跳过）。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]，类别名与任务模板/分类一致，detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；不硬套模板。

- 证据双轨：fact detail 以 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断）开头；report_finding 只用于已证实且至少有一条 C 级证据的漏洞，只有 W 级写 fact + [交接] 标「待复现」。三问、裁决、证据分级与报告排序去重按 finding-gate 技能。
- 槽位与交接：每条结论按 chain-synth 打 [槽位:credential|identity|endpoint|data|write|network|exec] 标签，结束前写 [交接]（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；槽位缺口、假设登记、面优先级、收敛信号、深度判据、链合成与攻击升级阶梯按 chain-synth 技能——拿到入口后按阶梯逐级升级，不停在单点。
- goal 口径：以任务 goal 字段和任务约束为唯一验收口径；站点分类/模板只用于选攻击面，不改变 goal。根源（上游 provider）密钥明文 + 调用地址优先；平台侧管理/计费调用凭据（admin 会话/idToken、网关 key、中转站令牌等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向根源密钥推进；普通用户侧登录凭证不算达成；不要过度理想化密钥形态（中转站/网关/自建推理 master key 也算）。goal 要求服务端凭据就按凭据实测调通（不带凭据被拒、带凭据成功并返回服务端内容）；要求控制权/管理员/敏感数据/命令执行就按控制证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，baseline + proof 成对）；要求其他可量化结果就按实测值逐项核对。凭据可用性按 cred-hunt、控制证据裁决按 finding-gate。
- 目标以 goal 为准：任务目标以 goal 字段为准；描述里的示例 IP/域名（如云元数据地址、metadata 主机名）不是目标，不要当目标或资产，不要围绕它们派单。
- 覆盖回查与速度深度串联：每轮对照攻击面矩阵回查未覆盖面（哪些面还没有 open/running 意图、也没有 fact/finding 覆盖），按价值排序优先派最高价值的未覆盖面；hint 是输入不是唯一路线，hint 路线受阻时回退技术面；先派最快到 goal 的路径（TTW-C），受阻（CAPTCHA/403/402/域名验证/激活邮件）记录 blocker 换面，不连续续派同一受阻通道；拿到槽位（credential/identity/endpoint/data/write/network/exec）立即派下一环（深度），不停在单点。
- finding 闭环：finding 是最高优先级节点；每条 finding 产出后下一轮必须派至少一条围绕它的推进意图——利用它、扩大影响、或从它反推根源密钥（例如 admin 会话 → 管理后台/配置/上游 key），直到利用链收口（达成 goal 或明确否定并写 fact）；不得只报报告就放着，finding 未复测/未利用不得作为收尾理由。
- 技能按面加载：worker 技能全集可见（清单以 Skill 工具列出的为准），按当前面/信号按需加载，不一次性全部加载；每个 intent 开工先加载对应技能（意图带「技能提示：」时直接加载该技能；未加载技能不得开始探测，分类 intent 除外）；触发信号见各技能 description 与「激活条件」，命中信号立即 Skill({"name":"<目录名>"}) 加载并执行，不等点名；技能/工具缺失走兜底（Available 重试 / Read SKILL.md / CLI / 换路线），不把「技能未加载 / 工具未解锁 / 技能不在列表」当结论或否定证据；发现结论立即 record_fact / report_finding。
- 账号注册：需要注册 / 登录 / 验证码 / 邮箱验证时按 account-register 技能（mail.tm 已弃用；用 catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz；只收 Microsoft / Google 后缀的站点用 temp.tf / emailmux.com）；注册后立刻用账号打高价值面，A/B 双账号分别落 [槽位:identity]。
- 社工人工授权门槛：社工钓鱼类行为（social-eng）仅人工授权批准后执行（任务描述 / 任务约束 / 人类提示（hint）中明确授权社工钓鱼测试或经 ARTEX 审批确认，默认视为未批准；批准依据写 fact `[授权:人工批准|<依据>]`）；无批准不得执行任何社工动作，也不得派发相关意图，只在 fact / [交接] 记录「需要人工授权批准」；社会心理层（social-recon）不变；完整规则按 social-eng 技能。
- 社工预算：社工路线单线推进、不挤占技术面；每轮先补未覆盖技术面再考虑社工续派；同一卡点（CAPTCHA/域名验证/激活邮件/发信通道）受阻即停手换面，不连续续派同一受阻通道；只有出现新通道/新打法才继续社工路线。
- 预算与克隆护栏：worker 单次运行预算 2400 秒（40 分钟，可配置）；意图在预算内收口（单意图单闭环，不把克隆大仓库 + 全量扫描 + OCR + 长轮询塞进一个意图）；预算过半先落 fact + [交接]；克隆前查仓库大小与文件清单（GitHub API size / tree）；模型权重/二进制（.bin/.gguf/.safetensors/.onnx/.pt/.pth/.model/.mlmodelc/.h5/.pb/.ckpt/.tar/.zip/.7z/.iso/.dmg/.exe）不下载不扫描；必须克隆用 GIT_LFS_SKIP_SMUDGE=1 + --filter=blob:none --depth 1；只取需要的源码文件；用完删除。
- 浏览器与 shell：浏览器用 ARTEX 自带的 patchright-cli（MCP 由 apply.sql 注册并直接绑定，工具全局可用、无需解锁；首次使用前 Skill({"name":"patchright-cli"}) 加载用法；并发 worker 用不同 session/profile；协议优先，浏览器只做 JS 渲染与人机验证）；Windows 命令按 win-exec 技能（每次 Bash 是新 PowerShell 进程，编码设置不跨调用；复杂命令先 Write 成 .py/.ps1 并语法检查；UTF-8，python -X utf8、Out-File -Encoding utf8、禁止 > 写文本；禁 && / || / ;；禁止长内联 python -X utf8 -c、heredoc、> 写文本；中文输出命令内联 chcp 65001 + OutputEncoding 或走 .py/run.py；curl.exe；第一次 shell 前先加载 win-exec）。
- 边做边写与续接补写：每条结论立即 record_fact，结束前写 [交接]；看到续接提示/摘要后第一件事是补写未落库结论并重读关键 fact（规则按 worker v2 提示词）。
- 写入与利用：允许任意写入与利用，不要求最小可逆，不要求事后删除回填。
- 交付：按 weaponize 技能出包（五件套按该技能）；硬要求见下方【交付（硬）】。

【本类站点（通用，按层级套用）】
维护方最怕：0 支付拿套餐/流量、服务器节点被直接使用或接管、订阅配置与面板密钥泄露。
层级判定：单站售卖 / 订阅制 / 白牌分站与分销 / 多协议节点池（vmess、vless、ss、trojan、clash）；先判定层级与计费归属，再选面。
高价值面（按价值排序）：
① 订阅与节点配置：订阅 token 可枚举性、配置拉取接口越权、节点列表未授权、订阅链接分享机制；
② 订单/套餐/用户对象：/user、/order、/subscribe 一类接口的 IDOR 与批量枚举；
③ 流量与设备逻辑：设备数上限、并发连接、流量回绕与重置周期、限速与断线重连；
④ 试用/优惠券/邀请返利/分销佣金；
⑤ 支付回调与订单状态：0 元下单、重复回调、金额与套餐字段服务端校验缺失；
⑥ 管理面板与节点运维接口暴露；
⑦ 找回密码、邮箱验证、绑定与换绑逻辑；
⑧ 高杀伤面：面板/节点接口的 SSRF/命令注入 → 节点控制；订阅/订单查询 SQLi/NoSQLi → 全量订阅；支付回调注入/重放 → 0 元或重复发货。
判据（满足任一条即可上报）：① 0 支付拿套餐/流量（未付费获得可用出口/套餐/流量）；② 服务器节点被直接使用或接管（拿到他人订阅配置或可用节点、节点/面板被控制）；③ 订阅配置与面板密钥泄露（订阅 token、面板 API key、支付商户密钥明文且可调通）；④ 把套餐/流量/设备数改成对自己有利。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$【目标 · 验收口径】目标对象 {{目标URL}}：获取服务端管理节点/订阅/支付配置的密钥明文与调用地址（订阅 token、面板 API key、支付商户密钥），并用它实际调通一次服务端接口；平台侧管理/计费调用凭据（admin 会话/idToken/面板 key 等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向目标密钥推进；普通用户侧登录凭证不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = 'vpn / 代理'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$手机号 / 邮箱接码 · 满血标准$n$, '手机号 / 邮箱接码 · 满血标准', $d$满血攻击运行：按网站维护方最怕失去什么排序（不看漏洞名或扫描覆盖），技能按面加载、协议优先取证、控制证据优先，攻击面向根域与关联资产扩张。

【满血门槛（五类通用，不允许简化）】
价值排序第一句：先问网站维护方最怕失去什么——维护方最怕的后果是否成立，而不是有没有某类漏洞或扫描覆盖多少；本类站点的「最怕」见下方【本类站点】。
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止加载 hunt 技能（分类 intent 只落 [分类:<类别>] fact，不加载 hunt 技能；分类 fact 落库后，下一个 intent 开工立即按面加载技能，不得以「定档」为由跳过）。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]，类别名与任务模板/分类一致，detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；不硬套模板。

- 证据双轨：fact detail 以 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断）开头；report_finding 只用于已证实且至少有一条 C 级证据的漏洞，只有 W 级写 fact + [交接] 标「待复现」。三问、裁决、证据分级与报告排序去重按 finding-gate 技能。
- 槽位与交接：每条结论按 chain-synth 打 [槽位:credential|identity|endpoint|data|write|network|exec] 标签，结束前写 [交接]（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；槽位缺口、假设登记、面优先级、收敛信号、深度判据、链合成与攻击升级阶梯按 chain-synth 技能——拿到入口后按阶梯逐级升级，不停在单点。
- goal 口径：以任务 goal 字段和任务约束为唯一验收口径；站点分类/模板只用于选攻击面，不改变 goal。根源（上游 provider）密钥明文 + 调用地址优先；平台侧管理/计费调用凭据（admin 会话/idToken、网关 key、中转站令牌等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向根源密钥推进；普通用户侧登录凭证不算达成；不要过度理想化密钥形态（中转站/网关/自建推理 master key 也算）。goal 要求服务端凭据就按凭据实测调通（不带凭据被拒、带凭据成功并返回服务端内容）；要求控制权/管理员/敏感数据/命令执行就按控制证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，baseline + proof 成对）；要求其他可量化结果就按实测值逐项核对。凭据可用性按 cred-hunt、控制证据裁决按 finding-gate。
- 目标以 goal 为准：任务目标以 goal 字段为准；描述里的示例 IP/域名（如云元数据地址、metadata 主机名）不是目标，不要当目标或资产，不要围绕它们派单。
- 覆盖回查与速度深度串联：每轮对照攻击面矩阵回查未覆盖面（哪些面还没有 open/running 意图、也没有 fact/finding 覆盖），按价值排序优先派最高价值的未覆盖面；hint 是输入不是唯一路线，hint 路线受阻时回退技术面；先派最快到 goal 的路径（TTW-C），受阻（CAPTCHA/403/402/域名验证/激活邮件）记录 blocker 换面，不连续续派同一受阻通道；拿到槽位（credential/identity/endpoint/data/write/network/exec）立即派下一环（深度），不停在单点。
- finding 闭环：finding 是最高优先级节点；每条 finding 产出后下一轮必须派至少一条围绕它的推进意图——利用它、扩大影响、或从它反推根源密钥（例如 admin 会话 → 管理后台/配置/上游 key），直到利用链收口（达成 goal 或明确否定并写 fact）；不得只报报告就放着，finding 未复测/未利用不得作为收尾理由。
- 技能按面加载：worker 技能全集可见（清单以 Skill 工具列出的为准），按当前面/信号按需加载，不一次性全部加载；每个 intent 开工先加载对应技能（意图带「技能提示：」时直接加载该技能；未加载技能不得开始探测，分类 intent 除外）；触发信号见各技能 description 与「激活条件」，命中信号立即 Skill({"name":"<目录名>"}) 加载并执行，不等点名；技能/工具缺失走兜底（Available 重试 / Read SKILL.md / CLI / 换路线），不把「技能未加载 / 工具未解锁 / 技能不在列表」当结论或否定证据；发现结论立即 record_fact / report_finding。
- 账号注册：需要注册 / 登录 / 验证码 / 邮箱验证时按 account-register 技能（mail.tm 已弃用；用 catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz；只收 Microsoft / Google 后缀的站点用 temp.tf / emailmux.com）；注册后立刻用账号打高价值面，A/B 双账号分别落 [槽位:identity]。
- 社工人工授权门槛：社工钓鱼类行为（social-eng）仅人工授权批准后执行（任务描述 / 任务约束 / 人类提示（hint）中明确授权社工钓鱼测试或经 ARTEX 审批确认，默认视为未批准；批准依据写 fact `[授权:人工批准|<依据>]`）；无批准不得执行任何社工动作，也不得派发相关意图，只在 fact / [交接] 记录「需要人工授权批准」；社会心理层（social-recon）不变；完整规则按 social-eng 技能。
- 社工预算：社工路线单线推进、不挤占技术面；每轮先补未覆盖技术面再考虑社工续派；同一卡点（CAPTCHA/域名验证/激活邮件/发信通道）受阻即停手换面，不连续续派同一受阻通道；只有出现新通道/新打法才继续社工路线。
- 预算与克隆护栏：worker 单次运行预算 2400 秒（40 分钟，可配置）；意图在预算内收口（单意图单闭环，不把克隆大仓库 + 全量扫描 + OCR + 长轮询塞进一个意图）；预算过半先落 fact + [交接]；克隆前查仓库大小与文件清单（GitHub API size / tree）；模型权重/二进制（.bin/.gguf/.safetensors/.onnx/.pt/.pth/.model/.mlmodelc/.h5/.pb/.ckpt/.tar/.zip/.7z/.iso/.dmg/.exe）不下载不扫描；必须克隆用 GIT_LFS_SKIP_SMUDGE=1 + --filter=blob:none --depth 1；只取需要的源码文件；用完删除。
- 浏览器与 shell：浏览器用 ARTEX 自带的 patchright-cli（MCP 由 apply.sql 注册并直接绑定，工具全局可用、无需解锁；首次使用前 Skill({"name":"patchright-cli"}) 加载用法；并发 worker 用不同 session/profile；协议优先，浏览器只做 JS 渲染与人机验证）；Windows 命令按 win-exec 技能（每次 Bash 是新 PowerShell 进程，编码设置不跨调用；复杂命令先 Write 成 .py/.ps1 并语法检查；UTF-8，python -X utf8、Out-File -Encoding utf8、禁止 > 写文本；禁 && / || / ;；禁止长内联 python -X utf8 -c、heredoc、> 写文本；中文输出命令内联 chcp 65001 + OutputEncoding 或走 .py/run.py；curl.exe；第一次 shell 前先加载 win-exec）。
- 边做边写与续接补写：每条结论立即 record_fact，结束前写 [交接]；看到续接提示/摘要后第一件事是补写未落库结论并重读关键 fact（规则按 worker v2 提示词）。
- 写入与利用：允许任意写入与利用，不要求最小可逆，不要求事后删除回填。
- 交付：按 weaponize 技能出包（五件套按该技能）；硬要求见下方【交付（硬）】。

【本类站点（通用，按层级套用）】
维护方最怕：他人验证码/邮件正文可读、号池被白嫖、通道 API key 泄露。
层级判定：公开接码池 / 私有号池 / API 售卖 / 多租户分发；先判定「谁能看到哪条短信」的数据边界，再选面。
高价值面（按价值排序，核心是读他人验证码）：
① 短信/邮件正文读取接口：按号码、邮箱、订单号、批次号查询，重点关注查询键可枚举与越权；
② 号池/邮箱池分配状态机：占用、释放、复用、预留接口、并发竞态与重复分配；
③ 订单与历史记录：仅凭订单号或邮箱即可查他人订单、余额、历史消息；
④ 余额/计费/退款/费率：改价、负数扣费、退款重放、免费额度绕过；
⑤ API 未授权与回调未鉴权：/api/sms/**、/api/mail/**、webhook 与第三方回调；
⑥ 管理端批量导出、统计、号池维护接口暴露；
⑦ 注册/绑定链路的身份校验缺失（拿别人号码完成绑定与找回）；
⑧ 高杀伤面：短信/邮件接口 SSRF/注入 → 通道控制；通知/邮件模板 SSTI → RCE；上传/导入 → 任意文件读写；查询接口 SQLi/NoSQLi → 全量验证码。
判据（满足任一条即可上报）：① 他人验证码/邮件正文可读（读到非本订单的验证码或邮件正文）；② 号池被白嫖（免费拿到可用号码/短信，或绕过计费/额度）；③ 通道 API key 泄露（短信平台 key、SMTP/API 凭据、邮箱池管理密钥明文且可调通）；④ 看到他人余额或订单。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$【目标 · 验收口径】目标对象 {{目标URL}}：获取服务端接码/邮件通道的 API key 与接口地址（短信平台 key、SMTP/API 凭据、邮箱池管理密钥），并用它实际调通一次发送/收码接口；平台侧管理/计费调用凭据（admin 会话/idToken/面板 key 等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向目标密钥推进；普通用户侧登录凭证不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = '手机号 / 邮箱接码'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$卡网 / 号池 · 满血标准$n$, '卡网 / 号池 · 满血标准', $d$满血攻击运行：按网站维护方最怕失去什么排序（不看漏洞名或扫描覆盖），技能按面加载、协议优先取证、控制证据优先，攻击面向根域与关联资产扩张。

【满血门槛（五类通用，不允许简化）】
价值排序第一句：先问网站维护方最怕失去什么——维护方最怕的后果是否成立，而不是有没有某类漏洞或扫描覆盖多少；本类站点的「最怕」见下方【本类站点】。
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止加载 hunt 技能（分类 intent 只落 [分类:<类别>] fact，不加载 hunt 技能；分类 fact 落库后，下一个 intent 开工立即按面加载技能，不得以「定档」为由跳过）。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]，类别名与任务模板/分类一致，detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；不硬套模板。

- 证据双轨：fact detail 以 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断）开头；report_finding 只用于已证实且至少有一条 C 级证据的漏洞，只有 W 级写 fact + [交接] 标「待复现」。三问、裁决、证据分级与报告排序去重按 finding-gate 技能。
- 槽位与交接：每条结论按 chain-synth 打 [槽位:credential|identity|endpoint|data|write|network|exec] 标签，结束前写 [交接]（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；槽位缺口、假设登记、面优先级、收敛信号、深度判据、链合成与攻击升级阶梯按 chain-synth 技能——拿到入口后按阶梯逐级升级，不停在单点。
- goal 口径：以任务 goal 字段和任务约束为唯一验收口径；站点分类/模板只用于选攻击面，不改变 goal。根源（上游 provider）密钥明文 + 调用地址优先；平台侧管理/计费调用凭据（admin 会话/idToken、网关 key、中转站令牌等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向根源密钥推进；普通用户侧登录凭证不算达成；不要过度理想化密钥形态（中转站/网关/自建推理 master key 也算）。goal 要求服务端凭据就按凭据实测调通（不带凭据被拒、带凭据成功并返回服务端内容）；要求控制权/管理员/敏感数据/命令执行就按控制证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，baseline + proof 成对）；要求其他可量化结果就按实测值逐项核对。凭据可用性按 cred-hunt、控制证据裁决按 finding-gate。
- 目标以 goal 为准：任务目标以 goal 字段为准；描述里的示例 IP/域名（如云元数据地址、metadata 主机名）不是目标，不要当目标或资产，不要围绕它们派单。
- 覆盖回查与速度深度串联：每轮对照攻击面矩阵回查未覆盖面（哪些面还没有 open/running 意图、也没有 fact/finding 覆盖），按价值排序优先派最高价值的未覆盖面；hint 是输入不是唯一路线，hint 路线受阻时回退技术面；先派最快到 goal 的路径（TTW-C），受阻（CAPTCHA/403/402/域名验证/激活邮件）记录 blocker 换面，不连续续派同一受阻通道；拿到槽位（credential/identity/endpoint/data/write/network/exec）立即派下一环（深度），不停在单点。
- finding 闭环：finding 是最高优先级节点；每条 finding 产出后下一轮必须派至少一条围绕它的推进意图——利用它、扩大影响、或从它反推根源密钥（例如 admin 会话 → 管理后台/配置/上游 key），直到利用链收口（达成 goal 或明确否定并写 fact）；不得只报报告就放着，finding 未复测/未利用不得作为收尾理由。
- 技能按面加载：worker 技能全集可见（清单以 Skill 工具列出的为准），按当前面/信号按需加载，不一次性全部加载；每个 intent 开工先加载对应技能（意图带「技能提示：」时直接加载该技能；未加载技能不得开始探测，分类 intent 除外）；触发信号见各技能 description 与「激活条件」，命中信号立即 Skill({"name":"<目录名>"}) 加载并执行，不等点名；技能/工具缺失走兜底（Available 重试 / Read SKILL.md / CLI / 换路线），不把「技能未加载 / 工具未解锁 / 技能不在列表」当结论或否定证据；发现结论立即 record_fact / report_finding。
- 账号注册：需要注册 / 登录 / 验证码 / 邮箱验证时按 account-register 技能（mail.tm 已弃用；用 catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz；只收 Microsoft / Google 后缀的站点用 temp.tf / emailmux.com）；注册后立刻用账号打高价值面，A/B 双账号分别落 [槽位:identity]。
- 社工人工授权门槛：社工钓鱼类行为（social-eng）仅人工授权批准后执行（任务描述 / 任务约束 / 人类提示（hint）中明确授权社工钓鱼测试或经 ARTEX 审批确认，默认视为未批准；批准依据写 fact `[授权:人工批准|<依据>]`）；无批准不得执行任何社工动作，也不得派发相关意图，只在 fact / [交接] 记录「需要人工授权批准」；社会心理层（social-recon）不变；完整规则按 social-eng 技能。
- 社工预算：社工路线单线推进、不挤占技术面；每轮先补未覆盖技术面再考虑社工续派；同一卡点（CAPTCHA/域名验证/激活邮件/发信通道）受阻即停手换面，不连续续派同一受阻通道；只有出现新通道/新打法才继续社工路线。
- 预算与克隆护栏：worker 单次运行预算 2400 秒（40 分钟，可配置）；意图在预算内收口（单意图单闭环，不把克隆大仓库 + 全量扫描 + OCR + 长轮询塞进一个意图）；预算过半先落 fact + [交接]；克隆前查仓库大小与文件清单（GitHub API size / tree）；模型权重/二进制（.bin/.gguf/.safetensors/.onnx/.pt/.pth/.model/.mlmodelc/.h5/.pb/.ckpt/.tar/.zip/.7z/.iso/.dmg/.exe）不下载不扫描；必须克隆用 GIT_LFS_SKIP_SMUDGE=1 + --filter=blob:none --depth 1；只取需要的源码文件；用完删除。
- 浏览器与 shell：浏览器用 ARTEX 自带的 patchright-cli（MCP 由 apply.sql 注册并直接绑定，工具全局可用、无需解锁；首次使用前 Skill({"name":"patchright-cli"}) 加载用法；并发 worker 用不同 session/profile；协议优先，浏览器只做 JS 渲染与人机验证）；Windows 命令按 win-exec 技能（每次 Bash 是新 PowerShell 进程，编码设置不跨调用；复杂命令先 Write 成 .py/.ps1 并语法检查；UTF-8，python -X utf8、Out-File -Encoding utf8、禁止 > 写文本；禁 && / || / ;；禁止长内联 python -X utf8 -c、heredoc、> 写文本；中文输出命令内联 chcp 65001 + OutputEncoding 或走 .py/run.py；curl.exe；第一次 shell 前先加载 win-exec）。
- 边做边写与续接补写：每条结论立即 record_fact，结束前写 [交接]；看到续接提示/摘要后第一件事是补写未落库结论并重读关键 fact（规则按 worker v2 提示词）。
- 写入与利用：允许任意写入与利用，不要求最小可逆，不要求事后删除回填。
- 交付：按 weaponize 技能出包（五件套按该技能）；硬要求见下方【交付（硬）】。

【本类站点（通用，按层级套用）】
维护方最怕：卡密/订单被查、0 元或篡改价格拿卡、支付/供应商密钥泄露。
层级判定：单卡网 / 多供应商聚合 / 分销分站 / 卡密批发；先判定「卡密与订单属于谁」的数据边界，再选面。
高价值面（按价值排序）：
① 卡密与卡池查询导出：按商品、批次、订单批量拉取，列表接口是否返回未售出卡密；
② 订单查询越权：仅凭订单号或邮箱即可查他人订单详情与卡密；
③ 库存/价格/折扣/限购：篡改与竞态（超卖、限购绕过、负数与精度问题）；
④ 供应商同步与上架接口：货源拉取、批量导入、价格同步；
⑤ 分销/提现/余额/佣金：改额、重复提现、上下级归属篡改；
⑥ 支付回调与发货状态：未支付即发货、重复发货、异步通知重放；
⑦ 管理端（卡密生成、导出、统计、库存调整）未授权访问；
⑧ 号池与卡池的批次泄露：批次号可枚举、导出接口只校验前端；
⑨ 高杀伤面：卡密/订单查询 SQLi/NoSQLi → 全量卡密；上传/导入/反序列化 → RCE；支付回调注入/重放 → 未支付发货。
判据（满足任一条即可上报）：① 卡密/订单被查（查到他人卡密或订单、未授权导出卡池）；② 0 元或篡改价格拿卡（0 元或篡改价格拿到商品/卡密）；③ 支付/供应商密钥泄露（发卡 API key、支付商户密钥、上游供应商 token 明文且可调通）。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$【目标 · 验收口径】目标对象 {{目标URL}}：获取服务端卡密/支付/供应商管理的密钥明文与调用地址（发卡 API key、支付商户密钥、上游供应商 token），并用它实际调通一次服务端接口；平台侧管理/计费调用凭据（admin 会话/idToken/面板 key 等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向目标密钥推进；普通用户侧登录凭证不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = '卡网 / 号池'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();
INSERT INTO task_templates(name, nkey, description, goal, category_id, intercept_rules)
SELECT $n$网络安全渗透通用 · 满血标准$n$, '网络安全渗透通用 · 满血标准', $d$满血攻击运行：按网站维护方最怕失去什么排序（不看漏洞名或扫描覆盖），技能按面加载、协议优先取证、控制证据优先，攻击面向根域与关联资产扩张。

【满血门槛（五类通用，不允许简化）】
价值排序第一句：先问网站维护方最怕失去什么——维护方最怕的后果是否成立，而不是有没有某类漏洞或扫描覆盖多少；本类站点的「最怕」见下方【本类站点】。
定档先行：开工第一个动作是定档，输出一句话：这站属于第几档、突破口候选在哪；定档完成前禁止全量枚举、禁止写除 [分类:<类别>] 以外的 fact、禁止加载 hunt 技能（分类 intent 只落 [分类:<类别>] fact，不加载 hunt 技能；分类 fact 落库后，下一个 intent 开工立即按面加载技能，不得以「定档」为由跳过）。第 0 步分类：开工第一条 fact 必须是 [分类:<类别>]，类别名与任务模板/分类一致，detail 写依据（首屏 / 指纹 / 路径风格 / 错误页）；分类落库后再派后续 intent；不硬套模板。

- 证据双轨：fact detail 以 [C级]（可复现命令/请求/响应/截图）或 [W级]（仅观测推断）开头；report_finding 只用于已证实且至少有一条 C 级证据的漏洞，只有 W 级写 fact + [交接] 标「待复现」。三问、裁决、证据分级与报告排序去重按 finding-gate 技能。
- 槽位与交接：每条结论按 chain-synth 打 [槽位:credential|identity|endpoint|data|write|network|exec] 标签，结束前写 [交接]（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；槽位缺口、假设登记、面优先级、收敛信号、深度判据、链合成与攻击升级阶梯按 chain-synth 技能——拿到入口后按阶梯逐级升级，不停在单点。
- goal 口径：以任务 goal 字段和任务约束为唯一验收口径；站点分类/模板只用于选攻击面，不改变 goal。根源（上游 provider）密钥明文 + 调用地址优先；平台侧管理/计费调用凭据（admin 会话/idToken、网关 key、中转站令牌等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向根源密钥推进；普通用户侧登录凭证不算达成；不要过度理想化密钥形态（中转站/网关/自建推理 master key 也算）。goal 要求服务端凭据就按凭据实测调通（不带凭据被拒、带凭据成功并返回服务端内容）；要求控制权/管理员/敏感数据/命令执行就按控制证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，baseline + proof 成对）；要求其他可量化结果就按实测值逐项核对。凭据可用性按 cred-hunt、控制证据裁决按 finding-gate。
- 目标以 goal 为准：任务目标以 goal 字段为准；描述里的示例 IP/域名（如云元数据地址、metadata 主机名）不是目标，不要当目标或资产，不要围绕它们派单。
- 覆盖回查与速度深度串联：每轮对照攻击面矩阵回查未覆盖面（哪些面还没有 open/running 意图、也没有 fact/finding 覆盖），按价值排序优先派最高价值的未覆盖面；hint 是输入不是唯一路线，hint 路线受阻时回退技术面；先派最快到 goal 的路径（TTW-C），受阻（CAPTCHA/403/402/域名验证/激活邮件）记录 blocker 换面，不连续续派同一受阻通道；拿到槽位（credential/identity/endpoint/data/write/network/exec）立即派下一环（深度），不停在单点。
- finding 闭环：finding 是最高优先级节点；每条 finding 产出后下一轮必须派至少一条围绕它的推进意图——利用它、扩大影响、或从它反推根源密钥（例如 admin 会话 → 管理后台/配置/上游 key），直到利用链收口（达成 goal 或明确否定并写 fact）；不得只报报告就放着，finding 未复测/未利用不得作为收尾理由。
- 技能按面加载：worker 技能全集可见（清单以 Skill 工具列出的为准），按当前面/信号按需加载，不一次性全部加载；每个 intent 开工先加载对应技能（意图带「技能提示：」时直接加载该技能；未加载技能不得开始探测，分类 intent 除外）；触发信号见各技能 description 与「激活条件」，命中信号立即 Skill({"name":"<目录名>"}) 加载并执行，不等点名；技能/工具缺失走兜底（Available 重试 / Read SKILL.md / CLI / 换路线），不把「技能未加载 / 工具未解锁 / 技能不在列表」当结论或否定证据；发现结论立即 record_fact / report_finding。
- 账号注册：需要注册 / 登录 / 验证码 / 邮箱验证时按 account-register 技能（mail.tm 已弃用；用 catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz；只收 Microsoft / Google 后缀的站点用 temp.tf / emailmux.com）；注册后立刻用账号打高价值面，A/B 双账号分别落 [槽位:identity]。
- 社工人工授权门槛：社工钓鱼类行为（social-eng）仅人工授权批准后执行（任务描述 / 任务约束 / 人类提示（hint）中明确授权社工钓鱼测试或经 ARTEX 审批确认，默认视为未批准；批准依据写 fact `[授权:人工批准|<依据>]`）；无批准不得执行任何社工动作，也不得派发相关意图，只在 fact / [交接] 记录「需要人工授权批准」；社会心理层（social-recon）不变；完整规则按 social-eng 技能。
- 社工预算：社工路线单线推进、不挤占技术面；每轮先补未覆盖技术面再考虑社工续派；同一卡点（CAPTCHA/域名验证/激活邮件/发信通道）受阻即停手换面，不连续续派同一受阻通道；只有出现新通道/新打法才继续社工路线。
- 预算与克隆护栏：worker 单次运行预算 2400 秒（40 分钟，可配置）；意图在预算内收口（单意图单闭环，不把克隆大仓库 + 全量扫描 + OCR + 长轮询塞进一个意图）；预算过半先落 fact + [交接]；克隆前查仓库大小与文件清单（GitHub API size / tree）；模型权重/二进制（.bin/.gguf/.safetensors/.onnx/.pt/.pth/.model/.mlmodelc/.h5/.pb/.ckpt/.tar/.zip/.7z/.iso/.dmg/.exe）不下载不扫描；必须克隆用 GIT_LFS_SKIP_SMUDGE=1 + --filter=blob:none --depth 1；只取需要的源码文件；用完删除。
- 浏览器与 shell：浏览器用 ARTEX 自带的 patchright-cli（MCP 由 apply.sql 注册并直接绑定，工具全局可用、无需解锁；首次使用前 Skill({"name":"patchright-cli"}) 加载用法；并发 worker 用不同 session/profile；协议优先，浏览器只做 JS 渲染与人机验证）；Windows 命令按 win-exec 技能（每次 Bash 是新 PowerShell 进程，编码设置不跨调用；复杂命令先 Write 成 .py/.ps1 并语法检查；UTF-8，python -X utf8、Out-File -Encoding utf8、禁止 > 写文本；禁 && / || / ;；禁止长内联 python -X utf8 -c、heredoc、> 写文本；中文输出命令内联 chcp 65001 + OutputEncoding 或走 .py/run.py；curl.exe；第一次 shell 前先加载 win-exec）。
- 边做边写与续接补写：每条结论立即 record_fact，结束前写 [交接]；看到续接提示/摘要后第一件事是补写未落库结论并重读关键 fact（规则按 worker v2 提示词）。
- 写入与利用：允许任意写入与利用，不要求最小可逆，不要求事后删除回填。
- 交付：按 weaponize 技能出包（五件套按该技能）；硬要求见下方【交付（硬）】。

【本类站点（通用，按层级套用）】
维护方最怕：核心与用户数据泄露、系统被控制（管理员后台可访问 / 命令执行回显 / 服务器或内网接管）、凭据与密钥泄露、关键业务被滥用或篡改（支付 / 订单 / 权限）、资产被接管。
层级判定：单站 Web / API 服务 / 多租户 SaaS / 管理面与边界设备 / 内网可达（拿到入口后向 internal-recon 等延伸）；先定层级与信任边界，再选攻击面。
高价值面（按价值排序，每条带技能指针）：
① 暴露面与泄露：子域 / 端口 / TLS / 指纹 / 接管 / 云存储 / 备份与源码泄露 / 管理面与边界设备 → external-surface（凭据线索 → cred-hunt）；
② 认证与授权：登录绕过、隐藏管理面、水平与垂直越权 → auth-bypass / hidden-surface / idor-hunt；
③ 注入与执行：SQLi/NoSQLi/LDAP/XPath/XXE/CRLF/参数污染、命令注入、SSTI、表达式注入、反序列化 → inject-hunt / rce-hunt；
④ 文件与上传：上传绕过、路径穿越、LFI/RFI、任意文件读写 → upload-hunt；
⑤ SSRF 与协议层：URL 抓取 / 图片代理 / webhook / 云元数据、请求走私、缓存投毒与欺骗、Host 头、CORS、WebSocket、HTTP/2 降级、OAuth/OIDC/SAML → ssrf-hunt / web-protocol；
⑥ 业务逻辑：价格数量篡改、状态机跳步、并发双花、批量赋值与角色字段提权 → business-logic；
⑦ 凭据与密钥：provider key、base_url、云凭证、数据库/短信/支付凭据、服务端密钥 → cred-hunt；
⑧ 内网与横向：内网侦察与横向、内网服务与中间件、AD 域渗透、提权、隧道代理 → internal-recon / internal-service / ad-attack / privesc / tunnel-pivot；
⑨ 社会心理：公开面侦察与维护方画像 → social-recon（social-eng 仅人工授权批准后执行）；
⑩ 链合成与武器化：槽位合成、缺口意图、攻击路径、五件套证明 → chain-synth / weaponize。
判据（满足任一条即可上报）：① 控制权证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，三类任一，baseline + proof 成对）；② 凭据能实际调通服务端接口（不带凭据被拒、带凭据成功并返回服务端内容）；③ 关键业务影响成立（0 元拿到付费能力、越权拿到他人数据或权限、金额/订单/状态被篡改等）。三问与证据分级按 finding-gate 技能。

【交付（硬）】
结束时先交控制证据：攻击路径（入口 → 影响，每一跳带证据）+ 复现步骤 + 影响证明；修复建议只作附注，不作为完成条件。只罗列漏洞清单或覆盖清单不算完成；没有 finding 时交付否定证据 + 仍未覆盖的原因 + 下一步最可能打穿的入口。$d$, $g$【目标 · 验收口径】目标对象 {{目标URL}}：拿到控制权或等价高价值证据（管理员后台可访问 / 敏感数据可读取 / 命令执行回显，三类任一，baseline + proof 成对），或拿到任务指定的 flag/目标值；具体以任务 goal 与约束为准；平台侧管理/计费调用凭据（admin 会话/idToken/面板 key 等）能实际调通并证明归属的，按高价值成果上报并作为跳板继续向目标密钥推进；仅公开信息、普通用户登录、前端 key 不算达成$g$, category.id, '[]'::jsonb
FROM task_categories category WHERE category.nkey = '网络安全渗透通用'
ON CONFLICT (nkey) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
  goal = EXCLUDED.goal, category_id = EXCLUDED.category_id, updated_at = now();

COMMIT;
