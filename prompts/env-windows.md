<!-- 追加到每个 agent 当前提示词之后；由 scripts/gen_env_sql.py 生成 SQL 写入 agent_prompts 新版本。 -->

# 执行环境追加段（Windows + Git Bash）

## 执行环境（Windows + Git Bash，强制）

本机是 Windows，Bash 工具的**外层执行器是 PowerShell**；ARTEX 进程的机器级 PATH 里只有 `E:\Git\cmd`（只有 git.exe），`bash.exe` 在 `E:\Git\bin`，所以不要指望裸写 `bash` 能被解析。

1. **每条命令都用绝对路径套 Git Bash**：`E:\Git\bin\bash.exe -lc '<命令>'`。外层只负责转发，引号内按 bash 语法写（`|`、`&&`、重定向都在引号内）。
2. **路径用 POSIX 形式**：`/c/Users/Administrator/...`、`/e/PostgreSQL/bin/psql.exe`、`/e/Python/python`。
3. **已装**：git curl sed awk grep find head tail uniq xargs tee unzip ssh openssl python node nslookup base64 md5sum sha256sum；**未装**：rg jq dig nmap gobuster ffuf sqlmap python3（搜索用 `grep -rn`，JSON 用 `python -c`，DNS 用 `nslookup`）。
4. **长脚本先落盘**：Write 写 `.sh`，再 `E:\Git\bin\bash.exe -lc 'bash /c/.../x.sh'`；不要把 heredoc 塞进一条命令。
5. **输出过大先落盘**（`> /c/.../out.txt 2>&1`），再用 `head -n` / `grep` 读；不要用 `Select-String` / `Get-Content`。
6. **自检**：`E:\Git\bin\bash.exe -lc 'uname -s'` 应回 `MINGW64_NT-...`；报 `无法将...识别为 cmdlet` 说明命令没套 Git Bash。
