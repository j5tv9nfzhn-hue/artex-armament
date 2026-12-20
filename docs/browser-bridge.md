# 浏览器接管：扩展桥（无调试端口、零依赖、真实 profile）

> 目标：让 ARTEX 直接接管**用户日常那个 Chrome**，用真实 cookie 与登录态过 Cloudflare 挑战，
> 既不依赖特定版本浏览器，也不引入 Node / Playwright / aiohttp 之类额外依赖。

## 一、为什么是这条路线

三条常见路线在本机的实际结论（2026-12-20，Chrome 159.0.8154.112）：

| 路线 | 依赖 | 能不能用真实 profile | 结论 |
| --- | --- | --- | --- |
| `--remote-debugging-port` + Playwright/Puppeteer | 需 Node/Playwright，且要指定浏览器内核 | 要复制 profile 或导出 cookie，迁移麻烦 | 调试端口本身是可识别信号；profile 复制易坏 |
| 品牌版 Chrome `--load-extension` | 无 | 可以 | **已死**：Chrome 137 起移除，142 起 `--disable-features=DisableLoadExtensionCommandLineSwitch` 也失效 |
| **MV3 扩展 + `chrome.debugger` + 本地 WebSocket 桥** | 只用 Python 标准库 | **就是真实 profile** | 本仓库采用 |

关键事实：

1. 扩展用 `chrome.debugger` 自己发 CDP，浏览器**不需要**开调试端口——少一个可被指纹识别的面。
2. 扩展装在用户日常 Chrome 里，cookie、登录态、`cf_clearance` 天生是真的，**不需要导出、迁移、落库**。
3. 只要 Chromium ≥ 125，装法都一样；换机器只需要重新「加载已解压的扩展程序」。

## 二、架构

```mermaid
flowchart LR
  A[ARTEX / cmd] -->|stdio 或函数调用| B[extension_client.py<br/>ExtensionChannel]
  B -->|WebSocket 127.0.0.1:47821+| C[ws_bridge.py<br/>标准库 WS 服务端]
  C <-->|JSON 请求/响应| D[MV3 service worker<br/>service-worker.js]
  D -->|chrome.scripting| E[页面 MAIN world<br/>读文本 / token / 视口几何]
  D -->|chrome.debugger| F[CDP<br/>DOM 穿透 / 截图 / 点击]
  G[extension_client.os_click_viewport] -->|Win32 SendInput| H[真实鼠标事件]
```

分层原则：

- **读页面走 `chrome.scripting`**（固定函数、MAIN world、不 eval），不 attach debugger，不触发页面 CSP 问题；
- **只有穿透 closed shadow DOM、截图、CDP 点击**才 attach debugger；
- **点击默认走 CDP**：不动鼠标、不抢前台，用户能继续用别的程序。CDP 派发的鼠标事件在
  `screenX/screenY` 上留过指纹（Cloudflare 曾用「CDP 点击的 screenX 小于 100」判定自动化），
  所以留了 `--mode os` / `--os-fallback` 这条退路：**点完立刻把光标和前台窗口还原**，
  而且**窗口提不到前台就拒点**——绝不把点击落到用户正在用的程序上。

## 三、三个场景与官方测试入口

| 场景 | 出现位置 | 通过判据 | 官方测试入口 |
| --- | --- | --- | --- |
| **整页挑战**（`Just a moment...`） | 直接访问站点时 | 页面不再出现挑战文案 **且** 拿到 `cf_clearance` | Cloudflare 没有公开的整页 demo；官方做法是给自己的 zone 开 **Under Attack Mode**（Security Level: I'm Under Attack） |
| **局部 Turnstile**（注册/登录） | 表单内 widget | `input[name=cf-turnstile-response]` 出现非空 token | `https://demo.turnstile.workers.dev/`（官方仓库 `cloudflare/turnstile-demo-workers`） |
| **必须点盾**（可见 checkbox） | 上述两种都可能 | 点击后 token / clearance 才出现 | 测试 sitekey **`3x00000000000000000000FF`**（强制交互），本地页即可复现 |

官方测试 sitekey（[文档](https://developers.cloudflare.com/turnstile/troubleshooting/testing/)），
在 `localhost` / `127.0.0.1` 上同样有效：

| sitekey | 行为 |
| --- | --- |
| `1x00000000000000000000AA` | 可见，永远通过 |
| `2x00000000000000000000AB` | 可见，永远失败 |
| `1x00000000000000000000BB` | 不可见，永远通过 |
| `2x00000000000000000000BB` | 不可见，永远失败 |
| `3x00000000000000000000FF` | **强制交互**（必须点盾） |

`cmd/cf_bench.py` 自带一个本地页，把上面三个 key 直接渲染出来，因此「必须点盾」这一条
不依赖任何第三方站点就能复现。

## 四、安装（只需做一次）

1. Chrome 打开 `chrome://extensions`。
2. 右上角打开 **开发者模式**。
3. 点 **加载已解压的扩展程序**，选择：

   ```
   <本仓库>\skills\recon\browser-ctl\extension
   ```

4. 记下扩展卡片上的 ID（形如 `gafncfebmflocmmganfcnnebhkmfhnbj`），确认它是启用状态。
5. 首次 attach 时 Chrome 顶部会出现「ARTEX Browser Bridge 正在调试此浏览器」的提示条——正常现象，
   关掉不影响连接。

> 用 `--launch` 自动加载只在 **Chrome for Testing / Chromium** 上有效；品牌版 Chrome 请按上面手动装。

## 五、实测协议

```powershell
# 1) 必须点盾：本地页 + 3x...FF（官方强制交互 key）
python cmd\cf_bench.py --scenario interactive --attempts 3

# 2) 可见 Turnstile：1x...AA（永远通过）
python cmd\cf_bench.py --scenario visible --attempts 3

# 3) 不可见 Turnstile：1x...BB（应当不点也能出 token）
python cmd\cf_bench.py --scenario invisible --attempts 3

# 4) 整页挑战：给一个真的会出整页挑战的地址
python cmd\cf_bench.py --scenario fullpage --url https://<your-cf-protected-site>/ --attempts 3

# 5) CDP 点击过不去时，再补一次真实鼠标（点完还原光标；窗口不在前台会拒点）
python cmd\cf_bench.py --scenario interactive --mode os
python cmd\cf_bench.py --scenario interactive --os-fallback
```

浏览器没开不用管：连不上扩展时脚本会用**默认 profile** 把 Chrome 拉起来（扩展就装在那儿），
再等它连上；`--no-auto-launch` 可关掉这个行为。

验收口径（只看结果，不看过程）：

| 指标 | 及格线 |
| --- | --- |
| `interactive` 的 `pass_rate` | 1.0（3/3），且每轮 `clicked=true` |
| 用户干扰 | 默认模式下光标不动、前台窗口不变（`--mode os` 时 `restored.cursor=true`） |
| `visible` 的 `pass_rate` | 1.0 |
| `invisible` 的 `clicked` | 0（不该去点隐藏帧） |
| `fullpage` 的 `pass` | 3/3，且 `cf_clearance=true` |
| 单轮耗时 | 点盾到出 token ≤ 5 s |

## 六、本机实测记录（2026-12-20）

环境：Chrome 159.0.8154.112（品牌版，`--load-extension` 不可用），Windows 10，1366×768 @96 DPI。

**第一轮：临时 profile（CDP `Extensions.loadUnpacked` 装载）**

| 场景 | 方式 | 结果 |
| --- | --- | --- |
| `interactive`（3x…FF） | CDP 点击 | **2/2**，token `XXXX.DUMMY.TOKEN.XXXX`，约 2.0 s |
| `interactive`（3x…FF） | OS 原生点击 | **2/2**，屏幕坐标 (138, 363.4)，约 3.0 s |
| `visible`（1x…AA） | OS 原生点击 | **2/2** |
| `invisible`（1x…BB） | 不点击 | **2/2**，`clicked=0` |

**第二轮：真实 profile（手动「加载已解压的扩展程序」，用户日常 Chrome）**

| 场景 | 尝试 | 通过 | 点击 | 单轮耗时 |
| --- | ---: | ---: | ---: | ---: |
| `interactive`（3x…FF，强制点盾） | 3 | **3/3** | 3/3 | 2.2 / 3.0 / 6.1 s |
| `visible`（1x…AA） | 3 | **3/3** | 3/3 | — |
| `invisible`（1x…BB） | 3 | **3/3** | 0/3 | — |

真实 profile 下窗口位置是 (40, 2)、1280×733，原生点击换算到屏幕 (118, 359.4) 一次命中；
`invisible` 全程没有点击隐藏帧，符合「不点 1×1 / `pointer-events:none`」的判据。

**第三轮：真实 profile + 关掉浏览器 + 默认 CDP 点击**

把 Chrome 完全退出后直接跑，脚本自己把浏览器拉起来（`launched_browser: true`），
扩展随即连上，**CDP 点击 3/3**，单轮 2.0–2.6 s，全程没有移动鼠标、没有抢前台。

| 模式 | 尝试 | 通过 | 光标还原 | 前台窗口还原 |
| --- | ---: | ---: | ---: | ---: |
| 默认 `cdp`（自动拉起浏览器） | 3 | **3/3** | 不适用（未动光标） | 不适用（未抢焦点） |
| `os`（原生点击 + 还原） | 3 | **3/3** | 3/3 | 受前台锁限制，未必成功 |

同轮验证到的两个真实缺陷（已修）：

1. `service-worker.js` 里 `probe(tabId)` 与端口探测 `probe(port)` 重名。脚本模式下重复函数声明合法，
   但 MV3 的 `type: module` worker 会抛 `SyntaxError: Identifier 'probe' has already been declared`，
   **整个 worker 不启动**，表现为「扩展已加载但永远连不上桥」。`node --check` 查不出来，
   现由 `tests/test_extension_static.py` 兜住。
2. `ClientToScreen` 拿到的是客户区原点，而 Chrome 的标签栏/地址栏画在客户区**里面**，
   视口还要再补 `outerHeight - innerHeight`；边框已在客户区原点里，不能再加一次。

## 七、已知限制

- **整页挑战没有官方 demo**：Cloudflare 只公开 Turnstile 的测试站与测试 key。要复现整页挑战，
  最接近官方的做法是给自己控制的域名开 Under Attack Mode；第三方页面（如 `nopecha.com/demo/cloudflare`）
  可以当替代，但站点会变，不适合当固定基线。
- **原生点击要求窗口在前台**：脚本会 `ShowWindow` + `SetForegroundWindow`，被前台锁挡住时先点一下标题栏再试；
  **仍提不到前台就拒点并回报原因**，不会把点击落到别的程序上。默认的 CDP 点击没有这个约束。
- **多显示器与高 DPI**：坐标以 CSS px 报出、按物理像素点击，当前按 DPR=1 处理；125%/150% 缩放
  或多屏负坐标尚未实测，需要时按 `devicePixelRatio` 折算。
- **文件上传 / 文件拖放**：需要 `DOM.setFileInputFiles` 的 backendNodeId，而扩展只拿到 tab 级 CDP，
  目前明确报错；需要时让用户手动选文件，或直接用 `browser_http_request` 上传。
- **init_js / 改请求头 / 对话框**：会影响用户日常浏览器的行为，扩展模式不提供，调用会返回明确原因。

## 八、接进 MCP（`engine: extension`）

把 `config.json` 的 `engine` 设成 `extension`（或环境变量 `ARTEX_BROWSER_ENGINE=extension`），
47 个 `browser_*` 工具就全部走扩展通道——agent 不需要知道底下是扩展还是 DrissionPage。

```json
{
  "engine": "extension",
  "extension_ports": [47821, 47822, 47823, 47824],
  "extension_auto_launch": true,
  "extension_wait_s": 30
}
```

- `extension_auto_launch`：连不上扩展时用**默认 profile** 拉起 Chrome（扩展就装在那儿）；
- `extension_ports`：桥监听的端口，扩展会按这个顺序试；
- `browser_status` 会做一次 3 秒短探测（不拉浏览器），报告 `connected` / 扩展版本 / 当前标签页；
- `browser_close` 只停桥，**不会关用户的浏览器**。

工具覆盖（MCP stdio 实测，2026-12-20）：

| 能力 | 工具 | 状态 |
| --- | --- | --- |
| 导航 / 刷新 / 后退 | `navigate` `refresh` `navigate_back` | ✅ |
| 快照 / 文本 / HTML / JS | `snapshot` `page_text` `html` `evaluate` `run_code_unsafe` `find` `wait_for` | ✅ |
| 交互 | `click` `type` `fill_form` `select_option` `press_key` `hover` `check` `drag` | ✅ |
| 挑战 | `challenge` `turnstile`（detect / click / click_native / wait） | ✅ |
| 标签页 | `tabs`（list / new / switch / close） | ✅ |
| 证据 | `take_screenshot` `cookies` `storage_export` `storage_apply` | ✅ |
| 流量 | `network_requests` `network_request` `capture_start` `capture_clear` `console_messages` | ✅（CDP 事件） |
| 窗口 / 仿真 | `resize` `emulate_media` | ✅ |
| 文件上传 / 拖放、init_js、改头、对话框 | `file_upload` `drop` `add_init_js` `set_headers` `handle_dialog` | ⚠️ 明确报错并给替代路径 |

同轮实测：47 个工具全部列出；`browser_status` 报 `connected=true` / 扩展 `0.2.0`；
`browser_navigate` 返回 `grade=interactive`；`browser_page_text` 217 字；`browser_snapshot` 带 ref；
`browser_turnstile click` 后 `token_present=true`；`browser_evaluate` 返回页面标题；
截图 17,173 B；`browser_cookies` 1 条；`browser_storage_export` 落盘成功。

## 九、与既有 browser-ctl 的关系

| 通道 | 何时用 |
| --- | --- |
| `engine=chrome`（DrissionPage 自启） | 常规侦察、批量页面操作；不需要真实 profile |
| `engine=extension`（本文） | 需要真实登录态 / 真实 cookie / 过 Cloudflare 挑战时；注册、登录、拿 `cf_clearance` |
| `browser_http_request`（curl_cffi） | 已知 API 源站，直接协议复放，不碰前端 |

判断顺序不变：**先看能不能直取 API 源站，再考虑过盾**。扩展桥是「必须过盾」时的最后一段路，
不是默认起手式。
