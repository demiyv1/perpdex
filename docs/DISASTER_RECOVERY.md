# Disaster Recovery

目标基线：RPO ≤ 24 小时，RTO ≤ 4 小时；两者只有在真实演练后才能标记 PASS。

恢复顺序：新 Ubuntu 主机初始化 → 轮换全部 secret → 取回并校验异地备份 → 恢复至隔离 PostgreSQL → 核对 Alembic revision 与关键 row counts/hash → 启动只读 API → 恢复 collector watermark → 分页 backfill 并检查 gap → 切换 Caddy/Cloudflare → 发布复盘。

恢复演练不得覆盖生产数据库。每月至少隔离恢复一次，每季度执行完整新机演练。

