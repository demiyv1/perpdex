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
INDICATIVE_EXECUTION_MAX_TIME_SKEW_SECONDS = 600
INDICATIVE_EXECUTION_CALCULATION_VERSION = "variational-directional-execution-v4"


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


def _parse_timestamp(value: datetime | str | None) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def indicative_execution_na_reason_100k(
    bid_value: Any,
    ask_value: Any,
    reference_value: Any,
    *,
    quote_updated_at: datetime | str | None,
    reference_updated_at: datetime | str | None,
) -> str | None:
    bid = _positive_decimal(bid_value)
    ask = _positive_decimal(ask_value)
    reference = _positive_decimal(reference_value)
    if bid is None or ask is None:
        return "QUOTE_UNAVAILABLE"
    if ask < bid:
        return "INVALID_BID_ASK"
    if reference is None:
        return "REFERENCE_UNAVAILABLE"
    quote_time = _parse_timestamp(quote_updated_at)
    reference_time = _parse_timestamp(reference_updated_at)
    if quote_time is None:
        return "QUOTE_TIMESTAMP_UNAVAILABLE"
    if reference_time is None:
        return "REFERENCE_TIMESTAMP_UNAVAILABLE"
    if abs((reference_time - quote_time).total_seconds()) > INDICATIVE_EXECUTION_MAX_TIME_SKEW_SECONDS:
        return "REFERENCE_QUOTE_TIME_SKEW"
    return None


def indicative_execution_metrics_100k(
    bid_value: Any,
    ask_value: Any,
    reference_value: Any,
    *,
    quote_updated_at: datetime | str | None = None,
    reference_updated_at: datetime | str | None = None,
) -> dict[str, Any] | None:
    """Calculate directional USD 100K taker costs against Variational Mark.

    Long consumes the public size_100k ASK and Short consumes BID. Both use the
    same USD 100,000 notional quantity derived from the independent mark price.
    The full ASK-to-BID loss remains available only as a separately labelled
    round-trip metric.
    """
    bid = _positive_decimal(bid_value)
    ask = _positive_decimal(ask_value)
    reference = _positive_decimal(reference_value)
    if bid is None or ask is None or reference is None or ask < bid:
        return None

    quote_time = _parse_timestamp(quote_updated_at)
    reference_time = _parse_timestamp(reference_updated_at)
    if quote_time is not None and reference_time is not None:
        if (
            abs((reference_time - quote_time).total_seconds())
            > INDICATIVE_EXECUTION_MAX_TIME_SKEW_SECONDS
        ):
            return None

    notional = INDICATIVE_EXECUTION_REFERENCE_NOTIONAL_USD
    quantity = notional / reference
    long_cost_usd = quantity * (ask - reference)
    short_cost_usd = quantity * (reference - bid)
    round_trip_cost_usd = quantity * (ask - bid)
    long_cost_bp = (long_cost_usd / notional) * Decimal("10000")
    short_cost_bp = (short_cost_usd / notional) * Decimal("10000")
    round_trip_cost_bp = (round_trip_cost_usd / notional) * Decimal("10000")
    time_skew_seconds = (
        str(abs((reference_time - quote_time).total_seconds()))
        if quote_time is not None and reference_time is not None
        else None
    )
    return {
        "reference_notional_usd": str(notional),
        "reference_price": str(reference),
        "reference_price_source": "VARIATIONAL_MARK_PRICE",
        "reference_timestamp": _timestamp(reference_time),
        "quote_timestamp": _timestamp(quote_time),
        "reference_quote_time_skew_seconds": time_skew_seconds,
        "long_entry": {
            "execution_price": str(ask),
            "reference_price": str(reference),
            "position_quantity": str(quantity),
            "execution_cost_usd": str(long_cost_usd),
            "execution_cost_bp": str(long_cost_bp),
            "trading_fee_usd": "0",
        },
        "short_entry": {
            "execution_price": str(bid),
            "reference_price": str(reference),
            "position_quantity": str(quantity),
            "execution_cost_usd": str(short_cost_usd),
            "execution_cost_bp": str(short_cost_bp),
            "trading_fee_usd": "0",
        },
        "round_trip": {
            "ask_entry_price": str(ask),
            "bid_unwind_price": str(bid),
            "position_quantity": str(quantity),
            "spread_cost_usd": str(round_trip_cost_usd),
            "spread_cost_bp": str(round_trip_cost_bp),
        },
        "price_basis": "VARIATIONAL_MARK_WITH_SIZE_100K_BID_ASK",
        "validation_status": "PASS",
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
