# 提示词加固：planner v2 / worker v2

技能只能约束"怎么写"，管不了"谁来收尾"。ARTEX 的多代理结构里，链条断在交接处：worker A 拿到了线索、跑完就结束，planner 在另一头看不到价值，于是按覆盖度收了尾。这一层必须改提示词。

改动方式：**在 `agent_prompts` 里追加新版本**，不动内置默认，指针切到新版本。`db/apply.sql` 幂等，重复执行不会生成 v3。

## 一、worker v2：让线索有结构地留下来

追加约 473 字符，两条规则：

```
1. record_fact 的 detail 开头用固定标签标注这条结论提供的"弹药"：
   [槽位:credential] 账号/密钥/连接串
   [槽位:identity]   可用身份、可篡改的角色字段
   [槽位:endpoint]   可访问的接口
   [槽位:data]       枚举出的 id、内部字段、内网地址
   [槽位:write]      能落库或能改他人数据的写入点
   [槽位:network]    可达内网段/端口

2. 收尾前写一条 [交接] fact：本环提供什么 / 下一环应做什么 / 还缺什么 / 不建议重复做什么
```

为什么是"标签"而不是"更好的总结"：总结是给人读的，标签是给**下游 agent 与 planner**读的。没有固定词汇，planner 无法在 `recent_facts` 里识别"这条事实是弹药"，也无法判断它有没有被消费。

## 二、planner v2：有未消费槽位就不许收尾

追加约 766 字符，四条规则：

1. **槽位读取**：`recent_facts` 里带 `[槽位:*]` 的事实是可复用弹药，不是普通结论。
2. **未消费槽位不得收尾**：`prove_goal` 之前核对是否存在「已记录但未被任何意图或发现消费」的槽位；存在且目标未达成 → 禁止以"覆盖度够了""已有中危"收尾，必须先派合成意图，`parent_ids` 指向产出该槽位的意图。
3. **交接段判定**：意图 `done` 但 yields 的事实既无实质结论也无交接段 → 视为信息不全，按 `blocked` 处理，先 `get_worker_output` 看实际进度再决定续派或换打法。
4. **深度判据**：跨身份（≥2 角色）/ 跨面（读→写或控制）/ 跨资产（跨端口/子域/内网），同一接口换参数不算；交付形态是"攻击路径 + 复现 + 影响 + 修复"。

## 三、版本与回滚

| agent | v1（内置） | v2（本包） | 合并后 |
| --- | --- | --- | --- |
| planner | 4,343 字符 | 766 字符（含分隔空行） | 5,109 字符 |
| worker | 1,155 字符 | 473 字符（含分隔空行） | 1,628 字符 |

- 追加段源文件：`prompts/planner-v2.md`、`prompts/worker-v2.md`
- 生成 SQL：`scripts/gen_apply_sql.py` → `db/apply.sql`
- 播种逻辑：ARTEX 的 `EnsurePrompt` 只在 `current_prompt_id IS NULL` 时补版本，所以 v2 不会被启动覆盖
- **回滚**：v1 行仍在 `agent_prompts` 表里，改指针即可——

```sql
UPDATE agents SET current_prompt_id = (
  SELECT id FROM agent_prompts WHERE agent_id = agents.id AND version = 1)
WHERE key IN ('planner','worker');
```

## 四、与技能的分工

| 层 | 载体 | 负责 | 失效表现 |
| --- | --- | --- | --- |
| 试什么 | 技能（hunt/*） | 枚举覆盖面 | 只试两三种就放弃 |
| 算不算 | 技能（discipline/*） | 证据与裁决 | 误报、假阳性、无证据的 finding |
| 串成什么 | 技能（synthesis/*）+ 提示词 v2 | 槽位与收尾 | 三条孤立 finding，合成率为 0 |

**只装技能不改提示词**：worker 不会写槽位标签，planner 也不会读——合成层等于空转。
**只改提示词不装技能**：有槽位但没有可试的清单，TTFF/TTV 不会改善。

两者必须一起上，这是"三层武装"的含义。

## 执行环境层（`db/env-gitbash.sql`）

ARTEX 原生按 Linux 设计，本机是 Windows：Bash 工具的外层执行器是 PowerShell，
`head` / `dig` / `$VAR` / `~/x` 会在 PowerShell 层就失败（实测 `head : 无法将 head 项识别为 cmdlet`、`At line:1 char:62`）。

这一层不进 prompts/*.md 的 v2 段，而是**给 8 个 agent 各自追加一段**并升版本：

- 规则：所有命令写成 `E:\Git\bin\bash.exe -lc '<命令>'`（绝对路径，不依赖 PATH）；路径用 POSIX；已装/未装工具清单；长脚本落盘再执行；
- 另写一条 `kind=shell` 的工具行（`git-bash`），它会被拼到 Bash 工具描述后面——即使 agent 没加载技能，也能看到这条约束；
- 生成器 `scripts/gen_env_sql.py`，源文件 `prompts/env-windows.md`，产物 `db/env-gitbash.sql`；
- `db/apply.sql` 的"指针指回"逻辑只在当前指针更旧时生效，避免把环境段挤掉（已修）。
