# CarryScope

协作分支、Pull Request 审核及生产固定 SHA 部署流程见
[`docs/COLLABORATION_AND_DEPLOYMENT.md`](docs/COLLABORATION_AND_DEPLOYMENT.md)。

CarryScope 是一个中文、公开只读的跨平台衍生品持仓成本研究系统。Markets 页面已接入 Variational 官方公开市场统计；长期成本实验已实现持久化事件与只读查询，OLP 使用核心账本范围；各环境的实际运行状态以 API 和采集记录为准。实时市场数据不代表跨平台研究结论，也不能解除生产发布门禁。

当前代码状态与本地验证边界见 [数据口径变更说明](docs/DATA_INTEGRITY.md)。下方早期验证状态不能直接作为当前生产状态证明。

## 本地启动

```bash
cp .env.example .env
docker compose up --build
```

将 `.env` 中的 `DATA_MODE` 改为 `live` 可启用 Variational 近实时 Markets；保持 `fixture` 则使用冻结演示数据。官方市场统计接口无需 Token。唯一的分钟快照任务用一次 `/metadata/stats` 请求覆盖全部标的及双边 OI，将已验证响应写入 PostgreSQL；API、OLP、普通采集和价值捕获只读该快照。长期实验仅在快照超过 60 秒时通过共享 advisory lock 刷新一次。上游客户端继续保留 1.1 秒最小请求间隔和 429 有界退避。

discovery 发现名称严格以 `Swap on ` 开头的新合约时，会读取 Variational 官方 Swap Markdown 文档并自动核验标准交易时段；既有映射每 24 小时复核一次。唯一匹配自动启用，歧义、文档缺失或格式变化保持 `UNKNOWN` 并进入 Data Health 告警，不影响市场和 OI 展示。

Swap 明细页将 100K 指示价拆为独立成交成本监视器；长期实验位于 `/experiments/long-hold`。V2 先运行 `PRESTART_CAPTURE`，保存 TradeXYZ metadata、费用配置、Variational 融资可用性和每个 Swap 的启动闸门。全部证据通过后，系统才在单一事务同步创建 Variational/TradeXYZ 的 Long/Short 四腿。每腿 1M 现金、目标 1M 敞口（实际 1x，上限配置 2x），四腿使用相同底层数量以避免把残余方向敞口混入成本研究。费用、资金事件和缺口以 append-only 账本保存，并可由只读 API 确定性导出 CSV。Variational 双向融资已有 HTTP 采集路径；符合闸门的资产可以进入 ACTIVE 模拟实验，来源缺失的资产继续阻断。ACTIVE 不代表真实交易或已满足跨平台结论门槛。

- Web：<http://localhost:3000>
- API：<http://localhost:8000/api/v1/summary>
- OpenAPI：<http://localhost:8000/docs>

OLP 监视器代码位于 `/olp`，默认通过 `NEXT_PUBLIC_OLP_MONITOR_ENABLED=false`
保持导航不可点击。只有 Factory 历史回填、完整同区块 Multicall、USDC Transfer
对账和抽样验证完成后才能启用。首次初始化顺序与数据口径见
`docs/OLP_MONITOR.md`。

生产环境必须设置 `APP_ENV=production`、`DATA_MODE=live`、真实数据库凭证与 `VARIATIONAL_MARKET_SCHEMA_VERIFIED=true`。Variational 市场统计使用官方公开只读接口且无需 Token；funding 方向验证使用独立门禁，未通过时方向 carry 保持暂停。

## 验证

```bash
python -m pytest
cd apps/web && npm run build
carryscope validate-variational-live --output docs/validation/variational-live-latest.json
python services/research/main.py experiment-discover
```

Variational public metadata、详细 Long/Short OI schema 与官方 Swap 标准时段文档匹配已具有真实 `PASS` 证据；Markets API 同时返回 signed/absolute 净 OI、LONG/SHORT/BALANCED 方向、净敞口比例和时段证据。Swap 类型分类和 funding 方向仍为 `PARTIAL`。TradeXYZ、VPS、Cloudflare、域名、备份恢复与 soak test 仍为 `NOT_TESTED`，发布状态为 `BLOCKED`。详细边界见 `docs/CURRENT_STATE_AUDIT.md` 与 `docs/validation/RELEASE_STATUS.md`。

## F1 硬闸门

Rolling 30D 的生产创建任务在执行前会读取 F1 reconciliation manifest。仓库内默认模板的全部 MUST 项均为 `NOT_TESTED`，所以任务会失败关闭：

```bash
carryscope validate-f1 docs/validation/f1-template.json
```

只有 Funding、Long/Short L2、固定数量退出与 all-in 成本全部为 `PASS`，且 Entry、Exit、Carry 证据可读、逐事件金额误差小于 USD 0.01，才允许进入 Phase G。
