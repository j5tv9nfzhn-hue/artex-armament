---
name: web-search
description: 联网搜索与网页抓取：用户提到联网/搜索/查一下/上网/最新/新闻/资料/公开信息/网页内容/抓取时加载。多引擎免费检索（Bing/360/DuckDuckGo/Brave/Mojeek/Startpage/Ecosia/Yahoo/Baidu/Sogou/Qwant/Marginalia/Wikipedia/GitHub/SearXNG）+ 网页正文抓取（HTML→文本/标题/链接）+ 免费数据源（Wayback/crt.sh/urlscan/NVD/CVE.org/EPSS/KEV），按意图自动选源、交叉验证、失败降级。
---

# 联网搜索与网页抓取（免费多引擎 + 正文提取）

ARTEX 本体只带 DuckDuckGo 搜索；本技能补齐「免费、全面、可抓取」的联网能力：多引擎检索、网页正文/链接提取、历史快照、证书透明、URL 扫描与 CVE 公开数据源。所有入口免费匿名、无需 API key；脚本 `websearch.py` 只用 Python 标准库。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 用户话里出现：联网 / 搜索 / 搜一下 / 查一下 / 查资料 / 上网 / 最新 / 新闻 / 资料 / 公开信息 / 网页内容 / 抓取 / 打开这个链接 / 看看这个页面 / 帮我查查。
- 需要目标站以外的外部信息：CVE 详情、组件版本、厂商公告、泄露线索、公开面信息、历史快照、证书子域、URL 扫描记录。
- 用户给出 URL 要求「读一下 / 总结 / 提取 / 抓取」；或需要把网页正文转成文本再分析。
- 与 `cve-lookup` 搭配：InternetDB 返回 CVE 列表后，需要查 CVE 描述、CVSS、EPSS、KEV、PoC/利用线索。

## 边界（指针，不重复）

- `cve-lookup`：域名 / URL / IP / 网段 → 解析 IP → InternetDB 免费匿名接口读 `vulns`（CVE 列表）。本技能负责 CVE 详情、公开资料与利用线索检索，不重复 InternetDB 批量查询。
- `external-surface`：目标站自身的技术暴露面测绘（子域 / 端口 / TLS / 指纹 / 接管 / 泄露 / 边界设备）。本技能是通用联网检索与网页抓取，不替代目标测绘。
- `social-recon`：面向目标的人员 / 组织 / 供应链 OSINT 与维护方画像。本技能提供检索与抓取工具，OSINT 分析方法按 `social-recon`。
- `api-recon` / `hidden-surface`：目标站前端接口采集与隐藏接口验证；本技能抓到的页面/JS 线索交它们验证。
- `win-exec`：Windows 命令执行与「禁止二进制进上下文」规则；本技能脚本已内置二进制保护，但落盘/编码/调用方式仍按 `win-exec`。

## 1. 意图 → 动作（AI 自动判断，不等点名）

| 用户意图 / 信号 | 动作 |
| --- | --- |
| 「联网查一下 / 搜索 / 最新 / 新闻 / 资料」 | `websearch.py search --query "<关键词>"`，默认多引擎并发；中文内容优先看 Bing / 360 / Baidu / Sogou，英文技术内容看 Bing / DDG / Brave / Mojeek / Startpage |
| 「打开 / 读一下 / 总结这个网页」 | `websearch.py fetch --url "<URL>" --max-chars 8000`；需要链接再加 `--links 50` |
| 「这个站有哪些子域 / 历史页面 / 谁扫过」 | `crt --domain` / `wayback --url` / `urlscan --query` |
| 「这个 CVE 是什么 / 严重吗 / 有利用吗」 | `cve --cve CVE-xxxx-xxxxx`（CVE.org + EPSS + KEV，必要时 `--nvd`）；再用 `search --query "CVE-xxxx exploit PoC"` 查利用线索 |
| 「这个组件/版本有什么漏洞」 | 先 `search` 查版本与公告，再 `cve` / `nvd`；目标站自身资产测绘交 `external-surface` |
| 用户只给一个域名/URL 问「有什么漏洞」 | 先加载 `cve-lookup`（解析 IP → InternetDB → `vulns`），再回本技能查 CVE 详情与利用线索 |
| 需要多源交叉验证 | `search --engines all` 或指定多个引擎；合并结果按 URL 去重并保留 `sources` |

**自动调整原则**：先判断用户要的是「搜索结果 / 网页正文 / CVE 详情 / 历史快照 / 子域 / 扫描记录」中的哪一种，只跑对应子命令；结果不足或引擎失败时换引擎/换数据源，不原样重试同一失败调用；用户意图变化时立即切换子命令，不把上一轮结果当结论。

## 2. 搜索引擎矩阵（免费匿名）

| 引擎 | 入口 | 适用 / 备注 |
| --- | --- | --- |
| Bing | `https://www.bing.com/search?q=`（自动跳 cn.bing.com） | 中英文都稳，HTML 可直接解析；默认首选 |
| 360 搜索 | `https://www.so.com/s?q=` | 中文内容补充；结果带 `data-mdurl` 真实地址 |
| DuckDuckGo | `https://html.duckduckgo.com/html/?q=` / `lite.duckduckgo.com/lite/?q=` | 英文技术内容；部分网络会超时，失败自动跳过 |
| Brave Search | `https://search.brave.com/search?q=` | 英文独立索引；可能被挑战 |
| Mojeek | `https://www.mojeek.com/search?q=` | 独立索引；可能弹验证码 |
| Startpage | `https://www.startpage.com/sp/search?query=` | Google 结果代理；可能超时 |
| Ecosia | `https://www.ecosia.org/search?q=` | Bing 系结果；部分页面 JS 渲染 |
| Yahoo | `https://search.yahoo.com/search?p=` | Bing 系结果；可能 500 |
| Baidu | `https://www.baidu.com/s?wd=` | 中文内容；常出安全验证码，失败换 360/Bing |
| Sogou | `https://www.sogou.com/web?query=` | 中文内容；常出反爬验证码 |
| Qwant API | `https://api.qwant.com/v3/search/web?q=` | JSON 接口；部分网络超时 |
| Marginalia | `https://old-search.marginalia.nu/search?query=` | 小众/独立站点索引；有等待页 |
| Wikipedia API | `https://zh.wikipedia.org/w/api.php?action=query&list=search&srsearch=` | 百科/背景资料（JSON） |
| GitHub API | `https://api.github.com/search/repositories?q=` | 仓库/工具/源码线索（匿名 60 次/小时） |
| SearXNG | `https://searx.be/search?q=&format=json` | 公共实例，JSON 常被关闭；失败自动跳过 |

- 默认引擎集：`bing, so360, ddg, brave, mojeek, startpage, ecosia, yahoo, baidu, sogou, qwant, marginalia`；`--engines all` 含 wikipedia / github / searx；也可 `--engines bing,so360` 指定。
- 引擎可用性随网络/地区变化：脚本并发请求、逐引擎报告 `ok/error`，失败不影响其他引擎；**不要因为一个引擎失败就断言「搜不到」**，换引擎或换关键词再试。
- 结果去重按规范化 URL（去 utm 参数、去尾斜杠），同一 URL 合并 `sources`；摘要缺失时用其他引擎的 snippet 补齐。

## 3. 抓取能力（fetch / links）

- `fetch`：GET 页面 → 识别 Content-Type → 文本类解码（UTF-8 / GB18030，自动读 `<meta charset>`）→ HTML 去 script/style 转正文，提取 `title` / `description` / `text` / 可选 `links`。
- **二进制保护（防 NUL 400）**：Content-Type 非文本或前 512 字节含 NUL → 只返回 `status / content_type / bytes / hex16`，不打印 body；压缩响应（gzip/deflate）自动解压后再判断。
- `links`：提取页面所有 `http(s)` 链接（相对路径按 base 解析），去重，默认 80 条。
- 抓取失败（403 / 429 / 超时 / 验证码）：换镜像/换引擎缓存/换 Wayback 快照；需要真实浏览器渲染或过挑战时按 `patchright-cli`（仅挑战时用），不要为静态页开浏览器。
- 大页面用 `--out out\page.json` 落盘，再按需读取摘要，避免把整页塞进上下文。

## 4. 专用免费数据源

| 子命令 | 接口 | 用途 |
| --- | --- | --- |
| `wayback --url` | `web.archive.org/cdx/search/cdx` | 历史快照 / 旧接口 / 旧子域 / 已删除页面 |
| `crt --domain` | `crt.sh/?q=%.domain&output=json` | 证书透明子域枚举（含通配符展开） |
| `urlscan --query` | `urlscan.io/api/v1/search/` | 谁扫过该站、历史 URL / IP / 截图记录 |
| `nvd --cve` / `--keyword` | `services.nvd.nist.gov/rest/json/cves/2.0` | NVD 官方 CVE 描述 / CVSS / 引用（无 key 有速率限制） |
| `cve --cve` | CVE.org + EPSS + CISA KEV（+ 可选 NVD） | 单个 CVE 聚合：描述 / CVSS / EPSS / 是否在野利用 / 引用 |
| `kev --cve` / `--search` | CISA KEV JSON | 已知在野利用目录查询（按 CVE 或关键词） |

- `cve` 的 `--nvd` 会多打一次 NVD（无 key 约 5 次/30 秒），批量查多个 CVE 时优先用 EPSS + KEV + CVE.org，NVD 只对高价值 CVE 开。
- KEV JSON 约 2–3 MB，可用 `--kev-file` 复用已保存的文件（放 evidence 目录，不放临时目录）。

## 5. 工具脚本 `websearch.py`（stdlib only）

路径：本技能目录下的 `websearch.py`（`<ARTEX>/skills/web-search/websearch.py`，以 invoked-skill 消息里的 path 为准）。

```powershell
# 多引擎搜索（默认引擎集；--json 直接输出 JSON；--out 落盘）
python -X utf8 <技能目录>\websearch.py search --query "关键词" --limit 10
python -X utf8 <技能目录>\websearch.py search --query "关键词" --engines bing,so360,ddg --json --out out\search.json

# 抓取网页正文（--links 同时提取链接；--out 落盘）
python -X utf8 <技能目录>\websearch.py fetch --url "https://example.com" --max-chars 8000
python -X utf8 <技能目录>\websearch.py fetch --url "https://example.com" --links 50 --out out\page.json

# 专用源
python -X utf8 <技能目录>\websearch.py wayback --url "example.com" --limit 20
python -X utf8 <技能目录>\websearch.py crt --domain "example.com"
python -X utf8 <技能目录>\websearch.py urlscan --query "domain:example.com"
python -X utf8 <技能目录>\websearch.py nvd --cve CVE-2021-44228
python -X utf8 <技能目录>\websearch.py cve --cve CVE-2021-44228 --json
python -X utf8 <技能目录>\websearch.py kev --cve CVE-2021-44228
```

- 所有子命令支持 `--json` 与 `--out <file>`；`--out` 写 UTF-8 JSON，同时仍打印人类可读摘要。
- 脚本只读网络、不写临时文件；`--out` 路径放 evidence / 工作目录，不写系统临时目录。
- 输出里的 `error` 字段是单个引擎/数据源的失败原因，不代表整体失败；按其他源的结果继续。

## 6. 失败降级与反爬

| 现象 | 处理 |
| --- | --- |
| 某引擎超时 / 000 / 连接重置 | 跳过该引擎，换其他引擎（脚本已并发容错）；不要原样重试同一 URL |
| 200 但返回验证码 / 安全验证页 | 该引擎不可用，换引擎；不要循环刷 |
| 403 / 429 | 降低频率、换引擎/换源；429 按 `Retry-After` 等待 |
| 页面必须 JS 渲染 | 先看 Wayback / urlscan / 搜索引擎缓存；确需渲染按 `patchright-cli`（仅挑战时用） |
| 二进制 / 压缩响应 | 只记状态码 / 长度 / 类型 / 前 16 字节 hex；不读原文（防 NUL 400） |
| 中文乱码 | 脚本自动按 charset / GB18030 解码；仍乱码时用 `--out` 落盘后按 `win-exec` 用 Python 读字节转文本 |

## 7. 输出与落库

- 搜索/抓取结果写 fact 时带来源：`[C级] 来源=<URL> 标题=<...> 抓取时间=<...> 摘要=<...>`；公开信息本身不是 finding，实测到影响才按 `finding-gate` 三问报。
- 发现的子域 / 端口 / 端点线索打 `[槽位:endpoint]` / `[槽位:network]`，交 `external-surface` / `hidden-surface` 验证。
- 发现的 CVE 线索打 `[槽位:endpoint]` 或写 fact 交 `rce-hunt` / `inject-hunt` / `internal-service` 实测；未实测不报 finding。
- 引用外部资料时保留 URL 与抓取时间，便于复核；不要编造搜索结果或页面内容。

## 8. 与 `cve-lookup` 搭配（推荐组合）

1. 用户给域名 / URL / IP / 网段或问「这个站有什么漏洞」→ 先 `cve-lookup`：解析完整 IP → InternetDB → 读 `vulns`（CVE 列表）、`ports`、`hostnames`、`cpes`、`tags`。
2. 对 `vulns` 里的 CVE（按 EPSS / KEV / 端口相关性排序）→ 本技能 `cve --cve` 查描述 / CVSS / EPSS / KEV，再 `search --query "CVE-xxxx exploit PoC"` 查公开利用线索。
3. 需要目标站自身暴露面（子域 / 端口 / TLS / 指纹 / 泄露）→ 交 `external-surface`；需要实测利用 → 交 `rce-hunt` / `inject-hunt` / `internal-service`。
4. 用户只问「联网查资料」→ 只跑 `search` / `fetch`，不必触发 `cve-lookup`；用户只问「查 CVE」→ 以 `cve-lookup` 为主，本技能只做详情与利用线索补充。
