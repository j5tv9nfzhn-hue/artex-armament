# 安装与验证

## 前置

| 项 | 要求 | 说明 |
| --- | --- | --- |
| ARTEX | 0.3.x（Go 单二进制） | 技能目录为 `<ARTEX>/skills/`，提示词表为 `agent_prompts` |
| Python | 3.10+，带 PyYAML | 安装脚本与 browser-ctl 都用它 |
| psql | PostgreSQL 16 客户端 | `db` 子命令需要；找不到时用 `--psql` 指定 |
| Chrome | 本机已安装 | browser-ctl 驱动真实 Chrome，不下载内核（patchright 用 `channel=chrome`） |
| 数据库 | PostgreSQL 11+（推荐 16） | ARTEX 只支持 PG，不退回 SQLite |

## 三步安装

全部命令在 **Windows PowerShell 5.1+** 下执行。

```powershell
# ① 技能（摊平到 <ARTEX>/skills，保留目标端已有文件）
python scripts/artex_arm.py install --artex-dir "C:\path\to\ARTEX"

# ② browser-ctl 的 Python 依赖 + 本地配置
python -m pip install -r "C:\path\to\ARTEX\skills\browser-ctl\requirements.txt"
Copy-Item "C:\path\to\ARTEX\skills\browser-ctl\config.example.json" `
          "C:\path\to\ARTEX\skills\browser-ctl\config.json"
# 可选：patchright 找不到系统 Chrome 时补一次（channel=chrome 正常不需要）
python -m patchright install chrome

# ③ 数据库：提示词 v2 + 技能可见性 + MCP 注册
python scripts/artex_arm.py db --artex-dir "C:\path\to\ARTEX"
```

`db` 默认从 `<ARTEX>/config.json` 读数据库连接；没有该文件时显式给：

```powershell
python scripts/artex_arm.py db --artex-dir "C:\path\to\ARTEX" `
  --dsn "postgres://artex:pass@127.0.0.1:5432/artex?sslmode=disable" `
  --psql "C:\Program Files\PostgreSQL\16\bin\psql.exe"
```

想先看会做什么，加 `--dry-run`：`install` 只打印文件映射（仍会创建目标 `skills` 目录），`db` 会先写临时 SQL 再打印命令，不连库。

## 验证

```powershell
python scripts/artex_arm.py verify --artex-dir "C:\path\to\ARTEX"
```

输出会列出每个技能的描述长度、正文字符、`mcps` 声明，以及：

- `name` 与目录名是否一致（不一致会在 ARTEX 里静默失效）
- 全部技能可见时的 listing 占 8,000 字符预算的比例（本包为 22%）
- 目标目录已安装 / 未安装清单

静态门禁（N9）：`python scripts/check_all.py` 一条命令跑完 8 项检查：pytest → `artex_arm verify`（listing / 正文 / 区间）→ 文档数字核对（自动比对实测值）→ 矛盾扫描（跨文档数字/口径冲突）→ `check_prompt_keywords` → audit SQL 语法校验 → 生成物哈希对比 → 冲突预检；全绿才算静态完工，任一红不许宣布完工。加 `--log docs/check-all-report.txt` 可留存输出。

再启动一次 ARTEX，日志里应出现：

```
[config] skill 目录: ...\ARTEX\skills
[mcp] browser-ctl 发现 48 个工具并已缓存
```

## 槽位与引擎

`config.json` 的 `engine` 默认 `patchright`（打过补丁的 Playwright，`channel=chrome` 复用系统 Chrome，不下载内核）。浏览器不由 `mcp_server` 自己拉起，而是归**槽位守护进程**：

- **一槽位 = 一浏览器进程 = 一 profile = 一 IP**，槽位键 `(task, identity)`；
- profile 默认落 `<ARTEX>/skills/browser-ctl/profiles/_shared/<identity>/chrome-profile/`（同 identity 跨任务复用；`slot_profile_reuse=false` 时退回 `profiles/<task>/<identity>/chrome-profile/`），**等同凭据**（cookie / `cf_clearance` / 登录态），已在技能 `.gitignore` 内；
- 多个 `mcp_server` 子进程经本地 HTTP JSON-RPC（端口段 `47830 + 200`）共用同一浏览器，token 写在公告文件里，同槽位只允许一个守护进程；
- 首次调用才懒启动（`slot_start_s`，默认 25s），空闲 `slot_idle_s`（默认 900s）自动回收，profile 保留；
- 槽位留空时读 `ARTEX_TASK_ID` / `ARTEX_SLOT_IDENTITY`，再退回 `default` / `anon`；A/B 双账号对照用不同 identity。

`browser_status` 报 `engine_effective`、`capabilities` 与 `slot`（`mode` / `port` / `task` / `identity`）；`browser_slot {action:"list"}` 看已有槽位（含 `_shared` 跨任务 profile 与真实 `profile_dir`）。要换出口 IP 就换槽位，不要在会话中途换代理。


## 生效时机

- **技能**：每次 agent 运行时从磁盘读取，装完即生效，不必重启
- **可见性 / 提示词**：每次运行从数据库读取，同样不必重启
- 只有 MCP 服务器的注册表变更建议重启（避免与运行中的连接状态混淆）

## 卸载与回滚

```sql
-- 提示词回到内置 v1
UPDATE agents SET current_prompt_id = (
  SELECT id FROM agent_prompts WHERE agent_id = agents.id AND version = 1)
WHERE key IN ('planner','worker');

-- 移除技能可见性（保留技能文件时可随时再开）
DELETE FROM agent_skill_visibility
 WHERE skill_name IN ('finding-gate','proof-first','scope-check','win-exec','idor-hunt','hidden-surface',
                      'auth-bypass','business-logic','cred-hunt','chain-synth','weaponize',
                      'browser-ctl');

-- 注销 browser-ctl MCP
DELETE FROM agent_visibility WHERE resource_kind='mcp'
   AND resource_id IN (SELECT id FROM mcp_servers WHERE name='browser-ctl');
DELETE FROM mcp_servers WHERE name='browser-ctl';
```

技能文件本身直接删 `<ARTEX>/skills/<name>/` 即可，重启后不再加载。


## 常见问题

**`psql` 找不到** → `--psql "C:\Program Files\PostgreSQL\16\bin\psql.exe"`。

**路径含中文报 encoding 错** → 用 `scripts/artex_arm.py db`（它把 SQL 写成 UTF-8 文件再交给 psql）；手工执行时先 `$env:PGCLIENTENCODING = "UTF8"`，且不要把中文路径放在命令行参数里。PowerShell 字符串优先用单引号，双引号里的 `$` 会被插值。

**`browser-ctl/config.json` 被覆盖** → 不会：安装器默认跳过已存在的文件，只有 `--force` 才覆盖。

**技能装了但 agent 用不到** → 检查三件事：目录名与 front matter 的 `name` 一致、`agent_skill_visibility` 有对应行、技能总数没把 listing 挤爆（跑 `verify` 看预算）。

**改了提示词没生效** → 确认 `agents.current_prompt_id` 指向的是带 `armament` 标记的新版本：

```sql
SELECT a.key, p.version, p.note, a.current_prompt_id = p.id AS current
  FROM agents a JOIN agent_prompts p ON p.agent_id = a.id
 WHERE a.key IN ('planner','worker') ORDER BY a.key, p.version;
```
