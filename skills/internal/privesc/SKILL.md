---
name: privesc
description: 提权清单：Linux（SUID/sudo/capabilities/cron/内核/Docker 逃逸）、Windows（token 权限/服务路径/计划任务/AlwaysInstallElevated/UAC）、容器/K8s 与云 IAM 提权路径；判据是拿到管理员/root/SYSTEM/云管理员。
---

# 提权（从低权限到管理员/root/SYSTEM/云管理员）

本技能只负责**当前身份 → 更高权限**：Linux/Windows 本机、容器/K8s、云 IAM。从入口到 shell 归 `rce-hunt` / `upload-hunt` / `internal-service`；AD 域内横向与域控接管归 `ad-attack`；内网主机/服务发现归 `internal-recon`。前一步的 `[槽位:exec]` 只是起点，身份不够高就继续按本技能升级。

## 激活条件（黑盒信号 → 立即加载，不等阶段推进）

- 拿到低权限 shell（`www-data`、`nobody`、普通用户、服务账户）或容器 Pod 内执行点。
- 已有 `[槽位:exec]` 但 `id` / `whoami` 显示不是 root/SYSTEM/管理员/域管/云管理员。
- 拿到云临时凭据（环境变量、元数据、配置文件）需要确认能否升到云管理员。
- 出现 SUID/sudo 报错、服务账户、Docker socket、Kubernetes ServiceAccount 等线索。

判据与收口：三问按 `finding-gate`，终态断言按 `proof-first`，槽位/交接按 `chain-synth`，Windows 命令按 `win-exec`。

## 0. 先定基线

记录当前身份、组、权限、系统版本、可写目录、挂载、网络：`id`、`whoami /priv`、`whoami /groups`、`hostname`、`uname -a`、`cat /etc/os-release`、`systeminfo`、`mount`、`env`。基线就是之后 proof 的对照。

## 1. Linux 本机

- **SUID/SGID**：`find / -perm -4000 -type f 2>/dev/null`、`find / -perm -2000 -type f 2>/dev/null`；对每个二进制按 GTFOBins 思路找利用（`find`、`vim`、`python`、`bash`、`env`、`cp`、`awk`、`nmap`、`tar` 等），验证能否读 `/etc/shadow` 或起 root shell。
- **sudo 规则**：`sudo -l`；免密命令、`sudoedit`、通配符/参数注入、`LD_PRELOAD`/`LD_LIBRARY_PATH` 环境变量、`sudo -u <user>`、`Defaults` 配置；每条规则用最小命令验证实际效果。
- **capabilities**：`getcap -r / 2>/dev/null`（关注 `cap_setuid`、`cap_setgid`、`cap_dac_read_search`、`cap_sys_admin`、`cap_net_raw` 等）；按二进制能力组合验证。
- **cron/定时任务**：`/etc/crontab`、`/etc/cron.*`、`crontab -l`、systemd timers；找可写脚本、可写目录、PATH 劫持、`*` 通配符注入。
- **内核漏洞**：`uname -r` + 发行版/补丁 → 已知本地提权 CVE 线索；先确认可编译/可执行与兼容性，再实测；失败可能影响系统，写否定 fact 后换面。
- **环境与配置**：可写 PATH 目录、`/etc/ld.so.preload`、可写服务脚本/配置、`/etc/passwd`、sudoers、日志轮转、备份脚本。
- **Docker socket/容器逃逸**：`/var/run/docker.sock` 可写 → 通过 `curl.exe --unix-socket` 或 Python 调 Docker API 起 `-v /:/mnt` 容器读宿主机；`privileged` 容器、挂载宿主目录、`hostPath`、`/proc/self/status` 能力、`nsenter`、cgroup release_agent 思路；判据是能读到宿主机文件或执行宿主机命令。

## 2. Windows 本机

- **token/权限**：`whoami /priv`；`SeImpersonatePrivilege` / `SeAssignPrimaryTokenPrivilege` → Potato 家族（JuicyPotato/PrintSpoofer/GodPotato 思路，按系统版本选）；`SeBackupPrivilege` / `SeRestorePrivilege` → 复制 SAM/SYSTEM、读受保护文件；`SeDebugPrivilege` → dump LSASS/进程内存；`SeTakeOwnershipPrivilege`、`SeLoadDriverPrivilege`。
- **服务与路径**：未引用服务路径（`Get-CimInstance Win32_Service | Where-Object {$_.PathName -notmatch '"'}`、`wmic service get name,displayname,pathname,startmode`）、服务二进制/所在目录可写、服务 ACL、`sc config`/`sc create`。
- **计划任务**：`schtasks /query /fo LIST /v`、`Get-ScheduledTask`；任务脚本与目录可写。
- **AlwaysInstallElevated**：`reg query HKCU\Software\Policies\Microsoft\Windows\Installer` 与 `HKLM\...` 均为 1 → `.msi` 以 SYSTEM 执行。
- **UAC**：`whoami /groups` 看完整性级别与是否在 Administrators；按 UAC 配置试 auto-elevate 程序思路（`fodhelper`/`computerdefaults`/`sdclt`）；需要已有进程权限时注入/令牌窃取。
- **内核与补丁**：`systeminfo`、`Get-HotFix`、`wmic qfe` → 已知提权 CVE 实测。
- **凭据管理器**：`cmdkey /list`、`vaultcmd`、保存的 RDP/凭据文件、`unattend.xml`/`sysprep` 文件、`web.config`、注册表 Winlogon/LSA Secrets；`reg save HKLM\SAM` / `HKLM\SYSTEM` 后离线提取（或凭据可用性判定交 `cred-hunt`）。

## 3. 容器与 Kubernetes

- **ServiceAccount**：`/var/run/secrets/kubernetes.io/serviceaccount/token`、`ca.crt`、namespace；`curl.exe -k -H "Authorization: Bearer $TOKEN" https://kubernetes.default.svc/api/v1/namespaces/$NS/secrets`（PowerShell 变量写法按 `win-exec`）。
- **RBAC**：`kubectl auth can-i --list`、SelfSubjectRulesReview；可读 secret、可创建/exec pod、可 bind ClusterRole、可 impersonate、可改 rolebinding。
- **挂载与 hostPath**：`mount`、`/proc/1/root`、`/var/run/docker.sock`、hostPath 挂载、`privileged: true`、`hostPID`/`hostNetwork`、危险 capabilities → 宿主机。
- **etcd/kubelet**：2379/2380 未授权或证书可读 → 读 secret/改 RBAC；kubelet 10250/10255 未授权 API → 容器内执行。
- 容器内 root ≠ 宿主机 root：必须验证能读宿主机文件/进程或执行宿主机命令才算逃逸。

## 4. 云 IAM 提权

先枚举当前身份与权限（`aws sts get-caller-identity`、`aws iam get-account-authorization-details`；`gcloud auth list`；`az account show` / `az role assignment list`），再找常见路径并**实际调用 API 验证**：

- **AWS**：`iam:CreateAccessKey`、`iam:AttachUserPolicy` / `PutUserPolicy`、`sts:AssumeRole` 信任链、`iam:PassRole` + 计算/函数服务执行、`ssm:SendCommand`；ECS task role/元数据。
- **GCP**：可读 service account key、`iam.serviceAccounts.actAs` + Cloud Functions/Compute、`setIamPolicy`。
- **Azure**：Managed Identity token（IMDS）、Contributor/Owner 滥用、`Microsoft.Compute/virtualMachines/runCommand`、App Service/Key Vault 权限。

判据：拿到云管理员/跨账号高权限角色，调用高权限 API 拿到真实结果（新建 key/策略生效/读到跨账号资源），落 `[槽位:credential]` / `[槽位:exec]`。

## 5. 验证、槽位与交接

- 成功判据：新身份 `id`/`whoami` 显示 root/SYSTEM/Administrator/域管/云管理员；能读原本不可读的数据（`/etc/shadow`、SAM dump、宿主机目录、跨账号资源）或执行管理动作；baseline = 提权前身份，proof = 提权后身份与动作。
- 槽位：`[槽位:exec]`（新执行身份、可读范围、宿主机/容器关系）、`[槽位:credential]`（新 hash/key/token）、`[槽位:identity]`（新角色/域用户）。
- `record_fact` 的 detail 以 `[C级]`/`[W级]` 开头（分级按 `finding-gate`）；结束前写 `[交接]`；缺口写 fact 由 planner `add_intent`（`parent_ids` 指向该 fact 节点 id）；交付按 `weaponize`。

## 6. 误判与出口检查

- SUID/能力存在 ≠ 可提权，必须按实际版本与利用条件验证；sudo 规则未必能提权（GTFOBins 逐条核对）。
- 内核 exp 可能打崩目标：先核对版本/环境，失败记录否定 fact，不反复重试。
- 容器内是 root 不等于拿到宿主机；云 IAM 只读枚举不等于提权，必须实际调用高权限 API。
- 提权后立即重查基线身份并留 C 级证据，不把「命令执行成功」当提权成功。

```
[ ] 提权前基线（id/whoami/priv/系统版本）已记录
[ ] 对应平台（Linux/Windows/容器/K8s/云）适用面已逐项核对并实测
[ ] 提权成功有新身份或宿主/跨账号访问的 C 级证据
[ ] 新拿到的凭据/身份已打槽位，凭据可用性按 cred-hunt
[ ] 失败路径已写否定 fact，未反复重试同一形态
[ ] 交接段写清下一环缺口，finding 按 finding-gate，交付按 weaponize
```
