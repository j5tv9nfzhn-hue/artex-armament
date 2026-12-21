# 浏览器接管：扩展桥（无调试端口、零依赖、真实 profile）

> 目标：让 ARTEX 直接接管**用户日常那个 Chrome**，用真实 cookie 与登录态过 Cloudflare 挑战，
> 既不依赖特定版本浏览器，也不引入 Node / Playwright / aiohttp 之类额外依赖。
>
> 本文中的相对路径（如 `cmd/cdp_native.py`、`cmd/extension_bridge.py`、`extension/`、`engines/`）均相对 `skills/recon/browser-ctl/`。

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
  B -->|WebSocket 127.0.0.1:47821+| C[cmd/extension_bridge.py<br/>标准库 WS 服务端]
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

**第四轮：故障修复后的线上验收（2026-12-20 23:44，`engine: extension` 经 MCP stdio）**

目标站 `https://selgpt.app`（任务 #19，库内授权）。全程单进程 MCP、无自动拉起浏览器（`launched: false`）：

| 步骤 | 结果 |
| --- | --- |
| `browser_status` | `engine=extension`、`engine_effective=extension`、`config_loaded_at` 有值、`config_changed=false` |
| 扩展连通 | `connected=true`、`extensionVersion=0.2.0`，桥监听 `47821-47824`，绑定 `47821` |
| `browser_tabs new` + `wait_for load` | 临时页标题 `SelGPT: GPT, Claude, Gemini and Kimi in One AI Chat`，正文 7,890 字 |
| `browser_challenge` / `browser_turnstile detect` | `grade=none`、`cf_count=0`、`token_present=false`——**受信画像下 Turnstile 根本不出现** |
| 收尾 | 关掉临时页；用户原有的标签页没有被切换、没有被导航 |

同一份代码在修复前是 `chrome` 引擎每次新开空 profile → 必出 `interactive/hard` 且点击必败；
差别正是「受信 Chrome 的会话画像」，与出口 IP 无关。

**第五轮：真实注册流程（2026-12-21 00:11，selgpt.app / Clerk 注册）**

问题背景：AI 在没有盾的时候走 CDP 自启内核，等盾出现再重试必败。这轮用真实 Chrome 走完整注册：

| 阶段 | 观察 |
| --- | --- |
| 打开 `/register` | `grade=soft`、`kind=turnstile_widget`、`cf_count=0`、`needs_trigger=true`——页面上只有 `#clerk-captcha` 占位（`max-height:0`），widget 还没挂载 |
| 填表（随机 `qa…@outlook.com` + 20 位密码）后点 Continue | `cf_count=1`、`cf_visible=false`（1×1 隐藏帧 / `pointer-events:none`）、`token_present=false` → **不可见 Turnstile 已挂载** |
| 等 10 秒左右再 detect | `grade=none`、`cf_count=0`、`token_present=false`，页面已跳 `https://chat.selgpt.app/register/verify-email-address` |

结论：受信 Chrome 下这个站只出**不可见** Turnstile，**零点击自动放行**（不点、不刷新、不切 tab），
直接进入"Verify your email"要验证码的那一步。同一套代码在自启空 profile 上就是 `interactive/hard` +
点击必败——差别在画像，不在网络。

**第六轮：后台标签页注册（2026-12-21 00:41）**

同一流程改在**后台标签**跑（用户首页标签全程 `active=true`、URL 不变）：

| 步骤 | 结果 |
| --- | --- |
| 新建标签 | `browser_tabs new` 默认后台（`active=false`），用户前台不动 |
| 填表 | 邮箱 `qatik6eewq@outlook.com` → `value_len=22, verified=true`；20 位密码 → `value_len=20, verified=true` |
| 提交前复核 | `email=qatik6eewq@outlook.com`、`pwdLen=20`（回读校验，避免空密码提交） |
| 点 Continue | 2 秒后 `grade=none`、`cf=0`，进 `verify-email-address`，页面邮箱就是这个新邮箱 |
| 前台 | 首页标签全程 `active=true`，URL/标题未变 |

后台标签能跑挑战靠的是下面这节的焦点仿真 + 保活 screencast：以前 rAF 被压到 ~1Hz，组件算不出 token，
只能把标签切前台——那正是肉眼看到的"短暂跳 Tab"。

## 七、后台标签页：不切前台也能出帧

Chrome 对隐藏标签页同时做三件事：`requestAnimationFrame` 压到约 1 Hz、定时器压到约 1 次/秒、
输入确认被压住。CDP 点击能落在后台页上，但 Turnstile / Clerk 这类组件要等 rAF 驱动才算得完，
于是"不切前台"以前等价于"过不去"。

两个开关解决问题（`config.json`，默认都开）：

```json
{
  "focus_emulation": true,
  "keep_awake": true,
  "element_wait_s": 8
}
```

1. **焦点仿真**：首次碰到某个标签页时补 `Emulation.setFocusEmulationEnabled(true)` +
   `Page.setWebLifecycleState("active")`，页面报告 `visibilityState=visible`、`hasFocus=true`，
   但标签页不会切到前台、窗口也不会被抬起（资料：agent-browser #1427、browse #582 的 Akamai A/B：
   开之前 rAF 0 Hz、挑战永不完成；开之后 ~66 Hz）。
2. **保活 screencast**：在该标签页上开 `16px / quality=1 / everyNthFrame=30` 的极小录屏并逐帧
   `Page.screencastFrameAck`，渲染器被迫持续出帧。实测后台标签 3 秒 rAF 从 `1 帧` 恢复到
   `≈52 Hz`（15 秒 792 帧），而用户首页标签始终 `active=true`。`browser_live_view` 与它互斥
   （同一标签只保留一个 screencast），MCP 退出时一起收。

仍然会动前台窗口的只有显式动作：`browser_show`、滑块/点选挑战的自动还原、`browser_tabs switch`、
`browser_tabs new` 传 `activate=true`、以及 OS 原生点击 `click_native`（需要窗口在前台，提不到就拒点）。

## 八、已知限制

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

## 九、接进 MCP（`engine: extension`）

把 `config.json` 的 `engine` 设成 `extension`（或环境变量 `ARTEX_BROWSER_ENGINE=extension`），
47 个 `browser_*` 工具就全部走扩展通道——agent 不需要知道底下是扩展还是 DrissionPage。

```json
{
  "engine": "extension",
  "extension_ports": [47821, 47822, 47823, 47824],
  "extension_auto_launch": false,
  "extension_wait_s": 30,
  "focus_emulation": true,
  "keep_awake": true,
  "element_wait_s": 8
}
```

- `extension_ports` **只是追加端口**：`47821-47824` 永远会被监听，因为扩展侧的探测端口硬编码在
  `extension/service-worker.js`，扩展读不到本机 config。把它写成别的值不会再拆散两边
  （2026-12-20 的 RC-1 就是这里写错成 9377-9380，扩展永远连不上）。
- `extension_auto_launch` 默认 `false`：桥不通时报「扩展未连接」并列出桥端口、扩展探测端口和三条检查项，
  **不会**悄悄另起一个 Chrome（RC-4）。真想让引擎自己拉起日常 Chrome 再设 `true`，
  此时返回里带 `auto_launched: true`，AI 与日志都能看出来这次是新开的浏览器。
- `browser_status` 会做一次 3 秒短探测（不拉浏览器），报告 `connected` / 扩展版本 / 当前标签页 /
  `ports` / `hint`，并额外给出 `engine`、`engine_effective`、`config_source`、`config_loaded_at`、
  `config_mtime`、`config_changed`——排查「文件里写 extension、进程里还是 chrome」时先看这几项。
- 配置改动**热加载**：`mcp_server.py` 每个请求前比对 `config.example.json` / `config.json` /
  `--config=` 的 mtime+size，变了就重读并切换引擎（RC-2），改完不必重启 artex。
- `browser_navigate` 的 `engine` 参数支持 `chrome / protocol / hybrid / extension`，单次覆盖真的会切到
  对应引擎（RC-5），不再被 schema 吃掉参数。
- `browser_close` 只停桥，**不会关用户的浏览器**。

### 多进程：一条桥，多个 mcp_server 共用

ARTEX 会同时拉起多个 `mcp_server.py`，而扩展只维持一条 WebSocket。现在的分工是：

1. 第一个需要浏览器的进程绑第一个空闲端口（`47821`），成为**持桥者**，并把
   `{port, token, pid}` 写进 `%LOCALAPPDATA%rtex-browser-ctlridge.json`；
2. 之后的进程先读这个公告文件，用 token 走 `POST /artex-browser-bridge/v1/rpc`
   复用同一条扩展连接——请求、标签页、截图、cookie、`browser_network_requests`
   的增量事件全部一致，`browser_status` 会显示 `mode: shared`；
3. `mode: owner` 的进程才持有监听端口；持桥进程退出后公告文件随之删除，下一个
   进程重新绑端口成为新的持桥者；
4. 持桥者挂掉但端口还被残留进程占着时，公告文件里的 pid 对不上，进程会退回
   「端口都被占用」并点名占用端口；
5. **直播（`browser_live_view`）只在持桥进程可用**：MJPEG 需要本地订阅扩展事件，
   复用进程会明确报错并建议改用截图，不会假装在推流。

`cmd/extension_bridge.py serve` 也会写公告文件并挂同样的 RPC，所以想要"整机唯一一条桥"
时可以先起这个常驻服务，让所有 MCP 子进程都挂在它下面。

### 排查顺序（连不上时按这个走）

1. `browser_status` → `engine_effective` 是不是 `extension`？不是就看 `config_source` / `config_changed`。
2. `engine_state.connected=false` 且 `error` 提到「端口都被占用」→ 另一个 `mcp_server` 进程已经持有桥
   （扩展只保持一条连接，一次只能有一个进程拥有桥）；`_busy_hint` 会直接点名占用端口。
3. `engine_state.hint` 里三条：日常 Chrome 是否开着、`chrome://extensions` 是否加载了本扩展、端口归属。
4. 还是一直 `connected=false`：`netstat -ano | Select-String '4782[1-4]'` 看有没有 LISTENING，
   再看 `chrome://extensions` 里 service worker 有没有报错（`tests/test_extension_static.py` 管这一类）。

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

## 十、与既有 browser-ctl 的关系

| 通道 | 何时用 |
| --- | --- |
| `browser_http_request`（协议） | 前端逆向、接口抓取、参数枚举与越权矩阵的默认路线，不占浏览器 |
| `engine=chrome`（DrissionPage 自启） | 只在没装扩展的机器上用；`engine=extension` 时导航传 `engine=chrome` 会被强制改回 extension（空 profile 过盾必败） |
| `engine=extension`（本文） | 需要真实登录态 / 真实 cookie / 过 Cloudflare 挑战时；注册、登录、拿 `cf_clearance` |
| `browser_http_request`（curl_cffi） | 已知 API 源站，直接协议复放，不碰前端 |

判断顺序不变：**先看能不能直取 API 源站，再考虑过盾**。扩展桥是「必须过盾」时的最后一段路，
不是默认起手式。

## 十一、多实例（不用扩展）与「复制 profile」的实测结论

**结论先说：复制 Chrome profile 目录来复制登录态，在 Chrome 127+ 上已经不可行。**

本机实测（Chrome 159，Windows）：

| 步骤 | 结果 |
| --- | --- |
| 读真实 profile 的 `Default/Network/Cookies` | 741 条，密文前缀 **全部是 `v20`**（App-Bound Encryption） |
| 把 `Local State` + `Cookies` 复制到 `%TEMP%` 下，用 `--user-data-dir=<副本>` 启动并访问其中 cookie 最多的站点 | 启动无报错，但**运行后副本里 741 条 cookie 变成 0 条** |
| 原因 | Chrome 127 起 cookie 用 App-Bound 加密，密钥绑定「默认 UDD + 用户 + chrome.exe 路径」；Chromium [issue 394919677](https://issues.chromium.org/issues/394919677) 之后，**非标准 `--user-data-dir` 直接返回临时密钥错误、拒绝解密**，解不开的 cookie 被静默丢弃 |

也就是说：`--user-data-dir=<复制出来的目录>` 拿到的是一个「看起来有历史、实际没有登录态」的空壳。
网上那些「复制 profile 免登录」的教程，在 2025 年之后的 Chrome 上会静默失效（Selenium 用户看到的
`os_crypt_win.cc:105 Failed to decrypt` 就是同一件事）。

### 可行路线：每实例独立 profile + cookie 移植

多实例不需要扩展，也不需要复制密文：

1. **每个实例一个自己的 `--user-data-dir`**（全新目录）。自定义 UDD 下 Chrome 不启用 App-Bound，
   cookie 用普通 DPAPI 存，**重启不丢**，实例之间互不影响。
2. **登录态从真实 Chrome 移植**：真实 Chrome 里由 Chrome 自己解密，扩展桥 `browser_cookies reveal=true`
   拿到明文 jar（含 HttpOnly），再在目标实例上 `browser_cookies action=set cookies=[...]`，
   走 CDP `Network.setCookie` 写进去。
3. 之后该实例自己维持会话；`cf_clearance` 与 IP/UA 绑定，同机同版本 Chrome 直接可用。

```text
# 实例 A（真实 Chrome + 扩展）：导出 jar
browser_cookies  reveal=true                     → 存成 jar.json

# 实例 B/C/D（各自独立 profile 的 chrome 引擎）：灌进去
browser_cookies  action=set  cookies=[...]       → {"set": 12, "failed": []}
browser_navigate url=https://target/            → 带着登录态直接过
```

实测（本机）：`action=set` 写入 1 条 → 回读一致 → **停掉浏览器、用同一 profile 重启后仍在**。

### 与反指纹内核的取舍

| 方案 | 过 Turnstile 的底子 | 多实例 | 代价 |
| --- | --- | --- | --- |
| 扩展桥（现状） | 真实 Chrome + 真实 profile，且**不发 `Runtime.enable`**，CDP 痕迹最小 | 一 Chrome 一桥，需多端口 | 要装扩展；WS 断线要重连 |
| 独立 profile + CDP（DrissionPage） | 真实 Chrome，指纹/TLS 全真；DrissionPage 只在需要时 `Network.enable`，不常开 `Runtime` | 天然支持，N 个 profile/N 个端口 | 拿不到默认 profile 的 cookie，要移植或重登 |
| Patchright / rebrowser-patches | 打补丁的 Playwright/Puppeteer，专治 `Runtime.enable` 序列化泄漏 | 支持（persistent context） | 引入 Playwright 依赖与它自己的指纹面 |
| Camoufox（Firefox 内核） | 引擎级改指纹 | 支持 | 换内核，和 Chrome 指纹不是一回事 |
| 商业反指纹浏览器（AdsPower/Multilogin 等） | 内核级伪造 + 独立代理 | 原生多开 | 付费、闭源、指纹是「伪造」而非「真实」 |

对「真实站点 + 真实账号」这类目标，**真实 Chrome 的指纹比任何伪造内核都值钱**；反指纹内核解决的是
「一台机器要伪装成很多台设备」，不是「一台机器要跑很多个真实会话」。所以推荐顺序是：
扩展桥（种子/过盾）→ 独立 profile + cookie 移植（多实例）→ 反指纹内核（只在需要伪造设备时）。

## 十二、零依赖 CDP：不装扩展、不装 Playwright 也能过

`cmd/cdp_native.py` 是一条**只用标准库**的旁路：手写 WebSocket 握手/掩码帧，直接讲 CDP，
接管本机真实 Chrome。适合「机器上什么都不能装」的场景。

```bash
python cmd/cdp_native.py --url https://target/sign-up --proxy http://127.0.0.1:7897
python cmd/cdp_native.py --url ... --site-key 0x4AAAAAAA...   # 页面没渲染 widget 时自己注入
```

它做的事：`--remote-debugging-port=0` 起 Chrome → 读 `DevToolsActivePort` 拿端口和 browser 路径 →
`Target.createTarget` + `attachToTarget(flatten)` → `Page.navigate` → 找 widget 矩形 →
`Input.dispatchMouseEvent` 移过去点一下 → 轮询 `cf-turnstile-response`。

**为什么它比 Playwright 干净**

| 项 | Playwright/Puppeteer | cdp_native |
| --- | --- | --- |
| `Runtime.enable` | 默认发（console 序列化泄漏，页面可探测） | **从不发**，只用 `Runtime.evaluate` |
| 依赖 | playwright + node 驱动（本机实测缺 node 直接崩） | 零，标准库 |
| 启动参数 | 自带 `--enable-automation` 一类开关 | 只带 `--disable-blink-features=AutomationControlled` |
| 窗口 | 常见做法是屏外/最小化（页面 hidden，rAF 被节流） | 正常可见窗口 |

**实测（本机，Chrome 159，走本地代理，假邮箱 + 验证码 000000，未创建账号）**

| 步骤 | 结果 |
| --- | --- |
| 注入 widget + 点击 | 5 次点击，**14.2s** 拿到 773 字符 token |
| 提交伪造 token | `[invalid_argument] Invalid Cloudflare turnstile token. [WKE=anti-abuse:token-invalid]` |
| 提交 cdp_native 的 token | HTTP 200，**无 anti-abuse 报错** → 被接受 |

**推荐引擎：`engine=patchright`**（`engines/patchright.py`）。Patchright 是打过补丁的 Playwright，
协议层修掉了 `Runtime.enable` 序列化泄漏、`navigator.webdriver` 等痕迹；`channel="chrome"` 直接用系统 Chrome，
不下载内核，`launch_persistent_context` 一个 profile 一个实例。实测：`/register` 填表 + Enter 提交，
**12 秒到 `verify-email-address`**，挑战直接过。注册表单建议用 `browser_type submit=true`（Enter）提交，
比点按钮稳（按钮在密码校验通过前可能是 disabled）。

**已接成 MCP 引擎**：`config.json` 的 `"engine": "cdp"`（或 `ARTEX_BROWSER_ENGINE=cdp`）后，
47 个 `browser_*` 工具全部走这条零依赖通道，不再是 CLI 旁路。支持
`navigate / snapshot / click / click_at / type / press / select / cookies / tabs / challenge / turnstile / storage`；
抓包（`network_requests`）与 `console_messages` 明确报不支持（前者要额外 CDP 域，后者要 `Runtime.enable`，会留痕）。
配置项：`cdp_profile_dir`（专用 profile）、`cdp_proxy`（独立代理）、`cdp_headless`。

**限制**（和扩展桥同一套物理约束）

- Chrome 136+ 对**默认 profile** 禁用 `--remote-debugging-port`，所以必须用专用 `--user-data-dir`；
  这个 profile 里的登录态要自己登一次（或从扩展桥 `browser_cookies reveal` 导出后 `action=set` 灌进来）。
- 一个浏览器只能挂一个调试器：cdp_native 和扩展桥不能同时控制同一个 Chrome。
- 页面没渲染 widget 时要 `--site-key` 自己注入；sitekey 从页面 HTML 里抠（`0x4AAAAAAA…`）。
