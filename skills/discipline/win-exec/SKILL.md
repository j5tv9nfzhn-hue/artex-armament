---
name: win-exec
description: Windows 执行层：把 Linux 命令映射到 PowerShell / Git Bash / Python，处理引号、UTF-8 编码、路径与常见报错。任何 shell 命令在 Windows 上执行前先读本技能，避免 At line:1 char / 字符串未闭合 / 找不到文件 / 中文乱码这类踩雷。
---

# Windows 执行层（先选 shell，再改语法）

本机是 Windows。ARTEX 的 Bash 工具外层是 **Windows PowerShell 5.1+**，不是 Git Bash；
hunt / recon 技能里的 Linux 命令不能直接照抄。执行任何 shell 命令前，按本技能选 shell、改语法、定编码。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 在 Windows 上执行任何 shell 命令之前（Bash 工具外层即 PowerShell）。
- 需要把 Linux 命令映射到 PowerShell / Git Bash / Python，或遇到引号、UTF-8、路径、`At line:1 char`、找不到文件、中文乱码报错。

## 1. 选 shell（按优先级）

| 场景 | 用什么 | 说明 |
| --- | --- | --- |
| 单条命令、Windows 原生工具 | PowerShell 5.1+ | 默认；先 `Get-Command` 确认工具存在 |
| 需要 POSIX 管道 / `grep` / `sed` / `awk` | Git Bash（`bash -lc`） | 仅当工具确实存在；路径用 `/c/...` |
| 多行、引号复杂、要跨平台 | Python（`python -X utf8`） | 最稳；先 `Write` 成 `.py` 再跑 |
| 需要 WSL | `wsl -e bash -lc` | 仅当 WSL 已装且目标在 WSL 内 |

**不要混写**：PowerShell 里不要用 `&&` / `||` / `;` 串联、`/c/...`、`grep`；Git Bash 里不要用 `Get-ChildItem`。

## 2. 命令映射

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
| `cmd1 && cmd2` | 拆成两条命令，或落 `.ps1` / `.py` 用 `if ($LASTEXITCODE -eq 0)` 判断 | 禁用 `&&` / `||` / `;` 串联 |
| `chmod +x` | 不需要 | Windows 无执行位 |
| `sed -i` | 用 Python 或 `(Get-Content) -replace` | 复杂替换用 Python |
| `xargs` | `ForEach-Object` | |
| `which x` | `Get-Command x` | |

## 3. 引号与多行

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

## 4. 编码（中文 / UTF-8）

- 会话开头：`chcp 65001 > $null; [Console]::OutputEncoding = [Text.Encoding]::UTF8; $OutputEncoding = [Text.Encoding]::UTF8`
- Python：`$env:PYTHONIOENCODING='utf-8'; $env:PYTHONUTF8='1'; python -X utf8 script.py`
- 写文件：`Out-File -Encoding utf8`（不要用 `>`，默认 UTF-16）
- 读文件：`Get-Content -Encoding utf8`
- 输出重定向：`... *> out.txt` 后用 `Get-Content -Encoding utf8` 读

## 5. 路径

- 用 `C:\Users\...`；`Set-Location` 前先 `Test-Path`。
- 不要 `Set-Location` 到不存在的目录（会报 `does not exist`）。
- 路径含空格用引号；`Join-Path` 拼接。
- 不要写 `/c/...`（那是 Git Bash 的路径）。

## 6. 常见报错 → 修复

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

## 7. 统一执行器（推荐）

```powershell
python scripts/win_exec.py run -- "Get-ChildItem C:\path"          # 默认 powershell
python scripts/win_exec.py run --shell bash -- "rg -n foo ."
python scripts/win_exec.py map "grep -r foo ."
python scripts/win_exec.py check rg curl.exe python
```

`run` 统一 UTF-8、超时、JSON 输出（`ok/exit/stdout/stderr`），避免引号 / 编码踩雷。

## 8. 自检清单

- [ ] 用的是 PowerShell 语法（不是 Bash）？
- [ ] 没有 `&&` / `||` / `;` 串联 / `/c/...` / `grep` / `sed`？
- [ ] 中文输出前设了 UTF-8？
- [ ] 复杂命令先落盘成 `.ps1` / `.py`？
- [ ] `Set-Location` 前 `Test-Path`？
- [ ] 原生程序用全名（`curl.exe`、`python`）？
