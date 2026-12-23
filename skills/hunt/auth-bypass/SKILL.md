---
name: auth-bypass
description: 认证与权限绕过的枚举清单：401/403 后的路径变体、代理头与内部头伪造、JWT 算法与密钥弱点、会话固定与重放、旧版本前缀，以及每种绕过成立后的验证与取证要求。适用于遇到 401/403、API 网关、或前后端鉴权不一致的目标。
---

# 认证绕过清单（403 不是终点，是起点）

看到 401/403 就换目标，是自动化渗透里最贵的习惯。403 只说明**这条请求被拦了**，不说明**这个功能被保护了**——大多数绕过发生在「同一条逻辑、不同的表达方式」。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 请求/响应出现自定义身份头（`X-User-Id` / `X-Forwarded-For` 类）→ 立即按本技能做头伪造与对照。
- 同端点出现 401 vs 403 差异 → 立即跑路径 / 方法 / 版本变体。
- `OPTIONS` 暴露未声明方法 → 立即用该方法重放并验证终态。

判据与收口：三问按 `finding-gate`，终态断言按 `proof-first`，槽位/交接按 `chain-synth`。

## 1. 先分类：403 是哪种拦法

| 现象 | 含义 | 方向 |
| --- | --- | --- |
| 401 + `WWW-Authenticate` | 未认证 | 认证问题 → 会话/token |
| 403 + 统一错误页 | 网关/中间件按规则拦 | 表达方式变体、头伪造 |
| 403 只在某方法出现 | 路由级鉴权，方法间不一致 | 换方法 |
| 403 只在某版本出现 | 旧版本没接中间件 | 版本回退 |
| 200 但 body 是错误结构 | 应用层拒绝 | 参数/角色/对象级权限校验 |

## 2. 路径与方法变体（成本最低，先试）

```
/api/admin/users        → 403
/api/admin/users/       → 尾斜杠
/api/admin/users/.      → 点段
//api//admin//users     → 双斜杠
/api/admin/users%2f     → 编码斜杠
/API/ADMIN/USERS        → 大小写
/api/admin/users.json   → 扩展名
/api/v1/admin/users     → 版本
/api/admin/users;.css   → 分号截断
```

方法也要全试：`GET` 被拦不代表 `POST/PUT/PATCH/HEAD/OPTIONS` 也被拦。`OPTIONS` 常返回 `Allow` 头，直接告出可用方法。

## 3. 头伪造（网关信任问题）

按命中率排序，一次只加一个，避免混淆变量：

```
X-Forwarded-For: 127.0.0.1
X-Real-IP: 127.0.0.1
X-Originating-IP: 127.0.0.1
X-Forwarded-Host: localhost
X-Forwarded-Proto: https
X-Original-URL: /api/admin/users
X-Rewrite-URL: /api/admin/users
X-HTTP-Method-Override: GET
X-User-Id: 1
X-Remote-User: admin
```

能伪造 `X-Original-URL`/`X-Rewrite-URL` 的目标，通常前面有按路径匹配的 WAF 或鉴权。

**Host 头与代理头分工**：Host 头攻击（密码重置/邀请链接投毒、缓存投毒、虚拟主机与路由绕过）的完整验证归 `web-protocol`；本节只做与鉴权绕过相关的代理头/内部头伪造，命中后按本节验证流程取证。

## 4. JWT / token 弱点

| 手法 | 判据 |
| --- | --- |
| `alg: none` + 去掉签名 | 服务端仍接受 |
| 空签名 / 弱签名 | 常见密钥：`secret`、`changeme`、项目名 |
| 算法混淆 HS256↔RS256 | 用公钥当 HMAC 密钥签名被接受 |
| `kid` 注入 | `kid=../../dev/null`、`kid` 指向可控文件 |
| `jwk` 头注入 | 服务端信任 token 自带的公钥 |
| 声明篡改 | `role`、`sub`、`tenant` 改动后被接受 |
| 过期不校验 | `exp` 改到过去仍可用 |

拿到签名密钥后，先签一个**普通用户**的 token 验证可用，再签管理员——两步都做，证明的是「伪造能力」而不只是「猜中密钥」。

## 5. 会话类

- **固定**：登录前后 session id 不变 → 先拿一个未认证 session，诱导目标登录。
- **重放**：登出后旧 token 仍有效。
- **越权复用**：低权限 token 访问高权限接口（配合 `hidden-surface`）。
- **记住我**：`remember_token` 可预测或不过期。

## 6. 验证与取证

```
1. 对照组：同一请求不带绕过手段 → 403（保存为 baseline）
2. 实验组：加一种绕过 → 200 且 body 含管理数据（保存为 proof）
3. 只改一个变量：只加一个头/换一个路径，避免"组合生效但不知道哪个起作用"
4. 复现：换一个新目标对象再试，排除缓存
```

`traffic_refs` 里 baseline 与 proof 必须成对；`evidence` 写清「加了哪个头 / 换了哪段路径」。

## 7. 常见误判

- **200 是 WAF 挑战页**：body 是 HTML 且含 challenge 字样，不是绕过成功。
- **200 是 SPA fallback**：任何路径都回 index.html。
- **403 变 500**：说明绕过了鉴权但打崩了业务，属于「疑似」，需要构造正确参数再确认。
- **只在当前 IP 生效**：网关白名单基于来源 IP，换网络就失效——写进前置条件。

## 7.5 收口

绕过 401/403 后进入管理/调试/上传接口 → `hidden-surface` / `upload-hunt` / `rce-hunt`；JWT/会话伪造后能访问 URL 抓取/查询接口 → `ssrf-hunt` / `inject-hunt`；CORS 误配、请求走私、缓存投毒、WebSocket 与 OAuth/OIDC/SAML 流程问题 → `web-protocol`。绕过成功 = 一个 `[槽位:endpoint]`，如果拿到的 token 能换身份同时产出 `[槽位:identity]`；按 `chain-synth` 记账并继续按攻击升级阶梯拿到管理数据或命令回显，别把"绕过了一个 403"当成终点。
