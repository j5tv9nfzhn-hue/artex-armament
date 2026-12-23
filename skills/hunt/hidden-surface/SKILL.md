---
name: hidden-surface
description: 隐藏接口验证清单：端点采集按 ARTEX 官方 api-recon，本技能用「前端可见性 × 后端鉴权」四象限验证隐藏接口是否裸奔，含管理员对照组、常见漏法、方法/版本/批量差异与前端字段提权指针（字段提权归 business-logic）。
---

# 隐藏接口验证（前端藏起来 ≠ 后端拦住了）

「管理接口在前端菜单里看不到」是**产品设计**，不是安全控制。真实系统里最常见的高危来源就是：前端按角色隐藏了入口，后端却忘了加鉴权。这类点单看只是「疑似」，一旦串上身份线索就是 critical。本技能只负责**验证**隐藏接口，端点采集不在这里重复。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 出现 `/graphql`、`*.js.map` / `sourceMappingURL`、`/swagger`、`/openapi.json`、`/v3/api-docs`、`robots.txt`/`sitemap.xml` 差集、`.git`/`.env` → 端点采集按 ARTEX 官方 `api-recon`，拿到端点集合后立即做本技能四象限验证。
- bundle 路由表与 sitemap 出现差集 / 公开 bundle 出现未上线路由（`/admin`、`/internal`、调试开关）→ 立即做四象限验证。
- 已知存在管理端/内部接口、但前端入口被角色隐藏或只在特定状态出现。

判据与收口：三问按 `finding-gate`，终态断言按 `proof-first`，槽位/交接按 `chain-synth`。

## 1. 端点集合（按 api-recon）

端点采集与还原（JS bundle、sourcemap、路由表、Swagger/OpenAPI、GraphQL introspection、robots/sitemap 差集）按 ARTEX 官方 `api-recon`（worker/auto/pentest 可见）；本技能只消费 `api-recon` 产出的端点集合与 `traffic_search {host, contains:"/api/"}` 的实际流量做验证。

## 2. 前端可见性 × 后端鉴权：四象限

对每个端点回答两个问题：**前端有没有暴露入口**、**后端有没有拦住**。

| | 后端拦住 | 后端放行 |
| --- | --- | --- |
| **前端可见** | 正常 | 有入口但无角色限制 → 垂直越权（见 `idor-hunt`） |
| **前端隐藏** | 正常（产品分层） | **本技能的目标：裸奔的管理面** |

判定动作（每个端点跑一遍，记录状态码 + 响应体特征）：

```
匿名      → GET  /api/admin/users
普通用户  → GET  /api/admin/users     （带 A 账号 token）
普通用户  → POST /api/admin/users     （若 GET 被拦，换方法再试）
管理员    → GET  /api/admin/users     （对照组：确认这个端点本身是好的）
```

**必须带管理员对照组**：如果管理员也 404，说明端点是错的（拼错、版本不对），不是「裸奔」。

## 3. 常见漏法（按命中率排序）

- **只有前端做了角色判断**：菜单按 `role==='admin'` 隐藏，接口只校验「已登录」。
- **方法差异**：`GET` 有鉴权中间件，`POST/PUT/DELETE` 走另一条路由没挂。
- **路径变体**：`/api/admin/` 被拦，`/api//admin/`、`/api/admin/.`、`/api/Admin/`、`/api/v1/admin/` 放行（中间件按前缀匹配，路由按规范化匹配）。
- **旧版本**：`/v3/admin` 拦了，`/v1/admin` 没拦。
- **批量/导出**：`/api/admin/export`、`/api/users/bulk` 往往只校验登录。
- **GraphQL**：`query { users { ... } }` 不做字段级鉴权，前端只是不渲染。
- **网关与路由不一致**：只在网关拦了部分前缀，或内部路由信任 `X-Forwarded-For` / 自定义头（头伪造归 `auth-bypass`）。
- **前端字段信任**：JS 里有 `role`、`permissions`、`tenantId`，且请求体里也带 → 交 `business-logic` 做批量赋值/角色字段提权验证。

## 4. 前端字段 → 提权（交 business-logic）

JS 里出现 `role` / `permissions` / `tenantId` 等内部角色字段时，本技能只负责发现字段与写入接口；批量赋值/角色字段提权的验证路径归 `business-logic`（第 4 节）。

## 5. 链上的位置（深度来源）

这条技能产出的通常是**链的中段**，单独价值有限：

```
订单/文件越权（idor-hunt）→ 枚举出他人 user_id
        ↓
JS 里拿到 /api/admin/* 与 role 字段（api-recon 采集 + 本技能）
        ↓
校验缺失的管理端点（本技能）
        ↓
篡改 role 拿到管理员能力（business-logic）
        ↓
影响升级为 critical（weaponize 出证明包）
```

命中后按 `chain-synth` 的槽位规则记账：**端点槽位**（可访问的管理接口）、**身份槽位**（可篡改的角色字段）、**数据槽位**（读到的管理数据）。

## 5.5 收口

发现上传/导入/模板/调试接口 → `upload-hunt` / `rce-hunt`；发现 URL 抓取/图片代理/webhook → `ssrf-hunt`；发现导出/报表/查询接口 → `inject-hunt`；发现代理头/路径变体 → `auth-bypass`。隐藏管理面拿到管理数据 → 控制权证明（按 `finding-gate`）；能改模板/配置 → 继续验证命令回显 `[槽位:exec]`。

## 6. 误判

- **404 ≠ 不存在**：方法不对、版本不对、需要特定头（`X-Requested-With`、`Accept: application/json`）都会 404。
- **SPA fallback 200**：任何路径都返回 index.html 的站点，200 不代表端点存在——看 `Content-Type` 和 body 是不是 HTML。
- **403 是鉴权在工作**：别把 403 记成漏洞；要试的是绕过（见 `auth-bypass`），不是把它当结论。
- **429/503**：限流生效，换槽位或换出口再打。

## 7. 出口检查

```
[ ] 端点集合来自 api-recon 与已抓流量，不靠猜路径
[ ] 每个候选端点都有「管理员对照组」结果
[ ] 四象限里每一格都有实际请求支撑，不是推测
[ ] 命中项拿到了管理侧数据（不是「可能有」）
[ ] 前端字段已交 business-logic 验证落库与权限变化
[ ] 证据按 baseline/proof 成对绑定，端点与身份都写清楚
[ ] 面优先级按 chain-synth（[面:<url>] + 相对优先级依据）
[ ] 证据分级按 finding-gate（C 级才报已证实 finding）
```
