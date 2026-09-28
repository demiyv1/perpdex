# 日更与本地存储

## 已确定的产品范围

- HYPE、Aster、Lighter：核验实际回购支出及对应交易量。
- VAR：协议金库余额和变化；不加入实际回购，也不把金库变化直接解释为收入。
- 页面展示滚动 90 个完整 UTC 日的曲线；缺失数据留空。
- 每 1B 成交价值捕获 = 同窗口捕获金额 / 同窗口成交量 × 1,000,000,000。
  金库变化代理与回购支出分开标注，币种明确；时间窗不匹配、成交量缺失或为零时不计算。
- 新数据模块每日批处理，不因页面刷新重新采集，不恢复全量账本索引。

四平台页面采用同一 00:10 UTC 日界任务。Hyperliquid 与 Aster 保存可核验回购成交及官方 24H 成交额；Lighter 另用一个常驻、低写入采样器连续读取官方 L2 公开成交账本，只保存协议系统账户在 LIT/USDC 中作为买方的成交、一个当前游标和每日一条覆盖状态，不保存其余市场逐笔数据；Variational 使用既有分钟快照与金库日快照，不重复请求市场 API。具体能力与限制见 [VALUE_CAPTURE_PROTOTYPE.md](VALUE_CAPTURE_PROTOTYPE.md)。

## 价值捕获存储分工

服务器只保留页面所需的滚动窗口：页面 90 日、标准成交账本和日快照 92 日、原始 provider JSON 90 日。两日缓冲用于补采和 UTC 日界计算。到期任务会删除窗口外的标准成交、日期 manifest、协议成交额、Variational 金库和平台日快照；不建立长期全量账本。

当前价值捕获保留策略不包含异地上传，也没有“异地校验成功后才能删除”的前置条件。未来若采用异地归档，必须作为新的独立策略重新评审。Lighter 的公开 `recentTrades` 只有最近 100 笔且没有历史游标，因此每 30 秒采样一次；上一游标不在新窗口时，该 UTC 日自动降为 PARTIAL。该高频任务只写命中的协议买入，正常无命中轮次仅更新两条小型状态记录。

## OLP 热数据与冷归档

OLP 账本采用以下保留模型：

- PostgreSQL 保留当前 Pool 余额、完整 snapshot run 汇总、指标时间序列和最近 90 天的 OLP 关联 ERC20 流。
- 每个 Pool 的历史余额变化不再写入明细表；页面使用当前余额和聚合指标历史，不受影响。
- Variational listing current 仍每分钟更新；完整 listing 历史由每小时降为每日一次。
- 超过 90 天的 `erc20_flows` 与既有 `pool_balance_snapshots` 先导出为 CSV gzip，再验证 gzip、行数和 SHA-256；只有验证成功后才用事务性 table swap 释放数据库空间。
- `olp_archive_manifests` 保存不可变归档回执；`/opt/carryscope/archives/olp` 必须与部署 rsync 隔离，不能随版本发布被删除。
- 历史回填中存在 `1970-01-01` 时间戳的行不会被猜测修正。归档回执将其标记为 `PARTIAL_HISTORICAL_TIMESTAMP_UNAVAILABLE`，同时保留区块号、交易哈希和日志序号作为可验证身份。

月度 `carryscope-olp-archive.timer` 执行同一流程。归档前必须先生成校验通过的 PostgreSQL 备份；任何导出、计数或哈希检查失败都会保留数据库原表并恢复采集定时器。

## 可选人工导出命令

```bash
DATABASE_URL=sqlite+pysqlite:///local-data/buybacks.db \
  .venv/bin/carryscope archive-buybacks RUN_ID --directory local-data/archives
.venv/bin/carryscope verify-buyback-archive DOWNLOADED.jsonl.gz --sha256 EXPECTED_SHA256
```

每个 gzip 文件含一个采集 manifest，以及其引用的标准事件、原始成交、记录时间。该命令只在原始 JSON 尚处于 90 天保留期内可用，属于人工导出工具，不是定时异地存储策略。导出保留十进制字符串，不包含服务器密钥、配置或其他业务表。伴随 receipt 记录 SHA256、MD5、大小、记录数和日期；校验检查整个文件 SHA256、每条证据内容哈希，以及 manifest 成员数量和顺序。
