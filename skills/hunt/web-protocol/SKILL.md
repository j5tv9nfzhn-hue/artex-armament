---
name: web-protocol
description: Web 协议层与流程层专项：HTTP 请求走私（CL.TE/TE.CL/H2.CL）、缓存投毒与欺骗、Host 头攻击、CORS 误配、WebSocket 跨站劫持、HTTP/2 降级、OAuth/OIDC/SAML 流程问题；与 inject-hunt 头注入、auth-bypass 头伪造用指针分工。
---

# Web 协议与流程层专项（解析差异、缓存、跨域、联邦登录）

Web 清单技能覆盖参数、业务、鉴权与注入，协议与流程层常被漏掉：前后端解析不一致、CDN 缓存、跨域配置、握手与联邦登录流程。本技能只承接这些专项；已归属内容用指针：SQLi/NoSQLi/LDAP/CRLF/头注入/XXE 归 `inject-hunt`，路径穿越/文件包含归 `upload-hunt`，反序列化归 `rce-hunt`，代理头与路径/方法变体归 `auth-bypass`。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 响应出现 `Transfer-Encoding` / `Content-Length` 异常、CDN/反代头（`CF-Cache-Status`、`X-Cache`、`Age`、`Via`）或 HTTP/2 协商。
- 登录流程出现 OAuth/OIDC/SAML/SSO 跳转、`redirect_uri`、`SAMLResponse`、`state`、`id_token`。
- 响应带 `Access-Control-Allow-Origin` / `Allow-Credentials`，或页面/接口使用 WebSocket（`ws://`/`wss://`、`Upgrade: websocket`）。
- 密码重置/邀请/验证邮件链接受 `Host` / `X-Forwarded-Host` 影响。

判据与收口：三问按 `finding-gate`，终态断言按 `proof-first`，槽位/交接按 `chain-synth`，Windows 命令按 `win-exec`。

## 1. HTTP 请求走私（CL.TE / TE.CL / TE.TE / H2 降级走私）

- 原理：前端按 `Content-Length`、后端按 `Transfer-Encoding`（或反之）切分请求，第二个请求被夹带进同一连接。
- 探测（一次只发一种，先无害 payload）：CL.TE 在 body 用 `0\r\n\r\nG` 观察后续响应/超时；TE.CL 用 chunked 后接 `G`；TE.TE 用混淆头（`Transfer-Encoding : chunked`、双 TE、`xchunked`）；H2.CL / H2.TE 在 HTTP/2 降级到 HTTP/1.1 时利用 `content-length` 与 `transfer-encoding` 差异。
- 工具：Python raw socket 脚本（落 `.py`，`python -X utf8`）或 `curl.exe --http1.1` 手工构造；不要依赖装 Burp。
- 验证：走私出的第二个请求命中自己的可观测端点/带外 marker（或缓存 key），能稳定复现才算 `[C级]`；只出现超时、500、连接重置是 `[W级]` 线索。利用影响（绕过前置鉴权、投毒下一个响应）须有实际受害者侧/缓存证据。
- 边界：CRLF 头注入归 `inject-hunt`；本技能负责传输解析差异与 H2 降级走私。

## 2. 缓存投毒 / 缓存欺骗

- 识别缓存层（响应头、CDN 特征）；找「响应被缓存但输入不进入 cache key」的维度：`Host` / `X-Forwarded-Host`、`X-Forwarded-Scheme`、未键入的 query 参数、Cookie、路径后缀。
- **缓存投毒**：发带唯一 marker 的请求 → 再发不带该维度的请求，看是否拿到带 marker 的缓存响应（证明污染）。
- **缓存欺骗（Web Cache Deception）**：已登录用户访问 `/profile/x.css` 或 `/account;x.js` 类路径后被缓存，匿名拉同一 URL 拿到其资料；验证要用真实登录态（`patchright-cli` / 导出 cookie）与匿名对照。
- 与 `inject-hunt` 的 Host 头注入交叉：注入点在 `inject-hunt` §4，缓存侧验证在本节；没有缓存命中不报。

## 3. Host 头攻击

- 目标：密码重置/邀请/验证链接、缓存投毒、虚拟主机/路由绕过、服务端用 Host 发起内部请求。
- 测试：`Host: attacker.example`、`X-Forwarded-Host: attacker.example`、绝对 URI `GET http://attacker.example/path HTTP/1.1`；观察 `Location`、邮件正文、页面绝对 URL 是否变为可控域。
- 验证：先用自己的可控域名/回显端点做无害验证，再证明实际影响（重置链接指向可控域、缓存被污染、请求被路由到别的 vhost）；仅在自己请求里回显 Host 不算利用。鉴权绕过相关的 Host/代理头伪造归 `auth-bypass`。

## 4. CORS 误配

- 看 `Access-Control-Allow-Origin`、`Access-Control-Allow-Credentials`、`Vary: Origin`。
- 测试：`Origin: https://attacker.example` 是否原样回显且带凭据；`Origin: null`；子域/后缀/正则绕过（`attacker.target.com`、`target.com.attacker.example`、`target.com%60.attacker.example`）；`OPTIONS` 预检是否放行自定义头与方法。
- 验证：在真实浏览器上下文（`patchright-cli` 打开攻击页或本地 HTTP 页）用受害者登录态跨域 fetch，读到受保护响应体才算；`ACAO: *` 不带凭据、或回显 Origin 但无敏感数据不算（按 `finding-gate` 误报清单）。

## 5. WebSocket

- 握手：`Upgrade: websocket`、`Sec-WebSocket-Key`、`Origin`；测跨站 WebSocket 劫持（CSWSH）：恶意页 `new WebSocket("wss://target/...")` 能否携带受害者 cookie 建立连接并收发消息；测握手是否校验 Origin/CSRF token。
- 消息层：连接后的对象归属与字段鉴权（读他人消息/改他人状态 → 按 `idor-hunt` / `business-logic` 验证）；`ws://` 明文。
- 验证：在受害者登录态下用本地页面（`patchright-cli open`）建连并收到敏感消息或执行动作；只有 101 握手成功不算。工具：`patchright-cli eval`/console 或 Python `websockets` 脚本。

## 6. HTTP/2 降级

- 识别 h2/ALPN；比较 `curl.exe --http2` 与 `--http1.1` 的响应差异、H2C 升级（`Upgrade: h2c`）、h2 连接合并/请求拆分；与第 1 节 H2.CL/H2.TE 联动。
- 验证：降级后绕过只在 h2 生效的路由/鉴权，或暴露内部头/拿到不该拿的数据才算；仅协议版本不同不算。

## 7. OAuth / OIDC / SAML 流程问题

- **OAuth/OIDC**：`redirect_uri` 校验缺失（开放重定向、子域/路径后缀、`@`、fragment、`localhost` 通配）、`state` 缺失/可重用、`scope` 越权、`code` 重放/未绑定 client、PKCE 降级/缺失、`id_token` 签名未校验（`alg:none`、JWKS 混淆）、`nonce`/`aud`/`iss` 未校验、预注册账号接管（未验证邮箱绑定）。
- **SAML**：XML 签名绕过（XSW）、`NameID` 篡改、未验签、ACS URL 重定向、`RelayState` 开放重定向、弱签名算法；用 Python/XML 脚本构造并走完流程。
- 与 `auth-bypass` 分工：JWT 算法/签名/kid 弱点归 `auth-bypass`；OAuth/SAML 流程缺陷归本技能；OAuth 同意钓鱼属 `social-eng`（仅人工授权批准后执行）。
- 验证：跟完整个跳转（`proof-first` 跟 3xx、`patchright-cli` 跟到底），断言最终登录身份或读到的目标数据；只出现错误页不算。

## 8. 验证、槽位与交接

- baseline/proof 成对；用 `traffic_search`/`traffic_get` 绑定或保留脚本输出；`record_fact` 的 detail 以 `[C级]`/`[W级]` 开头（分级按 `finding-gate`），打 `[槽位:endpoint]` / `[槽位:identity]` / `[槽位:credential]` / `[槽位:write]`。
- 缺口写 fact + `[交接]`，由 planner `add_intent`（`parent_ids` 指向 fact 节点 id）；finding 按 `finding-gate`、终态按 `proof-first`、交付按 `weaponize`。

## 9. 常见误判与出口检查

- 有缓存头 ≠ 可投毒，必须看到污染后的缓存响应或受害者数据。
- CORS `*` 无凭据不算；Origin 回显但无敏感数据不算。
- WebSocket 101 只证明可达，要跨站读到数据或执行动作。
- 走私单次超时/异常不算稳定，重复复现并能取出第二个响应才记 `[C级]`。
- Host 在自己请求里回显不等于利用，要证明进入邮件/缓存/重置链接。
- SAML/OAuth 错误页 ≠ 绕过，必须拿到身份或数据。

```
[ ] 走私/缓存/Host/CORS/WS/H2/OAuth 各面按信号核对过，未测面写明原因
[ ] 每个命中都有 baseline + proof 与 C 级证据
[ ] 缓存/Host/走私影响有受害者侧、缓存或第二响应证据，不是仅自己请求回显
[ ] 跨域/WS 验证使用真实受害者登录态
[ ] OAuth/SAML 已跟完跳转并断言最终身份或数据
[ ] 槽位与交接段齐全，finding 按 finding-gate，交付按 weaponize
```
