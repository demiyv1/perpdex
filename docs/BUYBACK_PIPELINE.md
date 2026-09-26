# Hyperliquid 回购最小完整流程

本文说明 Hyperliquid Assistance Fund 的 HYPE/USDC 明细流程。本地已扩展 Aster、四平台页面和 VAR 金库指标，最新状态见 [VALUE_CAPTURE_PROTOTYPE.md](VALUE_CAPTURE_PROTOTYPE.md)。生产开关默认关闭；未推送、创建 PR、部署或启用服务器定时任务。

## 来源与范围（2026-09-22 核验）

- [官方费用机制](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees) 指定 Assistance Fund 地址 `0xfefefefefefefefefefefefefefefefefefefefe`，说明它将交易费转换为 HYPE。
- [官方 Info API](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint) 的 `userFillsByTime` 一次最多返回 2,000 笔，只保留最近 10,000 笔。范围端点为包含边界的毫秒时间。
- 实测 `spotMeta` 的 HYPE/USDC 为 `@107`，按 tokenId 而不是 ticker 识别：HYPE `0x0d01dc56dcaaca66ad901c959b4011ec`、USDC `0x6d1e7cde53ba9467b783cb7c530ce054`。启动时重新核对映射，缺失或歧义直接失败。
- 只有 `side=B`、`dir=Buy` 的对应市场成交进入购买统计。其他市场或异常卖出使当天覆盖降为 PARTIAL；原始价格、数量、手续费及手续费资产保留在证据中。
- Surf 在本机不可用（`surf sync` 返回 command not found）；本轮使用官方文档和官方公开接口，没有将研究插件接入生产运行时。

统计的是成交数量和成交价乘数量的 USDC 支出，不含手续费，不自动换算美元，也不将普通转账或烧毁再计为购买。手续费在明细单列。归属依据来自官方地址说明；不是自建节点独立证明每一笔交易的区块最终性。

## 采集与证据

只采集已结束且结束超过 5 分钟的 UTC 日期。先读取目标日期，再验证接口仍保留该日期之前的成交。任一区间达到返回上限时递归二分时间区间，避免以末笔时间加一分页漏掉同毫秒成交；单毫秒仍饱和或请求预算耗尽即失败。429/502/503/504 有限重试；每次任务最多 40 个请求。

COMPLETE 只表示在上述接口保留窗口和响应语义下覆盖成立。没有此前成交作为边界证据时，即使返回为空，也不能标记完整的零回购日。五分钟等待及 API 已返回成交是本版本确认依据，不伪装为独立区块审计。

某些成交 hash 为全零。事件身份使用账户与 `tid`，绝不把全零 hash 当唯一交易定位。页面展示最近 90 个完整 UTC 日；标准事件、日期 manifest 与日快照在 PostgreSQL 保留 92 日滚动窗口，原始 fill JSON 保留 90 日。内容完全相同的重跑复用同一 manifest，避免重复占用。该轻量板块不做异地归档，窗口外数据由受限留存任务删除。

PostgreSQL 使用事务级 advisory lock 防止同时采集；执行证据和日期 manifest 原子提交。失败在独立事务记录。读端优先保留最近 COMPLETE 结果，后续失败或历史截断不会把已有完整日期替换为空；同时显示最新尝试状态及旧结果采集时间。若始终无完整结果，显示最近非失败的小计。SQLite 仅供本地串行预览。

## 本地运行

在仓库根目录执行（Python 依赖已安装时）：

```bash
mkdir -p local-data
DATABASE_MIGRATOR_URL=sqlite+pysqlite:///local-data/buybacks.db .venv/bin/alembic upgrade head
APP_ENV=local BUYBACKS_ENABLED=true DATA_MODE=live \
DATABASE_INGEST_URL=sqlite+pysqlite:///local-data/buybacks.db \
.venv/bin/carryscope buybacks --day 2026-09-20
APP_ENV=local BUYBACKS_ENABLED=true DATA_MODE=live \
DATABASE_URL=sqlite+pysqlite:///local-data/buybacks.db \
.venv/bin/uvicorn apps.api.main:app --host 127.0.0.1 --port 8100
```

另一个终端进入 `apps/web`：

```bash
NEXT_PUBLIC_BUYBACKS_ENABLED=true API_INTERNAL_BASE_URL=http://127.0.0.1:8100 \
npm run dev -- --port 3100
```

访问 `http://127.0.0.1:3100/buybacks`。`local-data/` 已忽略，不提交数据库。示例历史日期随上游保留窗口移动可能变为 PARTIAL/UNKNOWN；省略 `--day` 则选择昨天 UTC。重启 API 时设置同样的显式数据库地址，避免读到内存数据库。

## API 与 UI

- `GET /api/v1/buybacks?days=7`：1–31 个已结束 UTC 日期，逐日显示空缺、采集时间和最近任务状态。
- `GET /api/v1/buybacks/runs/{run_id}?offset=0&limit=50`：按不可变 run 固定分页，最大每页 100 条；重采集不会让翻页串批次。
- `GET /api/v1/buybacks/evidence/{event_id}`：标准事件、provider 标识和内容哈希；90 天内同时返回原始成交，期满后明确返回 `PRUNED`。
- `/buybacks`：日支出图、日期选择、HYPE/USDC 指标、手续费与逐笔证据、双语方法说明。未采集日期用缺口表示，不使用演示成交填充。

这些 GET 路径仅访问已保存数据，不在用户刷新时请求交易平台。未启用或 fixture 环境返回 503，避免把虚构数据当真实回购。

## 调度与发布

新增 `carryscope-buybacks.timer` 为 00:10 UTC（北京时间 08:10），采集上一完整 UTC 日；相比零点留十分钟缓冲，不改现有日快照或实验调度。安装脚本不会自动启用新 timer。Persistent 补触发只采集最近完整日，不自动填满长时间停机缺口；历史补采通过显式 `--day` 串行执行，并受源窗口限制。

`carryscope-buyback-retention.timer` 每日清理到期原始 provider JSON，以及 92 日窗口外的标准执行账本、日期 manifest、协议成交额、Variational 金库与平台日快照。表仍禁止普通 UPDATE/DELETE；只有持有 advisory lock 且显式设置当前事务留存开关的 ingest 角色可以删除。该策略不配置、依赖或声明异地归档。

部署前必须核实稳定生产备份、隔离恢复、迁移兼容及 PostgreSQL 权限；本地 SQLite 测试不能替代这些证据。通过审核后才迁移到 `0013_buyback_evidence`，设置后端 `BUYBACKS_ENABLED=true`，以 `NEXT_PUBLIC_BUYBACKS_ENABLED=true` 重建前端。先人工跑一个完整日并抽查证据，再由维护者启用定时任务。

迁移仅新增两张表和只读/写入权限，不改现有账本。PostgreSQL 触发器禁止 UPDATE/DELETE。问题回退优先关闭新功能及 timer，保留已采集数据；不执行破坏性降级。生产完整备份未核实前不提交 PR。

## 本轮本地证据

| UTC 日期 | 接口覆盖 | 已识别买入笔数 | HYPE 数量 | 成交支出 USDC（不含费） |
|---|---|---:|---:|---:|
| 2026-09-18 | PARTIAL：存在其他市场 | 1,418 | 32,906.54 | 2,963,288.31620 |
| 2026-09-19 | COMPLETE | 651 | 15,011.55 | 1,390,214.55674 |
| 2026-09-20 | COMPLETE | 792 | 17,749.99 | 1,630,118.82197 |

这些数字为本地采集样本，不能称为上线指标或独立链上审计结果。三日共 2,861 条执行；保存后的原始价格×数量及数量合计独立复算一致，每日额外抽查 10 条 HTTP 证据返回。数据库约 6 MB，未长期压测存储增长。

后端全套本轮 183 passed、1 skipped（未配置 PostgreSQL 集成环境）；新增测试覆盖分页饱和、同毫秒成交、零 hash、重复、修订、覆盖下降、任务失败、接口只读和证据分页。SQLite 迁移通过；PostgreSQL 实例执行与容器构建尚未验证。浏览器已验证真实页面、日期选择、部分覆盖提示、缺失日期、分页、时间范围和中英文切换。
