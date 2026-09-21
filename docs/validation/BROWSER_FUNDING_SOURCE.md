# 浏览器页面融资观察源

配置 `VARIATIONAL_FUNDING_SOURCE=browser` 后，research 使用独立、无登录浏览器读取官方 Swap 页面可见的双向百分比、Pay/Receive 和 Daily 周期。默认仍为 http，fixture 不访问浏览器。

按现有工作日 17:05 America/New_York 任务运行；数据库冷却窗口防止重启或重复运行反复请求。挑战失败同样缓存至下次计划时点。不连接钱包、不使用隐身指纹、不解验证码、不读取隐藏网络响应。

来源证据保存在 append-only ExperimentSourceCapture：显示文本、UTC 观察时间、解析器版本、文本 hash、截图及其 SHA-256。API 仅输出白名单字段，截图留在数据库证据层，不输出到公共响应。备份随 PostgreSQL 现有备份一并保存。

当前页面显示值被标为 PARTIAL / DISPLAYED_UPCOMING。百分比按页面原始精度保存，方向仅来自显式 Pay/Receive；不将 APR 反推日费率，不用倒计时生成结算事件，不猜测周末倍数和结算价格。

缺少已应用费率事件时，四腿开仓仍为 WAITING_VARIATIONAL_APPLIED_EVENT；不写融资现金流。浏览器失败时保留历史证据，来源状态为不可用。普通浏览器能否在服务器直连需独立验证，本机可见不能替代部署验证。

依赖：仅 research 镜像安装 Playwright 1.62.0 / Chromium。使用非 root 用户与 Chromium sandbox；不为读取页面关闭 sandbox 或扩大宿主机权限。

容器使用 Playwright v1.62.0 官方 `utils/docker/seccomp_profile.json`（仓库文件 `infra/docker/browser-seccomp.json`），保留默认拒绝策略，仅为 Chromium sandbox 支持用户命名空间；同时 drop ALL capabilities、no-new-privileges、只读根文件系统及私有 /tmp、/dev/shm。不使用 privileged、SYS_ADMIN、host IPC 或 apparmor unconfined。

相对官方 profile，额外允许 `chroot` syscall，以便 Chromium 在自己的 user namespace 内建立沙箱；不向容器添加 CAP_SYS_CHROOT。内核仍要求该调用者在对应命名空间中具有权限。

## 2026-09-14 部署验证

- 本地测试：123 PASS、1 SKIPPED；Ruff、mypy strict、前端 lint/typecheck/build 通过。
- 服务器 Chromium sandbox：PASS（非 root、cap-drop ALL、只读根文件系统）。
- 服务器官方页面显示费率：FAIL。页面可见 `Are you a human?`、`Please complete the Captcha below to verify you're human and resume trading.`，费率和市场价格为空；原因 BROWSER_ACCESS_CHALLENGE。不绕过或自动完成验证码。
- 取得融资观察/已应用事件：NOT_TESTED（被上述挑战阻断），不能用本机浏览器可见值替代服务器自动采集验证。
- 同批次一旦遇到挑战，不再逐 ticker 打开页面；记录失败并等待下次每日时点。

### 完整 Google Chrome DOM 复核

2026-09-15 使用 Chrome for Testing 151.0.7922.34、Xvfb 图形模式、持久化 Profile API 和 JavaScript 渲染 DOM 在同一 VPS 出口进行单市场复核。结果：HTTP 200，但 `challenge_visible=true`、费率文本匹配 0、Mark Price 未加载；页面同时显示 `Error: Loading Configuration` 和人机验证提示。这证明切换到完整、有界面的 Chrome 不能消除当前 VPS 出口的挑战。
