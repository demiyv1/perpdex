# ADR-0001：首版架构

- 状态：ACCEPTED
- 选择：FastAPI + PostgreSQL 16 + Next.js + Docker Compose + systemd timers + Caddy + Cloudflare。
- 数据：raw、normalized、derived、evidence 分层，计算和修正全部版本化。
- 调度：不在 Web startup 中启动 scheduler；collector/research 由独立 CLI 与 systemd timers 触发。
- 安全：公开 API 仅 GET/HEAD/OPTIONS；管理操作只通过服务器 CLI。
- 限制：真实数据源未验证，本地 fixture PASS 不等于生产 PASS。

