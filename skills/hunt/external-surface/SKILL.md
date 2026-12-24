---
name: external-surface
description: 外网暴露面与资产测绘：子域枚举（字典/证书透明/被动 DNS/JS 引用/历史快照/暴力）、端口与服务扫描、TLS/证书、指纹、子域接管、云存储桶/OSS、备份与源码泄露、管理面与边界设备、版本→CVE 线索、邮件安全（SPF/DKIM/DMARC）。
---

# 外网暴露面与资产测绘（先把外网资产看全）

Web/API 清单技能回答「怎么打」，本技能补「外网到底暴露了什么」：子域、端口、TLS、指纹、接管、泄露、边界设备、版本线索与邮件安全。公开信息、开放端口、版本号本身不是 finding；实测到影响才按 `finding-gate` 三问报。产出统一打 `[槽位:endpoint]` / `[槽位:network]` / `[槽位:credential]`。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 开局只有根域/站点名，需要把外网资产面展开。
- 看到子域、CNAME、证书 SAN、开放端口、TLS 异常、边界设备登录页、组件版本、`/robots.txt`、`.git`/`.env`/备份文件。
- 已有站点打不动，需要找同主体的旧/边缘/测试资产作为入口。

判据与收口：三问按 `finding-gate`，终态断言按 `proof-first`，槽位/交接按 `chain-synth`，Windows 命令按 `win-exec`。

## 边界（指针，不重复）

- `social-recon`：公开渠道 OSINT（dorks、招聘、博客、备案、历史快照、人员、供应链、维护方画像）。本技能负责**面向目标的技术测绘**（子域/端口/TLS/指纹/接管/泄露/边界设备/邮件安全），人员与维护方画像不看。
- `api-recon` / `hidden-surface`：前端接口采集（JS bundle/sourcemap/路由表/UI 触发点）与隐藏接口四象限验证；本技能只到主机/服务/版本/泄露面。
- `cred-hunt`：泄露凭据的存活与权限判定；本技能发现 `.env`/`.git`/配置里的凭据线索后交 `cred-hunt`。
- `rce-hunt` / `inject-hunt` / `web-protocol` / `internal-service`：版本→CVE 与路径线索的实测和利用；本技能只给指纹/版本/入口线索。
- `internal-recon`：拿到内网可达后的侦察；本技能产出的 `[槽位:network]` 可作为入口。

## 1. 子域枚举（多源交叉）

- **字典/暴力**：常见命名（`www`、`api`、`admin`、`dev`、`test`、`staging`、`vpn`、`mail`、`oa`、`erp`、`git`、`jenkins`、`nacos`、`k8s`、`mq`、`db`、`monitor`、`status`、`static`、`cdn`…）+ 自有字典；先 `Resolve-DnsName`/Python 并发解析脚本（落 `.py`，`python -X utf8`）确认解析，再决定是否抓 HTTP。
- **证书透明**：crt.sh（`%.target.com`）、Censys/Shodan 思路。
- **被动 DNS**：SecurityTrails/VirusTotal/微步等公开数据或历史 DNS 记录。
- **JS 引用**：首页与公开 JS 里的域名、API host、对象存储、CDN 域（`curl.exe` 拉取 + 正则提取；完整 bundle 采集按 `api-recon`）。
- **历史快照**：Wayback Machine、archive.today 的旧子域/旧接口。
- **关联反查**：MX/TXT/SPF、IP/ASN 反查、证书 SAN；备案主体与人员线索交 `social-recon`。
- 每个新子域先 `list_assets` 查重再 `insert_assets` 登记（type 必填）；解析成功不等于可测，先看响应归属（CDN/停放页/第三方）。

## 2. 端口与服务扫描

- 常见端口优先（80/443/8080/8443/22/3389/21/25/53/110/143/445/3306/5432/6379/9200/2375/6443/8500/8848/2181/27017/5672/15672/5601/3000/9000/5985 等），再按时间与目标范围扩全端口。
- Windows：Python socket 并发脚本（`python -X utf8`）或 `Test-NetConnection`；`nmap.exe`/`masscan` 若已装先用 `Get-Command` 确认。
- 记录 banner/服务/版本；端口开放只是可达，不等于漏洞；服务利用归 `internal-service` / `rce-hunt` 边界。结果写 `[槽位:network]`。

## 3. TLS / 证书

证书 SAN（新子域）、过期/自签、弱协议（TLS 1.0/1.1）与弱套件、域名不匹配、CNAME 指向与源站暴露（历史 DNS/证书/子域探测到源站 IP）；信息写 fact 并作为 `[槽位:network]`。

## 4. 指纹识别

HTTP 头（`Server`、`X-Powered-By`、`Via`）、favicon hash、robots.txt、页面特征、JS 框架、Cookie 名、错误页、默认路径（`/actuator`、`/swagger`、`/.git` 只记线索，接口验证按 `hidden-surface`）；输出组件+版本 → CVE 线索。

## 5. 子域接管

- CNAME 指向已下线服务：S3/OSS、GitHub Pages、Heroku、Azure、CloudFront、Shopify、Tumblr、WordPress 等；响应特征（`NoSuchBucket`、`There isn't a GitHub Pages site here`、`NoSuchWebsite` 等）。
- 判据：CNAME 悬空 **且** 能在该服务上注册同名资源并返回自己的 marker（可控内容落地）才算接管；只有悬空未落地写 `[W级]` 线索。

## 6. 云存储桶 / OSS

前端引用与命名猜测（`bucket.oss-cn-*.aliyuncs.com`、`s3.amazonaws.com`、`storage.googleapis.com`、Azure Blob、COS）；匿名列桶（`?list-type=2`/`?prefix=`）、读对象、找备份/配置/凭据；有写权限时上传 marker 并独立取回；读到的凭据交 `cred-hunt` 判定。

## 7. 备份 / 源码泄露

`/.git/HEAD`、`/.git/config`、`/.svn/entries`、`/.env`、`/.env.bak`、`config.php.bak`、`backup.zip`、`db.sql`、`wwwroot.tar.gz`、`/swagger`、`/actuator/env`（接口侧验证归 `hidden-surface`/`cred-hunt`）。判据：取回内容含真实源码/配置/凭据；源码可用于白盒找入口、参数与密钥。

## 8. 管理面与边界设备

VPN（SSL VPN 登录页/版本）、防火墙/网关（Fortinet/SonicWall/Cisco/Palo Alto/F5 等）、堡垒机（JumpServer 等）、Confluence/Jenkins/GitLab/Nexus/Harbor/Zabbix/Grafana/Nacos 管理面。默认口令与已知 CVE 先指纹确认，再按 `rce-hunt` / `internal-service` 的实测纪律推进，本技能不重复 payload。

## 9. 版本 → CVE 线索

组件指纹（nginx/Apache/Tomcat/Spring/Shiro/Fastjson/Log4j/Struts/Exchange/Confluence/Jenkins 等）→ 对应 CVE 线索写 fact（`[W级]`），交 `rce-hunt` / `inject-hunt` / `web-protocol` / `internal-service` 实测；未实测不报 finding。

## 10. 邮件安全

DNS TXT 查 SPF（`Resolve-DnsName -Type TXT` / `nslookup.exe -type=txt`）、DKIM（`<selector>._domainkey`）、DMARC（`_dmarc`）。评分线索：SPF 缺失/`~all`/`?all`、DMARC 缺失/`p=none`、DKIM 缺失；只记录配置弱点与可伪造域线索。实际伪造邮件测试属社工钓鱼类行为，仅在 `social-eng` 人工授权批准后执行；未批准时只写事实线索，不发送。

## 11. 验证、槽位与交接

`record_fact` 的 detail 以 `[C级]`/`[W级]` 开头（分级按 `finding-gate`），打 `[槽位:endpoint]`（子域/管理面/登录口）、`[槽位:network]`（端口/源站 IP/内网线索）、`[槽位:credential]`（泄露凭据线索）；结束前写 `[交接]`；缺口写 fact 由 planner `add_intent`（`parent_ids` 指向该 fact 节点 id）；交付按 `weaponize`。

## 12. 常见误判与出口检查

- 子域解析成功 ≠ 可测资产（可能是 CDN、停放页、第三方）；先看响应归属。
- 端口开放、版本号、默认页面只是线索，不是漏洞。
- `.git` 的 403/404 不等于泄露，要看到 `HEAD`/`config`/对象内容。
- 悬空 CNAME 未实际接管不算接管；只能注册但未返回 marker 写 `[W级]`。
- 至少多源交叉（字典 + 证书透明 + 被动 DNS/JS 引用），未饱和要标注原因。

## 13. GitHub 仓库扫描护栏

- **先查大小与文件清单**：GitHub API `GET /repos/{owner}/{repo}` 的 `size`（KB）、`GET /repos/{owner}/{repo}/git/trees/{branch}?recursive=1`；先判断值不值得下载，再决定是否克隆。
- **模型权重 / 二进制不下载、不扫描**：`.bin` / `.gguf` / `.safetensors` / `.onnx` / `.pt` / `.pth` / `.model` / `.mlmodelc` / `.h5` / `.pb` / `.ckpt` / `.tar` / `.zip` / `.7z` / `.iso` / `.dmg` / `.exe` 一律跳过；模型本体不是分析对象。
- **必须克隆时**：`GIT_LFS_SKIP_SMUDGE=1 git clone --filter=blob:none --depth 1 <repo>`（PowerShell 先 `$env:GIT_LFS_SKIP_SMUDGE='1'`）；只取需要的源码文件（raw / API）；大克隆用完删除。
- 克隆前把仓库大小、文件清单与取舍理由写进 fact；克隆后清理并写 `[交接]`。

```
[ ] 子域多源枚举并去重，新资产已 insert_assets 登记
[ ] 端口/服务/TLS/证书/指纹结果已落 fact
[ ] 接管/云存储/源码泄露/备份均有 C 级验证或标 [W级]
[ ] 边界设备与管理面已识别，版本→CVE 线索已交对应技能实测
[ ] SPF/DKIM/DMARC 线索已记录；伪造邮件测试仅在 social-eng 人工授权批准后执行
[ ] 槽位与交接段齐全，finding 按 finding-gate，交付按 weaponize
```
