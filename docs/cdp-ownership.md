# 控制面归属：控制台「实时可见」与「过盾」为什么互斥，怎么解

> 结论先放：**冲突不在浏览器，在控制面。** 让控制台去看画面、不要让控制台去连 CDP，两者就能同时成立。
> 本文的实验数据来自本机 Chrome 159.0.8154.112，2026-12-20。

## 一、先纠正一个常见误判

「一个浏览器只能挂一个调试器」——**在本机实测不成立**。同一个 tab 上，
扩展的 `chrome.debugger` 和浏览器级 CDP 会话可以同时 attach，两边都能 `Runtime.evaluate`、
都能截图：

| 步骤 | 操作 | 实测结果 |
| --- | --- | --- |
| 1 | 扩展 attach 目标 tab | ok，`Runtime.evaluate` 返回 2 |
| 2 | 控制台 `Target.setAutoAttach` + `Target.attachToTarget` 同一 tab | ok |
| 3 | 控制台在该会话 `Runtime.evaluate` | 返回 4 |
| 4 | 页面打一条 console 日志，看两边谁收到 | 控制台 0 条、扩展 0 条（两边都没收到） |
| 5 | 扩展在被控制台占着时截图 | ok，59,636 字节 |

所以真正的冲突是两件事，而且都不是「attach 失败」：

1. **事件与流的归属**：`Page.screencastFrame`、`Network.*`、`Runtime.consoleAPICalled` 这类事件
   只发给「某个」会话。两个客户端同时在线时，谁 enable、谁收到并不稳定——这就是控制台
   「画面卡住/丢帧/时快时慢」的来源，也就是你说的**不稳定**。
2. **控制面指纹**：控制台一接进来，就会把 `Runtime.enable` 打进这个 tab。

## 二、第二点是致命的：Cloudflare 判的是协议握手

公开研究在这一层上的结论非常一致：

- 「让 CDP 驱动的 Chrome 可被检测的，**只有一条命令：`Runtime.enable`**」——真实 profile、
  真实登录态、真实指纹都救不了它。
- 2026 年的反检测基准里，**nodriver 能过而 Patchright 过不了**，原因不是浏览器内核，而是
  「控制面里有没有 Playwright shim」：Playwright 启动时会发 `Runtime.enable` 与
  `Target.setAutoAttach` 序列，Patchright 只能去补这两个调用，补不干净就照样被判定。
- 同一份基准里明确写了：控制台这一层如果带 Playwright，命中率就由这一层决定，与浏览器无关。

**推论**：把 ARTEX 控制台（Playwright/CDP）接到正在过盾的那个 tab 上，等于主动把
`Runtime.enable` 送给 Cloudflare。这时无论扩展多干净，过盾率都会掉——这正是你观察到的
「满足后者就无法满足前者」。

反过来，只让扩展持有这个 tab、控制台完全不 attach，扩展只发 `DOM.getDocument`、
`Page.captureScreenshot`、`Input.dispatchMouseEvent` 这几条命令，不发 `Runtime.enable`，
协议面就干净得多。

## 三、五种方案（红队实践里的常见做法）

| 方案 | 做法 | 控制台可见性 | 过盾影响 | 复杂度 |
| --- | --- | --- | --- | --- |
| **A. 单一控制面 + CDP 门面** | 桥独占浏览器，对外暴露 `/cdp`，把 `Browser.*` / `Target.*` 假实现，外部工具 `connectOverCDP` 到桥而不是 Chrome | 完整（能跑 Playwright） | 取决于门面是否**拒转** `Runtime.enable` / `setAutoAttach` | 高 |
| **B. 只读直播 + 坐标点击** | 扩展 `Page.startScreencast` 推帧，桥转成 MJPEG；控制台 `<img>` 看画面，点击发坐标 | 实时画面（JPEG 流） | **零影响**（没有任何额外 CDP 会话） | 低（已实现） |
| **C. 同窗口分 tab** | 控制台自己的 tab 用 CDP，攻击 tab 归扩展 | 控制台只能看自己那个 tab | 零影响 | 低 |
| **D. 双实例** | 控制台跑自己的 Chrome；攻击跑真实 profile 的 Chrome（扩展） | 两个窗口 | 零影响 | 低 |
| **E. 时序让渡** | 控制台要 CDP 时扩展 detach，用完再 attach | 间歇 | 竞态；挑战 token 5 分钟窗口内 detach/attach 容易丢状态 | 中，**不推荐** |

A 的参考实现是 BrowserMCP：它的 relay 里专门有一层「fakes `Browser.*` / `Target.*`」，
让 Playwright 以为自己连的是 Chrome；Playwright 的多客户端能力也是靠这个转出来的。

## 四、推荐组合

```
默认：B
  ├─ 控制台要「看见」 → GET /live.mjpg（<img> 直接显示）
  ├─ 控制台要「操作」 → browser_click_at / browser_* 工具
  └─ 攻击 tab 上永远只有一个调试器：扩展

需要外部工具（Playwright / Selenium / DevTools）时：A
  ├─ 门面必须黑名单：Runtime.enable、Target.setAutoAttach(waitForDebuggerOnStart=true)、
  │  Page.addScriptToEvaluateOnNewDocument
  └─ 其余命令原样转发给扩展

控制台自己也要 CDP：C 或 D —— 但**不要碰攻击 tab**
```

判断顺序：先问「控制台需要的是看见，还是需要自己驱动？」只需要看见就是 B；需要自己驱动才考虑 A，
而且 A 的门面必须做方法黑名单，否则等于把 `Runtime.enable` 送出去。

## 五、已实现（方案 B）

新增两个工具（`engine=extension` 下可用）：

| 工具 | 作用 |
| --- | --- |
| `browser_live_view` | `start` 启动 screencast 并起本地 HTTP：`/live.mjpg`（MJPEG 流）、`/frame.jpg`（单帧）、`/state`（帧数/字节/URL）；`stop` 关闭；`status` 查状态 |
| `browser_click_at` | 按**视口坐标**点击（帧上像素坐标），走 CDP `Input.dispatchMouseEvent`，不动系统光标、不建第二个会话 |

配置：`live_view_port`（默认 0=随机端口）、`live_view_quality`（默认 60）。

实测（MCP stdio，2026-12-20）：

| 项 | 结果 |
| --- | --- |
| 工具总数 | 47（新增 `browser_live_view` / `browser_click_at`） |
| 直播启动 | `http://127.0.0.1:55397/live.mjpg` |
| 帧 | 滚动 3 次后 3 帧，最后一帧 16,555 字节，JPEG 头校验通过 |
| 坐标点击 | `browser_click_at {x:120,y:200}` 成功 |
| 停止 | `stop` 返回已推帧数 |

注意：screencast 是**按变化推帧**，静态页面不会持续产生帧（这是特性，不是故障）；
需要持续帧时由页面动效或滚动触发。另外 screencast 需要 tab 可见，隐藏 tab 不出帧——
控制台正在看的那一页天然满足这个条件。

### 不新建、不切换标签页（硬约束）

挑战流程只操作**当前活动标签页**，`_pick_tab` 不再兜底建页，`turnstile click` 也不再自动
`show_window`。实测证明这不会削弱能力——把攻击页挤到后台（`visibility: hidden`、
`focused: false`）后，CDP 点击、穿透 DOM、截图全部照常，Turnstile 照样出 token：

| 项 | 后台 tab 实测 |
| --- | --- |
| `document.visibilityState` | `hidden` |
| `document.hasFocus()` | `false` |
| CDP 点击可见 Turnstile 帧 | 成功 |
| token | 21 字符（`XXXX.DUMMY.TOKEN.XXXX`） |
| 截图 | 18,826 字节 |
| 另一个标签页是否仍在前台 | 是 |

MCP 侧实测同一件事：`browser_navigate` + `browser_turnstile detect/click` 全程
标签页数量 3 → 3、活动标签页 id 不变。

会切 tab 的只有两个显式入口：`browser_show`（人工介入时把窗口提到前台）和
`browser_tabs {action:new}`（显式建页）。挑战路径不碰它们。

## 六、控制台怎么接

```html
<!-- 实时画面：浏览器原生 MJPEG，不需要 WebRTC、不需要 CDP -->
<img id="live" src="http://127.0.0.1:55397/live.mjpg" style="max-width:100%">
```

点击换算（帧是按 `max_width` 缩放的，必须换算回视口坐标）：

```js
const img = document.getElementById('live');
img.addEventListener('click', (e) => {
  const rect = img.getBoundingClientRect();
  const vw = window.__viewportWidth;   // 从 /state 或 browser_evaluate 拿 innerWidth
  const x = (e.clientX - rect.left) * vw / rect.width;
  const y = (e.clientY - rect.top) * vw / rect.width;   // 等比缩放，y 用同一个比例
  fetch('/mcp', {method: 'POST', body: JSON.stringify({
    name: 'browser_click_at', arguments: {x: Math.round(x), y: Math.round(y)}})});
});
```

## 七、还没做：方案 A 的 CDP 门面

要做的东西（按依赖顺序）：

1. `/cdp` WebSocket 端点 + `GET /json/version`（Playwright `connectOverCDP` 的入口）；
2. 假 `Browser.getVersion` / `Target.getTargets` / `Target.attachToTarget` / `Target.setAutoAttach`，
   把外部 session 映射到扩展的 tab 上；
3. 事件扇出：扩展收到的 `Page.*` / `Network.*` 按 session 分发给订阅者；
4. **方法黑名单**：`Runtime.enable`、`Target.setAutoAttach`（`waitForDebuggerOnStart=true`）、
   `Page.addScriptToEvaluateOnNewDocument` 一律拒绝，并回一条明确的错误——
   这层是 nodriver 与 Patchright 的分水岭，不做就等于白做；
5. 双通道隔离：门面来的命令走「低可信」队列，扩展自己的点击/穿透走「高可信」队列，避免互相阻塞。

工作量大约与现在的 `engines/extension.py` 同量级；建议先按 B 上线，等确实需要外部工具驱动时再做 A。

## 八、一句话

**控制台看画面（MJPEG），agent 用工具操作，浏览器上只有一个调试器（扩展），`Runtime.enable` 永远不发。**
