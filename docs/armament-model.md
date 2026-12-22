# 攻击型武装模型：TTW 与 ACD

这套攻击型武装不是"漏洞知识合集"，而是围绕两个可测指标设计的作业规程。搞清这两个指标，才知道每个技能为什么存在、该不该加。

## 一、速度：TTW-C 与 TTW（Time-to-Weaponization）

**默认作业目标：TTW-C（Time-to-Controllable-Evidence）**——从任务创建到产出「可证明控制权」的证据。满足任一即可：

- **管理员后台可访问**：一张截图 + 一条请求响应
- **敏感数据可读取**：一条脱敏样本 + 一条请求响应
- **命令执行回显**：`whoami` 级别一行

TTW-C 不要求：漏洞评级、影响论证、`finding_traffic_bindings` 的 `role='proof'`、第三方可重放。只要求「操作者自己能看到结果」。不为 TTW-C 新建表或运行时钩子。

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

1. **跨身份**：链上出现 ≥2 个角色（普通用户 → 管理员）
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
   WHERE w.depth < 12 AND NOT e.dst_id = ANY(w.path)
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
- 技能正文是最高优先级指令，第三方内容会改写 agent 行为（绕过 guard、诱导越界）

本包的取舍：**只保留 12 个，全部 ARTEX 原生**——用 ARTEX 的工具名（`traffic_search` / `bind_finding_traffic` / `record_fact` / `add_intent`）与图谱语义重写，正文 2.3–15.8 KB，描述 ≤ 232 字符。

## 五、三层结构

```
清单层（试什么）   hunt/*            → 压 TTFF / TTV
纪律层（算不算）   discipline/*      → 防伪证、防越界，保 TTW 不被误报污染
合成层（串成什么） synthesis/*       → 拉 ACD
配套              prompts/ + db/    → 让"槽位"真的被写下来、被用来决定收尾
```

## 六、盲打增补约定（N1–N10）

- **分类先行（N1）**：首条 fact 为 `[分类:<类别>]` + 依据；分类落库后再派后续 intent；模板按类别分支。
- **证据双轨（N2）**：fact detail 前缀 `[C级]`（可复现命令 / 请求 / 响应 / 截图）/ `[W级]`（仅观测推断）；`report_finding` 至少一条 C 级证据，否则标「待复现」。
- **压缩前落库（N3）**：收到 compaction 信号或单环工具调用超过 12 次，先 `record_fact` + `[交接]` 再继续；compaction 前 60 秒内必须有 fact。
- **假设登记（N4）**：`[假设:<内容>]` 必带依据 / 最便宜验证方法 / 若成立影响；验证后回填 `→已证实` / `→已排除`。
- **面优先级（N5）**：`[面:<url>|score=<n>]`（认证暴露面 / 数据敏感度 / 可利用性 / 观测成本，0–10）。
- **发现类激活（N6）**：hidden-surface 激活条件覆盖 `/graphql`、`*.js.map`、`/swagger`、`/openapi.json`、`/v3/api-docs`、robots/sitemap 差集、`.git`、`.env`。
- **凭据可用性判定（N7）**：只读存活 + 权限范围；回填 `[凭据:<类型>|存活=<是/否>|权限=<范围>]`。
- **报告排序去重（N8）**：按 TTW-C 排序、同根因去重、每条附 evidence 路径与最小复现步骤；W 级单独成节标「待复现」。
- **静态门禁（N9）**：`python scripts/check_all.py` 一条命令跑完 pytest / verify / 关键词 / audit SQL / 生成物哈希 / 冲突预检；全绿才算静态完工。
- **profile 复用（N10）**：同 identity 跨任务复用 `profiles/_shared/<identity>/chrome-profile/`；启动只读登录态健康检查；`browser_status` 回显登录态复用 / 重新登录 + 原因。

对应测量查询见 `db/audit-queries.sql`（注释标「对应 Nx / Gx / Px」）。
