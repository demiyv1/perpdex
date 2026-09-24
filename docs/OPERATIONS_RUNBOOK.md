# Operations Runbook

## 发布前

1. 确认 clean Git SHA、固定镜像 tag、`APP_ENV=production`、`DATA_MODE=live`。
2. 确认真实 provider schema、DEX 名称和 funding direction evidence 已审批。
3. 执行额外备份并校验 checksum、row counts、schema revision。
4. 运行 migration preflight；只允许向后兼容 upgrade。
5. 使用 `docker compose -f docker-compose.yml -f infra/compose/docker-compose.prod.yml up -d`。
6. 检查 health、公开 GET、写请求拒绝和数据库行数。

常规本地备份默认保留最近 3 份已生成 checksum 的 `carryscope-*.dump`；
`pre-*` 命名的人工恢复点不参与自动轮换。可通过
`CARRYSCOPE_BACKUP_RETENTION_COUNT` 调整数量，但生产值不得小于 2。
systemd journal 默认最多占用 300MB、保留 7 天，并为根文件系统预留
至少 2GB；该限制由 `infra/systemd/90-carryscope-journald.conf` 管理。
旧 `funding-sync` 和尚未开放的 `rolling-create` 默认禁用；长期实验继续使用
独立的 `experiment-variational-funding` 与 `experiment-funding` 任务。

## 长期实验运行检查

1. `/api/v1/experiments/long-hold/health` 必须显示五类任务的最近运行时间；systemd 为 active 不代表研究任务健康。
2. `PRESTART_CAPTURE` 是正常安全状态，不得手工改为 `ACTIVE`。
3. `experiment-open` 只有在全部 gates 为 `PASS` 时创建四腿；单个实验必须恰好有四腿且 `position_quantity` 完全一致。
4. `experiment-variational-funding` 在每个交易日 `17:05 America/New_York` 同步一次 Swap 日融资；`experiment-funding` 仅同步 TradeXYZ 小时资金事件。任一任务为 `PARTIAL` 或出现 `DATA_GAP` 时，相关实验进入 `PAUSED_DATA_GAP`；不得把缺失金额记为零。
5. 恢复后只补入具有唯一 provider event identity 和可信价格证据的事件；不可证明的缺口永久保留。
6. 每日检查 reconcile 输出的 `four_legs`、`fixed_equal_quantity` 和 `entry_events_complete`。
7. 负权益标记为 `COUNTERFACTUAL_NEGATIVE_EQUITY`，不得据此触发平仓或删除实验。

## 回滚

- Cloudflare 切换维护页，恢复上一不可变应用镜像。
- 不执行 downgrade、reset、truncate 或 `docker compose down -v`。
- 数据库错误通过新 migration 向前修复；需要恢复时只恢复到隔离库并验证后制定切换方案。

## Cloudflare 清单

- DNS proxy 开启；SSL/TLS 为 Full (strict)；DNSSEC 开启。
- Origin 只允许 Cloudflare 或受控来源访问 80/443。
- 启用基础 WAF、速率限制和缓存；API evidence 路径使用较短缓存。
- 不把数据库、SSH 密码、provider token 或对象存储 secret 写入 Cloudflare 前端变量。
