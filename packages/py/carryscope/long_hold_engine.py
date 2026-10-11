"""Event-sourced runtime for the permanent four-leg Swap cost experiment."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from datetime import time as datetime_time
from decimal import ROUND_DOWN, Decimal
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from .browser_funding import BrowserFundingUnavailable, VariationalBrowserFundingProvider
from .collector import _active_swap_schedules
from .config import Settings
from .long_hold import (
    ACTUAL_LEVERAGE,
    EXPERIMENT_VERSION,
    TRADE_XYZ_MAPPINGS,
    VARIATIONAL_POINTS_CALCULATION_VERSION,
    TradeXYZProvider,
    VariationalSwapFundingProvider,
    funding_cost,
    l2_execution,
    l2_reference_midpoint,
    normalized_position_quantity,
    tradexyz_fee_config,
    tradexyz_market_contexts,
    unrealized_pnl_from_reference,
    variational_swap_funding_cashflow,
    variational_swap_points_cashflow,
)
from .market_data import (
    LONG_HOLD_ENTRY_COST_CALCULATION_VERSION,
    directional_quote_cost_metrics,
    directional_quote_cost_na_reason,
)
from .models import (
    CohortDailyState,
    CohortLeg,
    ExecutionEvidence,
    ExperimentJobRun,
    ExperimentReadinessSnapshot,
    ExperimentSourceCapture,
    IngestRun,
    MarketObservation,
    MarketRegistry,
    SimulationCohort,
    SimulationCostEvent,
)
from .providers import (
    ProviderSnapshot,
    ProviderUnavailable,
    VariationalListing,
    VariationalPublicProvider,
    content_hash,
    schema_fingerprint,
)
from .trading_hours import evaluate_trading_status
from .variational_snapshot import current_or_refresh_for_entry

EXPERIMENT_JOBS = {
    "experiment-discover",
    "experiment-open",
    "experiment-variational-funding",
    "experiment-funding",
    "experiment-value",
    "experiment-reconcile",
}

VARIATIONAL_FUNDING_TIMEZONE = ZoneInfo("America/New_York")
VARIATIONAL_FUNDING_SYNC_TIME = datetime_time(17, 5)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _identity(*parts: object) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, ":".join(str(part) for part in parts)))


def _next_variational_funding_sync_after(value: datetime) -> datetime:
    local = _utc(value).astimezone(VARIATIONAL_FUNDING_TIMEZONE)
    candidate_date = local.date()
    if local.time().replace(tzinfo=None) >= VARIATIONAL_FUNDING_SYNC_TIME:
        candidate_date += timedelta(days=1)
    while candidate_date.weekday() >= 5:
        candidate_date += timedelta(days=1)
    candidate = datetime.combine(
        candidate_date,
        VARIATIONAL_FUNDING_SYNC_TIME,
        tzinfo=VARIATIONAL_FUNDING_TIMEZONE,
    )
    return candidate.astimezone(UTC)


def _latest_expected_variational_apply_at(value: datetime) -> datetime:
    et = _utc(value).astimezone(ZoneInfo("America/New_York"))
    candidate = datetime.combine(
        et.date(), datetime_time(17, 5), tzinfo=ZoneInfo("America/New_York")
    )
    if candidate > et:
        candidate -= timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate.astimezone(UTC)


def _funding_capture_covers_expected_window(
    capture: ExperimentSourceCapture | None, now: datetime
) -> bool:
    if capture is None or capture.status != "PASS":
        return False
    latest = capture.payload.get("latest_applied")
    if not isinstance(latest, dict) or not latest.get("apply_time"):
        return False
    try:
        applied_at = datetime.fromisoformat(str(latest["apply_time"]).replace("Z", "+00:00"))
    except ValueError:
        return False
    return _utc(applied_at) >= _latest_expected_variational_apply_at(now)


def _variational_funding_capture_is_current(
    capture: ExperimentSourceCapture | None,
    now: datetime,
    grace_seconds: int,
) -> bool:
    if capture is None or (
        capture.status != "PASS"
        and not (
            capture.status == "PARTIAL"
            and capture.payload.get("browser_observation", {}).get("source_type")
            == "BROWSER_DISPLAY"
        )
    ):
        return False
    retrieved_at = _utc(capture.retrieved_at)
    if retrieved_at - _utc(now) > timedelta(seconds=60):
        return False
    valid_until = _next_variational_funding_sync_after(retrieved_at) + timedelta(
        seconds=grace_seconds
    )
    return _utc(now) <= valid_until


def _json_datetime(value: datetime | None) -> str | None:
    return _utc(value).isoformat().replace("+00:00", "Z") if value else None


def _safe_payload(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        dumped = value.model_dump(mode="json")
        return dumped if isinstance(dumped, dict) else {"value": dumped}
    return value if isinstance(value, dict) else {"value": value}


def _source_capture(
    session: Session,
    *,
    provider: str,
    source_kind: str,
    source_key: str,
    retrieved_at: datetime,
    status: str,
    payload: dict[str, Any],
    source_timestamp: datetime | None = None,
    error_reason: str | None = None,
) -> ExperimentSourceCapture:
    digest = content_hash({"status": status, "payload": payload, "error": error_reason})
    capture = ExperimentSourceCapture(
        id=_identity(
            "experiment-capture",
            provider,
            source_kind,
            source_key,
            retrieved_at.isoformat(),
        ),
        provider=provider,
        source_kind=source_kind,
        source_key=source_key,
        source_timestamp=source_timestamp,
        retrieved_at=retrieved_at,
        status=status,
        content_hash=digest,
        schema_fingerprint=schema_fingerprint(payload) if payload else None,
        payload=payload,
        error_reason=error_reason,
    )
    session.add(capture)
    return capture


def _latest_capture(
    session: Session, provider: str, source_kind: str, source_key: str
) -> ExperimentSourceCapture | None:
    return session.scalar(
        select(ExperimentSourceCapture)
        .where(
            ExperimentSourceCapture.provider == provider,
            ExperimentSourceCapture.source_kind == source_kind,
            ExperimentSourceCapture.source_key == source_key,
        )
        .order_by(ExperimentSourceCapture.retrieved_at.desc())
    )


def _resolve_mapping(
    session: Session, settings: Settings, market: MarketRegistry
) -> tuple[str | None, str | None]:
    metadata = _latest_capture(
        session, "TradeXYZ", "MARKET_METADATA", settings.tradexyz_expected_dex
    )
    coins = metadata.payload.get("coins", []) if metadata and metadata.status == "PASS" else []
    manual = TRADE_XYZ_MAPPINGS.get(market.symbol)
    if manual and manual in coins:
        return manual, "MANUAL_VERIFIED_V1"
    ticker = market.symbol.upper()
    normalized = {ticker}
    if ticker.endswith(("S", "P")) and len(ticker) > 1:
        normalized.add(ticker[:-1])
    candidates = [coin for coin in coins if isinstance(coin, str) and coin.upper() in normalized]
    return (candidates[0], "AUTO_VERIFIED_EXACT_TICKER") if len(candidates) == 1 else (None, None)


def _swap_rows(session: Session) -> list[tuple[MarketRegistry, MarketObservation | None]]:
    markets = list(
        session.scalars(
            select(MarketRegistry)
            .where(
                MarketRegistry.platform == "Variational",
                MarketRegistry.instrument_type == "SWAP",
            )
            .order_by(MarketRegistry.symbol)
        )
    )
    result: list[tuple[MarketRegistry, MarketObservation | None]] = []
    for market in markets:
        observation = session.scalar(
            select(MarketObservation)
            .where(MarketObservation.market_id == market.id)
            .order_by(MarketObservation.retrieved_at.desc())
        )
        result.append((market, observation))
    return result


def _capture_tradexyz_discovery(
    session: Session,
    settings: Settings,
    now: datetime,
    provider: TradeXYZProvider,
) -> int:
    writes = 0
    universe: list[Any] = []
    coins: list[str] = []
    try:
        metadata, _ = provider.meta_and_asset_contexts()
        universe = metadata.get("universe", [])
        coins = [
            str(item.get("name")).removeprefix(f"{settings.tradexyz_expected_dex}:")
            for item in universe
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        ]
        _source_capture(
            session,
            provider="TradeXYZ",
            source_kind="MARKET_METADATA",
            source_key=settings.tradexyz_expected_dex,
            retrieved_at=now,
            status="PASS",
            payload={
                "dex": settings.tradexyz_expected_dex,
                "coins": coins,
                "metadata_hash": content_hash(metadata),
            },
        )
        writes += 1
    except Exception as error:
        _source_capture(
            session,
            provider="TradeXYZ",
            source_kind="MARKET_METADATA",
            source_key=settings.tradexyz_expected_dex,
            retrieved_at=now,
            status="FAIL",
            payload={},
            error_reason=str(error)[:128],
        )
        writes += 1

    desired_coins = set(TRADE_XYZ_MAPPINGS.values())
    for market, _ in _swap_rows(session):
        ticker_candidates = {market.symbol.upper()}
        if market.symbol.upper().endswith(("S", "P")):
            ticker_candidates.add(market.symbol.upper()[:-1])
        exact = [coin for coin in coins if coin.upper() in ticker_candidates]
        if len(exact) == 1:
            desired_coins.add(exact[0])
    for coin in sorted(desired_coins):
        candidates = [
            item
            for item in universe
            if isinstance(item, dict)
            and item.get("name") in {coin, f"{settings.tradexyz_expected_dex}:{coin}"}
        ]
        try:
            if len(candidates) != 1:
                raise ProviderUnavailable("WAITING_FEE_CONFIG")
            fee = tradexyz_fee_config(candidates[0], settings.tradexyz_base_taker_fee_rate)
            market_metadata_hash = content_hash(candidates[0])
            previous_fee = _latest_capture(session, "TradeXYZ", "FEE_CONFIG", coin)
            if (
                previous_fee
                and previous_fee.status == "PASS"
                and now - _utc(previous_fee.retrieved_at) < timedelta(hours=1)
                and previous_fee.payload.get("market_metadata_hash") == market_metadata_hash
            ):
                continue
            _source_capture(
                session,
                provider="TradeXYZ",
                source_kind="FEE_CONFIG",
                source_key=coin,
                retrieved_at=now,
                status="PASS",
                payload={
                    **fee.evidence,
                    "base_taker_rate": str(fee.base_taker_rate),
                    "effective_taker_rate": str(fee.effective_taker_rate),
                    "market_metadata_hash": market_metadata_hash,
                },
            )
        except Exception as error:
            _source_capture(
                session,
                provider="TradeXYZ",
                source_kind="FEE_CONFIG",
                source_key=coin,
                retrieved_at=now,
                status="FAIL",
                payload={},
                error_reason=str(error)[:128] or "WAITING_FEE_CONFIG",
            )
        writes += 1
    return writes


def _readiness(
    session: Session,
    settings: Settings,
    market: MarketRegistry,
    observation: MarketObservation | None,
    now: datetime,
    variational_listing: VariationalListing | None = None,
    variational_retrieved_at: datetime | None = None,
    tradexyz_context: dict[str, Any] | None = None,
    tradexyz_retrieved_at: datetime | None = None,
    entry_execution_evidence: str = "NOT_TESTED",
    l2_time: datetime | None = None,
) -> tuple[str, str | None, dict[str, bool], dict[str, Any]]:
    mapped_coin, mapping_basis = _resolve_mapping(session, settings, market)
    metadata = _latest_capture(
        session, "TradeXYZ", "MARKET_METADATA", settings.tradexyz_expected_dex
    )
    fee = _latest_capture(session, "TradeXYZ", "FEE_CONFIG", mapped_coin) if mapped_coin else None
    funding = _latest_capture(session, "Variational", "SWAP_FUNDING", market.symbol)
    browser_observation = funding.payload.get("browser_observation", {}) if funding else {}
    funding_event_stage = (
        "UPCOMING"
        if funding and funding.status == "PASS" and funding.payload.get("upcoming")
        else "LATEST_APPLIED"
    )
    http_funding = (
        funding.payload.get("upcoming") or funding.payload.get("latest_applied")
        if funding and funding.status == "PASS"
        else None
    )
    schedules = _active_swap_schedules(session)
    trading_status = (
        evaluate_trading_status(
            ticker=market.symbol,
            instrument_type="SWAP",
            now=now,
            quote_updated_at=(
                variational_listing.quotes.updated_at
                if variational_listing and variational_listing.quotes
                else None
            ),
            schedules=schedules,
        )
        if variational_listing is not None
        else None
    )
    quotes = variational_listing.quotes if variational_listing else None
    size_1k = quotes.size_1k if quotes else None
    size_1m = quotes.size_1m if quotes else None
    metadata_coins = (
        metadata.payload.get("coins", []) if metadata and metadata.status == "PASS" else []
    )
    capture_age_limit = timedelta(seconds=settings.long_hold_capture_max_age_seconds)
    funding_fresh = _variational_funding_capture_is_current(
        funding,
        now,
        settings.variational_funding_sync_grace_seconds,
    )
    fee_fresh = bool(
        fee and fee.status == "PASS" and now - _utc(fee.retrieved_at) <= capture_age_limit
    )
    xyz_available = bool(
        tradexyz_context
        and tradexyz_retrieved_at
        and abs((now - _utc(tradexyz_retrieved_at)).total_seconds())
        <= settings.long_hold_source_time_tolerance_seconds
    )
    variational_open = bool(trading_status and trading_status.trading_status == "OPEN")
    entry_window_ready = variational_open and xyz_available
    quote_time = quotes.updated_at if quotes else None
    quote_age = (now - _utc(quote_time)).total_seconds() if quote_time else None
    latest_observation_run = session.scalar(
        select(IngestRun)
        .where(IngestRun.job_type == "observation", IngestRun.status != "FAILED")
        .order_by(IngestRun.scheduled_at.desc())
    )
    gates = {
        "schedule_verified": market.symbol in schedules,
        "mapping_verified": bool(mapped_coin and mapped_coin in metadata_coins),
        "variational_funding_available": funding_fresh,
        "variational_funding_settlement_verified": not bool(browser_observation)
        and (settings.variational_funding_source != "browser"),
        "variational_funding_direction_verified": bool(
            settings.variational_funding_direction_verified
            and settings.variational_funding_sign_convention != "unverified"
        ),
        "tradexyz_fee_verified": fee_fresh,
        "variational_market_open": variational_open,
        "tradexyz_market_available": xyz_available,
        "entry_window_ready": entry_window_ready,
        "variational_1k_quote_available": bool(size_1k and size_1k.bid and size_1k.ask),
        "variational_1m_quote_available": bool(size_1m and size_1m.bid and size_1m.ask),
        "variational_quote_geometry_valid": bool(
            size_1k
            and size_1m
            and directional_quote_cost_na_reason(
                size_1k.bid,
                size_1k.ask,
                size_1m.bid,
                size_1m.ask,
                quote_updated_at=quote_time,
            )
            is None
        ),
    }
    ordered_reasons = (
        ("schedule_verified", "WAITING_SCHEDULE"),
        ("mapping_verified", "WAITING_TRADEXYZ_MAPPING"),
        ("variational_funding_available", "WAITING_VARIATIONAL_RATE_SOURCE"),
        ("variational_funding_settlement_verified", "WAITING_VARIATIONAL_APPLIED_EVENT"),
        ("variational_funding_direction_verified", "WAITING_FUNDING_SEMANTICS"),
        ("tradexyz_fee_verified", "WAITING_FEE_CONFIG"),
        ("variational_market_open", "WAITING_VARIATIONAL_MARKET_OPEN"),
        ("tradexyz_market_available", "WAITING_TRADEXYZ_MARKET_DATA"),
        ("variational_1k_quote_available", "WAITING_EXECUTION_REFERENCE"),
        ("variational_1m_quote_available", "WAITING_EXECUTION_EVIDENCE"),
        ("variational_quote_geometry_valid", "INVALID_QUOTE_GEOMETRY"),
    )
    reason = next((failure for gate, failure in ordered_reasons if not gates[gate]), None)
    status = "READY" if reason is None else "PRESTART_CAPTURE"
    evidence = {
        "historical_market_observation_id": observation.id if observation else None,
        "historical_market_observed_at": (
            _json_datetime(observation.retrieved_at) if observation else None
        ),
        "observation_pipeline_last_success_at": (
            _json_datetime(latest_observation_run.finished_at)
            if latest_observation_run and latest_observation_run.finished_at
            else None
        ),
        "status_evaluated_at_utc": _json_datetime(now),
        "status_evaluated_at_et": now.astimezone(ZoneInfo("America/New_York")).isoformat(),
        "variational_snapshot_retrieved_at": _json_datetime(variational_retrieved_at),
        "variational_quote_time": _json_datetime(quote_time),
        "variational_quote_age_seconds": quote_age,
        "variational_market_status": (
            trading_status.trading_status if trading_status else "UNKNOWN"
        ),
        "variational_status_reason": (
            trading_status.trading_status_reason
            if trading_status
            else "LIVE_MARKET_SNAPSHOT_UNAVAILABLE"
        ),
        "tradexyz_context_retrieved_at": _json_datetime(tradexyz_retrieved_at),
        "tradexyz_market_status": "AVAILABLE" if xyz_available else "UNAVAILABLE",
        "entry_window_ready": entry_window_ready,
        "entry_execution_evidence": entry_execution_evidence,
        "l2_time": _json_datetime(l2_time),
        "source_time_difference_seconds": (
            abs((_utc(quote_time) - _utc(l2_time)).total_seconds())
            if quote_time and l2_time
            else None
        ),
        "tradexyz_metadata_capture_id": metadata.id if metadata else None,
        "tradexyz_fee_capture_id": fee.id if fee else None,
        "variational_funding_capture_id": funding.id if funding else None,
        "variational_funding_source": settings.variational_funding_source,
        "variational_funding_source_error": funding.error_reason if funding else None,
        "variational_funding_observation": {
            key: browser_observation.get(key)
            for key in (
                "source_type",
                "source_url",
                "observed_at",
                "rate_status",
                "long_rate_percent",
                "short_rate_percent",
                "long_direction",
                "short_direction",
                "interval_label",
                "settlement_verified",
                "screenshot_sha256",
                "na_reason",
            )
        }
        if browser_observation
        else None,
        "variational_funding_event": {
            key: http_funding.get(key)
            for key in (
                "long_rate",
                "short_rate",
                "long_points",
                "short_points",
                "basis",
                "trade_date",
                "apply_time",
            )
        }
        if isinstance(http_funding, dict)
        else None,
        "variational_funding_event_stage": (
            funding_event_stage if isinstance(http_funding, dict) else None
        ),
        "variational_funding_rate_unit": (
            "DIRECTIONAL_PRICE_POINTS_PER_POSITION_UNIT"
            if isinstance(http_funding, dict)
            and str(http_funding.get("basis", "")).casefold() == "points"
            else "SIGNED_ANNUAL_DECIMAL_ACT_360"
        ),
        "variational_funding_sync_schedule": "17:05 America/New_York M-F",
        "variational_funding_next_sync_at": (
            _json_datetime(_next_variational_funding_sync_after(funding.retrieved_at))
            if funding
            else None
        ),
        "methodology": "COMMON_UNDERLYING_QUANTITY_DIRECTIONAL_ENTRY_COST_V2",
        "tradexyz_mapping_basis": mapping_basis,
    }
    return status, reason, gates, evidence


def _write_readiness(
    session: Session,
    settings: Settings,
    now: datetime,
    variational_listings: dict[str, VariationalListing],
    variational_retrieved_at: datetime | None,
    tradexyz_contexts: dict[str, dict[str, Any]],
    tradexyz_retrieved_at: datetime | None,
) -> tuple[int, list[dict[str, Any]]]:
    writes = 0
    summaries: list[dict[str, Any]] = []
    for market, observation in _swap_rows(session):
        mapped, _ = _resolve_mapping(session, settings, market)
        status, reason, gates, evidence = _readiness(
            session,
            settings,
            market,
            observation,
            now,
            variational_listing=variational_listings.get(market.symbol),
            variational_retrieved_at=variational_retrieved_at,
            tradexyz_context=tradexyz_contexts.get(mapped) if mapped else None,
            tradexyz_retrieved_at=tradexyz_retrieved_at,
        )
        row = ExperimentReadinessSnapshot(
            id=_identity("readiness", market.id, now.isoformat(), EXPERIMENT_VERSION),
            canonical_asset_id=market.canonical_asset_id or market.id,
            variational_ticker=market.symbol,
            tradexyz_market=f"{settings.tradexyz_expected_dex}:{mapped}" if mapped else None,
            observed_at=now,
            status=status,
            reason=reason,
            gates=gates,
            evidence=evidence,
            calculation_version=EXPERIMENT_VERSION,
        )
        session.add(row)
        writes += 1
        summaries.append({"asset": market.symbol, "status": status, "reason": reason})
    return writes, summaries


def _discover(
    session: Session,
    settings: Settings,
    now: datetime,
    xyz_provider: TradeXYZProvider,
) -> tuple[int, dict[str, Any]]:
    writes = _capture_tradexyz_discovery(session, settings, now, xyz_provider)
    return writes, {"assets": [], "mapping_refresh": "COMPLETE"}


def _funding_capture(
    session: Session,
    settings: Settings,
    now: datetime,
    funding_provider: VariationalSwapFundingProvider,
) -> tuple[int, int]:
    writes = 0
    failures = 0
    browser_challenged = False
    http_source_blocked = False
    for market, _ in _swap_rows(session):
        previous = _latest_capture(session, "Variational", "SWAP_FUNDING", market.symbol)
        if (
            settings.variational_funding_source == "http"
            and _funding_capture_covers_expected_window(previous, now)
        ):
            continue
        if (
            settings.variational_funding_source == "browser"
            and previous
            and (
                previous.payload.get("browser_observation")
                or (previous.error_reason or "").startswith("BROWSER_")
            )
            and _utc(previous.retrieved_at)
            <= now
            < _next_variational_funding_sync_after(previous.retrieved_at)
        ):
            # Persisted cooldown includes failed challenges: restarting cannot create a retry loop.
            failures += int(previous.status == "FAIL")
            continue
        try:
            if browser_challenged:
                raise ProviderUnavailable("BROWSER_ACCESS_CHALLENGE")
            if http_source_blocked:
                raise ProviderUnavailable("WAITING_VARIATIONAL_RATE_SOURCE")
            envelope = funding_provider.get(market.symbol)
            payload = _safe_payload(envelope)
            source_timestamp = (
                envelope.latest_applied.apply_time if envelope.latest_applied else None
            )
            _source_capture(
                session,
                provider="Variational",
                source_kind="SWAP_FUNDING",
                source_key=market.symbol,
                retrieved_at=now,
                source_timestamp=source_timestamp,
                status="PARTIAL" if payload.get("browser_observation") else "PASS",
                payload=payload,
            )
        except Exception as error:
            failures += 1
            browser_challenged = str(error) == "BROWSER_ACCESS_CHALLENGE"
            http_source_blocked = str(error) in {
                "WAITING_VARIATIONAL_RATE_SOURCE",
                "VARIATIONAL_FUNDING_SOURCE_UNAVAILABLE",
            }
            _source_capture(
                session,
                provider="Variational",
                source_kind="SWAP_FUNDING",
                source_key=market.symbol,
                retrieved_at=now,
                status="FAIL",
                payload={"browser_failure": error.evidence}
                if isinstance(error, BrowserFundingUnavailable)
                else {},
                error_reason=str(error)[:128],
            )
        writes += 1
    return writes, failures


def _already_active(session: Session, asset_id: str) -> bool:
    return (
        session.scalar(
            select(func.count())
            .select_from(SimulationCohort)
            .where(
                SimulationCohort.canonical_asset_id == asset_id,
                SimulationCohort.cohort_type == "LONG_HOLD_SWAP_EXPERIMENT",
                SimulationCohort.run_class == "PRODUCTION",
            )
        )
        or 0
    ) > 0


def _decimal_field(document: dict[str, Any], key: str, reason: str) -> Decimal:
    try:
        value = Decimal(str(document[key]))
    except (KeyError, ValueError) as error:
        raise ProviderUnavailable(reason) from error
    if value <= 0:
        raise ProviderUnavailable(reason)
    return value


def _open_one(
    session: Session,
    settings: Settings,
    now: datetime,
    market: MarketRegistry,
    listing: VariationalListing,
    xyz_context: dict[str, Any],
    xyz_provider: TradeXYZProvider,
) -> tuple[int, datetime | None]:
    if _already_active(session, market.canonical_asset_id or market.id):
        return 0, None
    quotes = listing.quotes
    if quotes is None or quotes.size_1k is None or quotes.size_1m is None:
        raise ProviderUnavailable("VARIATIONAL_DIRECTIONAL_QUOTES_INVALID")
    size_1k = quotes.size_1k
    size_1m = quotes.size_1m
    quote_time = quotes.updated_at
    entry_age_limit = timedelta(seconds=settings.long_hold_source_time_tolerance_seconds)
    if now - _utc(quote_time) > entry_age_limit:
        raise ProviderUnavailable("STALE_VARIATIONAL_QUOTE")
    if _utc(quote_time) - now > entry_age_limit:
        raise ProviderUnavailable("VARIATIONAL_QUOTE_TIMESTAMP_IN_FUTURE")
    quote_reason = directional_quote_cost_na_reason(
        size_1k.bid,
        size_1k.ask,
        size_1m.bid,
        size_1m.ask,
        quote_updated_at=quote_time,
    )
    if quote_reason is not None:
        raise ProviderUnavailable(quote_reason)
    reference_price = (size_1k.bid + size_1k.ask) / Decimal("2")
    raw_quantity = normalized_position_quantity(
        reference_price,
        settings.long_hold_reference_notional_usd,
    )
    mapped_coin, _ = _resolve_mapping(session, settings, market)
    if mapped_coin is None:
        raise ProviderUnavailable("WAITING_TRADEXYZ_MAPPING")
    metadata = xyz_context.get("metadata")
    if not isinstance(metadata, dict) or not isinstance(metadata.get("szDecimals"), int):
        raise ProviderUnavailable("TRADE_XYZ_SIZE_PRECISION_UNVERIFIED")
    step = Decimal("1").scaleb(-int(metadata["szDecimals"]))
    quantity = raw_quantity.quantize(step, rounding=ROUND_DOWN)
    if quantity <= 0:
        raise ProviderUnavailable("NORMALIZED_QUANTITY_ROUNDED_TO_ZERO")
    book = xyz_provider.l2_book(mapped_coin)
    book_time_raw = book.get("time")
    if not isinstance(book_time_raw, int):
        raise ProviderUnavailable("TRADE_XYZ_L2_TIME_MISSING")
    book_time = datetime.fromtimestamp(book_time_raw / 1000, tz=UTC)
    if now - book_time > entry_age_limit:
        raise ProviderUnavailable("STALE_TRADEXYZ_L2")
    if book_time - now > entry_age_limit:
        raise ProviderUnavailable("TRADEXYZ_L2_TIMESTAMP_IN_FUTURE")
    if abs((_utc(quote_time) - book_time).total_seconds()) > (
        settings.long_hold_source_time_tolerance_seconds
    ):
        raise ProviderUnavailable("ENTRY_SOURCE_TIME_MISMATCH")
    xyz_reference = l2_reference_midpoint(book)
    fee_capture = _latest_capture(session, "TradeXYZ", "FEE_CONFIG", mapped_coin)
    if fee_capture is None or fee_capture.status != "PASS":
        raise ProviderUnavailable("WAITING_FEE_CONFIG")
    effective_fee = Decimal(str(fee_capture.payload["effective_taker_rate"]))
    executions: dict[tuple[str, str], dict[str, Any]] = {}
    variational_metrics = directional_quote_cost_metrics(
        size_1k.bid,
        size_1k.ask,
        size_1m.bid,
        size_1m.ask,
        position_quantity=quantity,
        quote_updated_at=quote_time,
        calculation_version=LONG_HOLD_ENTRY_COST_CALCULATION_VERSION,
        reference_price_source="VARIATIONAL_SIZE_1K_QUOTE_MIDPOINT",
        target_quote_label="SIZE_1M",
    )
    if variational_metrics is None:
        raise ProviderUnavailable("INVALID_QUOTE_GEOMETRY")
    for side in ("LONG", "SHORT"):
        directional = variational_metrics["long_entry" if side == "LONG" else "short_entry"]
        price = Decimal(str(directional["execution_price"]))
        cost = Decimal(str(directional["execution_cost_usd"]))
        executions[("Variational", side)] = {
            "reference": reference_price,
            "vwap": price,
            "filled_notional": price * quantity,
            "execution_cost_usd": cost,
            "execution_cost_bp": Decimal(str(directional["execution_cost_bp"])),
            "reference_notional_usd": Decimal(
                str(variational_metrics["reference_notional_usd"])
            ),
            "fee_usd": Decimal("0"),
            "source_timestamp": quote_time,
            "consumed_levels": [{"price": str(price), "quantity": str(quantity)}],
            "evidence_kind": "OBSERVED_INDICATIVE",
            "reference_price_source": "VARIATIONAL_SIZE_1K_QUOTE_MIDPOINT",
            "reference_bid": size_1k.bid,
            "reference_ask": size_1k.ask,
            "calculation_version": LONG_HOLD_ENTRY_COST_CALCULATION_VERSION,
        }
    for side in ("LONG", "SHORT"):
        typed_side = cast(Literal["LONG", "SHORT"], side)
        execution = l2_execution(book, typed_side, quantity, xyz_reference["reference_price"])
        reference_notional = quantity * xyz_reference["reference_price"]
        execution.update(
            {
                "reference": xyz_reference["reference_price"],
                "reference_notional_usd": reference_notional,
                "execution_cost_bp": (
                    execution["execution_cost_usd"] / reference_notional * Decimal("10000")
                ),
                "fee_usd": execution["filled_notional"] * effective_fee,
                "source_timestamp": book_time,
                "evidence_kind": "L2_SIMULATED_FILL",
                "reference_price_source": "TRADE_XYZ_SAME_BOOK_BEST_BID_ASK_MIDPOINT",
                "reference_bid": xyz_reference["best_bid"],
                "reference_ask": xyz_reference["best_ask"],
                "calculation_version": LONG_HOLD_ENTRY_COST_CALCULATION_VERSION,
            }
        )
        executions[("TradeXYZ", side)] = execution

    cohort_id = f"{EXPERIMENT_VERSION}-{market.symbol.lower()}"
    cohort = SimulationCohort(
        id=cohort_id,
        canonical_asset_id=market.canonical_asset_id or market.id,
        cohort_type="LONG_HOLD_SWAP_EXPERIMENT",
        run_class="PRODUCTION",
        start_date_utc=now.replace(hour=0, minute=0, second=0, microsecond=0),
        scheduled_entry_at=now,
        actual_entry_at=now,
        scheduled_end_at=None,
        status="ACTIVE",
        data_confidence="PARTIALLY_VERIFIED",
        status_reason=None,
        calculation_version=EXPERIMENT_VERSION,
    )
    session.add(cohort)
    # The legs use scalar foreign-key ids rather than ORM relationships. Flush the
    # parent explicitly so a later query-triggered autoflush cannot batch child
    # inserts ahead of the cohort on PostgreSQL.
    session.flush([cohort])
    for venue in ("Variational", "TradeXYZ"):
        for side in ("LONG", "SHORT"):
            execution = executions[(venue, side)]
            leg_id = f"{cohort_id}-{venue.lower()}-{side.lower()}"
            source_market_id = (
                market.symbol
                if venue == "Variational"
                else f"{settings.tradexyz_expected_dex}:{mapped_coin}"
            )
            session.add(
                CohortLeg(
                    id=leg_id,
                    cohort_id=cohort_id,
                    venue=venue,
                    side=side,
                    source_market_id=source_market_id,
                    settlement_currency="USDC",
                    contract_multiplier=Decimal("1"),
                    target_notional_usd=settings.long_hold_reference_notional_usd,
                    initial_cash_usd=settings.long_hold_initial_cash_usd,
                    initial_margin_usd=settings.long_hold_initial_cash_usd,
                    actual_leverage=ACTUAL_LEVERAGE,
                    configured_leverage_limit=settings.long_hold_configured_leverage_limit,
                    opened_at=now,
                    entry_reference_price=execution["reference"],
                    entry_mark=execution["reference"],
                    entry_vwap=execution["vwap"],
                    execution_evidence_status="PASS",
                    position_quantity=quantity,
                    status="ACTIVE",
                )
            )
            session.add(
                ExecutionEvidence(
                    id=_identity("entry-evidence", leg_id),
                    leg_id=leg_id,
                    evidence_kind=execution["evidence_kind"],
                    source_timestamp=execution["source_timestamp"],
                    reference_mark=execution["reference"],
                    vwap=execution["vwap"],
                    filled_quantity=quantity,
                    filled_notional=execution["filled_notional"],
                    execution_cost_usd=execution["execution_cost_usd"],
                    liquidity_status="COMPLETE",
                    consumed_levels=execution["consumed_levels"],
                    raw_response_id=None,
                )
            )
            for event_type, amount in (
                ("ENTRY_SLIPPAGE", execution["execution_cost_usd"]),
                ("TRADING_FEE", execution["fee_usd"]),
            ):
                session.add(
                    SimulationCostEvent(
                        id=_identity("entry-event", leg_id, event_type),
                        leg_id=leg_id,
                        venue=venue,
                        side=side,
                        event_type=event_type,
                        source_event_identity=f"{cohort_id}:ENTRY:{event_type}",
                        event_timestamp=now,
                        period_start=None,
                        period_end=None,
                        raw_rate=effective_fee
                        if venue == "TradeXYZ" and event_type == "TRADING_FEE"
                        else None,
                        period_seconds=None,
                        position_quantity=quantity,
                        reference_price=execution["reference"],
                        notional_usd=(
                            execution["reference_notional_usd"]
                            if event_type == "ENTRY_SLIPPAGE"
                            else execution["filled_notional"]
                        ),
                        signed_cashflow_usd=-amount,
                        cost_usd=amount,
                        calculation_version=execution["calculation_version"],
                        raw_response_id=None,
                        supersedes_event_id=None,
                        evidence={
                            "status": "PASS",
                            "entry_evidence_kind": execution["evidence_kind"],
                            "accounting_basis": "DIRECTIONAL_ENTRY_COST_PLUS_SEPARATE_FEE",
                            "reference_price_source": execution["reference_price_source"],
                            "reference_bid": str(execution["reference_bid"]),
                            "reference_ask": str(execution["reference_ask"]),
                            "reference_notional_usd": str(
                                execution["reference_notional_usd"]
                            ),
                            "execution_cost_bp": str(execution["execution_cost_bp"]),
                            "quote_timestamp": _json_datetime(execution["source_timestamp"]),
                        },
                    )
                )
    return 13, book_time


def _open(
    session: Session,
    settings: Settings,
    now: datetime,
    xyz_provider: TradeXYZProvider,
    market_provider: VariationalPublicProvider | None,
) -> tuple[int, dict[str, Any]]:
    writes = 0
    outcomes: list[dict[str, Any]] = []
    snapshot: ProviderSnapshot | None = None
    variational_listings: dict[str, VariationalListing] = {}
    try:
        snapshot = (
            market_provider.snapshot(force=True)
            if market_provider is not None
            else current_or_refresh_for_entry(settings, now=now)
        )
        variational_listings = {item.ticker: item for item in snapshot.stats.listings}
        _source_capture(
            session,
            provider="Variational",
            source_kind="ENTRY_MARKET_SNAPSHOT",
            source_key="ALL",
            retrieved_at=now,
            source_timestamp=snapshot.source_response_at,
            status="PASS" if snapshot.cache_status == "FRESH" else "PARTIAL",
            payload={
                "content_hash": snapshot.content_hash,
                "schema_fingerprint": snapshot.schema_fingerprint,
                "listing_count": len(snapshot.stats.listings),
                "swap_tickers": sorted(
                    item.ticker
                    for item in snapshot.stats.listings
                    if item.name.startswith("Swap on ")
                ),
                "cache_status": snapshot.cache_status,
            },
            error_reason=snapshot.stale_reason,
        )
        writes += 1
    except Exception as error:
        _source_capture(
            session,
            provider="Variational",
            source_kind="ENTRY_MARKET_SNAPSHOT",
            source_key="ALL",
            retrieved_at=now,
            status="FAIL",
            payload={},
            error_reason=type(error).__name__,
        )
        writes += 1

    xyz_contexts: dict[str, dict[str, Any]] = {}
    xyz_retrieved_at: datetime | None = None
    try:
        xyz_metadata, raw_contexts = xyz_provider.meta_and_asset_contexts()
        xyz_contexts = tradexyz_market_contexts(
            xyz_metadata, raw_contexts, settings.tradexyz_expected_dex
        )
        xyz_retrieved_at = now
        _source_capture(
            session,
            provider="TradeXYZ",
            source_kind="ENTRY_MARKET_CONTEXT",
            source_key=settings.tradexyz_expected_dex,
            retrieved_at=now,
            status="PASS",
            payload={"coins": sorted(xyz_contexts), "market_count": len(xyz_contexts)},
        )
        writes += 1
    except Exception as error:
        _source_capture(
            session,
            provider="TradeXYZ",
            source_kind="ENTRY_MARKET_CONTEXT",
            source_key=settings.tradexyz_expected_dex,
            retrieved_at=now,
            status="FAIL",
            payload={},
            error_reason=type(error).__name__,
        )
        writes += 1

    readiness: list[dict[str, Any]] = []
    for market, observation in _swap_rows(session):
        listing = variational_listings.get(market.symbol)
        mapped, _ = _resolve_mapping(session, settings, market)
        xyz_context = xyz_contexts.get(mapped) if mapped else None
        status, reason, gates, evidence = _readiness(
            session,
            settings,
            market,
            observation,
            now,
            variational_listing=listing,
            variational_retrieved_at=snapshot.retrieved_at if snapshot else None,
            tradexyz_context=xyz_context,
            tradexyz_retrieved_at=xyz_retrieved_at,
        )
        outcome_status = reason or "READY"
        if status == "READY" and listing is not None and xyz_context is not None:
            try:
                created, l2_time = _open_one(
                    session,
                    settings,
                    now,
                    market,
                    listing,
                    xyz_context,
                    xyz_provider,
                )
                writes += created
                outcome_status = "ACTIVE" if created else "ALREADY_ACTIVE"
                evidence["entry_execution_evidence"] = "PASS" if created else "NOT_TESTED"
                evidence["l2_time"] = _json_datetime(l2_time)
                quote_time = listing.quotes.updated_at if listing.quotes else None
                evidence["source_time_difference_seconds"] = (
                    abs((_utc(quote_time) - _utc(l2_time)).total_seconds())
                    if quote_time and l2_time
                    else None
                )
            except ProviderUnavailable as error:
                status = "PRESTART_CAPTURE"
                reason = str(error)
                outcome_status = reason
                evidence["entry_execution_evidence"] = "FAIL"
                evidence["entry_execution_failure_reason"] = reason
        elif listing is None and reason is None:
            status = "PRESTART_CAPTURE"
            reason = "WAITING_VARIATIONAL_MARKET_DATA"
            outcome_status = reason

        row = ExperimentReadinessSnapshot(
            id=_identity("readiness", market.id, now.isoformat(), EXPERIMENT_VERSION),
            canonical_asset_id=market.canonical_asset_id or market.id,
            variational_ticker=market.symbol,
            tradexyz_market=f"{settings.tradexyz_expected_dex}:{mapped}" if mapped else None,
            observed_at=now,
            status=status,
            reason=reason,
            gates=gates,
            evidence=evidence,
            calculation_version=EXPERIMENT_VERSION,
        )
        session.add(row)
        writes += 1
        readiness.append({"asset": market.symbol, "status": status, "reason": reason})
        outcomes.append(
            {
                "asset": market.symbol,
                "status": outcome_status,
                "reason": reason,
            }
        )
    return writes, {
        "outcomes": outcomes,
        "readiness": readiness,
        "variational_upstream_requests": (snapshot.upstream_request_count if snapshot else 0),
        "tradexyz_context_requests": 1,
    }


def _active_cohorts(session: Session) -> list[SimulationCohort]:
    return list(
        session.scalars(
            select(SimulationCohort).where(
                SimulationCohort.cohort_type == "LONG_HOLD_SWAP_EXPERIMENT",
                SimulationCohort.status.in_(("ACTIVE", "PAUSED")),
            )
        )
    )


def _funding_reference_observation(
    session: Session,
    market_id: str,
    apply_time: datetime,
    tolerance_seconds: int,
) -> tuple[Decimal, datetime, str] | None:
    tolerance = timedelta(seconds=tolerance_seconds)
    observed_at = func.coalesce(MarketObservation.source_timestamp, MarketObservation.retrieved_at)
    candidates = list(
        session.scalars(
            select(MarketObservation).where(
                MarketObservation.market_id == market_id,
                MarketObservation.mark_price.is_not(None),
                observed_at >= _utc(apply_time) - tolerance,
                observed_at <= _utc(apply_time) + tolerance,
            )
        )
    )
    if not candidates:
        return None
    closest = min(
        candidates,
        key=lambda row: abs(
            (_utc(row.source_timestamp or row.retrieved_at) - _utc(apply_time)).total_seconds()
        ),
    )
    if closest.mark_price is None:
        return None
    return closest.mark_price, _utc(closest.source_timestamp or closest.retrieved_at), closest.id


def _write_variational_funding_events(
    session: Session,
    settings: Settings,
    cohort: SimulationCohort,
    capture: ExperimentSourceCapture,
) -> tuple[int, int]:
    latest = capture.payload.get("latest_applied")
    if not isinstance(latest, dict):
        return 0, 0
    apply_time = datetime.fromisoformat(str(latest["apply_time"]).replace("Z", "+00:00"))
    if cohort.actual_entry_at is None or _utc(apply_time) <= _utc(cohort.actual_entry_at):
        return 0, 0
    basis = str(latest.get("basis", "")).casefold()
    if basis not in {"rates", "points"}:
        return 0, _record_data_gap(
            session,
            cohort,
            "Variational",
            apply_time,
            "VARIATIONAL_FUNDING_BASIS_UNSUPPORTED",
        )
    close_price_raw = latest.get("close_price")
    reference: tuple[Decimal, datetime, str] | None = None
    if close_price_raw is not None:
        close_price: Decimal | None = Decimal(str(close_price_raw))
        price_time = _utc(apply_time)
        price_basis = "SOURCE_CLOSE_PRICE"
        price_observation_id = None
    else:
        reference = _funding_reference_observation(
            session,
            cohort.canonical_asset_id,
            apply_time,
            settings.variational_funding_price_tolerance_seconds,
        )
        if reference is None and basis == "rates":
            return 0, _record_data_gap(
                session,
                cohort,
                "Variational",
                apply_time,
                "VARIATIONAL_SETTLEMENT_REFERENCE_PRICE_MISSING",
            )
        if reference is None:
            close_price = None
            price_time = _utc(apply_time)
            price_observation_id = None
            price_basis = "NOT_REQUIRED_FOR_POINTS_SETTLEMENT"
        else:
            close_price, price_time, price_observation_id = reference
            price_basis = "MARK_OBSERVED_NEAR_APPLY_TIME"
    legs = list(
        session.scalars(
            select(CohortLeg).where(
                CohortLeg.cohort_id == cohort.id,
                CohortLeg.venue == "Variational",
            )
        )
    )
    writes = 0
    convention = settings.variational_funding_sign_convention
    if basis == "rates" and convention != "positive_is_cashflow":
        return 0, 0
    for leg in legs:
        if leg.position_quantity is None:
            continue
        if basis == "rates":
            directional_field = "long_rate" if leg.side == "LONG" else "short_rate"
            rate = Decimal(str(latest[directional_field]))
            if close_price is None:  # Defensive; rates already fail closed above.
                continue
            rate_notional_usd = leg.position_quantity * close_price
            notional_usd: Decimal | None = rate_notional_usd
            normalized = variational_swap_funding_cashflow(rate_notional_usd, rate)
            event_convention = convention
            formula = "POSITION_NOTIONAL_USD * SIGNED_ANNUAL_RATE / 360"
            rate_unit = "SIGNED_ANNUAL_DECIMAL"
            day_count_basis: str | None = "ACT_360"
        else:
            directional_field = "long_points" if leg.side == "LONG" else "short_points"
            rate = Decimal(str(latest[directional_field]))
            notional_usd = leg.position_quantity * close_price if close_price is not None else None
            normalized = variational_swap_points_cashflow(leg.position_quantity, rate)
            event_convention = "positive_is_cashflow"
            formula = "POSITION_QUANTITY * DIRECTIONAL_PRICE_POINTS"
            rate_unit = "PRICE_POINTS_PER_POSITION_UNIT"
            day_count_basis = None
        calculation_version = (
            EXPERIMENT_VERSION if basis == "rates" else VARIATIONAL_POINTS_CALCULATION_VERSION
        )
        source_identity = (
            f"{cohort.canonical_asset_id}:{latest['trade_date']}:{latest['apply_time']}:"
            f"{latest['basis']}"
        )
        event_id = _identity("funding", leg.id, source_identity, calculation_version)
        if session.get(SimulationCostEvent, event_id) is not None:
            continue
        session.add(
            SimulationCostEvent(
                id=event_id,
                leg_id=leg.id,
                venue=leg.venue,
                side=leg.side,
                event_type="FUNDING_PAYMENT",
                source_event_identity=source_identity,
                event_timestamp=apply_time,
                period_start=None,
                period_end=apply_time,
                raw_rate=rate,
                period_seconds=86400,
                position_quantity=leg.position_quantity,
                reference_price=close_price,
                notional_usd=notional_usd,
                signed_cashflow_usd=normalized["cashflow_usd"],
                cost_usd=normalized["cost_usd"],
                calculation_version=calculation_version,
                raw_response_id=None,
                supersedes_event_id=None,
                evidence={
                    "status": "PASS",
                    "capture_id": capture.id,
                    "directional_field": directional_field,
                    "sign_convention": event_convention,
                    "formula": formula,
                    "rate_unit": rate_unit,
                    "day_count_basis": day_count_basis,
                    "price_basis": price_basis,
                    "price_observed_at": _json_datetime(price_time),
                    "price_observation_id": price_observation_id,
                    "closure_adjustment": "ALREADY_INCLUDED_IN_SOURCE_RATE",
                },
            )
        )
        writes += 1
    return writes, 0


def _record_data_gap(
    session: Session,
    cohort: SimulationCohort,
    venue: str,
    event_time: datetime,
    reason: str,
) -> int:
    writes = 0
    legs = list(
        session.scalars(
            select(CohortLeg).where(
                CohortLeg.cohort_id == cohort.id,
                CohortLeg.venue == venue,
            )
        )
    )
    for leg in legs:
        source_identity = f"{venue}:{event_time.isoformat()}:{reason}"
        event_id = _identity("data-gap", leg.id, source_identity, EXPERIMENT_VERSION)
        if session.get(SimulationCostEvent, event_id) is not None:
            continue
        session.add(
            SimulationCostEvent(
                id=event_id,
                leg_id=leg.id,
                venue=leg.venue,
                side=leg.side,
                event_type="DATA_GAP",
                source_event_identity=source_identity,
                event_timestamp=event_time,
                period_start=event_time - timedelta(hours=1),
                period_end=event_time,
                raw_rate=None,
                period_seconds=3600,
                position_quantity=leg.position_quantity,
                reference_price=None,
                notional_usd=None,
                signed_cashflow_usd=None,
                cost_usd=None,
                calculation_version=EXPERIMENT_VERSION,
                raw_response_id=None,
                supersedes_event_id=None,
                evidence={"status": "PARTIAL", "reason": reason},
            )
        )
        writes += 1
    cohort.status = "PAUSED"
    cohort.status_reason = "PAUSED_DATA_GAP"
    cohort.data_confidence = "MISSING"
    return writes


def _variational_funding(
    session: Session,
    settings: Settings,
    now: datetime,
    funding_provider: VariationalSwapFundingProvider,
) -> tuple[int, dict[str, Any]]:
    writes, variational_failures = _funding_capture(session, settings, now, funding_provider)
    applied = 0
    gap_events = 0
    cohort_failures: set[str] = set()
    for cohort in _active_cohorts(session):
        market = session.get(MarketRegistry, cohort.canonical_asset_id)
        if market is None:
            cohort_failures.add(cohort.id)
            continue
        capture = _latest_capture(session, "Variational", "SWAP_FUNDING", market.symbol)
        if capture and capture.status == "PASS" and settings.variational_funding_direction_verified:
            event_writes, event_gaps = _write_variational_funding_events(
                session, settings, cohort, capture
            )
            applied += event_writes
            gap_events += event_gaps
            if event_gaps:
                cohort_failures.add(cohort.id)
        else:
            cohort_failures.add(cohort.id)
            gap_events += _record_data_gap(
                session, cohort, "Variational", now, "VARIATIONAL_FUNDING_UNAVAILABLE"
            )
    return writes + applied + gap_events, {
        "source_captures": writes,
        "variational_funding_events": applied,
        "data_gap_events": gap_events,
        "variational_source_failures": variational_failures,
        "sync_schedule": "17:05 America/New_York M-F",
        "cadence": "DAILY_AT_MARKET_CLOSE",
    }


def _tradexyz_funding(
    session: Session,
    settings: Settings,
    now: datetime,
    xyz_provider: TradeXYZProvider,
) -> tuple[int, dict[str, Any]]:
    writes = 0
    xyz_events = 0
    xyz_failures = 0
    gap_events = 0
    cohort_failures: set[str] = set()
    for cohort in _active_cohorts(session):
        market = session.get(MarketRegistry, cohort.canonical_asset_id)
        mapped_coin = None
        if market is not None:
            trade_leg = session.scalar(
                select(CohortLeg).where(
                    CohortLeg.cohort_id == cohort.id,
                    CohortLeg.venue == "TradeXYZ",
                )
            )
            if trade_leg and trade_leg.source_market_id:
                mapped_coin = trade_leg.source_market_id.split(":", 1)[-1]
        if market is None or mapped_coin is None or cohort.actual_entry_at is None:
            xyz_failures += 1
            cohort_failures.add(cohort.id)
            gap_events += _record_data_gap(
                session, cohort, "TradeXYZ", now, "TRADE_XYZ_MAPPING_OR_ENTRY_MISSING"
            )
            continue
        last_event = session.scalar(
            select(func.max(SimulationCostEvent.event_timestamp)).where(
                SimulationCostEvent.venue == "TradeXYZ",
                SimulationCostEvent.leg_id.in_(
                    select(CohortLeg.id).where(CohortLeg.cohort_id == cohort.id)
                ),
                SimulationCostEvent.event_type == "FUNDING_PAYMENT",
            )
        )
        start = _utc(last_event or cohort.actual_entry_at)
        try:
            history = xyz_provider.funding_history(
                mapped_coin,
                int(start.timestamp() * 1000) + (1 if last_event else 0),
                int(now.timestamp() * 1000),
            )
            context = xyz_provider.market_context(mapped_coin)
            oracle = Decimal(str(context["oracle_price"]))
            _source_capture(
                session,
                provider="TradeXYZ",
                source_kind="FUNDING_HISTORY",
                source_key=f"{settings.tradexyz_expected_dex}:{mapped_coin}",
                retrieved_at=now,
                status="PASS",
                payload={"events": history, "oracle_at_retrieval": str(oracle)},
            )
            writes += 1
        except Exception as error:
            xyz_failures += 1
            cohort_failures.add(cohort.id)
            _source_capture(
                session,
                provider="TradeXYZ",
                source_kind="FUNDING_HISTORY",
                source_key=f"{settings.tradexyz_expected_dex}:{mapped_coin}",
                retrieved_at=now,
                status="FAIL",
                payload={},
                error_reason=str(error)[:128],
            )
            writes += 1
            gap_events += _record_data_gap(
                session, cohort, "TradeXYZ", now, "TRADE_XYZ_FUNDING_UNAVAILABLE"
            )
            continue
        legs = list(
            session.scalars(
                select(CohortLeg).where(
                    CohortLeg.cohort_id == cohort.id,
                    CohortLeg.venue == "TradeXYZ",
                )
            )
        )
        for raw_event in history:
            raw_time = raw_event.get("time", raw_event.get("timestamp"))
            try:
                event_time = (
                    datetime.fromtimestamp(int(raw_time) / 1000, tz=UTC)
                    if isinstance(raw_time, (int, float))
                    or (isinstance(raw_time, str) and raw_time.isdigit())
                    else datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
                )
                rate = Decimal(str(raw_event.get("fundingRate", raw_event.get("rate"))))
            except (TypeError, ValueError):
                xyz_failures += 1
                continue
            source_identity = f"{mapped_coin}:{int(_utc(event_time).timestamp() * 1000)}:{rate}"
            oracle_is_near_event = abs((now - _utc(event_time)).total_seconds()) <= max(
                settings.long_hold_source_time_tolerance_seconds * 2,
                120,
            )
            for leg in legs:
                event_id = _identity("funding", leg.id, source_identity, EXPERIMENT_VERSION)
                if session.get(SimulationCostEvent, event_id) is not None:
                    continue
                if not oracle_is_near_event or leg.position_quantity is None:
                    cohort_failures.add(cohort.id)
                    cohort.status = "PAUSED"
                    cohort.status_reason = "PAUSED_DATA_GAP"
                    cohort.data_confidence = "MISSING"
                    session.add(
                        SimulationCostEvent(
                            id=event_id,
                            leg_id=leg.id,
                            venue=leg.venue,
                            side=leg.side,
                            event_type="DATA_GAP",
                            source_event_identity=source_identity,
                            event_timestamp=event_time,
                            period_start=event_time - timedelta(hours=1),
                            period_end=event_time,
                            raw_rate=rate,
                            period_seconds=3600,
                            position_quantity=leg.position_quantity,
                            reference_price=None,
                            notional_usd=None,
                            signed_cashflow_usd=None,
                            cost_usd=None,
                            calculation_version=EXPERIMENT_VERSION,
                            raw_response_id=None,
                            supersedes_event_id=None,
                            evidence={
                                "status": "PARTIAL",
                                "reason": "ORACLE_PRICE_NOT_OBSERVED_NEAR_FUNDING_EVENT",
                            },
                        )
                    )
                    xyz_events += 1
                    continue
                cost = funding_cost(
                    cast(Literal["LONG", "SHORT"], leg.side),
                    leg.position_quantity,
                    oracle,
                    rate,
                )
                session.add(
                    SimulationCostEvent(
                        id=event_id,
                        leg_id=leg.id,
                        venue=leg.venue,
                        side=leg.side,
                        event_type="FUNDING_PAYMENT",
                        source_event_identity=source_identity,
                        event_timestamp=event_time,
                        period_start=event_time - timedelta(hours=1),
                        period_end=event_time,
                        raw_rate=rate,
                        period_seconds=3600,
                        position_quantity=leg.position_quantity,
                        reference_price=oracle,
                        notional_usd=leg.position_quantity * oracle,
                        signed_cashflow_usd=-cost,
                        cost_usd=cost,
                        calculation_version=EXPERIMENT_VERSION,
                        raw_response_id=None,
                        supersedes_event_id=None,
                        evidence={
                            "status": "PASS",
                            "price_basis": "ORACLE_OBSERVED_NEAR_EVENT",
                            "source": "fundingHistory",
                        },
                    )
                )
                xyz_events += 1
    for cohort in _active_cohorts(session):
        if cohort.id not in cohort_failures:
            cohort.status = "ACTIVE"
            cohort.status_reason = None
            cohort.data_confidence = "PARTIALLY_VERIFIED"
    return writes + xyz_events + gap_events, {
        "source_captures": writes,
        "tradexyz_funding_events": xyz_events,
        "data_gap_events": gap_events,
        "tradexyz_source_failures": xyz_failures,
        "cadence": "HOURLY",
    }


def _value(
    session: Session,
    settings: Settings,
    now: datetime,
    xyz_provider: TradeXYZProvider,
) -> tuple[int, dict[str, Any]]:
    writes = 0
    gaps: list[str] = []
    for cohort in _active_cohorts(session):
        market = session.get(MarketRegistry, cohort.canonical_asset_id)
        if market is None:
            continue
        observation = session.scalar(
            select(MarketObservation)
            .where(MarketObservation.market_id == market.id)
            .order_by(MarketObservation.retrieved_at.desc())
        )
        mapped_coin = None
        trade_leg = session.scalar(
            select(CohortLeg).where(
                CohortLeg.cohort_id == cohort.id,
                CohortLeg.venue == "TradeXYZ",
            )
        )
        if trade_leg and trade_leg.source_market_id:
            mapped_coin = trade_leg.source_market_id.split(":", 1)[-1]
        try:
            xyz_context = xyz_provider.market_context(mapped_coin) if mapped_coin else None
        except Exception:
            xyz_context = None
        legs = list(session.scalars(select(CohortLeg).where(CohortLeg.cohort_id == cohort.id)))
        for leg in legs:
            current_mark = (
                observation.mark_price
                if leg.venue == "Variational" and observation is not None
                else Decimal(str(xyz_context["mark_price"]))
                if xyz_context is not None
                else None
            )
            if (
                current_mark is None
                or leg.position_quantity is None
                or leg.entry_reference_price is None
                or leg.initial_cash_usd is None
            ):
                gaps.append(leg.id)
                continue
            pnl = unrealized_pnl_from_reference(
                cast(Literal["LONG", "SHORT"], leg.side),
                leg.position_quantity,
                leg.entry_reference_price,
                current_mark,
            )
            superseded_ids = select(SimulationCostEvent.supersedes_event_id).where(
                SimulationCostEvent.supersedes_event_id.is_not(None)
            )
            cashflows = session.scalar(
                select(func.sum(SimulationCostEvent.signed_cashflow_usd)).where(
                    SimulationCostEvent.leg_id == leg.id,
                    SimulationCostEvent.id.not_in(superseded_ids),
                )
            ) or Decimal("0")
            costs = session.scalar(
                select(func.sum(SimulationCostEvent.cost_usd)).where(
                    SimulationCostEvent.leg_id == leg.id,
                    SimulationCostEvent.id.not_in(superseded_ids),
                )
            ) or Decimal("0")
            equity = leg.initial_cash_usd + pnl + cashflows
            state_id = _identity("value", leg.id, now.isoformat(), EXPERIMENT_VERSION)
            if session.get(CohortDailyState, state_id) is not None:
                continue
            session.add(
                CohortDailyState(
                    id=state_id,
                    cohort_id=cohort.id,
                    leg_id=leg.id,
                    state_date=now,
                    days_elapsed=max(0, (now.date() - _utc(leg.opened_at or now).date()).days),
                    values={
                        "current_mark": str(current_mark),
                        "unrealized_pnl_usd": str(pnl),
                        "cumulative_cashflow_usd": str(cashflows),
                        "cumulative_cost_usd": str(costs),
                        "simulated_equity_usd": str(equity),
                        "hypothetical_negative_equity": equity < 0,
                        "liquidation_policy": "COUNTERFACTUAL_NEVER_LIQUIDATE",
                    },
                    calculation_version=EXPERIMENT_VERSION,
                )
            )
            writes += 1
    return writes, {"valuations": writes, "data_gaps": gaps}


def _reconcile(session: Session, now: datetime) -> tuple[int, dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    for cohort in _active_cohorts(session):
        legs = list(session.scalars(select(CohortLeg).where(CohortLeg.cohort_id == cohort.id)))
        quantities = {leg.position_quantity for leg in legs}
        entry_counts = {
            leg.id: session.scalar(
                select(func.count())
                .select_from(SimulationCostEvent)
                .where(
                    SimulationCostEvent.leg_id == leg.id,
                    SimulationCostEvent.event_type.in_(("ENTRY_SLIPPAGE", "TRADING_FEE")),
                )
            )
            for leg in legs
        }
        checks.append(
            {
                "experiment_id": cohort.id,
                "four_legs": len(legs) == 4,
                "fixed_equal_quantity": len(quantities) == 1 and None not in quantities,
                "entry_events_complete": all(count == 2 for count in entry_counts.values()),
                "checked_at": _json_datetime(now),
            }
        )
    failed = [
        item
        for item in checks
        if not all(
            item[key] for key in ("four_legs", "fixed_equal_quantity", "entry_events_complete")
        )
    ]
    return 0, {"checks": checks, "failed": len(failed)}


def run_experiment_job(
    settings: Settings,
    job: str,
    *,
    scheduled_at: datetime | None = None,
    funding_provider: VariationalSwapFundingProvider | None = None,
    xyz_provider: TradeXYZProvider | None = None,
    market_provider: VariationalPublicProvider | None = None,
) -> dict[str, Any]:
    if job not in EXPERIMENT_JOBS:
        raise ValueError(f"unknown experiment job: {job}")
    now = _utc(scheduled_at or datetime.now(UTC).replace(microsecond=0))
    if settings.data_mode != "live" or not settings.long_hold_enabled:
        return {
            "service": "research",
            "job": job,
            "status": "BLOCKED",
            "reason": "FIXTURE_ONLY" if settings.data_mode != "live" else "EXPERIMENT_DISABLED",
            "calculation_version": EXPERIMENT_VERSION,
            "writes": 0,
        }
    engine = create_engine(settings.database_compute_url, pool_pre_ping=True, poolclass=NullPool)
    funding_client = funding_provider or (
        VariationalBrowserFundingProvider(settings)
        if settings.variational_funding_source == "browser"
        else VariationalSwapFundingProvider(settings)
    )
    xyz_client = xyz_provider or TradeXYZProvider(settings)
    # A supplied provider is a test/validation seam. Production entry reads the
    # PostgreSQL minute snapshot and refreshes it only when the 60-second gate expires.
    market_client = market_provider
    run_id = _identity("experiment-job", job, now.isoformat())
    with Session(engine) as session:
        if engine.dialect.name == "postgresql":
            acquired = session.execute(
                text("SELECT pg_try_advisory_xact_lock(hashtext(:name))"),
                {"name": f"carryscope:{job}"},
            ).scalar_one()
            if not acquired:
                return {
                    "service": "research",
                    "job": job,
                    "status": "BLOCKED",
                    "reason": "LOCKED_BY_ANOTHER_RUN",
                    "calculation_version": EXPERIMENT_VERSION,
                    "writes": 0,
                }
        existing = session.get(ExperimentJobRun, run_id)
        if existing is not None:
            return {
                "service": "research",
                "job": job,
                "status": existing.status,
                "reason": existing.reason,
                "calculation_version": EXPERIMENT_VERSION,
                "writes": existing.rows_written,
                "idempotent_replay": True,
            }
        started = datetime.now(UTC)
        try:
            if job == "experiment-discover":
                writes, details = _discover(session, settings, now, xyz_client)
            elif job == "experiment-open":
                writes, details = _open(session, settings, now, xyz_client, market_client)
            elif job == "experiment-variational-funding":
                writes, details = _variational_funding(session, settings, now, funding_client)
            elif job == "experiment-funding":
                writes, details = _tradexyz_funding(session, settings, now, xyz_client)
            elif job == "experiment-value":
                writes, details = _value(session, settings, now, xyz_client)
            else:
                writes, details = _reconcile(session, now)
        except Exception as error:
            # A failed database transaction cannot be reused. Roll it back, then persist
            # a compact operational failure record before allowing systemd to retry.
            session.rollback()
            session.add(
                ExperimentJobRun(
                    id=run_id,
                    job_type=job,
                    scheduled_at=now,
                    started_at=started,
                    finished_at=datetime.now(UTC),
                    status="FAILED",
                    rows_written=0,
                    reason=type(error).__name__,
                    details={"error_type": type(error).__name__},
                )
            )
            session.commit()
            raise
        reasons = sorted(
            {
                str(item.get("reason") or item.get("status"))
                for item in details.get("assets", details.get("outcomes", []))
                if item.get("reason") or str(item.get("status", "")).startswith("WAITING")
            }
        )
        if reasons and job in {"experiment-discover", "experiment-open"}:
            status = "BLOCKED"
        elif job == "experiment-variational-funding" and details.get(
            "variational_source_failures", 0
        ):
            status = "PARTIAL"
        elif job == "experiment-funding" and details.get("tradexyz_source_failures", 0):
            status = "PARTIAL"
        elif job == "experiment-value" and details.get("data_gaps"):
            status = "PARTIAL"
        elif job == "experiment-reconcile" and details.get("failed"):
            status = "PARTIAL"
        else:
            status = "COMPLETE"
        if reasons:
            reason = reasons[0]
        elif job == "experiment-variational-funding" and details.get(
            "variational_source_failures", 0
        ):
            reason = "WAITING_VARIATIONAL_RATE_SOURCE"
        elif job == "experiment-funding" and details.get("tradexyz_source_failures", 0):
            reason = "TRADEXYZ_FUNDING_SOURCE_FAILURE"
        elif job == "experiment-value" and details.get("data_gaps"):
            reason = "VALUATION_DATA_GAP"
        elif job == "experiment-reconcile" and details.get("failed"):
            reason = "RECONCILIATION_FAILED"
        else:
            reason = None
        session.add(
            ExperimentJobRun(
                id=run_id,
                job_type=job,
                scheduled_at=now,
                started_at=started,
                finished_at=datetime.now(UTC),
                status=status,
                rows_written=writes,
                reason=reason,
                details=details,
            )
        )
        session.commit()
    return {
        "service": "research",
        "job": job,
        "status": status,
        "reason": reason,
        "calculation_version": EXPERIMENT_VERSION,
        "writes": writes + 1,
        "details": details,
    }
