---
name: account-register
description: 网站账号注册与邮箱验证：注册/登录/验证码/邮箱验证/邀请码/试用注册/邮箱域名限制时加载。选临时邮箱（catchmail.io / puretempmail.com / tempmo.com / 教育临时邮箱 edumail.bz；只收 Microsoft/Google 后缀用 temp.tf / emailmux.com；mail.tm 已弃用），完成注册、收码、登录态落库与 A/B 双账号，注册后立刻打高价值面。
---

# 网站账号注册与邮箱验证（注册只是入口，不是目标）

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 目标站要注册 / 登录才能进功能面：出现 注册 / sign up / register / login / verify email / 验证码 / 邮箱验证 / 邀请码 / 试用 / 免费额度 / 绑定邮箱 入口或接口。
- 已有账号但需要第二个账号做 A/B 对照（IDOR / 越权 / 业务逻辑 / 双花 / 权限对照）。
- 注册被邮箱域名限制：只收 Gmail / Outlook / Microsoft / Google 后缀，或只收 .edu 教育域。
- 验证码收不到 / 邮箱被拒 / 域名被拉黑 / 提示 disposable email not allowed。

## 1. 选邮箱（按站点限制分流）

| 服务 | 地址 / 域名 | 收件方式 | 保留 / 限制 | 适用 |
| --- | --- | --- | --- | --- |
| catchmail.io（首选，可脚本化） | 任意地址 `@catchmail.io`（或自有域名 MX → `smtp.catchmail.io`） | API base `https://api.catchmail.io`：`GET /api/v1/mailbox?address=<addr>&page=&page_size=` 列邮件；`GET /api/v1/message/{id}?mailbox=<addr>` 读正文（text/html/attachments）；`DELETE /api/v1/message/{id}?mailbox=<addr>` 删邮件；附件用返回的 `download_url` | 匿名限速 1 请求/20 秒/IP，429 按 `Retry-After` 等待；空收件箱返回 200；`+tag` 共享基础邮箱（查询参数里 `+` 编码为 `%2B`）；无需注册 | 通用首选；协议注册、脚本轮询 |
| puretempmail.com（网页收件箱） | 自有单一域名 | 网页收件箱，打开即用，实时刷新 | 收件箱 1 小时、可 `+1 hr` 延长到 24 小时；只收不发 | 不想写脚本、快速收码 |
| tempmo.com（网页收件箱） | 随机 10 位地址 | 网页收件箱，每 5 秒刷新，自动提取验证码 | 24 小时删除；key 持有者可认领自定义名字（私有），无 key 用随机地址 | 网页收码、自动提取验证码 |
| 公共教育临时邮箱 edumail.bz | 教育风格域名（`.edu.pl` 子域等） | 网页收件箱，验证码高亮 / 确认链接 | 免费 10 分钟自动删除、每日约 20 个地址；**不是真实大学**，SheerID / UNiDAYS 类学籍验证过不了；备选 edu-mails.com | 只收 .edu 教育域的站点 |
| temp.tf | outlook.com / hotmail.com / gmail.com / high.edu.pl 地址 | 网页收件箱，无需注册 | plus 别名 + Gmail 点号变体 + edu 地址；收件箱随底层账号存活 | 只收 Microsoft / Google 后缀的白名单站点 |
| emailmux.com | gmail / outlook / hotmail / icloud 地址 | 网页收件箱 | 24 小时保留；可用 Custom Email 复用同一邮箱 | 只收 Microsoft / Google 后缀的白名单站点 |

- **mail.tm：已弃用，不要再用**。Okta / Auth0 威胁情报（2026-11）指出 AI agent 注册时首选 mail.tm，其域名被大规模标记 / 封禁（uberip.com / maxxspace.com / fldubai.com 等轮换），公开 API `/domains` 只轮换单个域名；很多站点直接拉黑，注册即被识别为自动化攻击。
- 选择顺序：默认 catchmail.io → tempmo.com → puretempmail.com → temp.tf / emailmux.com（Gmail / Outlook 后缀）→ 教育域 edumail.bz。被拒的域名记进 fact，避免下一个 worker 重复踩坑。

## 2. 注册流程（标准动作）

1. **看注册页 / 接口**：要哪些字段（邮箱 / 密码 / 用户名 / 邀请码 / 手机号 / 验证码 / 条款）、是否邮箱验证、是否手机验证、是否人机验证（Turnstile / reCAPTCHA / hCaptcha → patchright-cli 真实浏览器 + 持久 profile）。
2. **生成地址**：`catchmail.py new` 或网页服务；把地址 + 服务写进 fact（`[槽位:identity]`）。
3. **提交注册**：协议优先——`curl.exe` / Python 写 `.py` 文件（按 win-exec：先 Write 成 `.py`、`python -m py_compile` 语法检查、`python -X utf8` 运行）；需要 JS / 人机验证用 patchright-cli。
4. **收验证码**：catchmail API 轮询遵守限速（`catchmail.py wait`）；网页邮箱用 patchright-cli 打开收件箱；提取 6 位数字 / 确认链接，收到立刻用（验证码有时效）。
5. **登录并保存会话**：cookie / token / storage_state 落 evidence；凭据写 fact `[槽位:identity]`。
6. **双账号 A/B**：用不同服务 / 不同地址注册 A、B 两个账号，分别落库，用于 IDOR / 越权 / 业务逻辑对照。
7. **注册后立刻打高价值面**：会话 / 消息 / 订单 / 卡密 / 订阅 / 额度 / 邀请 / 团队空间 / API key / 管理接口——按站点类型与模板高价值面；不要停在「注册成功」。

## 3. 常见拦截与处理

| 拦截 | 处理 |
| --- | --- |
| 域名被拒（email domain not allowed / disposable email） | 按顺序换服务：catchmail → tempmo → puretempmail → temp.tf / emailmux（Gmail / Outlook 后缀）→ 教育域；记录被拒域名避免重复 |
| 验证码收不到 | 等队列延迟、检查地址拼写、重发一次（注意冷却）、换服务、看垃圾箱 |
| 激活邮件迟迟不到（如 Brevo 在 catchmail 被压制，frgptbrevo / frgptbrv2 未达；换 tempmo.com 后 ~90s 到达，fact #181） | 换 tempmo / puretempmail 再试，不要在同一邮箱服务上反复重注册 |
| 需要手机号 | 记录 `[交接]`（需要手机号 / 接码），不要卡住；有短信池按「手机号 / 邮箱接码」模板处理，否则换不需要手机号的面 |
| 人机验证 | patchright-cli 持久 profile，不要硬刷 |
| 429 / 频率限制 | 退避（`Retry-After`）、换服务 / 换出口 |
| 注册接口报错 | 看响应体按报错改参数，不要原样重试 |

## 4. 工具与脚本

- 本技能目录下的 `catchmail.py`（stdlib only，路径见 invoked-skill 消息里的 path）：
  - `new` 生成随机地址；`inbox --address` 列邮件；`read --address --id` 读正文；`code --address` 提取验证码 / 链接；`wait --address` 轮询等新邮件（默认间隔遵守 catchmail 匿名限速，429 按 `Retry-After` 等待）。
  - 调用：`python -X utf8 <技能目录>\catchmail.py ...`。
- 网页邮箱用 patchright-cli 打开收件箱。
- 所有脚本先 Write 成 `.py` 再跑（按 win-exec）。

## 5. 落库与交接

- `[槽位:identity]` fact 示例：`[C级] [槽位:identity] 账号A: email=... service=... password=... 登录态=... 权限=...`
- `[交接]` 四字段（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）。
- 注册失败 / 被拒也写 fact（W级 / C级），避免下一个 worker 重复踩坑。

## 6. 边界（指针，不重复）

- 注册只是入口不是目标；拿到账号后继续打高价值面。
- 凭据可用性判定交 `cred-hunt`；越权交 `idor-hunt`；业务逻辑交 `business-logic`；认证绕过交 `auth-bypass`。
- 社工（`social-eng`）仍需人工授权，注册测试账号不属于社工。
