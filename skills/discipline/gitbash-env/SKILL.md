---
name: gitbash-env
description: 本机（Windows）命令执行环境：外层是 PowerShell，所有命令必须用绝对路径的 Git Bash（E:\Git\bin\bash.exe -lc）执行；含可用/未装工具清单与常见报错对照。
---

# Git Bash 执行环境（Windows 本机）

## 为什么需要这个技能

ARTEX 原生的执行器假设 Linux（`/bin/bash` + coreutils）。本机是 Windows，Bash 工具的**外层执行器是 PowerShell**，模型若按 Linux 习惯直接写 `head` / `dig` / `$VAR` / `~/x`，会在 PowerShell 层直接失败，而不是命令本身失败。实测报错长这样：

- `head : 无法将 head 项识别为 cmdlet`（PowerShell 把 `head` 当 cmdlet）
- `At line:1 char:62`（引号/变量被 PowerShell 解析掉）
- `Set-Location: 找不到路径`（`~/` 被 PowerShell 展开到了别处）

## 唯一正确写法

```
E:\Git\bin\bash.exe -lc '<你要执行的 bash 命令>'
```

- 用**绝对路径**而不是裸 `bash`：ARTEX 进程的机器级 PATH 只有 `E:\Git\cmd`（只有 git.exe），`bash.exe` 在 `E:\Git\bin` 与 `E:\Git\usr\bin`，后台进程里裸写 `bash` 可能 command not found；
- 多命令、管道、重定向都写在引号内：`E:\Git\bin\bash.exe -lc 'curl -sS https://t/api | head -n 20'`；
- 需要嵌套单引号时用 `'\''`，或先把逻辑写成 `.sh` 文件再执行。

## 路径

| 用途 | 写法 |
|---|---|
| 盘符路径 | `/c/Users/Administrator/...`、`/e/PostgreSQL/bin/psql.exe` |
| Python | `/e/Python/python`（`python3` 不存在） |
| Git | `/e/Git/bin/bash.exe`、`/e/Git/cmd/git.exe` |
| 给 Windows 程序自身传参 | 可以用 `E:\...`，但要在引号内原样交给它 |

## 工具清单（本机实测）

**已装**：`git curl sed awk grep find sort uniq xargs head tail tee unzip ssh openssl python node nslookup base64 md5sum sha256sum`

**未装**：`rg jq dig nmap gobuster ffuf sqlmap python3`

| 想做 | 替代写法 |
|---|---|
| 全文搜索 | `grep -rn 'pat' /path` |
| JSON 解析 | `python -c 'import json,sys;print(json.load(sys.stdin)["k"])'` |
| DNS | `nslookup host`（或 `Resolve-DnsName`，但要走 PowerShell 才可用） |
| HTTP 调试 | `curl -sS -i 'https://target/api'` |
| 哈希 | `sha256sum file` |
| 端口探测 | `E:\Git\bin\bash.exe -lc 'for p in 22 80 443; do (echo >/dev/tcp/1.2.3.4/$p) 2>/dev/null && echo $p open; done'` |

## 长命令怎么办

1. 用 Write 把脚本写到 `~/.capy/work/xxx.sh`（实际路径 `/c/Users/<user>/.capy/work/xxx.sh`）；
2. 执行 `E:\Git\bin\bash.exe -lc 'bash /c/Users/<user>/.capy/work/xxx.sh'`；
3. 输出很大就 `> out.txt 2>&1` 落盘，再用 `head -n 40` / `grep` 读关键行。

## 自检顺序

1. `E:\Git\bin\bash.exe -lc 'uname -s'` 应回 `MINGW64_NT-...`——确认走的是 Git Bash；
2. `E:\Git\bin\bash.exe -lc 'command -v <tool>'` 确认工具在，不在就换替代方案；
3. 出错时先区分"PowerShell 层报错"（cmdlet / At line / Set-Location）与"命令自身报错"，前者说明没套 Git Bash。
