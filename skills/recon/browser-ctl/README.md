# browser-ctl — ARTEX 浏览器技能（本机 Chrome / DrissionPage + curl_cffi）

替换掉原来那套跑不起来的浏览器链路：

| | 上一代 | 现在 |
| --- | --- | --- |
| MCP | `npx` 起的 npm 包（stdio） | `python mcp_server.py`（stdio，自研） |
| 浏览器内核 | 需要先下载 chromium（**本机没有**，缓存目录 0.02 MB 空壳 → 连接报 `context canceled`） | DrissionPage 驱动**已装的 Chrome 158**，零下载 |
| 配套 CLI | 全局 npm 包（**模块缺失**，`MODULE_NOT_FOUND`） | 无外部 CLI；MCP 工具 + `cmd/probe.py` 自检 |
| 协议复放 | 无 | curl_cffi TLS 指纹降级 + storage_state 复用 |
| 留痕 | 依赖宿主往 MCP 启动参数里注入 `--proxy-server` | 引擎内建 CDP 抓包，另可配 `proxy` 接捕获代理 |

命名（2026-11-30 定稿）：技能目录 `skills\browser-ctl`，MCP 服务器名 `browser-ctl`，工具调用前缀 `mcp__browser-ctl__`。**不依赖任何 Node 包，也不再沿用上一代的名字。**

---

## 核心流程

```
config.example.json → config.json（.gitignore）
        ↓
mcp_server.py（stdio JSON-RPC）
        ├── engines/chrome.py    ← DrissionPage 动作实现体
        ├── engines/protocol.py  ← curl_cffi 协议复放
        ├── browser_session.py   ← Chrome 启停 / 线程本地 / 屏外守护 / 失败熔断
        ├── page_snapshot.py     ← DOM 快照 + ref 表
        ├── net_capture.py       ← 留痕缓存 + evidence 落盘
        ├── session_store.py     ← storage_state 导出/导入
        ├── protocol_http.py     ← 降级链与请求体
        └── connectivity.py      ← 启动前自检
```

## 功能

- 导航 / DOM 快照（带 ref）/ 点击 / 输入 / 下拉 / 按键 / 悬停 / 勾选 / 文件上传 / 元素拖拽 / 拖放文件
- JS 求值并序列化、`browser_html` / `browser_page_text` / `browser_find`
- **document-start 注入**（`browser_add_init_js`，即 CDP `Page.addScriptToEvaluateOnNewDocument`）：stub 登录 bootstrap、装 fetch/XHR hook、中和路由守卫
- CDP 网络留痕：清单 + 单条全量，敏感头自动脱敏，超限落 `evidence/`
- 多标签页、后退刷新、窗口尺寸、媒体仿真、console 回读、dialog 处理
- `storage_state` 导出/导入（cookies + localStorage + sessionStorage）
- 协议模式 HTTP：curl_cffi 指纹降级、复用会话、批量复放、回等价 curl.exe
- `browser_status` / `browser_connectivity` 自诊断（不再是干巴巴的 `context canceled`）
- `browser_turnstile`：CDP 穿透 **closed shadow DOM** 找 Turnstile iframe，识别 1x1 / `pointer-events:none` 隐藏态，只在可见时点击；`click` 自动激活 tab + 还原窗口，`click_native` 走 Windows 原生鼠标点击（真实 `screenX/screenY`）；返回 `grade=soft/interactive/hard`；不做自动 solver

共 **47 个工具**：25 个沿用上一代的名字（`browser_navigate` / `browser_click` / `browser_drag` …），22 个新增。全表见 [references/tools.md](references/tools.md)。

## 环境要求

- Windows + 本机 Chrome（或 Edge）；**不需要** Node / npx / npm
- Python 3.10+（命令 `python` 或 `py -3`；示例环境 3.13）
- 依赖见 `requirements.txt`：`DrissionPage==4.1.1.4`、`curl_cffi==0.17.0`、`psutil>=5.9.0`

## 安装

```powershell
python -m pip install -r requirements.txt
Copy-Item config.example.json config.json
python -m pytest tests -q
python cmd\probe.py
```

`cmd/probe.py`（或双击 `start-probe.cmd`）跑 9 步端到端自检：起 Chrome → 导航 → ref 交互 → JS → 留痕 → 截图 → storage_state → 协议请求 → document-start 注入。**全程不触外网**（用本地临时页 + Chrome 自身的 DevTools 端点）。全通过再接进 ARTEX。

Turnstile 通过率实测（只检测 token/页面就绪，**不提交表单、不创建账号**）：

```powershell
python cmd\turnstile_bench.py --url https://demo.turnstile.workers.dev/ --attempts 3 --mode cdp
python cmd\turnstile_bench.py --url https://accounts.example.test/sign-up --attempts 3 --mode native --persistent
```

`--mode cdp` 用 CDP 点击，`--mode native` 用 Windows 原生鼠标点击；`--persistent` 复用稳定 profile，默认每轮新临时 profile。整页 `cloudflare_interstitial` 不会被当成可点击 widget，`page_ready` 单独记录。

### 接管日常 Chrome：扩展桥（真实 profile、零依赖）

自启 Chrome 拿到的是干净 profile，过盾要靠现场点。要**真实 cookie / 登录态 / `cf_clearance`**，用扩展桥：扩展装在你自己那个 Chrome 里，通过本地 WebSocket 把 CDP 交给 ARTEX，浏览器**不开调试端口**，也不需要 Node / Playwright。

```powershell
# 1) 手动装一次：chrome://extensions → 开发者模式 → 加载已解压的扩展程序 → 选 extension/ 目录
# 2) 三类挑战实测（本地页 + 官方测试 key，不提交表单；浏览器没开会自动拉起）
python cmd\cf_bench.py --scenario interactive --attempts 3
python cmd\cf_bench.py --scenario visible     --attempts 3
python cmd\cf_bench.py --scenario invisible   --attempts 3
# 3) 整页挑战：给一个真的会出整页挑战的地址
python cmd\cf_bench.py --scenario fullpage --url https://<cf-protected-site>/ --attempts 3
# 4) CDP 点击过不去时再补真实鼠标（点完还原光标；窗口不在前台会拒点）
python cmd\cf_bench.py --scenario interactive --mode os
```

挑战流程**不新建、不切换标签页**：只操作当前活动页，后台 tab 上 CDP 点击同样有效（实测
`visibility=hidden` 也能出 token），所以不会打断控制台正在看的画面。

控制台要看画面但不想破坏过盾：用 `browser_live_view`（screencast → `http://127.0.0.1:<port>/live.mjpg`，
`<img>` 直接显示），点击用 `browser_click_at` 发视口坐标。观察面走 HTTP 帧、控制面走 MCP 工具，
攻击 tab 上始终只有一个调试器。为什么这样设计见 [docs/cdp-ownership.md](../../../docs/cdp-ownership.md)。

接进 MCP：`config.json` 里把 `"engine"` 设成 `"extension"`（或 `ARTEX_BROWSER_ENGINE=extension`），
47 个 `browser_*` 工具就全部走这条通道，`browser_status` 会报 `connected` / 扩展版本 / 当前标签页。
`browser_close` 只停桥，不关用户浏览器。

要点：读页面走 `chrome.scripting`（不 attach debugger），只有穿透 closed shadow DOM / 截图 / CDP 点击才 attach；**点击默认走 CDP**，不动鼠标也不抢前台，`--mode os` 才用 Windows `SendInput`（CDP 点击的 `screenX/screenY` 是已知指纹），点完还原光标、窗口不在前台则拒点。`interactive` 用官方 `3x00000000000000000000FF`（强制交互），`invisible` 用 `1x00000000000000000000BB`。设计与实测记录见 [docs/browser-bridge.md](../../../docs/browser-bridge.md)。

> 品牌版 Chrome 137+ 已移除 `--load-extension`，`--launch` 只对 Chrome for Testing / Chromium 有效；日常 Chrome 必须手动「加载已解压的扩展程序」。

## 配置

优先级：`DEFAULTS` < `config.example.json` < `config.json` < 环境变量。`_` 开头的键是注释。

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `connect_mode` | `auto` | `auto` = 调试端口在就 attach 外部有头 Chrome，否则自己启动；`attach` = 只连外部；`launch` = 老行为 |
| `debug_addr` | `127.0.0.1:9222` | attach 目标；由 `cmd/open_debug_chrome.py` 起的有头 Chrome 提供 |
| `engine` | `chrome` | `chrome` / `protocol` / `extension` / `hybrid`；`extension` = 接管日常 Chrome（见下） |
| `extension_ports` | `[47821,47822,47823,47824]` | 追加端口：这 4 个默认端口永远监听（扩展侧硬编码，读不到 config） |
| `extension_auto_launch` | `false` | 默认不拉浏览器：连不上就明确报「扩展未连接」；设 `true` 才用默认 profile 起 Chrome |
| `extension_wait_s` | `30` | 等扩展连上的秒数 |
| `focus_emulation` | `true` | 后台标签页也按「可见且聚焦」跑（`Emulation.setFocusEmulationEnabled` + `Page.setWebLifecycleState`），不激活标签 |
| `keep_awake` | `true` | 在受控标签页开 16px 保活 screencast 并逐帧 ack，让后台页 rAF 维持 ~50-60Hz |
| `element_wait_s` | `8` | `browser_type` / `browser_click` 等元素出现的秒数 |
| `challenge_settle_s` | `8` | 文档加载后最多再等几秒让 Clerk/Turnstile 异步挂载；认证页或已引用相关脚本时生效 |
| `challenge_wait_s` | `20` | 命中软性挑战时最多等多少秒自行通过；可见 Turnstile 立即返回 `needs_click` |
| `auto_show_on_challenge` | `true` | 命中挑战先把窗口还原到桌面（Turnstile 要真实出帧与点击） |
| `idle_close_s` | `600` | 浏览器空闲多少秒后自动回收；`0` = 关闭。自己启动的连进程一起收，attach 的只断开 |
| `chrome_path` | 空 | 留空自动找本机 Chrome/Edge |
| `local_port` | `0` | 0 = 每次挑空闲调试端口 |
| `unique_profile` | `true` | `true` 每次起独立临时 profile；`false` 复用 `profile_dir`（为空则用 `%TEMP%\artex-browser-chrome\persistent`），保留 cookie / `cf_clearance` / 登录态 |
| `headless` | `false` | true 走 `--headless=new` |
| `offscreen` | `true` | 有界面时把窗口挪到屏外 + 压底 + 降 IDLE 优先级 |
| `offscreen_minimize` / `offscreen_hide` | `false` | **别乱开**：最小化或隐藏会让 Chrome 停止出帧，截图直接超时 |
| `user_agent` | Chrome/158 UA | 无界面内核默认 UA 带 `HeadlessChrome`，必须覆写 |
| `proxy` | 空 | `http://127.0.0.1:7897` 之类；接 ARTEX 捕获代理就填它的地址 |
| `block_hosts` | Google 遥测 5 项 | 挡更新/遥测，避免污染留痕 |
| `snapshot_max_nodes` | `400` | 单次快照节点上限 |
| `body_limit` | `20000` | 回传给 LLM 的字符上限，超出落 `evidence/` |
| `capture_limit` | `200` | 每标签页留痕条数上限 |
| `capture_body_limit` | `1000000` | 单条留痕缓存完整 body/post 的字符上限，超出只留预览 |
| `capture_types` | `document,xhr,fetch,websocket` | 清单过滤器；**必须含 document**，空数组=不过滤 |
| `max_tabs` | `10` | 超过拒绝开新标签 |
| `start_fail_threshold` | `3` | 连续启动失败 N 次熔断 |

环境变量覆盖：`ARTEX_BROWSER_CONFIG` / `ARTEX_BROWSER_ENGINE` / `ARTEX_BROWSER_PROXY` / `ARTEX_BROWSER_PORT` / `ARTEX_BROWSER_CHROME_PATH` / `ARTEX_BROWSER_LOG_LEVEL`。

## 运行

接进 ARTEX（在 `mcp_servers` 中新增/更新一行）：

| 字段 | 值 |
| --- | --- |
| `name` | `browser-ctl` |
| `transport` | `stdio` |
| `command` | `python`（或 `py`） |
| `args` | `["<ARTEX_ROOT>/skills/browser-ctl/mcp_server.py"]` |
| `enabled` | `true` |

手动跑：`start-mcp.cmd`（可加 `--headless` / `--headed` / `--config=path` / `--proxy <url>`）。

### 先源站、后前端（注册/登录优先）

前端 CF 不是注册接口本身。先用 `browser_network_requests` 找页面真正调用的 API host，再用 `browser_http_request` 带上 `Origin` / `Referer` 直接打：CORS 只约束浏览器，`curl_cffi` 不受影响。API 返回 `captcha_missing_token` 说明验证码在服务端，前端盾只是外层；返回 HTML 挑战页才是 API 也被拦。注册路线至少探测邮箱+密码、邮箱验证码、OAuth、ticket/邀请、waitlist，不要只试一种。

Clerk 实例实测：`clerk.selgpt.app/v1/environment` 与 `POST /v1/client/sign_ups` 可直接到后端，绕过 `accounts.selgpt.app` 的整页 CF；但无 token 时返回 `captcha_missing_token`，所以不要把"直取 API"误当成"验证码不存在"。

**ARTEX 模型/接口不能识图**：判断挑战只用 `challenge.grade` / `cf_visible` / `token_present`、DOM 文本、HTTP 状态与 body；截图只作 evidence，不拿截图猜 checkbox 或滑块。

### 过 CF 盾：先起真实有头 Chrome，再 attach

```powershell
python cmd/open_debug_chrome.py                 # 127.0.0.1:9222 + 专用 profile（Chrome 136+ 必须带 --user-data-dir）
python cmd/open_debug_chrome.py --url https://target --port 9333 --proxy http://127.0.0.1:7897
```

在人手过一遍登录 / 盾之后，`connect_mode=auto` 会自动接上同一个窗口，登录态与 `cf_clearance` 都留在那个 profile 里。**整页 `cloudflare_interstitial`（`grade=hard`、无可见 widget）不是 Turnstile checkbox**：`browser_turnstile click` 不会推进挑战；应 `browser_show` 后人工过一次，配合 `unique_profile=false` 保留 `cf_clearance`，或先访问根域/登录页预热，或直取 API 源站。
导航返回里的 `challenge` / `render` 两块就是是否通过的判据；专用工具是 `browser_challenge`（wait/show）、`browser_turnstile`（detect/click/click_native/wait）与 `browser_show`。Clerk 的 `#clerk-captcha` 占位、closed shadow DOM 里的 1x1 Turnstile 都会被标成 `turnstile_widget` / `needs_trigger`，不再误判成“没有挑战”。`grade=interactive` 时必须 click，不会自动通过；`grade=hard` 先绕 API 或换外部 Chrome。
attach 模式下 `browser_close` / 进程退出**不会**关掉外部 Chrome（进程不归本技能管）。

## 输出文件

| 目录 | 内容 |
| --- | --- |
| `evidence/` | 超限时落盘的完整响应体 / HTML / JS 结果（含未脱敏原值，**等同凭据**） |
| `screenshots/` | 截图（引擎强制补 `.png`；DrissionPage 默认是 `.jpg`） |
| `storage_state/` | 导出的会话（cookies + storage，**等同凭据**） |
| 临时 `%TEMP%\artex-browser-chrome\*` | Chrome profile，`browser_close` 或进程退出时删除 |

三个输出目录都在 `.gitignore` 里。

## 稳定性

- 启动重试 4 次、退避递增，连续失败达 `start_fail_threshold` 熔断，避免 agent 反复重试堆满 chrome 进程
- 后台守护线程持续把浏览器进程降 IDLE 优先级、窗口压屏外
- `--disable-backgrounding-occluded-windows` 等三个反节流 flag：屏外窗口继续出帧，截图不卡
- 协议引擎按 `chrome142 → chrome → chrome136 → chrome133a → safari18_0 → edge101` 逐级降级（curl_cffi 0.17.0 逐个实测可用），结果里回 `downgraded_from`
- 大响应只回预览 + 文件路径，防上下文爆掉；留痕按标签页分桶，切页不串
- 退出时 `atexit` 关浏览器并删临时 profile

## 常见问题

**报 `浏览器启动失败` / `context canceled`**
先 `python cmd\probe.py`。九成是 Chrome 路径不对（改 `chrome_path`）或 `proxy` 指向了一个没在监听的端口（`connectivity` 会直接说"不可达"）。

**截图超时 `Page.captureScreenshot`**
窗口被最小化或隐藏就不出帧。确认 `offscreen_minimize` / `offscreen_hide` 是 `false`（默认即是）。

**`找不到元素 ref=N`**
每次导航/点击后 ref 表重建，旧 ref 失效。重新 `browser_snapshot` 再操作；确实要自己写选择器时支持 `css:` / `xpath:` / `id:` / `tag:` / `text:` 前缀。

**留痕是空的**
两因：一是 `capture_types` 漏了 `document`（默认已含）；二是抓包按标签页生效且要等下一次调用「抽干」。换标签后先 `browser_capture_start`。

**协议模式没有快照**
`engine=protocol/hybrid` 时不执行 JS，返回值里会写 `note`。需要渲染传 `{"engine":"chrome"}`。

**curl_cffi 报 `Impersonating chrome-131 is not supported`**
指纹名不带连字符版本号。0.17.0 实测可用：`chrome142 / chrome / chrome136 / chrome133a / chrome124 / safari18_0 / safari17_0 / safari15_5 / edge101 / tor145`；`chrome-131`、`firefox_133` 这类写法不存在。降级链写死在 `protocol_http.IMPERSONATE_CHAIN`。

**想复用登录态但 storage 没写进去**
localStorage 只在同源可写。`browser_storage_apply` 会先导航到导出时的 URL 再灌，跨源场景看返回的 `notes`。

## 目录结构

```text
skills/browser-ctl/
├── mcp_server.py          # 主程序：stdio JSON-RPC MCP，47 个工具
├── browser_session.py     # Chrome 启停 / 线程本地 / 屏外守护 / 失败熔断
├── page_snapshot.py       # DOM 快照 + ref 表
├── net_capture.py         # 留痕缓存 + evidence 落盘
├── session_store.py       # storage_state 导出/导入
├── protocol_http.py       # curl_cffi 客户端 + TLS 指纹降级
├── connectivity.py        # 启动前自检 (name, ok, detail)
├── config.py              # DEFAULTS + config.json + 环境变量
├── engines/
│   ├── __init__.py        # 引擎注册表（config.engine 选后端）
│   ├── common.py          # 共用工具：URL 校验 / 脱敏 / 截断 / 定位符归一
│   ├── chrome.py          # chrome 引擎实现体
│   └── protocol.py        # protocol 引擎实现体
├── cmd/probe.py           # 9 步端到端自检（离线）
├── cmd/turnstile_bench.py # Turnstile token/页面就绪通过率实测（不提交表单）
├── cmd/extension_bridge.py# 扩展桥 CLI：serve（等扩展）/ smoke（导航+取证）
├── cmd/cf_bench.py        # 三类挑战实测：interactive / visible / invisible / fullpage
├── engines/extension.py   # 扩展引擎（含 screencast 直播 LiveView）
├── ws_bridge.py           # 标准库 WebSocket 服务端（扩展桥传输层）
├── extension_client.py    # 扩展通道：probe / eval / 穿透 DOM / 截图 / 原生点击
├── extension/             # MV3 扩展（chrome.debugger 中继，手动「加载已解压」）
├── references/            # tools / refs-and-locator / storage-state / network-capture
├── tests/                 # 115 个纯逻辑单测，不触浏览器不触网
├── config.example.json
├── requirements.txt
├── conftest.py
├── start-mcp.cmd
├── start-probe.cmd
└── SKILL.md
```

## 回滚与改名说明

**上一代实现的备份已按要求删除**（原技能目录与 `mcp_servers` 原行都不再保留）。在 ARTEX 的 `mcp_servers` 中注册为：`name=browser-ctl`、`transport=stdio`、`command=python`、`args=["<ARTEX_ROOT>/skills/browser-ctl/mcp_server.py"]`、`enabled=true`。

要退回上一代：自行装回那个 npm 包，把 `command` 改回 `npx`、`args` 换成 `["<包名>", "--headless"]` 即可——本技能内不再保留其名称与文件。

改名已同步处理的部分：技能目录换成 `browser-ctl`；`mcp_servers.name` 与 `args` 路径同步更新；`agent_skill_visibility.skill_name`（8 行）与 `skill_usage`（20 行）一并改名，历史不丢；`mcp_tools_cache` 中该服务器的旧缓存已清空，ARTEX 首次连接会重新发现 47 个工具。
