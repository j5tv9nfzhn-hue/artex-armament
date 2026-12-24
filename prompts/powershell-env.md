<!-- 追加到内置 v1 提示词之后；用于替换 auto / goals / mainagent / pentest / reporter / retester 的历史 Git Bash 环境段。 -->

# Windows PowerShell 执行环境（v2 追加）

内置 v1 不含 shell 约定；本段统一为 Windows PowerShell 5.1+。

---

## 执行环境（Windows PowerShell）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。命令按 PowerShell 语法写：路径用 `C:\...`，字符串优先单引号，`curl.exe` 代替 `curl`，`grep` 用 `Select-String`。

硬规则：复杂命令先 Write 成 `.py`（首选）/ `.ps1` 再执行；写后先语法检查（`python -m py_compile` / PowerShell Parser）；UTF-8（`python -X utf8`、`Out-File -Encoding utf8`、禁止 `>` 写文本、`.ps1` 含中文带 BOM）；禁 `&&` / `||` / `;` 串联；`curl.exe` + `--data-binary @file`；`Select-String`；大输出落盘再读。每次 Bash 都是新的 PowerShell 进程：编码设置不跨调用；需要中文输出时在命令内联 `chcp 65001 | Out-Null; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Text.Encoding]::UTF8;`，或走 `.py`（`python -X utf8` + `sys.stdout.reconfigure(encoding='utf-8')`）/ `run.py run -- '...'`；禁止长内联 `python -X utf8 -c`、heredoc（`<<`）、`&&` / `||` / `;`、`>` 写文本。完整规则按 `win-exec` 技能。
