import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from .config import Settings
from .models import (
    CanonicalAsset,
    IngestRun,
    ListingEvent,
    MarketObservation,
    MarketRegistry,
    PlatformMetricDailySnapshot,
    ProtocolVaultDailySnapshot,
    RawApiResponse,
    SchemaChangeEvent,
    SourceSchemaVersion,
    SwapScheduleVersion,
)
from .olp_vault import ArbitrumProtocolVaultProvider
from .providers import (
    VariationalPublicProvider,
    VariationalStats,
    classify_variational_instrument,
    content_hash,
    provider_for,
    schema_fingerprint,
    variational_schema_fingerprint,
)
from .swap_schedule_sync import maybe_sync_swap_schedules
from .trading_hours import SWAP_SCHEDULES, SwapSchedule, evaluate_trading_status
from .variational_snapshot import read_variational_market_snapshot

ALLOWED_JOBS = {"discovery", "observation", "funding-sync", "daily-snapshot"}
LOGGER = logging.getLogger(__name__)
LISTING_MONITOR_VERSION = "listing-monitor-v1"
LISTING_MISSING_CONFIRMATIONS = 3


def _listing_event_exists(session: Session, market_id: str, event_type: str) -> bool:
    return (
        session.scalar(
            select(ListingEvent.id)
            .where(
                ListingEvent.market_id == market_id,
                ListingEvent.event_type == event_type,
            )
            .limit(1)
        )
        is not None
    )


def _latest_listing_event(session: Session, market_id: str) -> ListingEvent | None:
    return session.scalar(
        select(ListingEvent)
        .where(ListingEvent.market_id == market_id)
        .order_by(ListingEvent.detected_at.desc(), ListingEvent.created_at.desc())
    )


def _add_listing_event(
    session: Session,
    *,
    market_id: str,
    event_type: str,
    detected_at: datetime,
    raw_response_id: str,
    first_valid_tradable_at: datetime | None = None,
) -> bool:
    event_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"carryscope:{LISTING_MONITOR_VERSION}:{market_id}:{event_type}:"
            f"{detected_at.isoformat()}",
        )
    )
    if session.get(ListingEvent, event_id) is not None:
        return False
    session.add(
        ListingEvent(
            id=event_id,
            market_id=market_id,
            event_type=event_type,
            detected_at=detected_at,
            first_valid_tradable_at=first_valid_tradable_at,
            raw_response_id=raw_response_id,
        )
    )
    return True


def _valid_tradable_quote(listing: Any, retrieved_at: datetime) -> datetime | None:
    quotes = listing.quotes
    if quotes is None or listing.mark_price is None:
        return None
    if not any((quotes.base, quotes.size_1k, quotes.size_100k, quotes.size_1m)):
        return None
    quote_at = quotes.updated_at
    if quote_at.tzinfo is None:
        quote_at = quote_at.replace(tzinfo=UTC)
    age_seconds = (retrieved_at - quote_at).total_seconds()
    return quote_at if 0 <= age_seconds <= 600 else None


def _capture_fingerprint(job: str, payload: dict[str, Any]) -> str:
    if (
        job in {"discovery", "observation", "daily-snapshot"}
        and "total_volume_24h" in payload
        and "listings" in payload
    ):
        return variational_schema_fingerprint(payload)
    return schema_fingerprint(payload)


def _record_failed_ingest(
    settings: Settings, job: str, scheduled_at: datetime, error: Exception
) -> None:
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True, poolclass=NullPool)
    run_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"carryscope:{job}:{scheduled_at.isoformat()}"))
    try:
        with Session(engine) as session:
            if session.get(IngestRun, run_id) is not None:
                return
            now = datetime.now(UTC)
            session.add(
                IngestRun(
                    id=run_id,
                    job_type=job,
                    scheduled_at=scheduled_at,
                    started_at=now,
                    finished_at=now,
                    status="FAILED",
                    attempt=1,
                    rows_written=0,
                    source_watermark=None,
                    error={"error_type": type(error).__name__},
                )
            )
            session.commit()
    finally:
        engine.dispose()


def _active_swap_schedules(session: Session) -> dict[str, SwapSchedule]:
    registry = dict(SWAP_SCHEDULES)
    rows = list(
        session.scalars(
            select(SwapScheduleVersion).order_by(
                SwapScheduleVersion.api_ticker,
                SwapScheduleVersion.document_retrieved_at.desc(),
                SwapScheduleVersion.created_at.desc(),
            )
        )
    )
    latest: dict[str, SwapScheduleVersion] = {}
    for row in rows:
        latest.setdefault(row.api_ticker, row)
    for ticker, row in latest.items():
        if row.validation_status != "PASS" or row.windows is None or row.display_schedule is None:
            registry.pop(ticker, None)
            continue
        verified_at = row.document_retrieved_at
        if verified_at.tzinfo is None:
            verified_at = verified_at.replace(tzinfo=UTC)
        registry[ticker] = SwapSchedule(
            windows=tuple((int(window[0]), int(window[1])) for window in row.windows),
            label=row.display_schedule,
            document_market=row.document_market,
            source_url=row.source_url,
            verified_at=verified_at.isoformat().replace("+00:00", "Z"),
            match_basis="AUTO_VERIFIED_DOCUMENT",
            document_hash=row.document_hash,
            status_basis="VARIATIONAL_OFFICIAL_DOCUMENT",
            version=f"{row.parser_version}:{row.document_hash[:12]}",
        )
    return registry


def run_job(
    settings: Settings,
    job: str,
    scheduled_at: datetime | None = None,
    persist: bool = False,
) -> dict[str, Any]:
    if job not in ALLOWED_JOBS:
        raise ValueError(f"Unknown collector job: {job}")
    scheduled = scheduled_at or datetime.now(UTC).replace(microsecond=0)
    try:
        provider = provider_for(settings, job)
        if isinstance(provider, VariationalPublicProvider):
            snapshot = read_variational_market_snapshot(
                settings,
                database_url=settings.database_ingest_url,
            )
            payload = snapshot.payload
        elif job in {"discovery", "daily-snapshot"}:
            payload = provider.discover()
        elif job == "observation":
            payload = provider.observations()
        else:
            payload = provider.funding_history()
    except Exception as error:
        if persist:
            _record_failed_ingest(settings, job, scheduled, error)
        raise
    result: dict[str, Any] = {
        "job": job,
        "status": "FIXTURE_COMPLETE" if settings.data_mode == "fixture" else "COMPLETE",
        "scheduled_at": scheduled.isoformat(),
        "rows": len(payload.get("listings", payload.get("data", []))),
        "content_hash": content_hash(payload),
        "schema_fingerprint": _capture_fingerprint(job, payload),
        "data_mode": settings.data_mode,
        "validation_status": "NOT_TESTED" if settings.data_mode == "fixture" else "PENDING",
    }
    if persist:
        try:
            result["persistence"] = persist_raw_capture(settings, job, scheduled, payload)
        except Exception as error:
            _record_failed_ingest(settings, job, scheduled, error)
            raise
        if (
            settings.data_mode == "live"
            and job == "discovery"
            and result["persistence"] in {"CAPTURED", "NO_MARKET_CHANGE"}
        ):
            try:
                result["swap_schedule_sync"] = maybe_sync_swap_schedules(
                    settings, payload, scheduled
                )
            except Exception:
                LOGGER.exception("Swap schedule document sync failed after discovery persisted")
                result["swap_schedule_sync"] = {
                    "status": "PARTIAL",
                    "reason": "SCHEDULE_SYNC_INTERNAL_ERROR",
                }
        if settings.data_mode == "live" and job == "daily-snapshot":
            result["platform_metric_snapshot"] = persist_platform_metric_snapshot(
                settings, scheduled, payload
            )
            result["protocol_vault_snapshot"] = persist_protocol_vault_snapshot(
                settings, scheduled
            )
    else:
        result["persistence"] = "SKIPPED"
    return result


def persist_platform_metric_snapshot(
    settings: Settings, scheduled_at: datetime, payload: dict[str, Any]
) -> str:
    """Capture one immutable user-OI and trailing-volume point per UTC date."""
    snapshot_date = scheduled_at.astimezone(UTC).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    snapshot_id = f"platform-metric-{snapshot_date:%Y%m%d}"
    stats = VariationalStats.model_validate(payload)
    user_open_interest = sum(
        (
            listing.open_interest.long_open_interest
            + listing.open_interest.short_open_interest
            for listing in stats.listings
        ),
        start=Decimal("0"),
    )
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True, poolclass=NullPool)
    try:
        with Session(engine) as session:
            if engine.dialect.name == "postgresql":
                acquired = session.execute(
                    text("SELECT pg_try_advisory_xact_lock(hashtext(:lock_name))"),
                    {"lock_name": "carryscope:platform-metrics-daily"},
                ).scalar_one()
                if not acquired:
                    return "LOCKED_BY_ANOTHER_RUN"
            if session.get(PlatformMetricDailySnapshot, snapshot_id) is not None:
                return "ALREADY_CAPTURED"
            now = datetime.now(UTC)
            session.add(
                PlatformMetricDailySnapshot(
                    id=snapshot_id,
                    snapshot_date_utc=snapshot_date,
                    retrieved_at=now,
                    user_open_interest_usd=user_open_interest,
                    total_volume_24h_usd=stats.total_volume_24h,
                    market_count=len(stats.listings),
                    source_content_hash=content_hash(payload),
                    source="VARIATIONAL_METADATA_STATS",
                    data_quality="PASS",
                    calculation_version="platform-metrics-daily-v1",
                )
            )
            session.commit()
            return "CAPTURED"
    finally:
        engine.dispose()


def persist_protocol_vault_snapshot(settings: Settings, scheduled_at: datetime) -> str:
    """Capture one immutable native-USDC protocol wallet balance per UTC date."""
    snapshot_date = scheduled_at.astimezone(UTC).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    snapshot_id = str(
        uuid.uuid5(uuid.NAMESPACE_URL, f"carryscope:protocol-vault:{snapshot_date.date()}")
    )
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True, poolclass=NullPool)
    try:
        with Session(engine) as session:
            if engine.dialect.name == "postgresql":
                acquired = session.execute(
                    text("SELECT pg_try_advisory_xact_lock(hashtext(:lock_name))"),
                    {"lock_name": "carryscope:protocol-vault-daily"},
                ).scalar_one()
                if not acquired:
                    return "LOCKED_BY_ANOTHER_RUN"
            if session.get(ProtocolVaultDailySnapshot, snapshot_id) is not None:
                return "ALREADY_CAPTURED"

            chain_snapshot = ArbitrumProtocolVaultProvider(settings).snapshot(force=True)
            if chain_snapshot.cache_status != "FRESH":
                raise RuntimeError("PROTOCOL_VAULT_FRESH_SNAPSHOT_REQUIRED")
            session.add(
                ProtocolVaultDailySnapshot(
                    id=snapshot_id,
                    snapshot_date_utc=snapshot_date,
                    retrieved_at=chain_snapshot.retrieved_at,
                    balance_usdc=chain_snapshot.balance_usdc,
                    source_block_number=chain_snapshot.block_number,
                    wallet_address=chain_snapshot.wallet_address,
                    token_contract=chain_snapshot.token_address,
                    chain=chain_snapshot.chain,
                    source=chain_snapshot.source,
                    data_quality="PASS",
                    calculation_version="protocol-vault-balance-v1",
                )
            )
            session.commit()
            return "CAPTURED"
    finally:
        engine.dispose()


def persist_raw_capture(
    settings: Settings, job: str, scheduled_at: datetime, payload: dict[str, Any]
) -> str:
    """Persist one append-only capture with deterministic IDs and a process advisory lock."""
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True, poolclass=NullPool)
    digest = content_hash(payload)
    fingerprint = _capture_fingerprint(job, payload)
    market_signature = content_hash(
        [
            {"ticker": item.get("ticker"), "name": item.get("name")}
            for item in payload.get("listings", [])
        ]
    )
    run_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"carryscope:{job}:{scheduled_at.isoformat()}"))
    raw_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"carryscope:raw:{job}:{scheduled_at.isoformat()}:{digest}",
        )
    )
    schema_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"carryscope:schema:{job}:{fingerprint}"))
    endpoint_label = {
        "discovery": "market-discovery",
        "observation": "market-observations",
        "funding-sync": "funding-history",
        "daily-snapshot": "daily-snapshot-source",
    }[job]

    platform = (
        "Variational" if job in {"discovery", "observation", "daily-snapshot"} else "TradeXYZ"
    )

    with Session(engine) as session:
        if engine.dialect.name == "postgresql":
            acquired = session.execute(
                text("SELECT pg_try_advisory_xact_lock(hashtext(:lock_name))"),
                {"lock_name": f"carryscope:{job}"},
            ).scalar_one()
            if not acquired:
                return "LOCKED_BY_ANOTHER_RUN"

        if session.get(IngestRun, run_id) is not None:
            return "ALREADY_CAPTURED"

        now = datetime.now(UTC)
        if settings.data_mode == "live" and job == "discovery":
            latest_discovery = session.scalar(
                select(IngestRun)
                .where(IngestRun.job_type == "discovery")
                .order_by(IngestRun.scheduled_at.desc())
            )
            if latest_discovery and latest_discovery.source_watermark == market_signature:
                latest_discovery_raw_id = session.scalar(
                    select(RawApiResponse.id)
                    .where(
                        RawApiResponse.platform == "Variational",
                        RawApiResponse.endpoint_label == "market-discovery",
                    )
                    .order_by(RawApiResponse.retrieved_at.desc())
                )
                session.add(
                    IngestRun(
                        id=run_id,
                        job_type=job,
                        scheduled_at=scheduled_at,
                        started_at=now,
                        finished_at=now,
                        status="COMPLETE_NO_CHANGE",
                        attempt=1,
                        rows_written=0,
                        source_watermark=market_signature,
                        error=None,
                    )
                )
                _persist_variational_rows(
                    session,
                    payload=payload,
                    raw_response_id=latest_discovery_raw_id or "",
                    retrieved_at=now,
                    scheduled_at=scheduled_at,
                    include_observations=False,
                    capture_kind="discovery",
                )
                session.commit()
                return "NO_MARKET_CHANGE"
        session.add(
            IngestRun(
                id=run_id,
                job_type=job,
                scheduled_at=scheduled_at,
                started_at=now,
                finished_at=now,
                status="FIXTURE_COMPLETE" if settings.data_mode == "fixture" else "COMPLETE",
                attempt=1,
                rows_written=len(payload.get("listings", payload.get("data", []))),
                source_watermark=(
                    market_signature
                    if settings.data_mode == "live" and job == "discovery"
                    else str(payload.get("watermark") or digest)
                ),
                error=None,
            )
        )
        schema_exists = session.scalar(
            select(SourceSchemaVersion.id).where(SourceSchemaVersion.id == schema_id)
        )
        if schema_exists is None:
            previous_schema = session.scalar(
                select(SourceSchemaVersion)
                .where(
                    SourceSchemaVersion.platform == platform,
                    SourceSchemaVersion.endpoint_label == endpoint_label,
                )
                .order_by(SourceSchemaVersion.created_at.desc())
            )
            new_schema = SourceSchemaVersion(
                id=schema_id,
                platform=platform,
                endpoint_label=endpoint_label,
                fingerprint=fingerprint,
                schema_document={
                    "fingerprint": fingerprint,
                    "fixture": settings.data_mode == "fixture",
                    "top_level_fields": sorted(payload),
                    "fingerprint_basis": (
                        "VALIDATED_CONTRACT_PLUS_UNKNOWN_FIELDS"
                        if platform == "Variational"
                        else "OBSERVED_SHAPE"
                    ),
                },
                validation_status=("UNVERIFIED" if settings.data_mode == "fixture" else "PASS"),
            )
            session.add(new_schema)
            session.flush([new_schema])
            if previous_schema is not None:
                session.add(
                    SchemaChangeEvent(
                        id=str(
                            uuid.uuid5(
                                uuid.NAMESPACE_URL,
                                f"carryscope:schema-change:{previous_schema.id}:{schema_id}",
                            )
                        ),
                        platform=platform,
                        endpoint_label=endpoint_label,
                        previous_schema_id=previous_schema.id,
                        current_schema_id=schema_id,
                        change_set={
                            "previous_fingerprint": previous_schema.fingerprint,
                            "current_fingerprint": fingerprint,
                        },
                        status="OPEN",
                    )
                )
        session.add(
            RawApiResponse(
                id=raw_id,
                ingest_run_id=run_id,
                platform=platform,
                endpoint_label=endpoint_label,
                request_identity=f"{job}:{scheduled_at.isoformat()}",
                content_hash=digest,
                source_timestamp=None,
                retrieved_at=now,
                payload=payload,
                data_quality="UNVERIFIED" if settings.data_mode == "fixture" else "PASS",
            )
        )
        if settings.data_mode == "live" and job in {"discovery", "observation"}:
            _persist_variational_rows(
                session,
                payload=payload,
                raw_response_id=raw_id,
                retrieved_at=now,
                scheduled_at=scheduled_at,
                include_observations=job == "observation",
                capture_kind=job,
            )
        session.commit()
    return "CAPTURED"


def _persist_variational_rows(
    session: Session,
    *,
    payload: dict[str, Any],
    raw_response_id: str,
    retrieved_at: datetime,
    scheduled_at: datetime,
    include_observations: bool,
    capture_kind: str,
) -> None:
    stats = VariationalStats.model_validate(payload)
    schedules = _active_swap_schedules(session)
    existing_markets = list(
        session.scalars(select(MarketRegistry).where(MarketRegistry.platform == "Variational"))
    )
    known_by_id = {market.id: market for market in existing_markets}
    initial_baseline = not existing_markets
    current_ids = {f"variational:{listing.ticker}" for listing in stats.listings}

    if capture_kind == "discovery" and raw_response_id:
        for baseline_market in existing_markets:
            if baseline_market.id not in current_ids:
                continue
            if not any(
                _listing_event_exists(session, baseline_market.id, event_type)
                for event_type in ("BASELINE_OBSERVED", "FIRST_SEEN_BY_CARRYSCOPE")
            ):
                _add_listing_event(
                    session,
                    market_id=baseline_market.id,
                    event_type="BASELINE_OBSERVED",
                    detected_at=baseline_market.first_seen_at,
                    raw_response_id=raw_response_id,
                )

    for listing in stats.listings:
        asset_id = f"variational:{listing.ticker}"
        market_id = asset_id
        instrument_type, basis, classification_status = classify_variational_instrument(
            listing.name
        )
        if session.get(CanonicalAsset, asset_id) is None:
            asset = CanonicalAsset(
                id=asset_id,
                canonical_identity=asset_id,
                symbol=listing.ticker,
                name=listing.name,
                asset_class="UNKNOWN",
            )
            session.add(asset)
            session.flush([asset])
        market = known_by_id.get(market_id)
        if market is None:
            market = MarketRegistry(
                id=market_id,
                canonical_asset_id=asset_id,
                platform="Variational",
                source_market_id=listing.ticker,
                symbol=listing.ticker,
                name=listing.name,
                instrument_type=instrument_type,
                classification_basis=basis,
                classification_status=classification_status,
                market_status="OBSERVED",
                first_seen_at=retrieved_at,
                last_seen_at=retrieved_at,
            )
            session.add(market)
            session.flush([market])
            known_by_id[market_id] = market
            if capture_kind == "discovery" and raw_response_id:
                _add_listing_event(
                    session,
                    market_id=market_id,
                    event_type=(
                        "BASELINE_OBSERVED" if initial_baseline else "FIRST_SEEN_BY_CARRYSCOPE"
                    ),
                    detected_at=retrieved_at,
                    raw_response_id=raw_response_id,
                )
        else:
            latest_event = _latest_listing_event(session, market_id)
            if (
                capture_kind == "discovery"
                and raw_response_id
                and (
                    market.market_status == "NO_LONGER_OBSERVED"
                    or (
                        latest_event is not None and latest_event.event_type == "NO_LONGER_OBSERVED"
                    )
                )
            ):
                _add_listing_event(
                    session,
                    market_id=market_id,
                    event_type="REAPPEARED",
                    detected_at=retrieved_at,
                    raw_response_id=raw_response_id,
                )
            market.name = listing.name
            market.instrument_type = instrument_type
            market.classification_basis = basis
            market.classification_status = classification_status
            market.market_status = "OBSERVED"
            market.last_seen_at = retrieved_at
        if not include_observations:
            continue
        trading_status = evaluate_trading_status(
            ticker=listing.ticker,
            instrument_type=instrument_type,
            now=retrieved_at,
            quote_updated_at=listing.quotes.updated_at if listing.quotes else None,
            schedules=schedules,
        )
        long_oi = listing.open_interest.long_open_interest
        short_oi = listing.open_interest.short_open_interest
        observation_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"carryscope:variational:{listing.ticker}:{scheduled_at.isoformat()}",
            )
        )
        if session.get(MarketObservation, observation_id) is not None:
            continue
        session.add(
            MarketObservation(
                id=observation_id,
                market_id=market_id,
                raw_response_id=raw_response_id,
                source_timestamp=listing.quotes.updated_at if listing.quotes else None,
                retrieved_at=retrieved_at,
                mark_price=listing.mark_price,
                long_open_interest=long_oi,
                short_open_interest=short_oi,
                aggregate_open_interest=long_oi + short_oi,
                volume_24h=listing.volume_24h,
                raw_funding_rate=listing.funding_rate,
                metrics={
                    "base_spread_bps": str(listing.base_spread_bps)
                    if listing.base_spread_bps is not None
                    else None,
                    "funding_interval_seconds": listing.funding_interval_s,
                    "funding_direction_model": "SINGLE_RATE_AMBIGUOUS",
                    "quotes": listing.quotes.model_dump(mode="json") if listing.quotes else None,
                    **trading_status.as_public_fields(),
                },
                data_quality="PARTIAL",
                calculation_version="variational-market-v2",
            )
        )

        valid_quote_at = _valid_tradable_quote(listing, retrieved_at)
        if (
            capture_kind == "observation"
            and raw_response_id
            and valid_quote_at is not None
            and not _listing_event_exists(session, market_id, "FIRST_VALID_TRADABLE")
        ):
            _add_listing_event(
                session,
                market_id=market_id,
                event_type="FIRST_VALID_TRADABLE",
                detected_at=retrieved_at,
                first_valid_tradable_at=valid_quote_at,
                raw_response_id=raw_response_id,
            )

    if capture_kind != "discovery" or not raw_response_id:
        return
    for market in existing_markets:
        if market.id in current_ids:
            continue
        latest_event = _latest_listing_event(session, market.id)
        if latest_event is not None and latest_event.event_type == "NO_LONGER_OBSERVED":
            # A confirmed removal remains confirmed until a later complete market
            # set actually contains the instrument and writes REAPPEARED.
            market.market_status = "NO_LONGER_OBSERVED"
            continue
        market.market_status = "MISSING_PENDING"
        missed_runs = session.scalar(
            select(func.count())
            .select_from(IngestRun)
            .where(
                IngestRun.job_type == "discovery",
                IngestRun.status.in_(("COMPLETE", "COMPLETE_NO_CHANGE")),
                IngestRun.started_at > market.last_seen_at,
            )
        )
        if int(missed_runs or 0) >= LISTING_MISSING_CONFIRMATIONS and (
            latest_event is None or latest_event.event_type != "NO_LONGER_OBSERVED"
        ):
            market.market_status = "NO_LONGER_OBSERVED"
            _add_listing_event(
                session,
                market_id=market.id,
                event_type="NO_LONGER_OBSERVED",
                detected_at=retrieved_at,
                raw_response_id=raw_response_id,
            )


def backfill_listing_events(settings: Settings) -> dict[str, Any]:
    """Seed truthful monitor milestones from retained raw and normalized evidence."""
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True, poolclass=NullPool)
    baseline_created = 0
    tradable_created = 0
    try:
        with Session(engine) as session:
            if engine.dialect.name == "postgresql":
                acquired = session.execute(
                    text("SELECT pg_try_advisory_xact_lock(hashtext(:lock_name))"),
                    {"lock_name": "carryscope:listing-backfill"},
                ).scalar_one()
                if not acquired:
                    return {"status": "LOCKED_BY_ANOTHER_RUN"}

            markets = list(
                session.scalars(
                    select(MarketRegistry)
                    .where(MarketRegistry.platform == "Variational")
                    .order_by(MarketRegistry.first_seen_at, MarketRegistry.id)
                )
            )
            discovery_raws = list(
                session.scalars(
                    select(RawApiResponse)
                    .where(
                        RawApiResponse.platform == "Variational",
                        RawApiResponse.endpoint_label == "market-discovery",
                    )
                    .order_by(RawApiResponse.retrieved_at)
                )
            )
            first_raw_by_market: dict[str, str] = {}
            for raw in discovery_raws:
                listings = raw.payload.get("listings", []) if isinstance(raw.payload, dict) else []
                for item in listings:
                    if not isinstance(item, dict) or not item.get("ticker"):
                        continue
                    first_raw_by_market.setdefault(f"variational:{item['ticker']}", raw.id)

            observations = list(
                session.scalars(
                    select(MarketObservation).order_by(
                        MarketObservation.retrieved_at, MarketObservation.id
                    )
                )
            )
            first_observation_by_market: dict[str, MarketObservation] = {}
            first_valid_by_market: dict[str, MarketObservation] = {}
            for observation in observations:
                first_observation_by_market.setdefault(observation.market_id, observation)
                if observation.market_id in first_valid_by_market:
                    continue
                metrics = observation.metrics if isinstance(observation.metrics, dict) else {}
                quotes = metrics.get("quotes")
                if (
                    observation.mark_price is None
                    or observation.source_timestamp is None
                    or not isinstance(quotes, dict)
                    or not any(
                        isinstance(quotes.get(level), dict)
                        for level in ("base", "size_1k", "size_100k", "size_1m")
                    )
                ):
                    continue
                source_at = observation.source_timestamp
                retrieved_at = observation.retrieved_at
                if source_at.tzinfo is None:
                    source_at = source_at.replace(tzinfo=UTC)
                if retrieved_at.tzinfo is None:
                    retrieved_at = retrieved_at.replace(tzinfo=UTC)
                age_seconds = (retrieved_at - source_at).total_seconds()
                if 0 <= age_seconds <= 600:
                    first_valid_by_market[observation.market_id] = observation

            for market in markets:
                has_initial = any(
                    _listing_event_exists(session, market.id, event_type)
                    for event_type in ("BASELINE_OBSERVED", "FIRST_SEEN_BY_CARRYSCOPE")
                )
                if not has_initial:
                    fallback = first_observation_by_market.get(market.id)
                    raw_response_id = first_raw_by_market.get(market.id) or (
                        fallback.raw_response_id if fallback is not None else None
                    )
                    if raw_response_id and _add_listing_event(
                        session,
                        market_id=market.id,
                        event_type="BASELINE_OBSERVED",
                        detected_at=market.first_seen_at,
                        raw_response_id=raw_response_id,
                    ):
                        baseline_created += 1

                candidate_observation = first_valid_by_market.get(market.id)
                if (
                    candidate_observation is not None
                    and candidate_observation.source_timestamp is not None
                    and not _listing_event_exists(session, market.id, "FIRST_VALID_TRADABLE")
                    and _add_listing_event(
                        session,
                        market_id=market.id,
                        event_type="FIRST_VALID_TRADABLE",
                        detected_at=candidate_observation.retrieved_at,
                        first_valid_tradable_at=candidate_observation.source_timestamp,
                        raw_response_id=candidate_observation.raw_response_id,
                    )
                ):
                    tradable_created += 1
            session.commit()
            return {
                "status": "COMPLETE",
                "calculation_version": LISTING_MONITOR_VERSION,
                "markets_scanned": len(markets),
                "baseline_events_created": baseline_created,
                "first_valid_tradable_events_created": tradable_created,
            }
    finally:
        engine.dispose()
