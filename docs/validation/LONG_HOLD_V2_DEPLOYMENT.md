# Swap 长期成本实验 V2 部署记录

## 已部署能力

- 对每个已核验 Swap 维护一个预启动候选，并持久化逐门禁 readiness snapshot。
- 使用相同 underlying quantity 构建 Variational Long/Short 与 TradeXYZ Long/Short 四腿。
- 每腿 USD 1,000,000 初始现金和名义本金，实际杠杆 1x，配置上限 2x。
- Variational 使用 1M 公开指示性 bid/ask；TradeXYZ 使用同窗口 L2 并处理最后一档部分成交。
- 执行成本、交易手续费、融资/资金支付、数据缺口和修正均进入 append-only 事件账本。
- 当前权益采用固定数量和入场参考价计算；负权益只产生研究标记，不触发平仓或清算。
- API、CSV 和网页均从 PostgreSQL 权威账本读取；CSV 保持数值负号并防护文本公式注入。
- 程序退出状态与业务门禁状态分离；失败任务会留下不含敏感正文的审计记录。

## 当前运行状态

```text
6 个 Swap 候选
  → 官方交易时段：已验证
  → TradeXYZ 映射：已验证
  → TradeXYZ 手续费参数：已验证
  → Variational 双向融资源：HTTP 403，阻断
  → 四腿开仓：未执行
  → 正式 cohort / legs：0 / 0
```

该状态是安全的预期结果。系统没有把公开单一 funding rate 当成 Swap 双向融资，也没有以 0 填补缺失数据。

## 解除阻断的必要条件

1. 部署服务器能稳定读取官方双向融资响应，且响应 schema 通过验证。
2. 人工核实并配置融资符号语义；保留原始证据和 schema fingerprint。
3. 两个平台同时处于可用状态，且执行数据时间差不超过 60 秒。
4. Variational 1M quote 与 TradeXYZ 1M L2 都能完整覆盖共同数量。
5. 四腿及八条 entry cost events 在同一事务中写入。

未满足任一条件时，系统继续显示 `PRESTART_CAPTURE`，不会补写历史开仓。
