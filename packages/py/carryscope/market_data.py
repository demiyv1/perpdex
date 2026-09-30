from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from .formulas import netting_metrics
from .providers import (
    ProviderSnapshot,
    VariationalListing,
    classify_variational_instrument,
)
from .trading_hours import SwapSchedule, evaluate_trading_status

QUOTE_FRESHNESS_SECONDS = 600
INDICATIVE_EXECUTION_REFERENCE_NOTIONAL_USD = Decimal("100000")
INDICATIVE_EXECUTION_CALCULATION_VERSION = "variational-indicative-execution-v1"


def _decimal(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _quote(value: Any) -> dict[str, str] | None:
    if value is None:
        return None
    return {"bid": str(value.bid), "ask": str(value.ask)}


def _positive_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        result = Decimal(str(value))
    except (ArithmeticError, ValueError):
        return None
    return result if result.is_finite() and result > 0 else None


def _quote_impact(amount_usd: Decimal, bps: Decimal) -> dict[str, str]:
    kind = "COST" if amount_usd > 0 else "IMPROVEMENT" if amount_usd < 0 else "NEUTRAL"
    return {
        "kind": kind,
        "amount_usd": str(abs(amount_usd)),
        "bps": str(abs(bps)),
    }


def indicative_execution_metrics_100k(
    mark_value: Any,
    bid_value: Any,
    ask_value: Any,
) -> dict[str, Any] | None:
    """Calculate server-authoritative price impact for the public 100K indicative RFQ.

    The quote remains indicative rather than an executable fill. A price better than mark is
    represented as ``IMPROVEMENT`` instead of a negative cost.
    """
    mark = _positive_decimal(mark_value)
    bid = _positive_decimal(bid_value)
    ask = _positive_decimal(ask_value)
    if mark is None or bid is None or ask is None or ask < bid:
        return None

    notional = INDICATIVE_EXECUTION_REFERENCE_NOTIONAL_USD
    long_delta = ask - mark
    short_delta = mark - bid
    spread = ask - bid
    return {
        "reference_notional_usd": str(notional),
        "long_entry": _quote_impact(
            long_delta * (notional / ask),
            (long_delta / mark) * Decimal("10000"),
        ),
        "short_entry": _quote_impact(
            short_delta * (notional / bid),
            (short_delta / mark) * Decimal("10000"),
        ),
        "immediate_round_trip": _quote_impact(
            spread * (notional / ask),
            (spread / mark) * Decimal("10000"),
        ),
        "price_basis": "MARK_AND_SIZE_100K_INDICATIVE_RFQ",
        "calculation_version": INDICATIVE_EXECUTION_CALCULATION_VERSION,
    }


def quote_status(listing: VariationalListing, now: datetime) -> tuple[str, str | None]:
    if listing.quotes is None:
        return "QUOTE_UNAVAILABLE", "QUOTE_UNAVAILABLE"
    age = (now.astimezone(UTC) - listing.quotes.updated_at.astimezone(UTC)).total_seconds()
    if age > QUOTE_FRESHNESS_SECONDS:
        return "STALE_QUOTE", "QUOTE_OLDER_THAN_600_SECONDS"
    return "FRESH", None


def market_record(
    listing: VariationalListing,
    now: datetime,
    oi_source_timestamp: datetime | None = None,
    schedules: Mapping[str, SwapSchedule] | None = None,
) -> dict[str, Any]:
    instrument_type, basis, classification_status = classify_variational_instrument(listing.name)
    metrics = netting_metrics(
        listing.open_interest.long_open_interest,
        listing.open_interest.short_open_interest,
    )
    freshness, quote_na_reason = quote_status(listing, now)
    quotes = listing.quotes
    trading_status = evaluate_trading_status(
        ticker=listing.ticker,
        instrument_type=instrument_type,
        now=now,
        quote_updated_at=quotes.updated_at if quotes else None,
        schedules=schedules,
    )
    return {
        "id": f"variational:{listing.ticker}",
        "asset_id": f"variational:{listing.ticker}",
        "platform": "Variational",
        "source_market_id": listing.ticker,
        "symbol": listing.ticker,
        "name": listing.name,
        "instrument_type": instrument_type,
        "classification_basis": basis,
        "classification_status": classification_status,
        "market_status": "OBSERVED",
        "mark_price": _decimal(listing.mark_price),
        "long_open_interest": _decimal(listing.open_interest.long_open_interest),
        "short_open_interest": _decimal(listing.open_interest.short_open_interest),
        "gross_open_interest": _decimal(metrics.gross_oi),
        "user_net_exposure": _decimal(metrics.user_net_oi),
        "net_open_interest_signed": _decimal(metrics.user_net_oi),
        "net_open_interest_abs": _decimal(metrics.net_exposure_abs),
        "net_open_interest_direction": metrics.net_exposure_direction.value,
        "net_open_interest_ratio": _decimal(metrics.net_exposure_ratio),
        "natural_netting_ratio": _decimal(metrics.natural_netting_ratio),
        "volume_24h": _decimal(listing.volume_24h),
        "raw_funding_rate": _decimal(listing.funding_rate),
        "funding_interval_seconds": listing.funding_interval_s,
        "funding_direction_model": "SINGLE_RATE_AMBIGUOUS",
        "base_spread_bps": _decimal(listing.base_spread_bps),
        "quotes": {
            "base": _quote(quotes.base) if quotes else None,
            "size_1k": _quote(quotes.size_1k) if quotes else None,
            "size_100k": _quote(quotes.size_100k) if quotes else None,
            "size_1m": _quote(quotes.size_1m) if quotes else None,
        },
        "quote_updated_at": _timestamp(quotes.updated_at) if quotes else None,
        "oi_updated_at": _timestamp(oi_source_timestamp or now),
        "freshness": freshness,
        "na_reason": quote_na_reason,
        **trading_status.as_public_fields(),
    }


def asset_record(
    listing: VariationalListing,
    now: datetime,
    oi_source_timestamp: datetime | None = None,
    schedules: Mapping[str, SwapSchedule] | None = None,
) -> dict[str, Any]:
    market = market_record(listing, now, oi_source_timestamp, schedules)
    return {
        "id": market["asset_id"],
        "symbol": market["symbol"],
        "name": market["name"],
        "asset_class": "UNKNOWN",
        "platform": "Variational",
        "market_count": 1,
        "instrument_type": market["instrument_type"],
        "classification_status": market["classification_status"],
        "mark_price": market["mark_price"],
        "long_open_interest": market["long_open_interest"],
        "short_open_interest": market["short_open_interest"],
        "gross_open_interest": market["gross_open_interest"],
        "user_net_exposure": market["user_net_exposure"],
        "net_open_interest_signed": market["net_open_interest_signed"],
        "net_open_interest_abs": market["net_open_interest_abs"],
        "net_open_interest_direction": market["net_open_interest_direction"],
        "net_open_interest_ratio": market["net_open_interest_ratio"],
        "natural_netting_ratio": market["natural_netting_ratio"],
        "volume_24h": market["volume_24h"],
        "raw_funding_rate": market["raw_funding_rate"],
        "funding_interval_seconds": market["funding_interval_seconds"],
        "funding_direction_model": market["funding_direction_model"],
        "mapping_status": "NEEDS_REVIEW",
        "freshness": market["freshness"],
        "updated_at": market["quote_updated_at"],
        "oi_updated_at": market["oi_updated_at"],
        "na_reason": market["na_reason"],
        "trading_status": market["trading_status"],
        "trading_status_reason": market["trading_status_reason"],
        "trading_status_basis": market["trading_status_basis"],
        "trading_status_as_of": market["trading_status_as_of"],
        "trading_schedule": market["trading_schedule"],
        "trading_timezone": market["trading_timezone"],
        "trading_schedule_version": market["trading_schedule_version"],
        "trading_schedule_source_url": market["trading_schedule_source_url"],
        "trading_schedule_verified_at": market["trading_schedule_verified_at"],
        "trading_schedule_match_basis": market["trading_schedule_match_basis"],
        "trading_schedule_document_hash": market["trading_schedule_document_hash"],
    }


def markets_from_snapshot(
    snapshot: ProviderSnapshot,
    now: datetime | None = None,
    schedules: Mapping[str, SwapSchedule] | None = None,
) -> list[dict[str, Any]]:
    source_time = snapshot.source_response_at or snapshot.retrieved_at
    evaluation_time = now or datetime.now(UTC)
    return [
        market_record(item, evaluation_time, source_time, schedules)
        for item in snapshot.stats.listings
    ]


def assets_from_snapshot(
    snapshot: ProviderSnapshot,
    now: datetime | None = None,
    schedules: Mapping[str, SwapSchedule] | None = None,
) -> list[dict[str, Any]]:
    source_time = snapshot.source_response_at or snapshot.retrieved_at
    evaluation_time = now or datetime.now(UTC)
    return [
        asset_record(item, evaluation_time, source_time, schedules)
        for item in snapshot.stats.listings
    ]


def snapshot_meta(snapshot: ProviderSnapshot, sample_size: int) -> dict[str, Any]:
    source_time = snapshot.source_response_at or max(
        (item.quotes.updated_at for item in snapshot.stats.listings if item.quotes is not None),
        default=None,
    )
    return {
        "as_of": _timestamp(source_time),
        "source_timestamp": _timestamp(source_time),
        "retrieved_at": _timestamp(snapshot.retrieved_at),
        "calculation_version": "variational-market-v2",
        "schema_fingerprint": snapshot.schema_fingerprint,
        "data_confidence": "PARTIAL",
        "validation_status": "PASS",
        "sample_size": sample_size,
        "na_reason": snapshot.stale_reason,
        "data_mode": "live",
        "cache_status": snapshot.cache_status,
        "last_successful_retrieved_at": _timestamp(snapshot.retrieved_at),
        "upstream_rate_limit_count": snapshot.upstream_rate_limit_count,
        "upstream_request_count": snapshot.upstream_request_count,
        "notice": "Variational 官方公开市场数据；Swap 分类为名称规则识别",
    }
