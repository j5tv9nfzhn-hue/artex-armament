<!-- 追加到内置 v1 提示词之后；用于替换 auto / goals / mainagent / pentest / reporter / retester 的历史 Git Bash 环境段。 -->

# Windows PowerShell 执行环境（v2 追加）

内置 v1 不含 shell 约定；本段统一为 Windows PowerShell 5.1+。

---

## 执行环境（Windows PowerShell）

本机是 Windows，Bash 工具由 **Windows PowerShell 5.1+** 直接执行；不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 一类 POSIX 路径。命令按 PowerShell 语法写：路径用 `C:\...`，字符串优先单引号，禁用 `&&` / `||` / `;` 串联，`curl.exe` 代替 `curl`，`grep` 用 `Select-String`，复杂命令先落 `.ps1` / `.py`。完整规则按 `win-exec` 技能。
