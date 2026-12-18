-- ARTEX 执行环境约束：Windows 下所有命令走 Git Bash（绝对路径）
-- 由 scripts/gen_env_sql.py 生成，请改 prompts/env-windows.md / 本脚本后重新生成。
-- 幂等：当前提示词结尾已是本段则跳过；否则剥掉旧段再追加，版本 +1。

BEGIN;

-- ① 每个 agent 追加/更新环境段
WITH cur AS (
  SELECT a.id AS agent_id,
         coalesce(max(p.version), 0) AS max_ver,
         (SELECT p2.template_text FROM agent_prompts p2 WHERE p2.id = a.current_prompt_id) AS cur_text
    FROM agents a
    LEFT JOIN agent_prompts p ON p.agent_id = a.id
   GROUP BY a.id, a.current_prompt_id
), shaped AS (
  SELECT agent_id,
         max_ver,
         cur_text,
         rtrim(split_part(cur_text, '## 执行环境（Windows + Git Bash，强制）', 1)) AS base_text
    FROM cur
   WHERE coalesce(cur_text, '') <> ''
), need AS (
  SELECT agent_id, max_ver, base_text
    FROM shaped
   WHERE right(cur_text, length($env$## 执行环境（Windows + Git Bash，强制）

本机是 Windows，Bash 工具的**外层执行器是 PowerShell**；ARTEX 进程的机器级 PATH 里只有 `E:\Git\cmd`（只有 git.exe），`bash.exe` 在 `E:\Git\bin`，所以不要指望裸写 `bash` 能被解析。

1. **每条命令都用绝对路径套 Git Bash**：`E:\Git\bin\bash.exe -lc '<命令>'`。外层只负责转发，引号内按 bash 语法写（`|`、`&&`、重定向都在引号内）。
2. **路径用 POSIX 形式**：`/c/Users/Administrator/...`、`/e/PostgreSQL/bin/psql.exe`、`/e/Python/python`。
3. **已装**：git curl sed awk grep find head tail uniq xargs tee unzip ssh openssl python node nslookup base64 md5sum sha256sum；**未装**：rg jq dig nmap gobuster ffuf sqlmap python3（搜索用 `grep -rn`，JSON 用 `python -c`，DNS 用 `nslookup`）。
4. **长脚本先落盘**：Write 写 `.sh`，再 `E:\Git\bin\bash.exe -lc 'bash /c/.../x.sh'`；不要把 heredoc 塞进一条命令。
5. **输出过大先落盘**（`> /c/.../out.txt 2>&1`），再用 `head -n` / `grep` 读；不要用 `Select-String` / `Get-Content`。
6. **自检**：`E:\Git\bin\bash.exe -lc 'uname -s'` 应回 `MINGW64_NT-...`；报 `无法将...识别为 cmdlet` 说明命令没套 Git Bash。$env$)) <> $env$## 执行环境（Windows + Git Bash，强制）

本机是 Windows，Bash 工具的**外层执行器是 PowerShell**；ARTEX 进程的机器级 PATH 里只有 `E:\Git\cmd`（只有 git.exe），`bash.exe` 在 `E:\Git\bin`，所以不要指望裸写 `bash` 能被解析。

1. **每条命令都用绝对路径套 Git Bash**：`E:\Git\bin\bash.exe -lc '<命令>'`。外层只负责转发，引号内按 bash 语法写（`|`、`&&`、重定向都在引号内）。
2. **路径用 POSIX 形式**：`/c/Users/Administrator/...`、`/e/PostgreSQL/bin/psql.exe`、`/e/Python/python`。
3. **已装**：git curl sed awk grep find head tail uniq xargs tee unzip ssh openssl python node nslookup base64 md5sum sha256sum；**未装**：rg jq dig nmap gobuster ffuf sqlmap python3（搜索用 `grep -rn`，JSON 用 `python -c`，DNS 用 `nslookup`）。
4. **长脚本先落盘**：Write 写 `.sh`，再 `E:\Git\bin\bash.exe -lc 'bash /c/.../x.sh'`；不要把 heredoc 塞进一条命令。
5. **输出过大先落盘**（`> /c/.../out.txt 2>&1`），再用 `head -n` / `grep` 读；不要用 `Select-String` / `Get-Content`。
6. **自检**：`E:\Git\bin\bash.exe -lc 'uname -s'` 应回 `MINGW64_NT-...`；报 `无法将...识别为 cmdlet` 说明命令没套 Git Bash。$env$
), ins AS (
  INSERT INTO agent_prompts (agent_id, version, template_text, note, updated_by)
  SELECT agent_id, max_ver + 1, base_text || E'\n\n' || $env$## 执行环境（Windows + Git Bash，强制）

本机是 Windows，Bash 工具的**外层执行器是 PowerShell**；ARTEX 进程的机器级 PATH 里只有 `E:\Git\cmd`（只有 git.exe），`bash.exe` 在 `E:\Git\bin`，所以不要指望裸写 `bash` 能被解析。

1. **每条命令都用绝对路径套 Git Bash**：`E:\Git\bin\bash.exe -lc '<命令>'`。外层只负责转发，引号内按 bash 语法写（`|`、`&&`、重定向都在引号内）。
2. **路径用 POSIX 形式**：`/c/Users/Administrator/...`、`/e/PostgreSQL/bin/psql.exe`、`/e/Python/python`。
3. **已装**：git curl sed awk grep find head tail uniq xargs tee unzip ssh openssl python node nslookup base64 md5sum sha256sum；**未装**：rg jq dig nmap gobuster ffuf sqlmap python3（搜索用 `grep -rn`，JSON 用 `python -c`，DNS 用 `nslookup`）。
4. **长脚本先落盘**：Write 写 `.sh`，再 `E:\Git\bin\bash.exe -lc 'bash /c/.../x.sh'`；不要把 heredoc 塞进一条命令。
5. **输出过大先落盘**（`> /c/.../out.txt 2>&1`），再用 `head -n` / `grep` 读；不要用 `Select-String` / `Get-Content`。
6. **自检**：`E:\Git\bin\bash.exe -lc 'uname -s'` 应回 `MINGW64_NT-...`；报 `无法将...识别为 cmdlet` 说明命令没套 Git Bash。$env$, '环境：Git Bash（Windows）', 'capy'
    FROM need
  RETURNING id, agent_id
)
UPDATE agents a
   SET current_prompt_id = ins.id, updated_at = now()
  FROM ins
 WHERE a.id = ins.agent_id;

-- ② shell 类型环境声明：会被拼到 Bash 工具描述后面
INSERT INTO tools (key, system, description, schema, agents, enabled, kind, exec, deferred)
VALUES ('git-bash', false, $hint$
Git Bash 5.3（安装于 E:\Git）。本机 Bash 工具的外层执行器是 PowerShell，所有命令必须套绝对路径的 Git Bash：E:\Git\bin\bash.exe -lc '<命令>'，例：E:\Git\bin\bash.exe -lc 'curl -sS https://t/api | head -n 20'；路径用 POSIX 形式（/c/Users/...、/e/PostgreSQL/bin/psql.exe）。已装：git curl sed awk grep find head tail uniq xargs tee unzip ssh openssl python node nslookup base64 md5sum sha256sum；未装：rg jq dig nmap gobuster ffuf sqlmap python3（搜索用 grep -rn，JSON 用 python -c，DNS 用 nslookup）。长脚本先 Write 落盘再 E:\Git\bin\bash.exe -lc 'bash /c/.../x.sh'。
$hint$, '{}'::jsonb, '["goals", "planner", "mainagent", "worker", "auto", "pentest", "reporter", "retester"]'::jsonb, true, 'shell', '{}'::jsonb, false)
ON CONFLICT (key) DO UPDATE
   SET description = EXCLUDED.description,
       agents = EXCLUDED.agents,
       enabled = true,
       kind = 'shell',
       updated_at = now();

COMMIT;

-- 校验：每个 agent 的当前提示词都该带标记
SELECT a.key,
       p.version,
       length(p.template_text) AS prompt_chars,
       right(p.template_text, 60) LIKE '%Git Bash%' AS tail_is_env_block
  FROM agents a
  LEFT JOIN agent_prompts p ON p.id = a.current_prompt_id
 ORDER BY a.id;
