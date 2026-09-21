# OLP Monitor P0 deployment evidence

Date: 2026-09-18 UTC  
Environment: production VPS  
Public navigation: disabled (`NEXT_PUBLIC_OLP_MONITOR_ENABLED=false`)

| Check | Result | Evidence |
| --- | --- | --- |
| Forward migration | PASS | PostgreSQL Alembic revision `0010_olp_monitor_p0` |
| Pre-deployment backup checksum | PASS | `carryscope-20260918T170920Z.dump: OK` |
| Official Variational stats | PASS | 552 listings parsed; content hash `b3b5720d8a66c75a547e3426caf102683077304035cde9583019b50a692162f8` |
| Public Arbitrum RPC reachability | PASS | Confirmed-log scan and fixed-block Multicall both completed |
| Historical Factory backfill | PARTIAL | First run advanced all three streams to block `300905679`; safe head was above `506504619` |
| First PoolCreated window | PARTIAL | 21 unique pools inserted; full historical pool count is not yet known |
| First protocol-event window | PARTIAL | 78 accepted records; unknown addresses are retained as warnings, not inferred as pools |
| First Pool → Core window | PARTIAL | 48 relevant USDC transfers indexed |
| Same-block Pool Multicall | PARTIAL | 21/21 balances returned at block `506505039`; run remains `BACKFILLING` because the registry is incomplete |
| Verified TVL publication | NOT_TESTED | Aggregator correctly returned `NO_COMPLETE_POOL_SNAPSHOT` |
| Public API read-only enforcement | PASS | `POST /api/v1/olp/overview` returned HTTP 405 |
| Public navigation gate | PASS | Homepage contains no clickable `/olp` link |
| Isolated restore verification | NOT_TESTED | Backup checksum passed; restore drill remains a release gate |
| Arbiscan 20/20/20 manual samples | NOT_TESTED | Must be completed after historical backfill |

The observed partial Pool TVL is not a research result and must not be compared with official TVL. The page remains `BACKFILLING / GATED` until the full Factory count, complete Multicall, event/transfer reconciliation, restore drill, and manual samples have reproducible evidence.
