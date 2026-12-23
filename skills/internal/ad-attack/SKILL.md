---
name: ad-attack
description: Active Directory 域渗透清单：Kerberos（AS-REP roasting / Kerberoasting / 票据 / 委派）、NTLM relay 与 coerce、LDAP 与 BloodHound 枚举、ADCS ESC1–ESC8、DCSync、ACL 滥用与域控接管。
---

# 域渗透（Active Directory）

本技能只负责**域内（AD）攻击**：拿到域线索/域用户/域控可达后，枚举域结构、滥用 Kerberos 与证书、提权到域管。内网主机与端口发现、凭据复用型横向归 `internal-recon`；本机/容器/云 IAM 提权归 `privesc`；LDAP 注入类 payload 归 `inject-hunt`；凭据可用性判定归 `cred-hunt`。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 出现域名、域控主机、LDAP/Kerberos 端口或 `[槽位:identity]` 中的域用户/服务账户。
- SMB 共享/`net view`/`nltest` 显示域环境；SPN、ADCS、Exchange、`krbtgt` 等关键词。
- 已拿到域用户 hash/密码/ticket，需要升级到域管或横向到域控。

判据与收口：三问按 `finding-gate`，终态断言按 `proof-first`，槽位/交接按 `chain-synth`，Windows 命令按 `win-exec`。

## 1. 域与身份枚举

- 基础：`whoami /all`、`systeminfo`、`nltest /dclist:<domain>`、`Resolve-DnsName -Type SRV _ldap._tcp.dc._msdcs.<domain>`、`net group "Domain Admins" /domain`。
- PowerShell AD 模块：`Get-ADDomain`、`Get-ADUser -Filter * -Properties *`、`Get-ADGroup -Filter * -Properties Members`、`Get-ADComputer -Filter *`、`Get-ADTrust -Filter *`。
- LDAP：`ldapsearch -x -H ldap://<dc> -D '<user>' -w '<pass>' -b 'DC=target,DC=com' '(objectClass=user)'`，关注 `userAccountControl`、`servicePrincipalName`、`msDS-KeyCredentialLink`、`description`、`memberOf`。
- BloodHound 思路：SharpHound / `bloodhound-python` 采集，分析到 Domain Admins 的最短路径、可写 ACL、会话与委派；Windows 上可用 Python/impacket 脚本或 PowerShell 等价手段。
- 新发现的域主机/域控/用户先 `insert_assets` 登记（type 必填），结论写 `[槽位:identity]`/`[槽位:network]`。

## 2. Kerberos

| 手法 | 条件 | 动作/工具思路 |
| --- | --- | --- |
| AS-REP roasting | 账户未要求预认证（`DONT_REQ_PREAUTH`） | `GetNPUsers.py <domain>/ -usersfile users.txt -dc-ip <dc>` / `Rubeus asreproast` → 离线破解 |
| Kerberoasting | 服务账户有 SPN | `GetUserSPNs.py <domain>/<user>:<pass> -dc-ip <dc> -request` / `Rubeus kerberoast` → 离线破解 |
| 黄金票据 | 已有 `krbtgt` hash | 伪造 TGT（mimikatz `kerberos::golden` / impacket ticketer 思路），访问域内资源验证 |
| 白银票据 | 已有服务账户 hash | 伪造服务票据访问目标服务（HTTP/SMB/CIFS 等）验证 |
| 非约束委派 | `TRUSTED_FOR_DELEGATION` 主机/账户 | 诱导域管访问该主机后抓票据（`klist`/mimikatz） |
| 约束委派 | `msDS-AllowedToDelegateTo` | `getST.py` / `Rubeus s4u` 获取目标服务票据 |
| RBCD | 可写目标 `msDS-AllowedToActOnBehalfOfOtherIdentity` | 控制机器账户（`addcomputer.py` 或已有）→ 写属性 → `getST.py` 拿票据 |

口令喷洒/离线破解注意域账户锁定策略，不写死次数；破解出明文才按 `[槽位:credential]` 记录，拿到 hash 用票据/传递验证可用性。

## 3. NTLM relay 与 coerce

- 先看签名：SMB signing（`nmap --script smb2-security-mode` 或 `Get-SmbClientConfiguration`）、LDAP signing/channel binding、HTTP/HTTPS。
- 触发认证（coerce）：PetitPotam（EFSRPC）、PrinterBug（Spooler）、DFSCoerce、ShadowCoerce；目标为域控或高价值主机。
- 中继：`ntlmrelayx.py` 指向 LDAP(S)/SMB/ADCS/Exchange；成功拿到域对象写权限或会话后立即验证（改属性可重读、拿到 TGT/会话可用）。
- 不满足签名/中继条件时写否定 fact，转 Kerberos/ADCS 路线。

## 4. ADCS（ESC1–ESC8）

先枚举证书服务与模板：`certipy find -u <user>@<domain> -p <pass> -dc-ip <dc>` / `Certify.exe find`。

| 编号 | 缺陷 | 利用方向 |
| --- | --- | --- |
| ESC1 | 模板允许请求者指定 SAN + 客户端认证 + 可注册 | 以域管理员 SAN 申请证书 → PKINIT 拿 TGT |
| ESC2 | 模板任意用途（Any Purpose） | 申请证书冒充任意用户 |
| ESC3 | 注册代理模板 | 利用代理证书代表他人申请 |
| ESC4 | 模板 ACL 可写 | 改模板为 ESC1 配置再申请 |
| ESC5 | CA/模板对象 ACL 可写 | 改 CA 配置或模板 |
| ESC6 | CA 开启 `EDITF_ATTRIBUTESUBJECTALTNAME2` | 申请时注入 SAN |
| ESC7 | CA 管理权限可写 | 发行/吊销/改配置 |
| ESC8 | HTTP 证书端点未做 NTLM 保护 | 把 coerce 的认证中继到 `/certsrv/` 拿证书 |

申请：`certipy req ...`；用证书认证拿 TGT：`certipy auth -pfx <cert.pfx> -dc-ip <dc>`（或 PKINIT 工具）；验证 TGT 能访问目标资源，产出 `[槽位:credential]`/`[槽位:identity]`。

## 5. DCSync 与 ACL 滥用

- **DCSync**：需要复制目录权限（Domain Admins / Administrators / 显式 ACE）；`secretsdump.py <domain>/<user>:<pass>@<dc> -just-dc` 或 mimikatz `lsadump::dcsync`；拿到 `krbtgt` 与域管 hash → 黄金票据 / 直接登录域控；验证读域数据或管理操作。
- **ACL 滥用**（BloodHound 边）：`GenericAll`、`GenericWrite`、`WriteDacl`、`WriteOwner`、`ForceChangePassword`、`AddMember`、`AllExtendedRights`、`msDS-KeyCredentialLink`；测量：`Get-ACL` / `Get-DomainObjectAcl`；利用：重置密码、加入域管组、修改属性、Shadow Credentials（`certipy shadow` / Whisker）后 PKINIT 拿 TGT。
- 每次权限变更后重新读取对象确认落库，再验证新身份能访问什么（`proof-first`）。

## 6. Exchange 与域控接管

- Exchange：指纹版本（OWA/ECP 页面、响应头），已知 CVE 先确认版本与补丁再实测（利用推进按 `rce-hunt` / `web-protocol` 纪律）；Exchange 权限组（`Exchange Windows Permissions` 等）若可写 ACL → WriteDacl → DCSync。
- 域控接管判据：拿到域管理员身份并实际访问域控资源/管理操作（`\\<dc>\SYSVOL`、`Get-ADDomain` 管理写操作、DCSync 输出、`whoami` 显示域管或通过票据访问域内资源返回目标数据）；落 `[槽位:exec]` + `[槽位:credential]`。
- 交付前按 `weaponize` 留可复现命令/脚本与 baseline/proof 对照。

## 7. 槽位与交接

- `[槽位:identity]`：可用域身份、票据、可篡改/可写 ACL 的对象；`[槽位:credential]`：hash/密码/证书/krbtgt；`[槽位:exec]`：域控上的执行或管理能力；`[槽位:network]`：域控/内网主机。
- `record_fact` 的 detail 以 `[C级]`/`[W级]` 开头（分级按 `finding-gate`）；结束前写 `[交接]` 四字段；缺口写 fact，由 planner `add_intent`（`parent_ids` 指向该 fact 节点 id）。

## 8. 误判与出口检查

- 拿到 hash ≠ 能登录：SMB signing/防护可能挡住 pass-the-hash，需实际认证成功才算。
- Kerberoast/AS-REP hash 未破解或未换取可用票据前只是线索。
- 只读枚举、只看到域用户列表不算 finding；证书申请成功 ≠ 域控接管，要拿到 TGT 并访问资源。
- 改 ACL/组后必须重读并验证权限生效；失败写否定 fact 换路线（`proof-first`）。

```
[ ] 域/域控/用户/组/计算机/信任已枚举并落 fact
[ ] Kerberos 攻击面（无预认证、SPN、委派）已逐项验证
[ ] SMB/LDAP/ADCS 签名与中继条件已核对，coerce+relay 有实际命中
[ ] ADCS 模板已枚举，ESC 类型按条件实测并拿到可用证书/TGT
[ ] DCSync/ACL 路径有变更后重读与访问验证
[ ] 域控接管有 C 级证据（命令输出/票据访问/域数据）
[ ] 已按 chain-synth 打槽位并写交接段，finding 按 finding-gate，交付按 weaponize
```
