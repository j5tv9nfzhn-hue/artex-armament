# ARTEX 攻击型武装 · 技能目录

12 个技能，按「面 / 清单 / 纪律 / 合成」分组。仓库内按目录分组只为可读性；安装时全部**摊平**到 `<ARTEX>/skills/<name>/`，因为 ARTEX 只扫描一层子目录，且用目录名匹配可见性。

## 一、技能清单

| 组 | 技能 | 正文 | 描述 | 负责 | 一句话 |
| --- | --- | --- | --- | --- | --- |
| recon | `browser-ctl` | 16,178 | 232 | TTFF | 槽位守护进程 + patchright/CDP + curl_cffi，导航/交互/过盾/抓包/登录态复用（48 个 MCP 工具；同 identity profile 跨任务复用） |
| hunt | `idor-hunt` | 5,122 | 141 | TTV | 越权枚举：双账号协议、引用点矩阵、9 类绕过、证据成对绑定 |
| hunt | `hidden-surface` | 3,865 | 140 | TTV + 深度 | 前端隐藏但后端裸奔：四象限矩阵 + 前端字段提权路径；发现类激活条件（GraphQL / source map / Swagger / robots 差集） |
| hunt | `auth-bypass` | 2,794 | 116 | TTV | 401/403 后的路径与方法变体、头伪造、JWT 七弱点、会话类 |
| hunt | `business-logic` | 2,311 | 89 | TTV | 价格数量篡改、状态机跳步、并发双花、批量赋值 |
| discipline | `finding-gate` | 3,965 | 163 | 裁决 | 四问 + PASS/CHAIN-REQUIRED/DOWNGRADE/KILL，无证据不许报 |
| discipline | `proof-first` | 2,979 | 114 | TTV→TTP | 先命名成功条件、跟完 3xx、终态断言、三次法则 |
| discipline | `scope-check` | 3,022 | 125 | 边界 | 发前查范围、破坏性红绿灯、限量退避、脱敏 |
| discipline | `win-exec` | 3,980 | 156 | 执行 | Windows 执行层：Linux→PowerShell/Git Bash/Python 命令映射、引号/UTF-8/路径规则、常见报错修复 |
| hunt | `cred-hunt` | 4,032 | 99 | 高风险 | 服务端密钥与凭证泄露：sk-/AKIA/base_url、云凭证，含最小成本验证、只读可用性判定与计费影响证明 |
| synthesis | `chain-synth` | 3,992 | 117 | ACD | 槽位模型、缺口意图、交接段、假设/面评分/收敛信号、攻击路径输出 |
| synthesis | `weaponize` | 3,370 | 99 | TTP | 五件套：重放脚本 + 对照 + 影响量化 + 前置 + 修复 |

正文 2.3–15.8 KB，描述全部 ≤ 232 字符（上限 500）。**12 个全部可见时 listing 1,781 / 8,000 字符（22%）**，留 4 倍余量。

## 二、可见性矩阵（`agent_skill_visibility`）

| 技能 | planner | mainagent | worker | auto | pentest | reporter | retester |
| --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| api-recon（官方自带） | | | ✓ | ✓ | ✓ | | |
| browser-ctl | | | ✓ | ✓ | ✓ | | |
| idor-hunt | | | ✓ | ✓ | ✓ | | ✓ |
| hidden-surface | | ✓ | ✓ | ✓ | ✓ | | |
| auth-bypass | | ✓ | ✓ | ✓ | ✓ | | |
| business-logic | | ✓ | ✓ | ✓ | ✓ | | |
| cred-hunt | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| finding-gate | | ✓ | ✓ | ✓ | ✓ | | ✓ |
| proof-first | | | ✓ | ✓ | ✓ | | ✓ |
| scope-check | ✓ | ✓ | ✓ | ✓ | ✓ | | |
| win-exec | ✓ | ✓ | ✓ | ✓ | ✓ | | |
| chain-synth | ✓ | ✓ | ✓ | ✓ | ✓ | | |
| weaponize | | | ✓ | ✓ | ✓ | ✓ | ✓ |

设计依据：

- **planner** 拿 `scope-check`、`win-exec` 与 `chain-synth`——它要判收尾、给 Windows 命令定调，不需要漏洞清单
- **worker** 满血全开：官方 `api-recon` + `browser-ctl`、`idor-hunt`、`hidden-surface`、`auth-bypass`、`business-logic`、`cred-hunt`、`scope-check`、`win-exec`，以及 `finding-gate`、`proof-first`、`chain-synth`、`weaponize`；攻击面技能负责找面，四个闭环技能负责裁决、收口、串链和出重放证明。
- **pentest / auto** 拿清单层与执行层
- **retester** 拿「怎么证明成立/不成立」相关的 `finding-gate` + `proof-first` + `idor-hunt`，以及复核修复需要的 `weaponize`
- **reporter** 只拿 `weaponize`（它写报告，需要证明包结构）

## 三、与 MCP 的关系

`browser-ctl` 同时是技能和 MCP 服务器：

- 技能目录内是 Python 实现（`mcp_server.py`），暴露 48 个 `browser_*` 工具，调用前缀 `mcp__browser-ctl__`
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
skills/recon/browser-ctl/        →  <ARTEX>/skills/browser-ctl/（含 mcp_server.py、cmd/ 与测试等实现文件）
```

`scripts/artex_arm.py install` 负责摊平，并保留目标端已有文件（例如 `browser-ctl/config.json` 这种本地配置）。
