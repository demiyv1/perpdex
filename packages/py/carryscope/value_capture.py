"""Read-only value-capture projection; public requests never contact providers."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .buyback_hyperliquid import USDC_ID
from .buyback_store import _stamp
from .models import BuybackCaptureRun, ProtocolVolumeDailySnapshot
from .repository import DatabaseRepository

PLATFORMS = [
    (
        "hyperliquid",
        "HYPE",
        "USDC",
        "OFFICIAL_BUYBACK",
        "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees",
    ),
    (
        "aster",
        "ASTER",
        "USDT",
        "OFFICIAL_BUYBACK",
        "https://docs.asterdex.com/usdaster-token/tokenomics",
    ),
    (
        "lighter",
        "LIT",
        "USDC",
        "OFFICIAL_BUYBACK_UNVERIFIED_EXECUTIONS",
        "https://docs.lighter.xyz/about-lighter/lit-utility",
    ),
    (
        "variational",
        "VAR",
        "USDC",
        "EXPERIMENTAL_TREASURY_30_PERCENT_REFERENCE",
        "https://docs.variational.io/omni/the-omni-liquidity-provider-olp",
    ),
]

WINDOW_DAYS = 90
VARIATIONAL_REFERENCE_RATE = Decimal("0.30")
VARIATIONAL_REFERENCE_BASIS = "POSITIVE_DAILY_TREASURY_CHANGE_X_30_PERCENT"
VARIATIONAL_REFERENCE_NOTE = (
    "Variational 未发币，当前数据采用官方早前 30% 回购作为参考口径"
)


def per_billion(capture: str | None, volume: str | None, *, aligned: bool) -> str | None:
    if capture is None or volume is None or not aligned:
        return None
    with localcontext() as context:
        context.prec = 60
        numerator, denominator = Decimal(capture), Decimal(volume)
        if not numerator.is_finite() or not denominator.is_finite() or denominator <= 0:
            return None
        return str(numerator / denominator * Decimal(1_000_000_000))


def _best_attempts(rows: Iterable[Any]) -> dict[tuple[str, str], Any]:
    grouped: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for row in rows:
        grouped[(row.platform, row.day_utc)].append(row)
    selected = {}
    for key, attempts in grouped.items():
        selected[key] = next((row for row in attempts if row.status == "COMPLETE"), None)
        selected[key] = selected[key] or next(
            (row for row in attempts if row.status != "FAILED"), None
        )
    return {key: value for key, value in selected.items() if value is not None}


def _capture(platform: str, summary: dict[str, Any]) -> str | None:
    if platform == "hyperliquid":
        return (summary.get("payments_by_asset") or {}).get(f"hypercore:{USDC_ID}")
    if platform == "aster":
        value = summary.get("payment")
        return str(value) if value is not None else None
    return None


def overview(repository: DatabaseRepository, *, today: date | None = None) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    first = today - timedelta(days=WINDOW_DAYS)
    dates = [
        (first + timedelta(days=offset)).isoformat() for offset in range(WINDOW_DAYS)
    ]
    with Session(repository.engine) as session:
        buyback_rows = session.execute(
            select(
                BuybackCaptureRun.id,
                BuybackCaptureRun.platform,
                BuybackCaptureRun.day_utc,
                BuybackCaptureRun.status,
                BuybackCaptureRun.summary,
                BuybackCaptureRun.created_at,
                BuybackCaptureRun.reason,
            )
            .where(BuybackCaptureRun.day_utc < today.isoformat())
            .order_by(BuybackCaptureRun.created_at.desc(), BuybackCaptureRun.id.desc())
        ).all()
        volume_rows = session.execute(
            select(
                ProtocolVolumeDailySnapshot.id,
                ProtocolVolumeDailySnapshot.platform,
                ProtocolVolumeDailySnapshot.day_utc,
                ProtocolVolumeDailySnapshot.status,
                ProtocolVolumeDailySnapshot.volume_24h_usd,
                ProtocolVolumeDailySnapshot.captured_at,
                ProtocolVolumeDailySnapshot.source_evidence,
                ProtocolVolumeDailySnapshot.reason,
            )
            .where(
                ProtocolVolumeDailySnapshot.day_utc >= first.isoformat(),
                ProtocolVolumeDailySnapshot.day_utc < today.isoformat(),
            )
            .order_by(
                ProtocolVolumeDailySnapshot.created_at.desc(),
                ProtocolVolumeDailySnapshot.id.desc(),
            )
        ).all()
    buybacks = _best_attempts(buyback_rows)
    volumes = _best_attempts(volume_rows)
    vault_history = repository.protocol_vault_history(365)
    vault_by_date = {row["snapshot_date_utc"][:10]: row for row in vault_history}
    legacy_variational_volume = {
        row["snapshot_date_utc"][:10]: row
        for row in repository.platform_metric_history(WINDOW_DAYS)
    }
    platforms = []
    variational_business_series: list[dict[str, Any]] = []
    for platform, token, unit, kind, source in PLATFORMS:
        verified_total = Decimal(0)
        verified_days = 0
        first_capture_day = None
        for (row_platform, day), run in buybacks.items():
            if row_platform != platform or run.status != "COMPLETE":
                continue
            amount = _capture(platform, run.summary or {})
            if amount is not None:
                verified_total += Decimal(amount)
                verified_days += 1
                first_capture_day = min(first_capture_day or day, day)
        series = []
        for day in dates:
            run = buybacks.get((platform, day))
            volume_row = volumes.get((platform, day))
            amount = _capture(platform, run.summary or {}) if run else None
            volume = str(volume_row.volume_24h_usd) if volume_row else None
            volume_at = _stamp(volume_row.captured_at) if volume_row else None
            if platform == "variational" and volume is None:
                legacy = legacy_variational_volume.get(
                    (date.fromisoformat(day) + timedelta(days=1)).isoformat()
                )
                if legacy:
                    volume = legacy["total_volume_24h_usd"]
                    volume_at = legacy["retrieved_at"]
            balance = None
            treasury_change = None
            if platform == "variational":
                end_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
                start_vault = vault_by_date.get(day)
                end_vault = vault_by_date.get(end_day)
                balance = end_vault["balance_usdc"] if end_vault else None
                if start_vault and end_vault:
                    change = Decimal(end_vault["balance_usdc"]) - Decimal(
                        start_vault["balance_usdc"]
                    )
                    treasury_change = str(change)
                    amount = str(max(change, Decimal(0)) * VARIATIONAL_REFERENCE_RATE)
            if platform == "lighter":
                reason = "BUYBACK_EXECUTIONS_UNAVAILABLE"
            elif platform == "variational":
                reason = "VARIATIONAL_PRE_TGE_30_PERCENT_REFERENCE"
            elif run is None:
                reason = "BUYBACK_NOT_CAPTURED"
            elif volume is None:
                reason = "VOLUME_NOT_CAPTURED"
            else:
                reason = None
            series.append(
                {
                    "day": day,
                    "capture": amount,
                    "balance": balance,
                    "volume": volume,
                    "per_billion": per_billion(amount, volume, aligned=True),
                    "coverage": (
                        "PARTIAL"
                        if platform == "variational" and amount is not None
                        else run.status if run else "UNKNOWN"
                    ),
                    "volume_coverage": volume_row.status if volume_row else "UNKNOWN",
                    "run_id": run.id if run else None,
                    "captured_at": (
                        end_vault["retrieved_at"]
                        if platform == "variational" and end_vault
                        else _stamp(run.created_at) if run else volume_at
                    ),
                    "volume_captured_at": volume_at,
                    "reason": reason,
                    "estimated": platform == "variational" and amount is not None,
                }
            )
            if platform == "variational":
                subtotals = (
                    (volume_row.source_evidence or {}).get("business_subtotals", {})
                    if volume_row
                    else {}
                )
                perp_volume = subtotals.get("perp_volume_24h_usd")
                swap_volume = subtotals.get("swap_volume_24h_usd")
                perp_reference = None
                swap_reference = None
                if amount is not None and perp_volume is not None and swap_volume is not None:
                    perp_decimal = Decimal(str(perp_volume))
                    swap_decimal = Decimal(str(swap_volume))
                    total_business_volume = perp_decimal + swap_decimal
                    if total_business_volume > 0:
                        reference_decimal = Decimal(amount)
                        perp_reference = str(
                            reference_decimal * perp_decimal / total_business_volume
                        )
                        swap_reference = str(
                            reference_decimal * swap_decimal / total_business_volume
                        )
                variational_business_series.append(
                    {
                        "day": day,
                        "perp_volume": str(perp_volume) if perp_volume is not None else None,
                        "swap_volume": str(swap_volume) if swap_volume is not None else None,
                        "perp_reference_capture": perp_reference,
                        "swap_reference_capture": swap_reference,
                        "total_reference_capture": amount,
                        "treasury_change": treasury_change,
                        "coverage": (
                            "PARTIAL"
                            if amount is not None
                            and perp_volume is not None
                            and swap_volume is not None
                            else "UNKNOWN"
                        ),
                        "reason": "VARIATIONAL_PRE_TGE_30_PERCENT_REFERENCE",
                    }
                )
        cumulative_buyback = str(verified_total) if verified_days > 0 else None
        cumulative_days = verified_days
        cumulative_since = first_capture_day
        cumulative_basis = "COMPLETE_CAPTURED_UTC_DAYS_ONLY"
        if platform == "variational" and vault_history:
            latest_vault = vault_history[-1]
            cumulative_buyback = str(
                Decimal(latest_vault["balance_usdc"]) * VARIATIONAL_REFERENCE_RATE
            )
            cumulative_days = sum(row["capture"] is not None for row in series)
            cumulative_since = latest_vault["snapshot_date_utc"][:10]
            cumulative_basis = "LATEST_TREASURY_BALANCE_X_30_PERCENT_REFERENCE"
        platforms.append(
            {
                "id": platform,
                "token": token,
                "unit": unit,
                "kind": kind,
                "source": source,
                "series": series,
                "available_days": sum(row["capture"] is not None for row in series),
                "volume_available_days": sum(row["volume"] is not None for row in series),
                "cumulative_buyback": cumulative_buyback,
                "cumulative_verified_days": cumulative_days,
                "cumulative_since": cumulative_since,
                "cumulative_basis": cumulative_basis,
            }
        )
    return {
        "days": WINDOW_DAYS,
        "schedule": "00:10 UTC",
        "volume_window": "TRAILING_24H_SAMPLED_AFTER_UTC_BOUNDARY",
        "platforms": platforms,
        "variational_business": {
            "reference_rate": str(VARIATIONAL_REFERENCE_RATE),
            "reference_basis": VARIATIONAL_REFERENCE_BASIS,
            "reference_note": VARIATIONAL_REFERENCE_NOTE,
            "allocation_basis": "DAILY_VOLUME_SHARE",
            "series": variational_business_series,
        },
        "methodology_version": "value-capture-daily-v5",
    }
