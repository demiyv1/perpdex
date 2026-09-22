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
        "NO_OFFICIAL_BUYBACK_PROGRAM",
        "https://docs.variational.io/omni/about-omni",
    ),
]

WINDOW_DAYS = 90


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
    vault_by_date = {
        row["snapshot_date_utc"][:10]: row for row in repository.protocol_vault_history(365)
    }
    legacy_variational_volume = {
        row["snapshot_date_utc"][:10]: row
        for row in repository.platform_metric_history(WINDOW_DAYS)
    }
    platforms = []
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
            if platform == "variational":
                end_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
                vault = vault_by_date.get(end_day)
                balance = vault["balance_usdc"] if vault else None
            if platform == "lighter":
                reason = "BUYBACK_EXECUTIONS_UNAVAILABLE"
            elif platform == "variational":
                reason = "NO_OFFICIAL_BUYBACK_PROGRAM"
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
                    "coverage": run.status if run else "UNKNOWN",
                    "volume_coverage": volume_row.status if volume_row else "UNKNOWN",
                    "run_id": run.id if run else None,
                    "captured_at": _stamp(run.created_at) if run else volume_at,
                    "volume_captured_at": volume_at,
                    "reason": reason,
                    "estimated": False,
                }
            )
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
                "cumulative_buyback": str(verified_total) if verified_days > 0 else None,
                "cumulative_verified_days": verified_days,
                "cumulative_since": first_capture_day,
                "cumulative_basis": "COMPLETE_CAPTURED_UTC_DAYS_ONLY",
            }
        )
    return {
        "days": WINDOW_DAYS,
        "schedule": "00:10 UTC",
        "volume_window": "TRAILING_24H_SAMPLED_AFTER_UTC_BOUNDARY",
        "platforms": platforms,
        "methodology_version": "value-capture-daily-v4",
    }
