---
name: internal-recon
description: 内网侦察与横向移动清单：拿到内网可达点或 [槽位:network] 后的主机发现、端口服务识别、SMB/LDAP/WinRM/RDP/SSH/WMI/SNMP 枚举、域控与 DNS 发现、凭据复用与横向手段，产出下一环槽位。适用于 SSRF/RCE/隧道/VPN 进入内网之后。
---

# 内网侦察与横向移动（从可达点到内网立足）

本技能只在**已经拿到内网可达点**之后使用：`[槽位:network]`、SSRF 证明可达、命令执行回显、隧道/VPN 入口或内网凭据。SSRF 入口与元数据验证归 `ssrf-hunt`，建隧道/代理归 `tunnel-pivot`，域内 AD 攻击归 `ad-attack`，本机/容器/云 IAM 提权归 `privesc`，内网服务利用归 `internal-service`；本技能负责**看见内网、找到身份、用凭据横向**。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- fact 里出现 `[槽位:network]`、内网网段（10/172.16–31/192.168）、内网主机名、域控或 DNS 线索。
- SSRF 读到内网响应、RCE 拿到命令回显、拿到 VPN/隧道入口或内网凭据。
- 需要把单点执行点扩展成内网多主机访问、或需要找域控/内网管理面。

判据与收口：三问按 `finding-gate`，终态断言按 `proof-first`，槽位/交接按 `chain-synth`，Windows 命令按 `win-exec`。

## 1. 先定立足点与可达面

- 确认执行位置：命令回显/SSRF/代理/隧道分别能做什么（单次请求、TCP 转发、交互 shell）。
- 收集本机网络信息：`ipconfig /all`（Windows）、`ip addr`、`route print` / `Get-NetRoute`、`arp -a` / `Get-NetNeighbor`、`/etc/hosts`、`resolv.conf`、`Get-DnsClientServerAddress`。
- 新发现的网段/主机/域名先 `list_assets` 查重，再 `insert_assets` 登记（type 必填）；每条结论立即 `record_fact`，不要只留在上下文。

## 2. 主机发现

按成本从低到高，ICMP 不通不代表主机不存在：

| 方法 | 命令/思路 | 观察点 |
| --- | --- | --- |
| ARP/邻居表 | `arp -a`、`Get-NetNeighbor` | 同网段活跃主机 |
| ICMP | `ping`、`Test-Connection`、`nmap -sn`（若已装） | 存活，但可能被禁 |
| TCP 探测 | `Test-NetConnection host -Port 445`、Python socket 并发脚本落 `.py` | 端口存活即主机存活 |
| NetBIOS | `nbtstat -A <ip>` | 主机名、域/工作组 |
| mDNS/LLMNR/NBT-NS | 监听/响应记录 + LLMNR/NBT-NS 投毒捕获 NetNTLMv2（Responder 思路；中继/破解按 `ad-attack` / `cred-hunt`） | 主机名、广播线索、凭据槽位 |

Windows 没有 nmap/masscan 时用 PowerShell `Test-NetConnection` 或 Python 并发脚本（`python -X utf8`，先探测 `Get-Command nmap`）；大网段先按 /24 与网关/常见地址段推进，确认一片再扩一片。发现结果写 `[槽位:network]`。

## 3. 端口与服务识别

常见端口速查：`445/139` SMB/NetBIOS、`389/636/88/3268` LDAP/Kerberos/GC、`5985/5986` WinRM、`3389` RDP、`22` SSH、`135` WMI/RPC、`161` SNMP、`1433/3306/5432/6379/9200/2375/8500/8848/2181/6443` 数据库与中间件。

- 用 `nmap -sV -Pn`（已安装时）或协议 banner 判服务与版本；Windows 可用 Python 脚本读 banner。
- 端口开放只说明可达，不等于漏洞；服务利用归 `internal-service`，这里只输出端口/服务清单与版本线索。

## 4. 服务枚举

- **SMB**：`net view \\<host>`、`Get-SmbShare`、`smbclient -L` / `smbmap` / impacket `smbclient.py`；空会话、共享、用户与 RID 枚举（`lookupsid.py` 思路）。
- **LDAP**：匿名或凭据绑定枚举用户、组、计算机、SPN；`ldapsearch`、`Get-ADUser -Filter * -Properties *`、`Get-ADComputer`、`Get-ADGroup`；BloodHound 采集只在域内（见 `ad-attack`）。
- **WinRM / RDP / SSH / WMI / SNMP**：连通性、协议握手、默认/复用凭据测试；SNMP 试 `public` 等 community 读系统信息（`snmpwalk` / Python 脚本）。
- **域控与 DNS**：`nltest /dclist:<domain>`、`Resolve-DnsName -Type SRV _ldap._tcp.dc._msdcs.<domain>`、`whoami /all`、`systeminfo`、`net localgroup administrators`、`ipconfig /displaydns`。域控/域用户线索写 `[槽位:identity]` / `[槽位:network]`，域内攻击转 `ad-attack`。

## 5. 凭据复用与横向移动

- **凭据来源**：本机配置文件、环境变量、进程命令行、浏览器保存的密码、`~/.ssh`（key 与 `config`）、shell history、Windows 凭据管理器（`cmdkey /list`）、数据库连接串、服务账户/计划任务配置。
- **复用**：password reuse（同一密码试点其他主机前先看账户锁定策略，避免锁号）、pass-the-hash（impacket `wmiexec.py`/`psexec.py -hashes`、`evil-winrm -H`）、pass-the-ticket（已有票据 `klist`/Rubeus 导入）、SSH key/配置文件复用（`ssh -i`、`~/.ssh/config` 里的主机与用户）。
- **横向手段**：PsExec（`psexec.py`/`PsExec.exe`）、WMI（`wmiexec.py`/`Invoke-WmiMethod`）、WinRM（`evil-winrm`/`Enter-PSSession`/`Invoke-Command`）、SMB（服务创建、计划任务）、SSH（`ssh`/`scp`）、计划任务（`schtasks`/`crontab`）、服务创建（`sc create`）。Redis 写 key/cron 等内网服务写文件利用归 `internal-service`，本技能只做凭据复用型横向。
- 凭据可用性判定（存活 + 权限范围）按 `cred-hunt`；横向成功必须有执行证据：`whoami`/`hostname`/唯一 marker 回显、文件落地后取回、或新建身份可查到的对象。

## 6. 槽位与交接

`record_fact` 的 detail 以 `[C级]`/`[W级]` 开头（分级按 `finding-gate`），再打标签：

- `[槽位:network]`：新网段、主机、开放端口、可达服务、代理入口。
- `[槽位:identity]`：域用户/服务账户/会话/可登录身份。
- `[槽位:credential]`：复用成功的密码、hash、ticket、SSH key（写明来源与适用主机）。

结束前写 `[交接]` 四字段（本环提供 / 下一环应做 / 还缺什么 / 不建议重复）；缺口写 fact，由 planner 读 fact 后 `add_intent`（`parent_ids` 指向该 fact 节点 id）。不要重复已否定的扫描方向，先看 `node_detail(id)` 与已有 fact。

## 7. 边界（用指针，不重复）

- `ssrf-hunt`：SSRF 入口、协议走私、云元数据；本技能接它产出的 `[槽位:network]` 做内网侦察。
- `tunnel-pivot`：需要代理、端口转发、多层跳板时先建通道；本技能只消费已可达的通道。
- `ad-attack`：域内 Kerberos、NTLM relay/coerce、ADCS、DCSync、ACL、域控接管。
- `privesc`：拿到 shell/服务账户/容器后的本机与云 IAM 提权。
- `internal-service`：内网服务的未授权、弱口令、已知 CVE 与写文件 → RCE。
- `cred-hunt`：泄露凭据的存活与权限判定。

## 8. 常见误判与出口检查

- ping 不通 ≠ 主机不存在（ICMP 被禁，换 TCP/ARP/NetBIOS）。
- 端口开放 ≠ 可登录；凭据复用到 401/403 不算命中。
- 大量认证尝试可能触发锁定，先看账户锁定策略再试；无新信息就换主机/换凭据（`proof-first`）。
- 只扫一段就下「内网已覆盖」结论不算饱和，写清未覆盖面与原因。

```
[ ] 立足点、网段、DNS/域线索已 record_fact 并 insert_assets
[ ] 主机发现多方法交叉（ARP/TCP/ICMP 至少两种）
[ ] 开放端口有服务与版本判断，可疑服务已交 internal-service
[ ] 枚举到的主机/用户/共享/域控线索已打槽位
[ ] 凭据复用有实际登录/执行证据，未把 401/403 当命中
[ ] 横向每跳都有 C 级证据，交接段写清下一环缺口
[ ] 已按 chain-synth 记账，finding 门槛按 finding-gate，交付按 weaponize
```
