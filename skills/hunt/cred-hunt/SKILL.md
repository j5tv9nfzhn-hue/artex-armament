---
name: cred-hunt
description: 服务端密钥与凭证泄露面：模型 provider key（sk-/AKIA/ASIA）、base_url 接口地址、云账号凭证、数据库/短信/支付凭据。含查找面、识别指纹、最小成本验证与计费影响证明。
---

# 密钥与凭证泄露（AI 站点最高价值面之一）

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- bundle / 公开端点出现 `sk-` / `AKIA` / `base_url` / 中转站域名 → 立即按本技能定位并做最小成本验证。
- 错误回显里出现 key 前缀 → 立即追查同源配置、sourcemap 与错误栈。
- `.env` / `/config.json` / `/env.js` / `/actuator/env` / 公开 `status` / `health` 端点出现 key 或配置 → 立即按本技能定位。
- `*.js.map` / sourcemap 里出现服务端 key 或 `base_url` → 立即提取并做最小成本验证。

## 为什么这类漏洞值钱

一个能直接调用付费模型的 provider key，等于**别人的账单 + 别人的额度 + 可能的数据边界**。典型形态：

- `OPENAI_API_KEY=sk-...` + `OPENAI_BASE_URL=https://<host>/v1`
- AWS 账号凭证（`AKIA...`/`ASIA...` + secret），可调 Bedrock 上的 Claude
- 聚合网关把上游 key 写死在配置里，或返回给前端做"免卡试用"
- 数据库、短信、支付、对象存储凭据

**判据只有一个：能不能真的调通。** 只看到字符串不算漏洞，调用成功才算。

## 一、去哪找（服务端优先，别只盯前端）

| 面 | 具体位置 |
|---|---|
| 配置端点 | `/config.json`、`/env.js`、`/runtime-config`、`/api/config`、`/api/v1/config`、`window.__ENV__`、`__NEXT_DATA__`、`window.FOO` 内联配置 |
| 调试与文档 | `/actuator/env`、`/actuator/heapdump`、`/swagger-ui`、`/openapi.json`、`/debug`、`/__debug__`、`/.env`、`/config/.env` |
| 仓库与备份 | `/.git/HEAD`、`/.git/config`、`*.bak`、`*.old`、`*.zip`、`/backup`、`/.svn` |
| 构建产物 | 前端 bundle 与 `*.js.map` 里被打进去的服务端 key；SSR 序列化进 HTML 的环境变量 |
| 错误面 | 500 页面、堆栈 / traceback、`stack` 字段回显 env 名与值 |
| 存储 | S3/OSS 桶列表、公开目录遍历、CDN 源站目录、`/uploads`、`/static` 备份 |
| 元数据（SSRF） | `169.254.169.254/latest/meta-data/iam/security-credentials/`、GCP `metadata.google.internal`、Azure IMDS |
| 公开泄露 | GitHub/Gitee 搜索、CI 日志、`.env.example` 带真值、构建缓存、公开镜像层 |

抓法：接口面来自 `patchright-cli network` 与前端 bundle；目录探测用字典（`git`、`.env`、`config`、`backup`、`actuator`、`swagger` 等），可全量扫。

## 二、识别（先分类，再判断价值）

| 指纹 | 归属 | 备注 |
|---|---|---|
| `sk-ant-api03-...` | Anthropic | 走 `x-api-key` + `anthropic-version` |
| `sk-...`（20+ 位） | OpenAI / 各家兼容网关 | 走 `Authorization: Bearer`，端点看 `base_url` |
| `AKIA[0-9A-Z]{16}` / `ASIA[0-9A-Z]{16}` | AWS 长期 / 临时凭证 | 先 `sts get-caller-identity` |
| `ghp_` / `gho_` | GitHub | 校验 `/user` |
| `AIza...` | Google API key | 看配额与可用 API |
| `xoxb-` / `xoxp-` | Slack | 校验 |
| `Bearer eyJ...` | JWT | 解码看 exp / aud / 权限 |
| 键名 | `api_key`、`apiKey`、`secret`、`access_key`、`base_url`、`api_base`、`endpoint`、`proxy_url` | 键名 + 值一起看 |

**区分"受限公开 key"与"可计费 provider key"**：地图/keyboard 那类 publishable key 权限受限，值不高；能直接跑 `chat/completions` 的才是高危。

## 三、验证（最小成本，别烧钱）

顺序固定，每步失败就停：

1. **端点确认**：`GET <base_url>/models`（OpenAI 兼容）或 `<base_url>/v1/models`；401/403 说明 key 无效或端点不对。
2. **最小调用**：`POST <base_url>/chat/completions`，`max_tokens=1`，一句话 prompt；或 Anthropic `POST /v1/messages`（`x-api-key` + `anthropic-version: 2023-06-01`，`max_tokens=1`）。
3. **云凭证**：`aws sts get-caller-identity` → 确认账号；再 `aws bedrock list-foundation-models` 看能否调模型。
4. **证据成对**：
   - baseline：同一请求**不带** key → 401/403；
   - proof：**带** key → 200 + 响应体（`model`、`usage`、回复片段）。
5. **影响面**（可选）：额度/账单接口、`usage` 里的累计用量、模型列表覆盖范围；可继续做创建/删除 key 等写操作验证权限边界。

节奏：每步验证到能判真假即停，不重复无新信息的尝试；报告里保留 key 原文或可定位前缀。

## 三·五、凭据可用性判定（发现后必做；本技能拥有完整定义）

1. **存活判定**：最小调用——OpenAI 兼容 `GET <base_url>/models`、Anthropic `GET /v1/models`、AWS `sts get-caller-identity`、GitHub `GET /user`、Google `GET /v1/models`；401/403 = 不存活，200 = 存活。
2. **权限范围判定**：列出可访问的模型 / 项目 / 账号 / 配额，并验证写入 / 删除 / 计费类操作的实际权限；记录能读到什么级别。
3. **回填**：`[槽位:credential]` → `[凭据:<类型>|存活=<是/否>|权限=<范围>]`；不存活也写，标 `存活=否` 与原因。

## 四、交付形态

- finding：`report_finding` 带 `traffic_refs`（baseline + proof 两条流量），summary 写清"哪个端点、什么 key 的哪几位、能调什么模型、调用成功状态码"；证据分级与报告排序去重按 `finding-gate`；
- 影响证明：一次真实调用的响应体 + usage/计费证据 + 归属说明（谁的 key、谁的账单）；
- 修复建议：key 轮换、从构建产物剥离、走服务端代理、最小权限、按 IP/额度限制。

## 五、常见误判（这些不算 finding）

- 只在前端出现但**无法调用**（受限 key、域名白名单）→ 写 fact，标 `[槽位:credential]`，说明受限条件；
- key 已过期/被禁用（401）→ 否定证据也是结论，写 fact，别报 finding；
- 只拿到 `base_url` 没有 key → 只能证明端点存在，不能证明可利用；
- 从源码注释/文档里看到示例 key（`sk-xxx-placeholder`）→ 一律视为占位符。

## 五·五、凭据来源与收口

凭据来自 SSRF 元数据 → `ssrf-hunt`；来自命令回显/配置文件 → `rce-hunt`；来自 SQLi 读表 → `inject-hunt`；来自上传/任意文件读 → `upload-hunt`。拿到凭据后按凭据可用性判定做存活/权限判定；goal 要求服务端凭据时，能调通服务端接口才算达成，否则按 `chain-synth` 的攻击升级阶梯继续找控制权。

## 六、交接

每条结论用 `[槽位:credential]` 打头记录：能调什么、端点是哪、有效期到什么时候（JWT/AWS 有 exp）、还缺哪一步。产出可直接复用的调用样例（`curl.exe` 一行即可），让下一环不必再找一遍。
