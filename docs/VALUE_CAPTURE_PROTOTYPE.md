# 价值捕获雏形：运行与交接

公开入口为 `/buybacks`，四个平台各有 `/dex/{protocol}` 最小详情页。发布始终先执行 PostgreSQL 备份、前向迁移、构建与健康检查。

## 当前真实能力（2026-09-28）

| 平台 | 数据接入 | 页面 |
|---|---|---|
| Hyperliquid | 官方 Assistance Fund HYPE/USDC 成交与官方 perp+spot 24H 成交额 | 90 日回购/成交额曲线；逐笔证据仅在滚动窗口内提供 |
| Aster | 官方买回钱包公开 spot fills 与官方 perp+spot 24H 成交额 | 90 日回购/成交额曲线；缺少稳定逐笔链上哈希时不伪造 |
| Lighter | 官方 `exchangeStats` 24H 成交额；官方 L2 `recentTrades` 中协议系统账户的 LIT/USDC 买入 | 90 日回购/成交额曲线；覆盖中断日只显示已观测小计，不补零 |
| Variational | PostgreSQL 中的统一分钟市场快照、金库日快照 | 90 日 Perp/Swap 成交额与每日正向金库余额增量实验参考 |

VAR 本地快照 source 标为 `VARSCOPE_PUBLIC_API_MIRROR`，不是本轮独立 RPC 验证。生产环境运行时直接读取该环境原有每日快照表，不向 varscope.xyz 发请求。镜像原始响应在被 Git 忽略的 `local-data/var-vault.txt`、`var-volume.txt`。

Lighter 不使用他人账户授权，也不尝试绕过接口认证。Ethereum 只锚定 Lighter 批次，无法单独证明每笔回购成交；逐笔依据是 Lighter 自身公开 L2 成交账本，L2 `tx_hash` 不标成 Ethereum 交易哈希。

## 指标与曲线

`GET /api/v1/value-capture` 返回四个平台各 90 个已结束 UTC 日期。未采集值是 null，曲线断开；部分覆盖明确标注。只查询小型日汇总，页面访问不会请求任何交易平台。

每 1B = 捕获金额 / 对应成交量 × 1,000,000,000，输出为 USDC 或 USDT / 1B USD traded。未假定稳定币始终等于一美元，不跨币种直接排名。金额计算用 Decimal，只有图形坐标和展示转换为浮点。

VAR 用次日零点附近金库快照减当日快照，将结果归属于前一完整日；必须同钱包、同币种、同链、区块非倒退，快照间距与 24 小时偏差不超过 60 秒，结束时点与 UTC 零点偏差不超过 60 秒。成交量快照与结束时点也需相差不超过 60 秒。转账、资金调拨可影响差值，负值保留。2026-09-22 分工调整：已撤下差值除成交量的每 1B 估算，所有 VAR 行返回 per_billion=null、reason=VAR_COMPOSITE_PENDING；复合模型由仓库维护者提供，不从金库差值推断实际价值捕获。

## Aster 来源与采集

- [官方 tokenomics](https://docs.asterdex.com/usdaster-token/tokenomics) 指定买回钱包 `0xa0edBaBcb48034e368de286b49F9603C7AfA1b60`。
- [官方 RPC 文档](https://github.com/asterdex/api-docs/blob/master/RPC/aster-chain-rpc.md) 定义 `aster_spotUserFills`，每次最多 1000 条、时间窗不超过 7 日。
- 实现单日查询，满 1000 条递归拆成互不重叠毫秒区间，每日最多 40 请求；单毫秒饱和、返回时间窗或钱包不匹配时失败。privacy 非 disabled 或存在未适配成交时降为 PARTIAL。
- API 没有交易 ID；不捏造交易哈希，也不按同时间同金额去重。完整原始 fills 保存在不可变 run 的 source_evidence 中，汇总只计算 ASTERUSDT BUY 的 price × qty，不含手续费。COMPLETE 仅表示该公开 API 查询范围在此检查下完整，不是独立链上证明。

## Lighter 来源与最小留存

- [官方 LIT Utility](https://docs.lighter.xyz/about-lighter/lit-utility)说明交易费收入用于每日 24 小时 TWAP 回购，执行账户归属零地址协议金库。
- 采集器从官方 `systemConfig.fee_collector_account_index` 动态解析协议系统账户，并用 `accountsByL1Address(0x0)` 的唯一 type-5 账户和 `orderBooks` 的唯一活动 LIT/USDC spot 市场交叉校验。
- 只计算 `bid_account_id == fee_collector_account_index` 的已执行成交；支付额为 `price × size`。协议账户位于 ask 侧时只记录告警，不抵扣或伪装成回购。
- `recentTrades` 最多返回最近 100 笔且无历史游标。常驻进程每 30 秒采样一次；上一笔 `trade_id` 不在新窗口时记录缺口，该 UTC 日只能是 PARTIAL。
- PostgreSQL 不保存完整 100 笔窗口，只保存命中的协议买入、一个当前游标和每天一条覆盖状态。标准成交和日期 manifest 按 92 日循环，命中成交的原始行按 90 日循环。

## 日更命令

```bash
BUYBACKS_ENABLED=true DATA_MODE=live DATABASE_INGEST_URL=实际写入数据库 \
  .venv/bin/carryscope value-capture-daily
```

按顺序归档 Hyperliquid、Aster、Lighter 回购和四个平台的日成交额；某平台失败仍尝试其他平台，失败不会被写成零。Variational 只读取统一的 PostgreSQL 市场快照。`carryscope-buybacks.timer` 在 00:10 UTC 运行；`carryscope-lighter-buyback-watch.service` 常驻采样 Lighter L2 账本。

滚动留存见 [DAILY_STORAGE.md](DAILY_STORAGE.md)：页面 90 日、标准数据 92 日、原始响应 90 日，不做异地归档。

## 状态监控交接

见 [LONG_TERM_READONLY.md](LONG_TERM_READONLY.md)。五分钟状态 JSON 与交易数据日更互相独立。专用监控账号只读固定文件，没有 sudo 或 docker 组权限。当前仓库提供强制命令、快照脚本、SSH 配置和 systemd 单元，尚未远端安装。

本机 OpenSSH 用一次性本地主机密钥通过配置解析和 `-T` 有效策略检查；六类非白名单命令被拒绝。Linux systemd 实机行为、完整生产 SSH 配置合并仍需管理员验证。本轮 02:52 北京时间经原只读账号重新读取服务器：根分区 62%（约 22 GB 可用），内存可用约 2.0 GiB；未修改远端状态。

## 完成本地验证

- Python 全套 193 passed、1 skipped（未配置 PostgreSQL 集成环境）；ruff、mypy 通过。
- 前端全量 ESLint、TypeScript 和生产构建通过。
- Aster 30 日、50,497 条已保存原始买入记录，价格乘数量及数量逐日独立复算与汇总一致。
- 浏览器实测平台切换、Aster 曲线、VAR 每 1B 估算、Lighter 授权缺口、中英文切换；已检查桌面截图。移动端真机与 Linux 生产安装未验证。
