# CarryScope 发布状态

验证日期：2026-09-14（Asia/Shanghai）

`SITE_STATUS=ONLINE`

`LONG_HOLD_EXPERIMENT_STATUS=PRESTART_CAPTURE`

`PRODUCTION_RESEARCH_RELEASE_STATUS=BLOCKED`

网页与公开只读 API 已在线，但长期成本实验尚未创建正式持仓，也不发布平台优劣结论。当前唯一共同阻断原因是 `WAITING_VARIATIONAL_RATE_SOURCE`：部署服务器访问 Variational 双向 Swap 融资接口得到 HTTP 403，且方向语义尚未形成可复现证据。

| 门禁 | 状态 | 说明 |
|---|---|---|
| Unit / contract / API tests | PASS | 115 passed、1 skipped；新增 EST/EDT 日融资同步、跨周末有效期、实时门禁、请求复用、60 秒时差和契约型 fingerprint 覆盖；PostgreSQL 专项由生产实测补充 |
| Python lint / strict typecheck | PASS | Ruff 与 mypy strict；21 个 Python source files 无错误 |
| Next.js lint / typecheck / production build | PASS | Next.js 16.3.5；长期实验页和 Markets 动态路由构建成功 |
| PostgreSQL 16 V2 迁移 | PASS | 服务器为 `0004_long_hold_v2 (head)`；新表、唯一索引和不可变触发器已核验 |
| Docker Compose 镜像与健康检查 | PASS | Python 3.12.7 API/research 镜像和 Web 镜像构建成功；API、Web、PostgreSQL 正常运行 |
| Variational public metadata / OI | PASS | 单请求全市场采集；双边 OI、Decimal 和共享缓存已验证 |
| Observation pipeline / schema audit | PASS | 连续两次各写入 553 行；fingerprint 幂等，schema change 外键完整，Data Health 当前为 PASS |
| Variational Swap 分类 | PARTIAL | API 无结构化 instrument type；严格使用 `Swap on ` 名称前缀 |
| Swap 官方时段文档核验 | PASS | 当前 6 个 Swap 均有版本化官方文档证据；新增立即同步并每日复核 |
| TradeXYZ DEX / 市场 / 映射发现 | PASS | 从官方 metadata 动态发现 `xyz:` 市场；当前 6 对映射均保存双方证据 |
| TradeXYZ 零折扣手续费参数 | PASS | 从市场 metadata 读取 `deployerFeeScale` 与 `growthMode`，按版本化公式计算 |
| TradeXYZ 1M L2 实际开仓证据 | NOT_TESTED | 融资硬闸门在 L2 请求前生效；不得用独立探测替代同窗口四腿证据 |
| Variational 双向融资接口可达性 | FAIL | 服务器直连 `/api/funding/swap` 返回 HTTP 403；未人工抄录或推导费率 |
| Variational 融资方向语义 | NOT_TESTED | `VARIATIONAL_FUNDING_SIGN_CONVENTION=unverified`；正式资金事件禁止生成 |
| 四腿正式生产开仓 | NOT_TESTED | 6 个候选均为 `PRESTART_CAPTURE`；正式 cohort=0、legs=0 |
| 当前入场窗口状态 | PASS | V3 每 5 分钟使用当前全市场响应；核验时 Variational 为 OPEN、TradeXYZ 为 AVAILABLE |
| 小于 60 秒同窗口执行证据 | NOT_TESTED | 融资前置门禁未通过，未请求 L2；待首次真实原子开仓验证 |
| 生产任务调度 | PASS | discover/open 每 5 分钟；Variational Swap 融资在交易日 17:05 ET；TradeXYZ funding/value 每小时；reconcile 每日；systemd 统一使用生产 Compose |
| 公开 API 只读保护 | PASS | 实验页 HTTP 200；公开 POST 请求 HTTP 405 |
| 备份 checksum 与隔离恢复 | PASS | `carryscope-20260914T032414Z.dump` 校验通过；独立恢复库为 `0004_long_hold_v2` 且 V2 记录可读取 |
| 异地备份 | NOT_TESTED | 当前未配置对象存储或第二备份位置 |
| 安全复审 | PARTIAL | Cloudflare/Caddy/SSH 已部署；仍需周期性外部扫描和补丁复审 |
| 24–72 小时实验 soak test | NOT_TESTED | 必须从首个正式四腿开仓后开始计算，预启动等待时间不能替代 |

## 当前生产事实

- 候选 Swap：6。
- 已准备正式开仓：0。
- 阻断原因：`WAITING_VARIATIONAL_RATE_SOURCE`。
- readiness snapshots：2766（核验时点）。
- experiment job runs：506（核验时点）。
- source captures：481（核验时点）。
- 正式长期实验 cohort：0。
- 正式长期实验 legs：0。
- 正式长期实验 cost events：0。

只允许 `PASS | FAIL | PARTIAL | NOT_TESTED`。任务运行成功只代表程序执行完成，不代表业务门禁通过；`COMPLETE`、`BLOCKED` 等任务状态不直接替代验证结论。
