---
name: win-exec
description: Windows 执行层：把 Linux 命令映射到 PowerShell / Python，处理引号、UTF-8 编码、路径与常见报错。任何 shell 命令在 Windows 上执行前先读本技能，避免 At line:1 char / 字符串未闭合 / 找不到文件 / 中文乱码这类踩雷。
---

# Windows 执行层（先落文件，再语法检查，最后执行）

本机是 Windows。ARTEX 的 Bash 工具外层是 **Windows PowerShell 5.1+**，不是 Git Bash；
hunt / recon 技能里的 Linux 命令不能直接照抄。执行任何 shell 命令前，按本技能落文件、查语法、定编码。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 在 Windows 上执行任何 shell 命令之前（Bash 工具外层即 PowerShell）。
- 需要把 Linux 命令映射到 PowerShell / Python，或遇到引号、UTF-8、路径、`At line:1 char`、找不到文件、中文乱码、`&&` 报错、`ParserError`。
- 复杂命令（多行 / 管道 / 引号嵌套 / 循环 / JSON 解析 / HTTP 请求体 / 编码转换）。

## 硬规则（先做再跑）

1. **复杂命令一律先 Write 成文件**：首选 `.py`，其次 `.ps1`。超过一条简单命令、含 `|` / `;` / `&&` / 引号嵌套 / 多行 / 循环 / JSON 解析 / HTTP 请求体 / 编码转换 → 一律落文件；禁止塞进 Bash 内联命令。one-liner vs script 判据：含引号嵌套 / 分号 / 多行 / `-c` / 多步 → 落 `.py`。
2. **写文件后先语法检查再执行**：Python `python -m py_compile <file>`；PowerShell 用 `[System.Management.Automation.Language.Parser]::ParseFile('<path>',[ref]$null,[ref]$errs)` 检查 `$errs.Count`；语法不过不执行，先修。
3. **编码硬规则（每次 Bash 都是新的 PowerShell 进程）**：编码设置不跨调用——需要中文输出时在命令内联 `chcp 65001 | Out-Null; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Text.Encoding]::UTF8;`，或直接用 `.py`（`python -X utf8` + `sys.stdout.reconfigure(encoding='utf-8')`）或本技能目录的 `run.py run -- '...'`；PowerShell 5.1 的 `>` / `>>` 写 UTF-16LE → **禁止用 `>` 写文本**；用 `Out-File -Encoding utf8` / `Set-Content -Encoding utf8` / `[IO.File]::WriteAllText($p,$s,[Text.UTF8Encoding]::new($false))`；读文件 `Get-Content -Encoding utf8`；Python 写 `encoding='utf-8'`，读 PowerShell 写的文件用 `encoding='utf-8-sig'`；Python 一律 `python -X utf8`（并设 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`），脚本头 `sys.stdout.reconfigure(encoding='utf-8', errors='replace')`。
4. **`.ps1` 含中文必须带 UTF-8 BOM**：PowerShell 5.1 读无 BOM 的 `.ps1` 按系统 ANSI/GBK 解码 → 乱码 / 语法错；用 Python `encoding='utf-8-sig'` 写或 `Out-File -Encoding utf8`；首选 `.py`（Python 3 默认 UTF-8，无需 BOM）。
5. **禁止 `&&` / `||` / `;` 串联**（PowerShell 5.1 不支持 `&&`）；多步逻辑落 `.py` / `.ps1`，用 `if ($LASTEXITCODE -eq 0)` 或 Python `subprocess.run(..., check=True)`。
6. **禁止长内联 `python -X utf8 -c` / `python -c "..."`**（引号地狱）→ 超过一行 / 含引号嵌套 → 写 `.py` 文件；`python -c` 只用于无引号嵌套的一行。**禁止 heredoc（`<<`）**（PowerShell 不支持，用 Write 成 `.py` / `.ps1` 或 PowerShell here-string `@'...'@`）。**禁止 `>` 写文本**（用 `Out-File -Encoding utf8` 或 Python 写文件）。
7. **`curl` → `curl.exe`**；请求体写文件用 `--data-binary @body.json`（JSON 用 Python `json.dump` 生成，不要手拼引号）；输出用 `-o out.json -w "%{http_code}"` 而不是 `>`；`grep` / `sed` / `awk` / `head` / `tail` → `Select-String` / `Get-Content` 或 Python。
8. **执行方式**：`python -X utf8 C:\path\script.py`；`powershell -NoProfile -ExecutionPolicy Bypass -File C:\path\script.ps1`。
9. **大输出落盘再读**：`... *> out.txt` 或 `... | Out-File -Encoding utf8 out.txt`（或 Python 写文件），再 `Get-Content -Encoding utf8 -TotalCount 100` / `Select-String`。
10. **每条命令前写一行预期输出**；报错先归类（语法 / 编码 / 路径 / 引号 / 权限 / 网络），不要原样重试。
11. **批量执行（减少 LLM 往返）**：同质探测（多路径 / 多参数 / 多主机 / 多 payload / 多账号 / 多端点）写进一个 `.py` / `.ps1` 脚本一次跑完，结果落文件后一次读取/摘要；不要一条 `curl.exe` 一次 LLM 往返；每轮尽量推进一个完整验证步骤（探测 → 解析 → 落 fact）；批量脚本失败先看脚本输出定位，不要逐条重试。
12. **禁止二进制进上下文（防 NUL 400）**：图片（png/jpg/gif/webp/ico/bmp）/ 字体（woff/woff2/ttf/otf）/ PDF / 压缩包（zip/gz/br/7z/tar）/ wasm / exe·dll·so / sqlite·db / pyc / cer·der·p12 / docx·xlsx 等二进制文件与响应一律不要用 Read / Get-Content / type / curl 直接打印原文；用 Python 读字节后只输出文本摘要（大小、magic、strings、hex 前 16–64 字节、hash）。`curl.exe` 一律 `-o file` 落盘，不把响应体直接打印到 stdout；Content-Encoding 是 gzip/br/deflate 或 Content-Type 不是文本（text/*、json、javascript、xml、html、svg）时先解压/转文本再读，只对文本响应做 grep/Read；批量脚本输出前先判断响应类型，非文本只打印状态码/长度/类型/前 16 字节 hex，不打印 body。工具输出出现 NUL/乱码/二进制垃圾（`\x00`、`�`、不可读字节）立即停止，不重试同一调用（重试会得到同样的 400），写 fact 说明「该 URL/文件返回二进制，已改用文本提取」并换文本提取方式；上下文已被污染（连续 model_error 400 NUL）尽快 record_fact + `[交接]` 结束本 intent。

## 1. 选 shell（按优先级）

| 场景 | 用什么 | 说明 |
| --- | --- | --- |
| 单条命令、Windows 原生工具 | PowerShell 5.1+ | 默认；先 `Get-Command` 确认工具存在 |
| 需要 POSIX 工具（`grep` / `sed` / `awk`） | PowerShell 等价（`Select-String` / `Get-Content`）或 Python | 不要套 `bash.exe` / `git-bash.exe`，不要写 `/c/...` 路径 |
| 多行、引号复杂、要跨平台 | Python（`python -X utf8`） | 最稳；先 `Write` 成 `.py` 再跑，先 `py_compile` |
| 需要 WSL | `wsl -e bash -lc` | 仅当 WSL 已装且目标在 WSL 内 |

**不要混写**：PowerShell 里不要用 `&&` / `||` / `;` 串联、`/c/...`、`grep`；不要套 `bash.exe` / `git-bash.exe` 当外层 shell。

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

完整规则见上方硬规则第 3 条（每次 Bash 新进程内联 `chcp 65001` + `OutputEncoding`，或走 `.py` / `run.py`；`python -X utf8`，PowerShell 里 `$env:PYTHONIOENCODING='utf-8'; $env:PYTHONUTF8='1'`；写文件 `Out-File -Encoding utf8`，禁 `>`；读 `Get-Content -Encoding utf8`；大输出 `*> out.txt` 或 `| Out-File -Encoding utf8` 后读）。

## 5. 路径

- 用 `C:\Users\...`；`Set-Location` 前先 `Test-Path`。
- 不要 `Set-Location` 到不存在的目录（会报 `does not exist`）。
- 路径含空格用引号；`Join-Path` 拼接。
- 不要写 `/c/...`（POSIX 路径，PowerShell 不认）。

## 6. 常见报错 → 修复

| 报错 | 原因 | 修复 |
| --- | --- | --- |
| `At line:1 char:11` | PowerShell 解析到未转义的引号 / `&` / `|` | 用单引号包住参数，或 `--%` |
| `The string is missing the terminator: '.` | 单引号没闭合 | 用 here-string `@'...'@` |
| `ALERT: Please enter an email address` | 命令被当成交互式 CLI 的输入 | 把 payload 用引号包住，或改用 `--data-binary` |
| `The token '&&' is not a valid statement separator` | PowerShell 5.1 不支持 `&&` | 拆成多条命令，或落 `.py` / `.ps1` 用 `if ($LASTEXITCODE -eq 0)` |
| `Missing file specification after redirection operator` / `<<` 报错 | heredoc（`cat > file << 'EOF'`）在 PowerShell 不支持 | 用 Write 落 `.py` / `.ps1`，或 PowerShell here-string `@'...'@` |
| `python -X utf8 -c` 引号解析错 / `At line:1 char` | 长内联 `-c` 引号嵌套被 PowerShell 解析 | 超过一行 / 含引号嵌套 → 写 `.py` 文件再 `python -X utf8 script.py` |
| `ParserError` / `Unexpected token` / `Missing terminator` | 脚本语法错 | 先 `python -m py_compile` / PowerShell Parser 检查，修完再跑 |
| `UnicodeDecodeError: 'gbk' codec can't decode` | Python 按 GBK 读 UTF-8 文件 / 输出 | `python -X utf8`，读写显式 `encoding='utf-8'`（或 `utf-8-sig`） |
| `'utf-16'` 乱码 / 文件带 NUL 字节 | 用 `>` / `>>` 写了文本（UTF-16LE） | 不要用 `>` 写文本；改 `Out-File -Encoding utf8` 或 Python 写 UTF-8 |
| `ARTEX�` / `�λ�` 路径乱码 | 每次 Bash 是新 PowerShell 进程，编码设置不跨调用 | 命令内联 `chcp 65001 | Out-Null; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Text.Encoding]::UTF8;`，或走 `.py` / `run.py` |
| `TokenRouter: Prompt text cannot contain a NUL (U+0000)` / `openai: status 400` | 工具输出把二进制字节（NUL）带进了上下文 | 不重试同一调用（重试还是 400）；改用文本提取（Python 读字节只输出摘要），写 fact 说明「该 URL/文件返回二进制，已改用文本提取」，上下文已被污染尽快 record_fact + `[交接]` 收口 |
| `python : Traceback` | Python 脚本报错 | 先 `python -m py_compile`，`python -X utf8`，本地跑通再上目标 |
| `curl: (6) Could not resolve host` | 代理 / 网络不通或域名错 | 检查代理环境变量与 `Resolve-DnsName` |
| `Invoke-WebRequest` 卡住 | PowerShell 别名 `curl` 走了 IWR | 改用 `curl.exe`，请求体用 `--data-binary @body.json` |
| `GetFileAttributesEx ... cannot find the file` | 路径错（多一层目录 / 反斜杠） | `Test-Path` / `Resolve-Path` 确认 |
| `Set-Location ... does not exist` | 目录不存在 | `Test-Path` 后再 `Set-Location` |
| `The term 'xxx' is not recognized` | 工具没装 / 用了 Unix 命令 | `Get-Command xxx`，换 Windows 等价命令 |
| `无法将“...”项识别为 cmdlet` | 同上 | 同上 |

## 7. 统一执行器（本技能目录下的 run.py）

本技能目录下的 `run.py`（与 SKILL.md 同目录，路径见 invoked-skill 消息）：

```powershell
python -X utf8 <技能目录>\run.py run -- "Get-ChildItem C:\path"          # 默认 powershell
python -X utf8 <技能目录>\run.py map "grep -r foo ."
python -X utf8 <技能目录>\run.py check rg curl.exe python
```

`run` 统一 UTF-8、超时、JSON 输出（`ok/exit/stdout/stderr`），避免引号 / 编码踩雷。

## 8. 标准 `.py` 模板（短）

```python
# -*- coding: utf-8 -*-
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

data = {"ok": True, "note": "中文不转义"}
with open(r"C:\path\out.json", "w", encoding="utf-8") as fp:
    json.dump(data, fp, ensure_ascii=False, indent=2)
print(json.dumps(data, ensure_ascii=False))
```

## 9. 克隆/下载护栏（GitHub / 大仓库）

- **先查大小与文件清单**：GitHub API `GET /repos/{owner}/{repo}` 的 `size`（KB）、`GET /repos/{owner}/{repo}/git/trees/{branch}?recursive=1` 看文件清单；或 `git ls-remote` / raw 单文件。先判断值不值得下载，再决定是否克隆。
- **模型权重 / 二进制不下载、不扫描**：`.bin` / `.gguf` / `.safetensors` / `.onnx` / `.pt` / `.pth` / `.model` / `.mlmodelc` / `.h5` / `.pb` / `.ckpt` / `.tar` / `.zip` / `.7z` / `.iso` / `.dmg` / `.exe` 一律跳过；模型本体不是分析对象。
- **必须克隆时**：`GIT_LFS_SKIP_SMUDGE=1 git clone --filter=blob:none --depth 1 <repo>`（PowerShell 先 `$env:GIT_LFS_SKIP_SMUDGE='1'` 再 `git clone --filter=blob:none --depth 1 <repo>`）；只取需要的源码文件（raw / API）；大克隆用完删除，不留在任务目录。
- 克隆前先落 fact 记录仓库大小与取舍理由；克隆后清理并写 `[交接]`。

## 10. 自检清单

- [ ] 用的是 PowerShell 语法（不是 Bash）？
- [ ] 复杂命令先落盘成 `.py`（首选）/ `.ps1` 了吗？
- [ ] 写文件后先做语法检查了吗（`python -m py_compile` / PowerShell Parser）？
- [ ] 每次 Bash 新进程编码设了吗（命令内联 `chcp 65001` + `OutputEncoding`，或走 `.py` / `run.py`）？
- [ ] 编码设了吗（`python -X utf8`、`Out-File -Encoding utf8`、没有用 `>` 写文本）？
- [ ] `.ps1` 含中文带 UTF-8 BOM 了吗？
- [ ] 没有 `&&` / `||` / `;` 串联 / `/c/...` / `grep` / `sed`？
- [ ] 没有长内联 `python -X utf8 -c` / `python -c "..."` / heredoc（`<<`）/ `>` 写文本了吗？
- [ ] 克隆前查仓库大小与文件清单了吗？模型权重 / 二进制没下载吧？大克隆用完删了吗？
- [ ] `curl.exe` 用 `--data-binary @file`、大输出落盘再读了吗？
- [ ] 同质探测合并进一个脚本一次跑完了吗（不要一条 `curl.exe` 一次 LLM 往返）？
- [ ] 二进制/压缩响应只落盘不读原文；`curl.exe` 一律 `-o`；Read 只读文本文件？
- [ ] `Set-Location` 前 `Test-Path`？
- [ ] 原生程序用全名（`curl.exe`、`python`）？
