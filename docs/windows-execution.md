# Windows 执行层

本仓库的 hunt / recon 技能大多按 Linux 工具链写（`bash`、`rg`、`grep`、`dig`、`nmap`、`curl`）。
ARTEX 在 Windows 上运行时，Bash 工具的外层执行器是 **Windows PowerShell 5.1+**，不是 Git Bash；
直接照抄 Linux 命令会踩到引号、编码、路径、工具缺失四类雷。本文是统一的执行层参考，
配套技能 `skills/discipline/win-exec/SKILL.md` 与执行器 `scripts/win_exec.py`。

## 1. 为什么需要这一层

一次真实运行（2026-12-21，原版 ARTEX + 知识库，51 分钟）里，Bash 调用 526 次、报错 62 次，
典型错误：

- `At line:1 char:11` —— PowerShell 解析到未转义的引号 / `&` / `|`
- `The string is missing the terminator: '.` —— 单引号没闭合
- `ALERT: Please enter an email address` —— 命令被当成交互式 CLI 的输入
- `python : Traceback (most recent call last)` —— Python 脚本报错
- `GetFileAttributesEx ... The system cannot find the file specified` —— 路径错（多一层目录）
- `Set-Location ... does not exist` —— 目录不存在
- `dig` / `head` / `Select-String` 混用 —— 把 Unix 命令和 PowerShell cmdlet 写进同一条命令

这些不是模型能力问题，是执行层没有统一约定。本层把「选 shell → 改语法 → 定编码 → 落盘 → 自检」
固化成流程，并在提示词（planner / worker）与技能（`win-exec`）两侧同时生效。

## 2. 选 shell

| 场景 | 用什么 | 说明 |
| --- | --- | --- |
| 单条命令、Windows 原生工具 | PowerShell 5.1+ | 默认；先 `Get-Command` 确认工具存在 |
| 需要 POSIX 管道 / `grep` / `sed` / `awk` | Git Bash（`bash -lc`） | 仅当工具确实存在；路径用 `/c/...` |
| 多行、引号复杂、要跨平台 | Python（`python -X utf8`） | 最稳；先 `Write` 成 `.py` 再跑 |
| 需要 WSL | `wsl -e bash -lc` | 仅当 WSL 已装且目标在 WSL 内 |

**不要混写**：PowerShell 里不要用 `&&`、`/c/...`、`grep`；Git Bash 里不要用 `Get-ChildItem`。

## 3. 命令映射

| Linux | Windows PowerShell | 备注 |
| --- | --- | --- |
| `rg pattern` | `rg pattern`（若装了）或 `Select-String -Pattern pattern -Path ...` | 先 `Get-Command rg` |
| `grep` | `Select-String` | 不要直接 `grep` |
| `head -n 20` | `Get-Content -TotalCount 20` | |
| `tail -n 20` | `Get-Content -Tail 20` | |
| `cat` | `Get-Content` | |
| `ls` | `Get-ChildItem` | |
| `find . -name x` | `Get-ChildItem -Recurse -Filter x` | |
| `curl` | `curl.exe` | `curl` 是 `Invoke-WebRequest` 别名 |
| `dig` | `Resolve-DnsName` | |
| `nslookup` | `Resolve-DnsName` / `nslookup.exe` | |
| `nc -zv host port` | `Test-NetConnection host -Port port` | |
| `nmap` | `nmap.exe`（若装了） | 先 `Get-Command nmap` |
| `python3` | `python` / `py -3` | |
| `export X=1` | `$env:X = '1'` | 仅当前进程 |
| `cmd1 && cmd2` | `cmd1; if ($LASTEXITCODE -eq 0) { cmd2 }` | 不要 `&&` |
| `chmod +x` | 不需要 | Windows 无执行位 |
| `sed -i` | 用 Python 或 `(Get-Content) -replace` | 复杂替换用 Python |
| `xargs` | `ForEach-Object` | |
| `which x` | `Get-Command x` | |

## 4. 引号与多行

- 优先单引号：`'C:\path\file'`；单引号内 `$`、`\`、`"` 都不插值。
- 需要插值才用双引号；`$` 用反引号转义：`` `$ ``。
- 多行 / 含单引号：用 here-string：

  ```powershell
  $body = @'
  line with 'quotes' and $dollar
  '@
  ```

- 传给原生程序（`curl.exe`、`python`）的参数含 `&`、`|`、`;` 时，用单引号包住，或 `--%` 停止解析。
- 不要把多行 here-string 塞进一条 `bash -c`；先 `Write` 成 `.ps1` / `.py` 再执行。

## 5. 编码（中文 / UTF-8）

- 会话开头：`chcp 65001 > $null; [Console]::OutputEncoding = [Text.Encoding]::UTF8; $OutputEncoding = [Text.Encoding]::UTF8`
- Python：`$env:PYTHONIOENCODING='utf-8'; $env:PYTHONUTF8='1'; python -X utf8 script.py`
- 写文件：`Out-File -Encoding utf8`（不要用 `>`，默认 UTF-16）
- 读文件：`Get-Content -Encoding utf8`
- 输出重定向：`... *> out.txt` 后用 `Get-Content -Encoding utf8` 读

## 6. 路径

- 用 `C:\Users\...`；`Set-Location` 前先 `Test-Path`。
- 不要 `Set-Location` 到不存在的目录（会报 `does not exist`）。
- 路径含空格用引号；`Join-Path` 拼接。
- 不要写 `/c/...`（那是 Git Bash 的路径）。

## 7. 常见报错 → 修复

| 报错 | 原因 | 修复 |
| --- | --- | --- |
| `At line:1 char:11` | PowerShell 解析到未转义的引号 / `&` / `|` | 用单引号包住参数，或 `--%` |
| `The string is missing the terminator: '.` | 单引号没闭合 | 用 here-string `@'...'@` |
| `ALERT: Please enter an email address` | 命令被当成交互式 CLI 的输入 | 把 payload 用引号包住，或改用 `--data-binary` |
| `python : Traceback` | Python 脚本报错 | `python -X utf8`，先本地跑通 |
| `GetFileAttributesEx ... cannot find the file` | 路径错（多一层目录 / 反斜杠） | `Test-Path` / `Resolve-Path` 确认 |
| `Set-Location ... does not exist` | 目录不存在 | `Test-Path` 后再 `Set-Location` |
| `The term 'xxx' is not recognized` | 工具没装 / 用了 Unix 命令 | `Get-Command xxx`，换 Windows 等价命令 |
| `无法将“...”项识别为 cmdlet` | 同上 | 同上 |

## 8. 统一执行器

`scripts/win_exec.py`（stdlib only）把 UTF-8、超时、JSON 输出固定下来：

```powershell
python scripts/win_exec.py run -- "Get-ChildItem C:\path"          # 默认 powershell
python scripts/win_exec.py run --shell bash -- "rg -n foo ."
python scripts/win_exec.py map "grep -r foo ."
python scripts/win_exec.py check rg curl.exe python
```

输出：

```json
{
  "ok": true,
  "exit": 0,
  "shell": "pwsh",
  "command": "Get-ChildItem C:\\path",
  "stdout": "...",
  "stderr": ""
}
```

`run` 的 `--timeout` 默认 120 秒；超时返回 `ok=false, exit=-1`，不会把整轮拖死。

## 9. 自检清单

- [ ] 用的是 PowerShell 语法（不是 Bash）？
- [ ] 没有 `&&` / `/c/...` / `grep` / `sed`？
- [ ] 中文输出前设了 UTF-8？
- [ ] 复杂命令先落盘成 `.ps1` / `.py`？
- [ ] `Set-Location` 前 `Test-Path`？
- [ ] 原生程序用全名（`curl.exe`、`python`）？
