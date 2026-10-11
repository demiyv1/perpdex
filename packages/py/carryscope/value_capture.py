"""Read-only value-capture projection; public requests never contact providers."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .buyback_hyperliquid import USDC_ID
from .buyback_store import _stamp
from .models import (
    BuybackCaptureRun,
    ProtocolVolumeDailySnapshot,
    VariationalListingSnapshot,
)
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
        "USD",
        "PUBLIC_AGGREGATOR_BUYBACK",
        "https://defillama.com/protocol/lighter-perps",
    ),
    (
        "variational",
        "VAR",
        "USDC",
        "EXPERIMENTAL_TREASURY_INCREASE_100_PERCENT",
        "https://x.com/i/article/2102929439063765192",
    ),
]

WINDOW_DAYS = 90
VARIATIONAL_REFERENCE_RATE = Decimal("1.00")
VARIATIONAL_REFERENCE_BASIS = "POSITIVE_DAILY_TREASURY_INCREASE_X_100_PERCENT"
VARIATIONAL_REFERENCE_NOTE = (
    "Variational 已宣布 TGE 后拟将进入协议金库的收入 100% 用于回购并销毁 VAR；"
    "‘协议金库收入’按每日正向 USDC 余额增量计算，属于实验口径；"
    "充值和调拨也会改变余额，因此不等于经审计收入或已执行回购"
)
VARIATIONAL_LISTING_RECOVERY_MAX_DELAY = timedelta(hours=3)


def per_billion(capture: str | None, volume: str | None, *, aligned: bool) -> str | None:
    if capture is None or volume is None or not aligned:
        return None
    with localcontext() as context:
        context.prec = 60
        numerator, denominator = Decimal(capture), Decimal(volume)
        if not numerator.is_finite() or not denominator.is_finite() or denominator <= 0:
            return None
        return str(numerator / denominator * Decimal(1_000_000_000))


def annualized_reference_amount(
    series: list[dict[str, Any]], window_days: int
) -> str | None:
    """Annualize a complete daily reference window as a USDC/year run rate."""
    window = series[-window_days:]
    if len(window) != window_days or any(row["capture"] is None for row in window):
        return None
    with localcontext() as context:
        context.prec = 60
        total = sum((Decimal(row["capture"]) for row in window), Decimal(0))
        return str(total / Decimal(window_days) * Decimal(365))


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
    if platform == "lighter":
        value = summary.get("payment")
        return str(value) if value is not None else None
    return None


def _variational_listing_volume_fallbacks(
    session: Session,
    days: list[str],
) -> dict[str, dict[str, Any]]:
    """Recover UTC-boundary business splits from persisted listing snapshots.

    A listing snapshot reports trailing-24h volume.  Only the first complete batch
    observed shortly after the following UTC boundary is eligible; later snapshots
    are not used to invent a historical day.
    """
    if not days:
        return {}
    requested = set(days)
    first_boundary = datetime.combine(
        date.fromisoformat(min(days)) + timedelta(days=1),
        datetime.min.time(),
        tzinfo=UTC,
    )
    last_boundary = datetime.combine(
        date.fromisoformat(max(days)) + timedelta(days=1),
        datetime.min.time(),
        tzinfo=UTC,
    )
    rows = session.execute(
        select(
            VariationalListingSnapshot.timestamp,
            func.count(VariationalListingSnapshot.id).label("market_count"),
            func.sum(
                case(
                    (
                        VariationalListingSnapshot.name.like("Swap on %"),
                        VariationalListingSnapshot.volume_24h,
                    ),
                    else_=Decimal(0),
                )
            ).label("swap_volume"),
            func.sum(
                case(
                    (
                        ~VariationalListingSnapshot.name.like("Swap on %"),
                        VariationalListingSnapshot.volume_24h,
                    ),
                    else_=Decimal(0),
                )
            ).label("perp_volume"),
        )
        .where(
            VariationalListingSnapshot.timestamp >= first_boundary,
            VariationalListingSnapshot.timestamp
            <= last_boundary + VARIATIONAL_LISTING_RECOVERY_MAX_DELAY,
        )
        .group_by(VariationalListingSnapshot.timestamp)
        .order_by(VariationalListingSnapshot.timestamp)
    ).all()
    recovered: dict[str, dict[str, Any]] = {}
    for row in rows:
        observed_at = row.timestamp
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
        observed_at = observed_at.astimezone(UTC)
        boundary = datetime.combine(observed_at.date(), datetime.min.time(), tzinfo=UTC)
        delay = observed_at - boundary
        day = (observed_at.date() - timedelta(days=1)).isoformat()
        if (
            day not in requested
            or day in recovered
            or delay < timedelta(0)
            or delay > VARIATIONAL_LISTING_RECOVERY_MAX_DELAY
            or int(row.market_count or 0) == 0
            or row.perp_volume is None
            or row.swap_volume is None
        ):
            continue
        recovered[day] = {
            "perp_volume_24h_usd": str(row.perp_volume),
            "swap_volume_24h_usd": str(row.swap_volume),
            "observed_at": observed_at.isoformat(),
            "delay_seconds": int(delay.total_seconds()),
            "market_count": int(row.market_count),
            "source": "VARIATIONAL_LISTING_SNAPSHOT_RECOVERY",
        }
    return recovered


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
            .where(
                BuybackCaptureRun.day_utc >= first.isoformat(),
                BuybackCaptureRun.day_utc < today.isoformat(),
            )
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
        lighter_snapshot_rows = session.execute(
            select(
                BuybackCaptureRun.id,
                BuybackCaptureRun.summary,
                BuybackCaptureRun.created_at,
            )
            .where(
                BuybackCaptureRun.platform == "lighter",
                BuybackCaptureRun.status == "COMPLETE",
            )
            .order_by(BuybackCaptureRun.created_at.desc(), BuybackCaptureRun.id.desc())
            .limit(32)
        ).all()
        volume_attempts = _best_attempts(volume_rows)
        missing_variational_days = []
        for day in dates:
            row = volume_attempts.get(("variational", day))
            subtotals = (row.source_evidence or {}).get("business_subtotals", {}) if row else {}
            if (
                subtotals.get("perp_volume_24h_usd") is None
                or subtotals.get("swap_volume_24h_usd") is None
            ):
                missing_variational_days.append(day)
        variational_listing_fallbacks = _variational_listing_volume_fallbacks(
            session,
            missing_variational_days,
        )
    buybacks = _best_attempts(buyback_rows)
    volumes = volume_attempts
    lighter_snapshot = next(
        (
            row
            for row in lighter_snapshot_rows
            if (row.summary or {}).get("source")
            == "DEFILLAMA_DAILY_HOLDERS_REVENUE"
        ),
        None,
    )
    lighter_summary = lighter_snapshot.summary if lighter_snapshot else {}
    lighter_by_day = {
        str(point["day"]): str(point["amount_usd"])
        for point in lighter_summary.get("daily_chart", [])
        if isinstance(point, dict)
        and point.get("day") is not None
        and point.get("amount_usd") is not None
    }
    lighter_source_day = (
        date.fromisoformat(lighter_summary["source_latest_day"])
        if lighter_summary.get("source_latest_day")
        else None
    )
    lighter_delayed = bool(
        lighter_source_day is not None and (today - lighter_source_day).days > 2
    )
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
            if platform == "lighter" and lighter_snapshot is not None:
                amount = lighter_by_day.get(day)
            volume = str(volume_row.volume_24h_usd) if volume_row else None
            volume_at = _stamp(volume_row.captured_at) if volume_row else None
            if platform == "variational" and volume is None:
                legacy = legacy_variational_volume.get(
                    (date.fromisoformat(day) + timedelta(days=1)).isoformat()
                )
                if legacy:
                    volume = legacy["total_volume_24h_usd"]
                    volume_at = legacy["retrieved_at"]
                recovered_split = variational_listing_fallbacks.get(day)
                if recovered_split:
                    volume = str(
                        Decimal(recovered_split["perp_volume_24h_usd"])
                        + Decimal(recovered_split["swap_volume_24h_usd"])
                    )
                    volume_at = recovered_split["observed_at"]
            balance = None
            treasury_change = None
            treasury_increase = None
            reason: str | None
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
                    treasury_increase_decimal = max(change, Decimal(0))
                    treasury_increase = str(treasury_increase_decimal)
                    amount = str(treasury_increase_decimal * VARIATIONAL_REFERENCE_RATE)
            if platform == "variational":
                reason = "VARIATIONAL_TREASURY_INCREASE_100_PERCENT_MODEL"
            elif platform == "lighter" and lighter_snapshot is not None:
                reason = (
                    "DEFILLAMA_DATA_UPDATE_DELAY"
                    if lighter_delayed and amount is not None
                    else "DEFILLAMA_DAY_NOT_AVAILABLE"
                    if amount is None
                    else None
                )
            elif run is None:
                reason = "BUYBACK_NOT_CAPTURED"
            elif platform == "lighter" and run.status != "COMPLETE":
                reason = "PARTIAL_L2_LEDGER_COVERAGE"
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
                        else "COMPLETE"
                        if platform == "lighter"
                        and lighter_snapshot is not None
                        and amount is not None
                        else run.status if run else "UNKNOWN"
                    ),
                    "volume_coverage": volume_row.status if volume_row else "UNKNOWN",
                    "run_id": (
                        lighter_snapshot.id
                        if platform == "lighter" and lighter_snapshot is not None
                        else run.id if run else None
                    ),
                    "captured_at": (
                        end_vault["retrieved_at"]
                        if platform == "variational" and end_vault
                        else _stamp(lighter_snapshot.created_at)
                        if platform == "lighter" and lighter_snapshot is not None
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
                split_source = "PROTOCOL_VOLUME_DAILY_SNAPSHOT"
                split_observed_at = volume_at
                split_delay_seconds = None
                split_market_count = None
                if (
                    subtotals.get("perp_volume_24h_usd") is None
                    or subtotals.get("swap_volume_24h_usd") is None
                ):
                    recovered_split = variational_listing_fallbacks.get(day)
                    if recovered_split:
                        subtotals = recovered_split
                        split_source = recovered_split["source"]
                        split_observed_at = recovered_split["observed_at"]
                        split_delay_seconds = recovered_split["delay_seconds"]
                        split_market_count = recovered_split["market_count"]
                perp_volume = subtotals.get("perp_volume_24h_usd")
                swap_volume = subtotals.get("swap_volume_24h_usd")
                business_volume = None
                if perp_volume is not None and swap_volume is not None:
                    business_volume = str(Decimal(str(perp_volume)) + Decimal(str(swap_volume)))
                variational_business_series.append(
                    {
                        "day": day,
                        "perp_volume": str(perp_volume) if perp_volume is not None else None,
                        "swap_volume": str(swap_volume) if swap_volume is not None else None,
                        # Compatibility: reference_buyback remains while the treasury page
                        # adopts the reader-facing "protocol treasury income" label.
                        "reference_buyback": amount,
                        "treasury_income": amount,
                        "income_per_billion": per_billion(
                            amount,
                            business_volume,
                            aligned=business_volume is not None,
                        ),
                        "treasury_change": treasury_change,
                        "daily_treasury_increase": treasury_increase,
                        "coverage": (
                            "PARTIAL"
                            if amount is not None
                            and perp_volume is not None
                            and swap_volume is not None
                            else "UNKNOWN"
                        ),
                        "volume_coverage": (
                            "PASS"
                            if perp_volume is not None and swap_volume is not None
                            else "MISSING"
                        ),
                        "treasury_coverage": "PASS" if amount is not None else "MISSING",
                        "volume_source": (
                            split_source
                            if perp_volume is not None and swap_volume is not None
                            else None
                        ),
                        "volume_observed_at": split_observed_at,
                        "volume_snapshot_delay_seconds": split_delay_seconds,
                        "volume_market_count": split_market_count,
                        "missing_fields": [
                            field
                            for field, value in (
                                ("perp_volume", perp_volume),
                                ("swap_volume", swap_volume),
                                ("treasury_income", amount),
                            )
                            if value is None
                        ],
                        "reason": "VARIATIONAL_TREASURY_INCREASE_100_PERCENT_MODEL",
                    }
                )
        cumulative_buyback = str(verified_total) if verified_days > 0 else None
        cumulative_days = verified_days
        cumulative_since = first_capture_day
        cumulative_basis = "ROLLING_90D_COMPLETE_CAPTURED_UTC_DAYS_ONLY"
        buyback_24h = None
        buyback_7d = None
        buyback_30d = None
        source_updated_at = None
        source_latest_day = None
        source_name = None
        burn_status = None
        if platform == "lighter" and lighter_snapshot is not None:
            cumulative_buyback = lighter_summary.get("total_all_time_usd")
            cumulative_days = int(lighter_summary.get("history_points_source") or 0)
            cumulative_since = lighter_summary.get("history_first_day")
            cumulative_basis = "DEFILLAMA_HOLDERS_REVENUE_TOTAL_ALL_TIME"
            buyback_24h = lighter_summary.get("total_24h_usd")
            buyback_7d = lighter_summary.get("total_7d_usd")
            buyback_30d = lighter_summary.get("total_30d_usd")
            source_updated_at = _stamp(lighter_snapshot.created_at)
            source_latest_day = lighter_summary.get("source_latest_day")
            source_name = "DefiLlama · Holders Revenue"
            burn_status = "NOT_MEASURED"
        if platform == "variational":
            observed: list[tuple[str, str]] = []
            for row in series:
                capture_value = row.get("capture")
                if isinstance(capture_value, str):
                    observed.append((str(row["day"]), capture_value))
            cumulative_buyback = (
                str(sum((Decimal(capture) for _, capture in observed), Decimal(0)))
                if observed
                else None
            )
            cumulative_days = len(observed)
            cumulative_since = observed[0][0] if observed else None
            cumulative_basis = "ROLLING_90D_SUM_OF_DAILY_POSITIVE_TREASURY_INCREASE_VALUES"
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
                "buyback_24h": buyback_24h,
                "buyback_7d": buyback_7d,
                "buyback_30d": buyback_30d,
                "source_updated_at": source_updated_at,
                "source_latest_day": source_latest_day,
                "source_name": source_name,
                "burn_status": burn_status,
                "annualized_reference_7d": (
                    annualized_reference_amount(series, 7)
                    if platform == "variational"
                    else None
                ),
                "annualized_reference_30d": (
                    annualized_reference_amount(series, 30)
                    if platform == "variational"
                    else None
                ),
                "annualized_reference_unit": (
                    "USDC_PER_YEAR" if platform == "variational" else None
                ),
                "data_status": (
                    "STALE"
                    if platform == "lighter"
                    and lighter_snapshot is not None
                    and lighter_delayed
                    else "OBSERVED"
                    if platform == "lighter" and lighter_snapshot is not None
                    else
                    "OBSERVED"
                    if (
                        platform != "lighter"
                        and any(row["capture"] is not None for row in series)
                    )
                    or any(
                        row["capture"] is not None and row["coverage"] == "COMPLETE"
                        for row in series
                    )
                    else "PARTIAL_OBSERVED"
                    if any(row["capture"] is not None for row in series)
                    else "AWAITING_FIRST_COMPLETE_DAY"
                ),
            }
        )
    return {
        "days": WINDOW_DAYS,
        "schedule": "00:10 UTC",
        "volume_window": "TRAILING_24H_SAMPLED_AFTER_UTC_BOUNDARY",
        "storage_policy": {
            "display_days": WINDOW_DAYS,
            "database_retention_days": repository.settings.value_capture_retention_days,
            "raw_evidence_retention_days": repository.settings.buyback_raw_retention_days,
            "policy": "ROLLING_LOCAL_RETENTION_NO_OFFSITE_ARCHIVE",
        },
        "platforms": platforms,
        "variational_business": {
            "reference_rate": str(VARIATIONAL_REFERENCE_RATE),
            "reference_basis": VARIATIONAL_REFERENCE_BASIS,
            "reference_note": VARIATIONAL_REFERENCE_NOTE,
            "business_value_basis": "VOLUME_ONLY_NO_BUYBACK_ALLOCATION",
            "series": variational_business_series,
        },
        "methodology_version": "value-capture-daily-v12",
    }
