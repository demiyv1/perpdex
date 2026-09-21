# CarryScope V2 / V3 验证结果

执行日期：2026-09-14（Asia/Shanghai）

## 本地自动化

| 检查 | 结果 | 证据摘要 |
|---|---|---|
| Ruff | PASS | `All checks passed!` |
| mypy strict | PASS | 21 个 source files 无错误 |
| pytest | PASS | 113 passed、1 skipped；跳过项为未配置本地 `TEST_POSTGRES_URL` 的 PostgreSQL 专项 |
| Alembic 空库迁移 | PASS | SQLite 隔离库升级至 `0004_long_hold_v2 (head)` |
| Next.js ESLint | PASS | 无 lint 错误 |
| Next.js TypeScript | PASS | `tsc --noEmit` |
| Next.js production build | PASS | Next.js 16.3.5 + webpack；20 个页面构建完成 |

测试覆盖共同 underlying 数量、Variational 1M 指示价、TradeXYZ L2 部分成交、执行成本、双向 funding cashflow、四腿原子事务、幂等事件、负权益继续记账、预启动门禁、CSV 数值与公式注入防护、健康接口和公开只读方法。

## 真实数据 smoke

| 检查 | 结果 | 证据摘要 |
|---|---|---|
| Variational metadata | PASS | 单次响应 553 listings；发现 6 个严格名称规则 Swap |
| Swap 时段与映射 | PASS | 6/6 官方时段文档唯一匹配；6/6 TradeXYZ 市场映射保存证据 |
| TradeXYZ fee metadata | PASS | 6/6 市场读取 `deployerFeeScale` 与 `growthMode` |
| Variational 双向融资接口 | FAIL | 部署服务器 HTTP 403；系统保持 fail closed |
| 正式持仓写入 | NOT_TESTED | 门禁未满足，未创建任何真实实验 cohort 或 leg |

## Ubuntu 生产验证

| 检查 | 结果 | 证据摘要 |
|---|---|---|
| Python 3.12 容器构建 | PASS | `python:3.12.7-slim-bookworm` API/research 镜像构建完成 |
| PostgreSQL 16 migration | PASS | `0004_long_hold_v2 (head)` |
| V2 constraints | PASS | `uq_long_hold_production_asset` 与 3 个实验不可变 trigger 存在 |
| 五类任务执行 | PASS | discover/open 正确 BLOCKED；funding 正确 PARTIAL；value/reconcile 无持仓时安全完成 |
| 公网实验页 | PASS | `https://varscope.xyz/experiments/long-hold` 返回 HTTP 200 |
| 公网只读保护 | PASS | POST 实验接口返回 HTTP 405 |
| 备份恢复 | PASS | checksum 通过；独立数据库恢复到 `0004_long_hold_v2`，V2 表与记录可读 |

## 仍需现场证据

- Variational 双向融资接口必须从服务器稳定直连，并验证 Long/Short、apply time、trade date、close price 和符号语义。
- 只有随后同一 60 秒窗口内的双平台开放状态、Variational 1M 指示价和 TradeXYZ 1M L2 全部成立，才允许首次四腿原子开仓。
- 首次正式开仓后再验证 hourly funding 连续性、每日对账、30/90 日统计门槛及 24–72 小时 soak test。
- 异地备份仍为 `NOT_TESTED`。

fixture 和单独 live smoke 只能验证程序与来源结构，不能替代正式长期实验的生产证据。

## V3 开市状态修复

- 使用 `America/New_York` 覆盖 EST、EDT、17:00/18:00、UKOIL 20:00、周末、未来时间和陈旧报价边界。
- 可选 quote 出现或消失不改变契约 fingerprint；必需字段缺失 fail closed；未知新增字段触发 schema change。
- 陈旧小时 observation 不参与当前开仓门禁；单轮只拉取一次 Variational 全市场和一次 TradeXYZ context。
- 任一实时来源超过 60 秒、跨平台时差超过 60 秒或 L2 不完整时禁止四腿写入。
- 生产连续 observation 和 schema 外键专项已实测通过，详见 `LONG_HOLD_V3_DEPLOYMENT.md`。
