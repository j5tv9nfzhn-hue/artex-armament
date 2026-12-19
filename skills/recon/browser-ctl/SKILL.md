---
name: browser-ctl
description: 浏览器操作与流量留痕技能（本机 Chrome + DrissionPage 驱动，协议复放走 curl_cffi）。需要在真实浏览器里点页面、过 Cloudflare/JS 渲染、抓 XHR/WebSocket、导出并复用登录态跑批量请求时使用。涉及 browser_navigate / browser_snapshot / browser_network_requests / browser_http_batch 等工具时按本技能流程操作。
mcps: browser-ctl
---

# 浏览器（本机 Chrome / DrissionPage + curl_cffi 协议复放）

本技能只描述**怎么用**。引擎实现、配置项、故障排查见同目录 [README.md](README.md)。

工具通过 MCP 服务器 `browser-ctl` 暴露，调用名前缀 `mcp__browser-ctl__`。全部动作跑在**同一个本机 Chrome 实例**上（不需要、也没有下载任何浏览器内核）。

---

## 边界（先读，违反即越界）

- 只在**已授权**目标上用。`block_hosts` 只是防止 Google 遥测污染留痕，**不是**授权范围控制——范围由任务的 `task_scope` / `company_scope` 决定。
- 每次会话结束调 `browser_close`：它会关掉 Chrome 并**删除临时 profile**，凭据不落盘（除你显式 `browser_storage_export`）。
- 返回给你的 cookie / Authorization / Set-Cookie 值都是**缩略或脱敏**的。需要原值时用 `browser_network_request index=N`，全量体落 `evidence/`，把**文件路径**写进 fact，不要把密钥抄进上下文。
- 截图/HTML/JS 结果超过 `body_limit` 会自动落盘并回预览 + 路径，不要反复重取同一份大响应。

---

## 标准循环（照这个顺序，别跳步）

```
1. browser_status / browser_connectivity      ← 出问题时第一步，别盲目重试
2. browser_navigate {url}                     ← 自动返回 DOM 快照（带 ref）+ 开始留痕
3. 读快照里的 [N] 序号 → browser_click / browser_type / browser_select_option
4. browser_network_requests                   ← 看页面真打了哪些接口
5. browser_network_request {index}            ← 取某条全量（超限自动落 evidence/）
6. browser_storage_export                     ← 登录成功后导出会话
7. browser_http_request / browser_http_batch  ← 带着会话跑批量，不再开浏览器
8. browser_close
```

**ref 是一切交互的入口。** 每次导航、点击、提交后 ref 表都会重建；旧 ref 报「找不到元素」就重新 `browser_snapshot`，不要自己猜 CSS 选择器。

---

## 引擎选择（关键，省一半时间）

| 场景 | 用什么 | 为什么 |
|---|---|---|
| 纯 API 探测、越权矩阵、参数枚举 | `browser_http_request` / `browser_http_batch` | curl_cffi 带 TLS 指纹降级（chrome142→chrome→chrome136→chrome133a→safari18_0→edge101），复用导出的 storage_state，快且不占浏览器 |
| 页面有 JS 渲染 / SPA | `browser_navigate`（chrome 引擎） | 需要真实渲染与执行 |
| 有 Cloudflare 盾 / 人机挑战 / 登录态要复用 | **先 attach 真实有头 Chrome**（见下一节） | 自动化自己拉起的内核最容易在这里被挡；外部启动 + CDP 接管是差别最大的那条路 |
| 不确定 | 把 `config.json` 的 `engine` 设 `hybrid` | 先协议，命中 403/429/503 或 CF 标记自动切内核，返回值里带 `fallback_reason` |

`browser_navigate` 支持单次覆盖：`{"engine": "protocol"}` 或 `{"engine": "chrome"}`。协议模式**不执行 JS，因此没有 DOM 快照**，返回值会给 `note` 说明——此时要读结构请改用 `browser_http_request` 的 body。

---

## 过 CF 盾 / 人机挑战（先走这条路，别在启动参数上打转）

实测结论：**瓶颈不在 flag，在"浏览器是谁启动的"**。自动化工具自己拉起的内核，即使 headless=false、屏外窗口、UA 覆盖，Turnstile 与 "Just a moment..." 照样过不去；换成"人先启动一个真实有头 Chrome，脚本事后用 CDP 接管"，同一环境常常直接就进了。

### 1) 启动带调试端口的真实 Chrome（一次）

```powershell
python cmd/open_debug_chrome.py                       # 127.0.0.1:9222 + 专用 profile
python cmd/open_debug_chrome.py --url https://target --port 9333
```

- Chrome 136 起 `--remote-debugging-port` 对**默认 profile** 直接失效，脚本固定带 `--user-data-dir`（默认 `%LOCALAPPDATA%\artex-debug-chrome`）；
- 这个 profile 里会留下你的登录态与 `cf_clearance`，**下次不用再登**；
- 窗口是可见的。第一次手工登录 / 过盾就在这里做，之后脚本接上同一个窗口。

### 2) 让技能接上去

`config.json`：

```json
{"connect_mode": "auto", "debug_addr": "127.0.0.1:9222", "challenge_wait_s": 20, "auto_show_on_challenge": true}
```

- `auto`：端口在就 attach，不在就回落到自己启动（默认值，最省事）；
- `attach`：只连外部 Chrome，连不上直接报错（明确要求"必须用我那个有登录态的窗口"时用）；
- `launch`：老行为，每次独立临时 profile。

### 3) 判断"过没过去"，别看感觉，看返回值

`browser_navigate` 现在固定返回两块：

```json
{"challenge": {"detected": true, "kind": "cloudflare_interstitial", "reasons": ["页面出现挑战文案：just a moment"]},
 "render":    {"ok": true, "visibility": "visible", "focused": true, "viewport": [1280, 645], "text_len": 12043}}
```

`kind` 取值：`none` / `cloudflare_interstitial`（整页挑战）/ `turnstile_widget`（页面上挂件，页面本身可用）/ `hidden_blank`（窗口不可见或没出帧）。

专用工具：

```json
{"name": "browser_challenge", "arguments": {"wait_s": 20, "show": true}}
{"name": "browser_show", "arguments": {}}
```

- `browser_show` 把窗口从屏外/最小化还原到桌面并置前——**Turnstile 需要真实出帧与点击**，屏外窗口点不中；
- `browser_challenge {wait_s}` 等挑战自行通过（托管挑战常见 5–20 秒），返回 `cleared` / `needs_human` / `timed_out`；
- `needs_human: true` 就该把窗口摆到桌面上，等人点一下，然后把这条写进 fact 交接给下一环，不要空转重试。

### 空闲回收（别让浏览器在后台挂着）

- 空闲超过 `idle_close_s`（默认 600 秒）自动回收：**自己启动的内核连进程一起收**，attach 的外部 Chrome **只断开连接、不杀进程**；
- 每次工具调用都会刷新活跃时间，所以任务在跑时不会误收；
- MCP 服务器退出（ARTEX 重启/崩溃）时也会兜底关掉自己启动的内核；
- 想立刻收：`browser_close`；想关掉自动回收：`idle_close_s: 0`。

### 4) 什么情况该换路

| 现象 | 处理 |
|---|---|
| `attach 失败：127.0.0.1:9222 上没有可用的调试端口` | 先跑 `cmd/open_debug_chrome.py`；或把 `connect_mode` 设回 `auto` |
| `kind=hidden_blank` | 先 `browser_show`，再看 `render.problems`；这类是渲染问题不是盾 |
| `kind=cloudflare_interstitial` 且 `wait_s` 到点没过 | 人工过一次（窗口就在桌面上），cf_clearance 进了 profile 后重试导航 |
| `kind=turnstile_widget` | 页面能用，组件只是挂在表单上；不要为了点它阻塞枚举，先抓接口面 |

---

## 常用调用样例

导航并看结构：
```json
{"name": "browser_navigate", "arguments": {"url": "https://target.test/login"}}
```

按 ref 填表并提交（`snapshot_after` 默认 true，会直接回新快照）：
```json
{"name": "browser_type", "arguments": {"ref": "3", "text": "admin@x.test", "submit": false}}
{"name": "browser_click", "arguments": {"ref": "6"}}
```

被遮挡/自绘控件点不动时走 JS 点击：
```json
{"name": "browser_click", "arguments": {"ref": "6", "element_is_tricky": true}}
```

只看接口面（先点几轮再收网）：
```json
{"name": "browser_network_requests", "arguments": {"keyword": "/api/", "status": 200}}
{"name": "browser_network_request", "arguments": {"index": 12}}
```

导出会话后批量复放（越权矩阵示例）：
```json
{"name": "browser_storage_export", "arguments": {"name": "target"}}
{"name": "browser_http_batch", "arguments": {"requests": [
  {"method": "GET", "url": "https://target.test/api/admin/users"},
  {"method": "GET", "url": "https://target.test/api/admin/users?role=superadmin"},
  {"method": "POST", "url": "https://target.test/api/internal/export", "json": {"scope": "all"}}
]}}
```
每条结果附等价 `curl.exe`，可直接交接给 PowerShell 侧工具。

其他：`browser_find {regex}` 在快照里定位；`browser_evaluate` 跑 JS 取值；`browser_html {as_text:true}` 读正文；`browser_set_headers` 加自定义头测 WAF；`browser_tabs {action:"new"}` 多标签并行；`browser_resize` 触发响应式；`browser_console_messages` 捞前端报错与泄露的调试信息。

---

## 常见坑（都是实测）

| 现象 | 原因 / 处置 |
|---|---|
| `找不到元素 ref=N` | 页面已跳转或重渲染，ref 表重建 → 重新 `browser_snapshot` |
| `截图超时 / Page.captureScreenshot` | 窗口被最小化或隐藏就不出帧。确认 `config.json` 的 `offscreen_minimize` / `offscreen_hide` 为 `false` |
| 导航回来是 `Just a moment...` / `Checking your browser` | 挑战页，不是站点崩了。看 `challenge.kind`；先 `browser_show` + `browser_challenge{wait_s:20}`，再考虑 attach 真实 Chrome |
| `render.problems` 里有 `document.visibilityState=hidden` | 窗口没出帧，任何挑战与懒加载都不会正常跑——先还原窗口 |
| `浏览器已连续启动失败 N 次，熔断中` | 达 `start_fail_threshold`。先 `browser_connectivity` 看 chrome/deps/proxy 哪项不合格 |
| 导航返回 `note: 协议模式未执行 JS` | 当前 `engine` 是 protocol/hybrid。需要渲染就显式传 `{"engine":"chrome"}` |
| 留痕为 0 条 | 抓包是按标签页的；换 tab 或导航后要 `browser_capture_start`，且留痕只在**下一次调用前**持续抽干 |
| 跑 `cmd/probe.py` 报路径/编码错误 | 先 `cd` 到技能目录，用默认 `python cmd/probe.py`；路径含中文时确认解释器与终端编码一致 |
| 想复用登录态却报错 | `browser_storage_apply` 需要先导航到同源（工具会自动做，但跨源 storage 会整批失败，看返回的 `notes`） |
| 上传文件没反应 | DrissionPage 的方式是**先声明路径再点触发元素**：`browser_file_upload {paths:[...], ref:"<按钮>"}`，ref 指向那个会弹文件框的按钮 |

---

## 与旧版的差异（如果你看到历史结论）

- 上一代那套「全局 npm 可执行文件 + npx 起的 MCP」已废弃，不再依赖任何 Node 包。凡是历史 fact/报告里写旧 CLI 命令的，对应到本技能的 MCP 工具。
- 工具名（`browser_navigate` / `browser_drag` / `browser_run_code_unsafe` …）保持与上一代一致；但 MCP 服务器已改名 **`browser-ctl`**，完整调用前缀随之变为 `mcp__browser-ctl__`，旧的工具缓存已清空由 ARTEX 重连时重建。
- 新增 19 个：`browser_status`、`browser_connectivity`、`browser_open_browser`、`browser_restart`、`browser_refresh`、`browser_html`、`browser_page_text`、`browser_check`、`browser_cookies`、`browser_set_headers`、`browser_capture_start`、`browser_capture_clear`、`browser_storage_export`、`browser_storage_apply`、`browser_add_init_js`、`browser_http_request`、`browser_http_batch`、`browser_challenge`、`browser_show`。
- `browser_drop` 现在真的支持**向元素拖放本机文件/文本**（`actions.drag_in`）；`browser_drag` 负责元素→元素。
- `browser_add_init_js` = CDP `Page.addScriptToEvaluateOnNewDocument`，是旧 `preload.js` 的等价注入时机。

按需细看：
- 工具全表与参数 → [references/tools.md](references/tools.md)
- ref 与定位符规则 → [references/refs-and-locator.md](references/refs-and-locator.md)
- 会话复用与 storage_state → [references/storage-state.md](references/storage-state.md)
- 留痕与证据落盘 → [references/network-capture.md](references/network-capture.md)
