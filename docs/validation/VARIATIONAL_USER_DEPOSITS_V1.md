# Variational user deposits v1 — audit and repair

Status: implementation and pre-deployment validation complete. Production status is
determined from the active release audit, migration revision and API health evidence.

## Root cause

The previous `olp-settlement-daily-v2` metric did not collect ordinary user deposits. It
summed retained `OLPToPoolTransfer` rows whose source was not the configured Core OLP or
Loss Refund address and labeled those rows as user deposits. Recent reconciliation moved
to `olp_reconciliation_results`, while the legacy `clearing_events.reconciled` field stayed
null. The old query therefore returned zero even though ordinary `depositUSDC` activity
existed. The UTC day boundaries and front-end cache were not the cause.

The production `receipt_flows` stream is intentionally disabled in Core Ledger mode, so
ordinary user funding receipts were never retained by the bounded core pipeline.

## Old and repaired pipelines

Old:

`OLPToPoolTransfer → legacy reconciled flag → exclude two configured addresses → daily zero → overview API → all pages`

Repaired:

`Deposited topic → batch transaction selector filter → decode depositUSDC sender/pool UUID → Pool participant match → exact native-USDC Transfer reconciliation → compact evidence table → complete UTC-day aggregate → shared overview API → /settlements and /onchain`

`tx.from` is stored for audit only. It is not used as the user address because the
transaction may be submitted by a relayer.

## Three-day read-only audit

| UTC day | Pools at day end | New / active Pools | Old value | Verified ordinary deposits | Events / user-side addresses | Other Deposited-path activity | Ordinary coverage |
|---|---:|---:|---:|---:|---:|---:|---|
| 2026-10-08 | 201,082 | 444 / 18,759 | 0 | 13,800,131.954142 USDC | 2,833 / 2,068 | 49,797,707.049331 USDC | COMPLETE |
| 2026-10-09 | 201,590 | 508 / 14,918 | 0 | 8,714,872.362279 USDC | 2,082 / 1,695 | 37,952,631.010155 USDC | COMPLETE |
| 2026-10-10 | 201,930 | 340 / 8,327 | 0 | 5,108,271.564194 USDC | 1,401 / 1,161 | 21,470,428.573046 USDC | COMPLETE |

All 6,316 ordinary deposit events across the three dates had exactly one matching native
USDC transfer and zero raw-unit reconciliation differences. Full Pool inflow remains
`PARTIAL`: Atomic, Batch and other call paths were deliberately not inferred or summed.
The other Deposited-path activity was emitted by
`0x6df2af891379af92bfdc0a97e9feb12e53a047ba` through selector `0x45c6b8c7`.
It remains unclassified and is not a permanent user or OLP allow/deny-list entry.

The machine-readable audit summary is
`docs/validation/variational-user-deposits-v1-audit.json`.

## Evidence samples

- `0x233949628319ec2fedb5090916b3d1612774b478fb7c527c805c51fca34b50da`
- `0x8c218f4268c8ccbf054c74a45ebae9dd5464a30b230931924c0b1d4d86e0eb00`
- `0xf3cd1ffa030378521460c7caf1b345bc50b78290b1d34c880ebc5d0cad192df5`

Each sample is traceable by chain id, block, transaction hash, event log index, transfer
log index, Pool UUID, depositor and amount. The API evidence endpoint is
`GET /api/v1/olp/user-deposits`.

## External cross-check

The public Dune query references
`variational_arbitrum.oracle_call_depositusdc`, filters successful calls and uses the
decoded `sender` rather than `call_tx_from`. This matches the repaired identity rule.
The unauthenticated public page did not expose a stable row export for the requested
dates, so numeric Dune comparison is `NOT_TESTED`; the production metric does not depend
on Dune.

## Storage and runtime

- One bounded daily job plus one retry; no resident process and no page-time RPC.
- One-time initial range: 1,500,000 blocks, enough to cover the three audited days.
- Typical day: about 1,400–2,800 retained deposit rows; non-deposit protocol activity is
  filtered before receipt fetching and is not persisted in the new table.
- Evidence retention: 35 days; daily snapshot retention: 100 complete UTC days.
- Expected steady-state table plus indexes: roughly 50–120 MB at the observed rate.
- RPC work is I/O-bound and rate-limited in batches of 20 with 1.5 seconds between
  batches. The 2026-10-08 read-only audit used 6,443 transaction lookups and 2,833 receipt
  lookups; the deployed collector only performs this once per UTC day.

## Rollback

Disable `carryscope-olp-user-deposits.timer` and roll the application image back. Existing
v2 daily rows are not overwritten or recalculated. Migration downgrade is intentionally
disabled; a forward repair may leave the compact evidence table unused without affecting
the existing OLP ledger.
