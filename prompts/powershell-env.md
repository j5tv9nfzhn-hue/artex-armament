<!-- 追加到内置 v1 提示词之后；用于替换 auto / goals / mainagent / pentest / reporter / retester 的历史 Git Bash 环境段。 -->

# Windows PowerShell 执行环境（v2 追加）

内置 v1 不含 shell 约定；本段统一为 Windows PowerShell 5.1+。

---

## 执行环境（Windows PowerShell，强制）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。

1. **命令按 PowerShell 语法写**：路径用 `C:\Users\...`；字符串优先单引号，单引号内 `$`、反斜杠、双引号都不插值；需要插值才用双引号，并注意 `$` 展开与反引号转义。
2. **禁用 `&&` / `||` / `;` 串联**：一条命令只做一件事；多步逻辑落 `.ps1` / `.py`，用 `if ($LASTEXITCODE -eq 0)` 判断；管道与重定向可直接用。
3. **原生程序写全名**：`curl.exe`（`curl` 是 `Invoke-WebRequest` 别名）、`python` / `py -3`；找文本用 `Select-String`，不要 `grep` / `sed` / `awk`。
4. **复杂命令先落盘**：`Write` 写 `.ps1`（含中文用 UTF-8 BOM）或 `.py`，再 `powershell -NoProfile -ExecutionPolicy Bypass -File C:\...\x.ps1`；不要把多行 here-string 塞进一条命令。
5. **输出过大先落盘**：`> C:\...\out.txt 2>&1`，再用 `Get-Content -TotalCount` / `Select-String` 读。
6. **自检**：`$PSVersionTable.PSVersion` 应 ≥ 5.1；报 `无法将...识别为 cmdlet` 说明用了 Unix 命令或 Git Bash 写法。
