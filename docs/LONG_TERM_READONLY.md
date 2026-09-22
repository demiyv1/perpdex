# 长期只读状态接入：可部署初稿

采用独立账号 `carryscope-monitor`，与四小时临时 `auditor` 完全分离。服务器每五分钟将资源、失败服务、CarryScope 定时器及容器状态写入一个小 JSON；SSH 只能读取这一份文件。产品数据仍日更，状态快照不抓取交易数据。

这比给账号普通 shell 再限制 sudo 更适合长期状态读取。账号无 sudo、无 docker 组、无日志读取权限；不能改文件、查看 .env、读数据库业务行或部署。没有新增公开 HTTP 管理端口。连接不触发 root 命令，避免频繁请求放大服务器负载。

依据 [OpenSSH 官方配置文档](https://man.openbsd.org/sshd_config)：ForceCommand 固定入口；DisableForwarding 禁止转发；PermitTTY 和 PermitUserRC 关闭。独立模板不声明 `AllowUsers`，因为多个 drop-in 中该选项不是可安全追加的列表；安装时必须把 `carryscope-monitor` 加入服务器现有、唯一且权威的全局 `AllowUsers` 行。管理员需核查实际版本的 AllowUsers、DenyUsers、Match 顺序和有效配置，不能仅凭模板认为部署成功。

## 管理员安装步骤（当前未执行）

以下文件应随审核后的代码交付，**不能让四小时只读账号提权安装**。保留一个管理员 SSH 会话完成验证后再关闭。

1. 为监控单独生成 Ed25519 密钥，私钥保存在客户端，不发给朋友或写入 Git；服务器仅接收公钥。不要复用临时审计、GitHub 或生产部署密钥。
2. 创建 `carryscope-monitor` 普通用户，登录 shell `/bin/sh`，不加入其他权限组；home 由 root 拥有且不可写。禁止密码认证，用不可复用的随机密码哈希保持公钥登录与 PAM 兼容；不设置永久通用 sudo 权限。
3. 创建 `/etc/carryscope-monitor`（root:root 0755）及 `/var/lib/carryscope-monitor`（root:carryscope-monitor 0750）。公钥写入 `/etc/carryscope-monitor/authorized_keys`（root:root 0644），每行以 `restrict` 开头。
4. 将 `infra/security/carryscope-monitor-read` 安装到 `/usr/local/sbin/`，root:root 0755；将 `carryscope-monitor-snapshot.py` 安装到同目录，root:root 0644。
5. 将 snapshot service/timer 安装到 `/etc/systemd/system/`，root:root 0644；运行 `systemd-analyze verify`、`systemctl daemon-reload`，先手工启动一次 service，检查 JSON 与权限，再启用 timer。文件时间超过 15 分钟应视为过期，失败命令的 ok=false 不能被当成正常。
6. 先把 `carryscope-monitor` 加入服务器现有的全局 `AllowUsers` 白名单，保留 `root`、`ubuntu`、部署及已批准审计账号；不要在第二个 drop-in 中另写一条 `AllowUsers`。再将 `92-carryscope-monitor.conf` 安装到 `/etc/ssh/sshd_config.d/`。执行 `sshd -t`，并分别用 `sshd -T -C user=carryscope-monitor,...` 与当前管理员用户核对有效配置；只有两类账号都通过后才 reload SSH。
7. 客户端核验主机密钥指纹，使用 `ssh -o BatchMode=yes -o IdentitiesOnly=yes -i 专用私钥 carryscope-monitor@43.152.67.95 status`。测试 `id`、`cat /etc/passwd`、SFTP 和端口转发均被拒绝，并确认原管理员仍可登录。

## 维护和撤销

- 建议每 90 天轮换密钥，先加入新公钥、验证、再移除旧公钥。只有服务器管理员可改公钥文件。
- 撤销时删除该专用公钥并终止该用户现有会话；停止 timer 并移除专属 SSH 配置即可停用整套功能，保留管理员白名单。
- Ubuntu/OpenSSH 登录日志记录身份和时间。状态快照不包含原始日志、环境变量、私钥、Docker inspect 输出或数据库内容。
- 完整安全审计、生产备份验证仍使用另行授权的短期通道。此接入解决日常状态读取，不意味着拥有部署权限。

当前只完成仓库内配置、快照脚本和拒绝命令测试。尚未在 Linux 生产机安装验证，未创建长期账号、密钥或后台监控任务。
