# Variational September 2026 Public Research Data

This archive accompanies the PerpDEX report **Variational 2026年9月观察报告**.

## Contents

- `source/`: observed protocol, market, wallet and public historical TVL CSV inputs.
- `derived/`: deterministic tables and calculation summaries used by the report.
- `validation/`: input-integrity and calculation-consistency results.
- `provenance/`: delivery index, export manifest and schema mapping.

## Important limits

- Most market, protocol and wallet observations cover only mid-to-late September 2026.
- `variational_tvl_daily_public.csv` is a public historical aggregation series with partially verified upstream provenance; it is not presented as Variational's official historical API.
- Validation `PASS` means that the calculations are consistent with the included inputs. It does not mean that the historical record is complete or that every economic interpretation has been verified.
- Wallet balance changes are not equivalent to protocol revenue, profit or complete OLP capital.
- Analysis and report-build scripts are intentionally not included in this public data archive.

All timestamps and report windows use UTC unless explicitly stated otherwise.
