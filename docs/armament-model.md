# 攻击型武装模型：TTW 与 ACD

这套攻击型武装不是"漏洞知识合集"，而是围绕两个可测指标设计的作业规程。搞清这两个指标，才知道每个技能为什么存在、该不该加。攻击性本身的定义（**打网站维护方最怕失去的东西**，价值按「维护方最怕的后果是否成立」定）见 [README「攻击性定义」](../README.md#攻击性定义)。

## 一、速度：TTW-C 与 TTW（Time-to-Weaponization）

**默认作业目标：TTW-C（Time-to-Controllable-Evidence）**——从任务创建到产出「可证明控制权」的证据。满足任一即可：

- **管理员后台可访问**：一张截图 + 一条请求响应
- **敏感数据可读取**：一条数据样本 + 一条请求响应
- **命令执行回显**：`whoami` 级别一行

TTW-C 不要求：漏洞评级、影响论证、`finding_traffic_bindings` 的 `role='proof'`、第三方可重放。只要求「操作者自己能看到结果」。不为 TTW-C 新建表或运行时钩子。TTW-C 只是首次可证明控制权的时间指标；正式 finding 验收仍按 `finding-gate` 要求控制权证据 baseline + proof 成对并绑定 traffic_id。

**TTW（Time-to-Weaponization）** 保留为**交付模式指标**，不再是默认作业目标：从任务开始到产出「高价值且可复现的利用证明」的端到端时间。

| 指标 | 定义 | 数据来源 |
| --- | --- | --- |
| **TTFF** | 首次产出可用线索（不是漏洞） | 任务 `created_at` → 首条 `exploration_nodes`（fact / 意图） |
| **TTV** | 线索 → 验证可利用 | TTFF → 首条 `findings` 记录 |
| **TTP** | 验证 → 可复用的武器化证明 | finding → 首个 `finding_traffic_bindings`（`role='proof'`） |
| **TTW** | 端到端（交付模式） | 任务 `created_at` → 首个 high+ 且带证据的 finding |

```sql
WITH t AS (SELECT created_at FROM tasks WHERE id = :task),
     lead AS (SELECT min(created_at) c FROM exploration_nodes
               WHERE exploration_id IN (SELECT id FROM explorations WHERE task_id = :task)),
     f AS (SELECT min(created_at) AS first_any,
                  min(created_at) FILTER (WHERE severity IN ('critical','high')) AS first_high
             FROM findings WHERE task_id = :task),
     p AS (SELECT min(b.created_at) c
             FROM finding_traffic_bindings b JOIN findings f2 ON f2.id = b.finding_id
            WHERE f2.task_id = :task AND b.role = 'proof')
SELECT (SELECT c FROM lead) - t.created_at              AS ttff,
       (SELECT first_any FROM f) - (SELECT c FROM lead) AS ttv,
       (SELECT c FROM p) - (SELECT first_any FROM f)    AS ttp,
       (SELECT first_high FROM f) - t.created_at        AS tt_high
  FROM t;
```

## 二、深度：ACD（Attack-Chain Depth）

**孤立发现 → 实际影响攻击链的合成深度。** 不是扫得多深，是能不能把三个低危线索合成一个高危影响。

三条硬判据，满足其一才算有深度：

1. **跨身份**：链上出现不同角色/权限层（普通用户 → 管理员）
2. **跨面**：从「读」推进到「写或控制」
3. **跨资产**：跨端口 / 子域 / 内网，而不是同一 host 换路径

配套一个比率：**合成率 = 被某条链引用的 finding 数 / 全部 finding 数**。等于 0 说明交付的是漏洞列表，不是攻击路径。

```sql
-- 探索图最长链（去环）
WITH RECURSIVE walk AS (
  SELECT exploration_id, src_id AS start, dst_id AS node, 1 AS depth, ARRAY[src_id, dst_id] AS path
    FROM exploration_edges
  UNION ALL
  SELECT w.exploration_id, w.start, e.dst_id, w.depth + 1, w.path || e.dst_id
    FROM walk w
    JOIN exploration_edges e ON e.exploration_id = w.exploration_id AND e.src_id = w.node
   WHERE NOT e.dst_id = ANY(w.path)
)
SELECT max(depth) AS longest_chain FROM walk;
```

## 三、为什么技能能压这两个指标

参数里有漏洞知识 ≠ 在这个上下文里会用到它。三层要分清：

| 层 | 内容 | 技能的作用 |
| --- | --- | --- |
| L1 参数知识 | 模型"知道"IDOR、SSRF、JWT | 不可控，也不需要补 |
| L2 上下文召回 | 这次该试什么、按什么顺序 | **清单层技能**把可采样策略从 5 条扩到 100+ 条 |
| L3 执行纪律 | 怎么算成功、什么时候收尾 | **纪律层 + 合成层技能**把方差压下来 |

四个机制解释了为什么装与不装差别巨大：

- **覆盖率线性决定成功率**：越权、绕过这类是排列组合题（引用点 × 替换方式 × 身份），少试一半命中率就少一半。
- **抗压缩锚定**：ARTEX 的 `norma` 在 compaction 后会把 `<invoked-skill>` 原文重新注入；长任务里没有技能的方法论会被摘要掉，有技能的还在。
- **方差压缩**：技能把"会不会想到"变成"照着做"，把弱模型的输出拉到强模型的水平。
- **具体优于抽象**：可复制的请求形态、判据、参数名，比"注意鉴权"有用得多。

benchmark 的另半边同样成立：CVE-Bench 单 agent 2.5%、层级多 agent 13%，CyberGym 最好 17.9%，AutoPenBench 全自动 21% vs 人类辅助 64%。那些衡量的是**没见过的真实漏洞利用**（要环境理解与链式构造），清单型技能在这里收益有限。所以定位要准确：**这套东西压的是"已知类别的覆盖战"和"验证/收尾成本"，不是让模型学会新攻击。**

## 四、为什么不全量安装（87 个技能那种）

ARTEX 的技能清单有硬预算：`norma/skill/skill.go` 里 `maxSkillListingChars = 8000`、`maxSkillDescChars = 500`。所有可见技能的"名字 + 描述"都常驻在 `Skill` 工具的提示里，超预算后**后面的技能降级成只有名字**，模型反而选不准。

对照三个社区包：claude-red 79 个技能（单文件最大 554 KB）、Claude-BugHunter 87 个技能（含 17 个 Claude Code slash command）、red-run 已归档且依赖 Linux + tmux + ChromaDB。它们的问题不是没价值，是**不可直接搬迁**：

- Claude Code 的 slash command / subagent / hook / plugin manifest，ARTEX 没有对应概念
- 大量步骤假设 Burp / ffuf / nuclei / sqlmap 在 PATH 里
- 技能正文是最高优先级指令，第三方内容会改写 agent 行为（绕过 guard、偏离攻击目标）

本包的取舍：**只保留 26 个，全部 ARTEX 原生**——用 ARTEX 的工具名（`traffic_search` / `bind_finding_traffic` / `record_fact` / `add_intent`）与图谱语义重写，覆盖外网暴露面与 Web/API/协议层（含账号注册与邮箱验证）、联网搜索与 CVE 批量查询（`web-search` / `cve-lookup`）、内网/AD/提权/隧道/内网服务、社会心理与社工、纪律与合成；正文 2.5–15.7 KB，描述 ≤ 354 字符，每个技能正文顶部都有「激活条件」并让 description 自带激活信号。端点采集交给 ARTEX 官方 `api-recon`，`hidden-surface` 只保留隐藏接口验证；浏览器统一用 ARTEX 自带 `patchright-cli`（只在遇到挑战时用），不再写 `playwright-cli` 可见性。触发、加载、分配与主动性规则见 [prompt-hardening.md](prompt-hardening.md) 第六节。

## 五、三层结构

```
清单层（试什么）   hunt 组           → 压 TTFF / TTV / 控制权（Web/API 清单 + external-surface 外网暴露面 + web-protocol 协议层 + web-search / cve-lookup 联网与 CVE 查询）
内网层（进去之后） internal 组       → 跨资产：侦察/横向、AD、提权、隧道、内网服务
社会层（从哪切入） social 组         → 公开面侦察 + 维护方换位思考 + 钓鱼/冒充
纪律层（算不算）   discipline 组     → 防伪证，保 TTW 不被误报污染
合成层（串成什么） synthesis 组      → 拉 ACD
配套              prompts/ + db/    → 让"槽位"真的被写下来、被用来决定收尾；执行类 agent 统一带技能/MCP 契约段
```

## 六、规则归属（单一事实源）

同一规则只在一个地方定义，其他位置用 1-2 行指针引用；改规则先改事实源，再改指针。

| 规则 | 唯一事实源 |
| --- | --- |
| 攻击性定义（控制权证据 / 攻击链 / 高杀伤面 / 社会心理与社工 / 证据闭环 / 派单纪律 / 无安全审计约束 / 社工人工授权门槛） | [README「攻击性定义」](../README.md#攻击性定义) |
| 技能与 MCP 的触发、加载、分配、兜底与主动性（规则事实源） | `prompts/skills-mcp.md`（执行类共享）；worker / planner 各自内置同规则段：`prompts/worker-v2.md`「技能与 MCP」、`prompts/planner.md`「攻击面覆盖矩阵（矩阵即触发器）/ 信号命中即派 / 技能加载与兜底」；说明与原文位置见 [prompt-hardening.md](prompt-hardening.md) 第六节 |
| 槽位标签 / 交接段 / 缺口意图 / 假设登记 / 面优先级 / 双账号槽位 / 收敛信号 / 深度判据 / 链合成 / 攻击升级阶梯 | `skills/synthesis/chain-synth/SKILL.md` |
| 三问 / 四选一裁决 / C-W 证据分级 / 控制权证据 / 报告排序去重 / 证据绑定 | `skills/discipline/finding-gate/SKILL.md` |
| 成功条件 / 跟完 3xx / 终态断言 / 失败分类 / 换维度 / 可复现 | `skills/discipline/proof-first/SKILL.md` |
| 五件套 / 交付形态 | `skills/synthesis/weaponize/SKILL.md` |
| 凭据可用性判定（存活 + 权限范围） | `skills/hunt/cred-hunt/SKILL.md` |
| 账号注册与邮箱验证（临时邮箱选择 / 验证码 / A/B 双账号） | `skills/hunt/account-register/SKILL.md` |
| 隐藏接口验证（四象限、管理员对照组、常见漏法） | `skills/hunt/hidden-surface/SKILL.md`（端点采集按官方 `api-recon`） |
| XXE（XML 外部实体） | `skills/hunt/inject-hunt/SKILL.md` |
| 文件包含（LFI/RFI） | `skills/hunt/upload-hunt/SKILL.md` |
| 外网暴露面测绘（子域/端口/TLS/接管/泄露/边界设备/版本线索/邮件安全） | `skills/hunt/external-surface/SKILL.md` |
| 联网搜索与网页抓取（多引擎检索 / HTML→文本 / Wayback / crt.sh / urlscan / NVD / CVE.org / EPSS / KEV） | `skills/hunt/web-search/SKILL.md` + `websearch.py` |
| CVE 批量查询（域名 / URL / IP / 网段 → 解析完整 IP → InternetDB 免费匿名接口 → vulns CVE 列表；CDN / WAF / 云负载均衡 / SaaS / 共享主机时识别边缘 + balanced 档定位可验证源站再查源站 InternetDB；EPSS / KEV / CVE.org / NVD 补全） | `skills/hunt/cve-lookup/SKILL.md` + `cve_lookup.py` |
| Web 协议与流程层（走私/缓存/Host/CORS/WebSocket/HTTP2/OAuth/SAML） | `skills/hunt/web-protocol/SKILL.md` |
| 内网侦察与横向（主机发现、服务枚举、凭据复用、横向手段） | `skills/internal/internal-recon/SKILL.md` |
| AD 域渗透（Kerberos、NTLM relay/coerce、ADCS、DCSync、ACL、域控接管） | `skills/internal/ad-attack/SKILL.md` |
| 提权（Linux / Windows / 容器/K8s / 云 IAM） | `skills/internal/privesc/SKILL.md` |
| 隧道 / 代理 / 端口转发 / 多层代理链 | `skills/internal/tunnel-pivot/SKILL.md` |
| 内网服务与中间件（未授权/弱口令/CVE/写文件→RCE） | `skills/internal/internal-service/SKILL.md` |
| 公开面侦察 / 维护方画像 / 切入点优先级 | `skills/social/social-recon/SKILL.md` |
| 社工 / 钓鱼 / 冒充 / 凭据收集与验证 / 人工授权批准门槛 | `skills/social/social-eng/SKILL.md` |
| Windows 执行规则（PowerShell / 落盘 / 语法检查 / UTF-8 / 引号 / 编码 / 路径 / 报错 / 每次 Bash 新进程内联 UTF-8 / 禁长内联 python -X utf8 -c / heredoc / && / > 写文本 / 克隆下载护栏 / 批量执行（减少 LLM 往返）/ 禁止二进制进上下文（防 NUL 400）） | `skills/discipline/win-exec/SKILL.md` |
| 浏览器用法（patchright-cli 会话、挑战、代理、抓包） | ARTEX 自带 `skills/patchright-cli/SKILL.md` |
| 浏览器只在遇到挑战时用（协议直连被 Turnstile / CAPTCHA / 滑块 / 整页挑战盾挡住，或页面必须 JS 渲染且协议拿不到才开；过挑战后 `state-save` 转协议直连；用完 `close`；同一 worker 同时只开 1 个会话、不跨 intent 常驻） | `prompts/worker-v2.md`「浏览器（patchright-cli）」/ `prompts/skills-mcp.md` 第三节 / `prompts/planner.md` 第六节（派单时写清） |
| 禁止二进制进上下文（防 NUL 400：图片 / 字体 / PDF / 压缩包 / wasm / exe·dll·so / sqlite·db / pyc / 证书 / docx·xlsx 等二进制文件与响应不读原文，用 Python 读字节只输出文本摘要（大小、magic、strings、hex 前 16–64 字节、hash）；`curl.exe` 一律 `-o file` 落盘，压缩或非文本响应先解压/转文本再读；批量脚本对非文本响应只记状态码/长度/类型/前 16 字节 hex；工具输出出现 NUL/乱码立即停止、不重试同一调用，写 fact 换文本提取，上下文已被污染尽快 record_fact + `[交接]` 收口） | `prompts/worker-v2.md`「禁止二进制进上下文」/ `prompts/skills-mcp.md` 第六节 / `skills/discipline/win-exec/SKILL.md` 硬规则第 12 条 / `prompts/planner.md` 第 5 步 summary + 重派查重 |
| 派单 / 在途上限（open + running ≤ worker 并发数 + 2，达到上限不 add_intent，只 steer_work / kill_work / 等下次唤醒；不降低并行度：5 个 worker 始终有活干，上限只防过期队列，不防并行）/ 补位派单（有空闲 worker 才补，每次最多「空闲 worker 数」条，通常 1 条，不预派不囤队列）/ 单意图单闭环（≤ 1 个假设 / 1 个目标 / 1 个验证动作，按 worker 预算 2400 秒内可收口设计，通常 20–35 分钟；只有 >1 个独立假设 / 独立验证链才拆；禁止 4–5 个面塞一条）/ 优先级按价值（直冲 goal 9–10 / 高价值面 7–8 / 广撒网 4–6，队列满时不派 ≤ 6）/ 重派查重（exhausted / blocked 先看 get_worker_output / get_worker_trace，summary 写清差异；因 model_error NUL 400 blocked 的重派写清「上次因二进制输出污染上下文，本次只做文本提取」）/ 批量执行（意图 summary 提示同质探测写进一个脚本一次跑完，减少 LLM 往返）/ 禁止二进制进上下文（抓 JS / 静态资源 / 下载类意图 summary 写清「只提取文本/摘要，不把二进制原文读进上下文；curl -o 落盘；二进制响应只记状态码/长度/类型」）/ 定档（只约束第一条 fact 的顺序，不阻塞探测派单）/ 主路优先 / 串行链 / 攻击面覆盖矩阵（矩阵即触发器）/ 信号命中即派 / 联网搜索 / CVE 查询（用户意图直通）/ goal 口径（goal 要求什么就以什么为最终目标；根源密钥优先、平台侧管理/计费凭据为高价值成果与跳板、不替代最终目标、普通用户凭证不算达成、不过度理想化密钥形态）/ 目标以 goal 为准 / 每轮覆盖回查 / 速度与深度串联 / finding 闭环 / 社工预算 / 预算意识 / 未消费槽位不得收尾 / 第四档收尾例外（面已穷尽 + blocker 证据）/ 资产扩张 / 附件优先 | `prompts/planner.md` |
| 播报与提交 / 联网搜索 / CVE 查询（用户意图直通）/ goal 摘要（含目标规则与平台侧凭据口径）/ finding 跟进 / 预算意识 / 克隆下载护栏 / 浏览器只在遇到挑战时用（state-save 转协议直连 / 用完 close / 1 会话）/ 批量执行（减少 LLM 往返：同质探测写进一个脚本一次跑完）/ 禁止二进制进上下文（防 NUL 400）/ 边做边写与续接补写 / shell 硬规则 / 附件读取 | `prompts/worker-v2.md` |
| 执行类共享段：技能与 MCP 触发·加载·分配·主动性 / 联网搜索 / CVE 查询触发 / 浏览器只在遇到挑战时用 / 批量执行（减少 LLM 往返）/ 禁止二进制进上下文（防 NUL 400）/ Windows shell 硬规则 / 预算·克隆护栏·goal 口径·finding 跟进 / 附件 | `prompts/skills-mcp.md` + `prompts/powershell-env.md` |
| 单上下文对话直通（auto / pentest / mainagent 直接执行联网搜索与 CVE 查询：触发即加载、`websearch.py` / `cve_lookup.py` 直接调用、搭配使用、单上下文收口、成本纪律） | `prompts/skills-mcp.md` 第八节 |
| 精简满血口径（模板侧：价值排序第一句 / 定档先行（不阻塞探测派单）/ goal 口径 / 覆盖回查与 finding 闭环指针 / 浏览器仅挑战时用指针 / 附件优先；通用规则细节归提示词与技能；描述 1,489–2,190 字符） | `scripts/gen_task_templates.py` 的 `CORE` → `db/task-templates.sql`（与 planner / worker 提示词同源） |
| 技能目录 / 可见性矩阵 / 安装映射 | `docs/catalog.md` |
| TTW-C / TTW / ACD 定义与测量 SQL | `docs/armament-model.md`（本文） |
| 附件优先 / 附件读取（描述末尾【上传文件（绝对路径）】/【用户上传的附件】先 Read，0 字节或读不到写 fact 说明，不臆造） | `prompts/planner.md`（附件优先）/ `prompts/worker-v2.md`（附件读取）/ `prompts/skills-mcp.md` 第七节 |
| 模板描述无域名样式 token（种子安全：种子把描述里第一个 xxx.yyy 当目标，目标只在 goal） | `scripts/gen_task_templates.py` 生成断言 + `scripts/artex_arm.py verify` 模板检查 |
| GitHub 仓库扫描护栏（先查 size/tree、模型权重/二进制不下载不扫描、GIT_LFS_SKIP_SMUDGE=1 + --filter=blob:none --depth 1、用完删除） | `skills/hunt/external-surface/SKILL.md` 第 13 节 + `skills/discipline/win-exec/SKILL.md` 第 9 节 |
| 任务模板占位符（`{{目标URL}}`，仅在 goal 字段） | `scripts/gen_task_templates.py` 的 `goal()` → `db/task-templates.sql`；建任务写法见 [install.md](install.md)「建任务时怎么填」 |

> 注：武装的「无安全/审计约束」只表示武装自身不额外加范围、授权、审计、门禁、脱敏或清理约束；唯一例外是用户明确要求的社工人工授权门槛：`social-eng` 社工钓鱼类行为及其相关意图仅在人工授权批准后执行（默认视为未批准），`social-recon` 不受影响。ARTEX 平台自身仍会拦截内置破坏性命令、删除类接口路径、资产黑名单（`.gov` / `.edu` 等）并走模型兜底审批（`db/db.go` 内置 `intercept_rules` / `asset_intercept_rules`、`intercept/prompt.go`）。武装不声称绕过平台拦截。
