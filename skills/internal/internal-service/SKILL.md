---
name: internal-service
description: 内网服务与中间件攻击清单：Redis/MySQL/MSSQL/PostgreSQL/MongoDB/etcd/Consul/Nacos/Zookeeper/RabbitMQ/Elasticsearch/Docker API/K8s API/Jenkins 等未授权、弱口令、配置泄露、已知 CVE 与写文件→RCE。
---

# 内网服务与中间件攻击（从开放端口到控制）

本技能负责**服务层的利用**：拿到端口/服务指纹后，测未授权、弱口令、配置泄露与已知 CVE，并把写文件/API 能力变成执行或数据访问。Web 注入点（SQLi/NoSQLi/LDAP 注入/命令注入/SSTI）归 `inject-hunt` / `rce-hunt`；上传点归 `upload-hunt`；泄露凭据的存活与权限判定归 `cred-hunt`；内网主机发现与凭据复用横向归 `internal-recon`；域内 AD 归 `ad-attack`；提权归 `privesc`。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 端口扫描或 `[槽位:network]` 指向内网/公网服务端口（Redis、数据库、中间件、Docker/K8s API 等）。
- 响应出现服务指纹：`redis_version`、MySQL/MSSQL 握手、`HTTP 200` 的 Jenkins/Consul/Nacos/Kibana 页面、Docker `/version`、K8s API JSON。
- 已拿到读权限或配置泄露，需要验证未授权写、写文件 → RCE、或 API 控制。

判据与收口：三问按 `finding-gate`，终态断言按 `proof-first`，槽位/交接按 `chain-synth`，Windows 命令按 `win-exec`。

## 1. 指纹与版本

先用 `nmap -sV -Pn`（若已装）或 Python socket / `curl.exe` 读 banner、HTTP 头、默认页面、图标指纹；Windows 用 `Test-NetConnection` 测连通、Python 脚本读响应。版本号只是 CVE **线索**：先确认服务/版本/配置，再按对应 POC 实测，不因版本号直接报 finding。

## 2. 未授权、弱口令与配置泄露矩阵

| 服务（端口） | 快速检查 | 典型利用与验证 |
| --- | --- | --- |
| Redis（6379） | `redis-cli -h <host>` → `INFO`、`CONFIG GET dir`；`-a` 试弱口令 | 未授权写 `authorized_keys`（`CONFIG SET dir` + `dbfilename`）、写 cron、写 Web 目录脚本（按目标环境）；主从复制 RCE；`MODULE LOAD` 思路；写文件前确认路径存在可写，验证取回/命令回显 |
| MySQL（3306） | 空密码/弱口令 `mysql -h <host> -u root` | `INTO OUTFILE` 写 Web 目录（看 `secure_file_priv`）、读 `mysql.user` 哈希、UDF 提权思路 |
| MSSQL（1433） | `sa` 弱口令 | 开启并执行 `EXEC xp_cmdshell 'whoami'`；`sp_OACreate`/OLE Automation；读文件；进一步提权交 `privesc` |
| PostgreSQL（5432） | `postgres` 弱口令 | 超级用户 `COPY ... TO PROGRAM 'id'`；`pg_read_file`/`pg_ls_dir`；扩展执行 |
| MongoDB（27017） | 未授权 `mongosh <host>` → `show dbs`；弱口令 | 读业务库与用户集合；注入类 `$where` 归 `inject-hunt` |
| etcd（2379） | `curl.exe http://<host>:2379/v2/keys/?recursive=true`；v3 `/v3/kv/range`（base64 key） | 读 K8s secret/配置/凭据；写 key 改配置（验证读取或业务响应变化） |
| Consul（8500） | `/v1/agent/services`、`/v1/agent/self`、`/v1/kv/?recurse` | 读服务与 KV 配置/凭据；未启用 ACL 时注册服务/改配置 |
| Nacos（8848） | `/nacos/v1/auth/users`、默认 `nacos/nacos`、`/nacos/v1/cs/configs` | 配置泄露（数据库/密钥）；已知认证绕过 CVE 先指纹再实测 |
| Zookeeper（2181） | `echo srvr \| nc` / `zkCli` 四字命令 `conf`/`srvr` | 未授权读 znode/配置/Kafka 元数据 |
| RabbitMQ（5672/15672） | 管理台 `guest/guest`（受本机限制时找代理）、`/api/overview` | 未授权/弱口令读队列消息（凭据/验证码）、改 vhost/用户 |
| Elasticsearch（9200） | `/_cat/indices`、`/_search`、`/_nodes` | 未授权读索引数据；旧版本脚本执行 CVE 先实测 |
| Docker API（2375/2376、docker.sock） | `/version`、`/containers/json` | 未授权 `POST /containers/create` 起挂载宿主 `/` 的容器并 `start`；TLS 2376 需客户端证书 |
| K8s API（6443）/kubelet（10250/10255） | 匿名或 ServiceAccount token 访问 API；kubelet `/pods`、`/run/` | 读 secrets、创建 privileged pod 挂 hostPath、exec；kubelet 未授权执行命令 |
| Jenkins（8080/50000） | `/script`、`/cli`、`/api/json`、版本指纹 | 未授权脚本控制台/Groovy 执行；读凭据存储；已知 CVE 按版本实测 |
| Kibana（5601）/Grafana（3000） | 默认 `admin/admin`（Grafana）、版本指纹、`/api/health` | 默认口令、未授权仪表盘、已知 CVE、配置中的弹性/数据库凭据 |
| MinIO（9000/9001） | 默认 `minioadmin/minioadmin`、匿名 bucket 列举 | 读/写对象存储、S3 API 凭据 |
| SMB/WinRM/RDP/SSH/Telnet/FTP/SNMP/LDAP | 空会话、默认/弱口令（FTP `anonymous`、SNMP `public` community、Telnet 默认口令、WinRM/SSH 凭据复用）；RDP 注意锁定策略 | SMB 共享/空会话枚举；SNMP 读系统信息并查写权限；LDAP 匿名枚举（域内攻击归 `ad-attack`）；RDP 弱口令防锁号，成功登录后取证 |

弱口令/默认口令测试先试无凭据与默认值，再按目标锁定策略推进（避免锁号）；失败写否定 fact，换服务/换面（`proof-first`）。

## 3. 写文件 / API → RCE

- Redis 写 SSH key/cron/Web 脚本；MSSQL `xp_cmdshell`；PostgreSQL `COPY TO PROGRAM`；Docker API 起特权容器挂宿主；K8s API 起 privileged pod 挂 hostPath；Jenkins script console/Groovy；Nacos/Consul/etcd 改配置后的影响验证。
- 验证：命令回显（`whoami`/`id`/`hostname`/唯一 marker）、文件落地可读、API 返回新建实例/对象；写入后重读配置或触发业务确认生效。
- 写入可能影响服务可用性：先记录原始配置/对象，验证后保留证据（按 `weaponize`）。

## 4. 凭据复用与配置泄露

- 配置/环境变量/启动参数/备份/日志里的数据库密码、API key、云密钥、集群 token → `[槽位:credential]`，存活与权限判定按 `cred-hunt`。
- 同密码复用到其他内网主机/服务（先看锁定策略）归 `internal-recon`；凭据可登录服务管理台后按本技能对应服务继续验证影响。

## 5. 验证、槽位与交接

- baseline（无凭据/正常请求）vs proof（利用后读到数据/执行回显/创建容器或对象）；用 `traffic_search`/`traffic_get` 绑定或保留命令输出；证据分级按 `finding-gate`。
- 槽位：`[槽位:exec]`、`[槽位:credential]`、`[槽位:data]`、`[槽位:network]`、`[槽位:endpoint]`；`record_fact` detail 以 `[C级]`/`[W级]` 开头；结束前写 `[交接]`；缺口写 fact 由 planner `add_intent`（`parent_ids` 指向该 fact 节点 id）；finding 按 `finding-gate`、终态按 `proof-first`、交付按 `weaponize`。

## 6. 边界与误判

- `rce-hunt`：Web 参数进入命令/模板/表达式/反序列化的注入 → RCE；本技能只做服务自身功能/API/写文件路径。
- `inject-hunt`：SQLi/NoSQLi/LDAP 注入 payload；本技能用已有凭据/未授权配置访问数据库，不重复注入测试。
- `cred-hunt`：泄露凭据的存活/权限判定；`upload-hunt`：上传点利用；`privesc`：拿到 shell/数据库执行后的本机提权。
- 误判：端口开放/版本号 ≠ 有漏洞；401/403 不算未授权；Redis 写文件常受 `protected-mode`/目录权限/`rename-command` 限制，失败换路径或换服务；Docker/K8s 先用只读端点确认未授权再创建对象；只读泄露与写操作要分开记录影响。

```
[ ] 服务与版本已指纹并核对已知 CVE 线索，实测不靠版本号
[ ] 未授权/默认口令/弱口令按锁定策略验证，失败有否定 fact
[ ] 写文件/API 控制有执行回显、对象创建或数据读取的 C 级证据
[ ] 读到的凭据/配置已打槽位并交 cred-hunt 做可用性判定
[ ] 原始配置/对象已记录，影响与对照已绑定
[ ] 交接段写清下一环，finding 按 finding-gate，交付按 weaponize
```
