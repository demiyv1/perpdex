# 日更与 Google Drive 存储

## 已确定的产品范围

- HYPE、Aster、Lighter：核验实际回购支出及对应交易量。
- VAR：协议金库余额和变化；不加入实际回购，也不把金库变化直接解释为收入。
- 页面展示滚动 30 个完整日的曲线；缺失数据留空。
- 每 1B 成交价值捕获 = 同窗口捕获金额 / 同窗口成交量 × 1,000,000,000。
  金库变化代理与回购支出分开标注，币种明确；时间窗不匹配、成交量缺失或为零时不计算。
- 新数据模块每日批处理，不因页面刷新重新采集，不恢复全量账本索引。

四平台页面、滚动 30 日曲线、HYPE/Aster 真实采集和 VAR 金库变化估算已在本地实现；Lighter 实际成交与 HYPE/Aster 同窗口成交量仍待接入。具体能力与缺口见 [VALUE_CAPTURE_PROTOTYPE.md](VALUE_CAPTURE_PROTOTYPE.md)，均未部署生产。

## 存储分工

服务器保留体积很小的历史日汇总及归档索引，页面默认查询最近 30 日。近期明细供证据查询使用；较早的核心明细按平台、日期压缩存入 Drive。Drive 用于文件归档，不作为线上数据库或网页实时数据接口。

采集、数据库提交、导出、上传、远端下载校验应依次执行；上传失败不丢失已采集结果。日更降低请求频率，压缩归档减少本地明细占用，但不能解决全量采集的计算成本，也不能保证上游接口保留完整一天的历史。必须继续检查接口覆盖；超出上游保留窗口时标记不完整。

## OLP 热数据与冷归档

OLP 账本采用以下保留模型：

- PostgreSQL 保留当前 Pool 余额、完整 snapshot run 汇总、指标时间序列和最近 90 天的 OLP 关联 ERC20 流。
- 每个 Pool 的历史余额变化不再写入明细表；页面使用当前余额和聚合指标历史，不受影响。
- Variational listing current 仍每分钟更新；完整 listing 历史由每小时降为每日一次。
- 超过 90 天的 `erc20_flows` 与既有 `pool_balance_snapshots` 先导出为 CSV gzip，再验证 gzip、行数和 SHA-256；只有验证成功后才用事务性 table swap 释放数据库空间。
- `olp_archive_manifests` 保存不可变归档回执；`/opt/carryscope/archives/olp` 必须与部署 rsync 隔离，不能随版本发布被删除。
- 历史回填中存在 `1970-01-01` 时间戳的行不会被猜测修正。归档回执将其标记为 `PARTIAL_HISTORICAL_TIMESTAMP_UNAVAILABLE`，同时保留区块号、交易哈希和日志序号作为可验证身份。

月度 `carryscope-olp-archive.timer` 执行同一流程。归档前必须先生成校验通过的 PostgreSQL 备份；任何导出、计数或哈希检查失败都会保留数据库原表并恢复采集定时器。

## 已实现的归档命令

```bash
DATABASE_URL=sqlite+pysqlite:///local-data/buybacks.db \
  .venv/bin/carryscope archive-buybacks RUN_ID --directory local-data/archives
.venv/bin/carryscope verify-buyback-archive DOWNLOADED.jsonl.gz --sha256 EXPECTED_SHA256
```

每个 gzip 文件含一个采集 manifest，以及其引用的标准事件、原始成交、记录时间。导出按事件逐条读取，保留十进制字符串，不包含服务器密钥、配置或其他业务表。伴随 receipt 记录 SHA256、MD5、大小、记录数和日期。重复导出同一 run 不覆盖既有文件。校验检查整个文件 SHA256、每条证据内容哈希，以及 manifest 成员数量和顺序；它不是完整数据库恢复程序。

## 2026-09-22 云盘兼容性实测

- 已通过 Google Drive 插件创建 `CarryScope 数据归档` 文件夹。
- 已上传 2026-09-20 HYPE 样本：792 条，139,133 字节（约 139 KB）。
- Drive 元数据回读确认文件名、类型和大小与本地一致。
- 本地压缩文件解压和全部证据校验通过；SHA256 为 `c158ff0f4ca921654b68f0df74d8e43e37adfbdc634f62645061add483bfd9eb`。
- 插件返回的临时下载地址在本机下载时返回 HTTP 403；元数据封装未返回请求的 checksum 字段。因此**远端字节级校验尚未完成**，receipt 保持 `cloud_verified=false`，未删除本地数据。
- 样本：https://drive.google.com/file/d/17v76GQUb3HlfAc52hXLeR2PQbDuK0ESm/view

目前只是桌面插件上传验证，服务器无人值守 Drive OAuth 授权与定时上传尚未配置。用户提供 5 TB 额度信息，尚未查询实际剩余容量；不能用单日 HYPE 样本保证四平台长期用量。Google Drive 支持普通文件上传及断点续传，见 [官方上传文档](https://developers.google.com/workspace/drive/api/guides/manage-uploads)。服务器后续应使用独立授权、受限目录、有限重试和下载校验，不依赖桌面对话常驻。
