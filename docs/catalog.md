# 技能目录

12 个技能，按「面 / 清单 / 纪律 / 合成 / 编排」分组。仓库内按目录分组只为可读性；安装时全部**摊平**到 `<ARTEX>/skills/<name>/`，因为 ARTEX 只扫描一层子目录，且用目录名匹配可见性。

## 一、技能清单

| 组 | 技能 | 正文 | 描述 | 负责 | 一句话 |
| --- | --- | --- | --- | --- | --- |
| orchestration | `auto-task-dispatch` | 10,878 | 213 | 决策 | 收到目标先侦察、先讨论，明确许可后才下发；把偏移与空转关进流程 |
| recon | `browser-ctl` | 7,919 | 223 | TTFF | 本机 Chrome + curl_cffi，导航/交互/过盾/抓包/登录态复用（44 个 MCP 工具） |
| hunt | `idor-hunt` | 4,760 | 141 | TTV | 越权枚举：双账号协议、引用点矩阵、9 类绕过、证据成对绑定 |
| hunt | `hidden-surface` | 3,191 | 140 | TTV + 深度 | 前端隐藏但后端裸奔：四象限矩阵 + 前端字段提权路径 |
| hunt | `auth-bypass` | 2,617 | 116 | TTV | 401/403 后的路径与方法变体、头伪造、JWT 七弱点、会话类 |
| hunt | `business-logic` | 2,194 | 89 | TTV | 价格数量篡改、状态机跳步、并发双花、批量赋值 |
| discipline | `finding-gate` | 3,558 | 163 | 裁决 | 四问 + PASS/CHAIN-REQUIRED/DOWNGRADE/KILL，无证据不许报 |
| discipline | `proof-first` | 2,804 | 114 | TTV→TTP | 先命名成功条件、跟完 3xx、终态断言、三次法则 |
| discipline | `scope-check` | 2,856 | 125 | 边界 | 发前查范围、破坏性红绿灯、限量退避、脱敏 |
| hunt | `cred-hunt` | 3,233 | 99 | 高风险 | 服务端密钥与凭证泄露：sk-/AKIA/base_url、云凭证，含最小成本验证与计费影响证明 |
| synthesis | `chain-synth` | 3,132 | 117 | ACD | 槽位模型、缺口意图、交接段、攻击路径输出 |
| synthesis | `weaponize` | 3,015 | 99 | TTP | 五件套：重放脚本 + 对照 + 影响量化 + 前置 + 修复 |

正文 2.2–10.8 KB，描述全部 ≤ 223 字符（上限 500）。**12 个全部可见时 listing 1,839 / 8,000 字符（22%）**，留 4 倍余量。

## 二、可见性矩阵（`agent_skill_visibility`）

| 技能 | planner | mainagent | worker | auto | pentest | reporter | retester |
| --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| auto-task-dispatch | | | | ✓ | | | |
| api-recon（官方自带） | | | ✓ | ✓ | ✓ | | |
| browser-ctl | | | ✓ | ✓ | ✓ | | |
| idor-hunt | | | ✓ | ✓ | ✓ | | ✓ |
| hidden-surface | | ✓ | ✓ | ✓ | ✓ | | |
| auth-bypass | | ✓ | ✓ | ✓ | ✓ | | |
| business-logic | | ✓ | ✓ | ✓ | ✓ | | |
| cred-hunt | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| finding-gate | | ✓ | | ✓ | ✓ | | ✓ |
| proof-first | | | | ✓ | ✓ | | ✓ |
| scope-check | ✓ | ✓ | ✓ | ✓ | ✓ | | |
| chain-synth | ✓ | ✓ | | ✓ | ✓ | | |
| weaponize | | | | ✓ | ✓ | ✓ | ✓ |

设计依据：

- **planner** 只拿 `scope-check` 与 `chain-synth`——它要判收尾，不需要漏洞清单
- **worker** 默认拿攻击面技能：官方 `api-recon` + `browser-ctl`、`idor-hunt`、`hidden-surface`、`auth-bypass`、`business-logic`、`cred-hunt`、`scope-check`；`finding-gate` / `proof-first` / `chain-synth` / `weaponize` / `auto-task-dispatch` 按需加载
- **pentest / auto** 拿清单层与执行层
- **retester** 只拿「怎么证明成立/不成立」相关的 `finding-gate` + `proof-first` + `idor-hunt`
- **reporter** 只拿 `weaponize`（它写报告，需要证明包结构）
- **retester** 除了裁决类，还拿 `weaponize`——复核修复时需要可重放的证明包

## 三、与 MCP 的关系

`browser-ctl` 同时是技能和 MCP 服务器：

- 技能目录内是 Python 实现（`mcp_server.py`），暴露 44 个 `browser_*` 工具，调用前缀 `mcp__browser-ctl__`
- 注册在 `mcp_servers`：`transport=stdio`、`command=python`、`args=["<ARTEX>/skills/browser-ctl/mcp_server.py"]`
- 技能 front matter 声明 `mcps: browser-ctl`，ARTEX 加载该技能时会解锁这些工具；同时 `agent_visibility` 让它们对 agent 直接可见（两条路都通，任一条生效即可）

MCP 的 agent 绑定独立于技能可见性，只给真正要浏览器的 5 个（技能本身只对 worker / auto / pentest 可见，mainagent / retester 直接拿工具）：

| agent | browser-ctl |
| --- | :-: |
| worker / auto / pentest / mainagent / retester | ✓ |
| planner | ✗（提示词明确禁止 planner 自行探测，给它浏览器工具等于放开越权探测） |
| goals / reporter | ✗（不需要） |

安装脚本会写入这 5 行，并删除其余 agent 上残留的 browser-ctl 绑定，保证重装后仍然收敛。

## 四、安装映射

```
skills/hunt/idor-hunt/SKILL.md   →  <ARTEX>/skills/idor-hunt/SKILL.md
skills/recon/browser-ctl/        →  <ARTEX>/skills/browser-ctl/（含 mcp_server.py 等 34 个文件）
```

`scripts/artex_arm.py install` 负责摊平，并保留目标端已有文件（例如 `browser-ctl/config.json` 这种本地配置）。
