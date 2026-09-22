"""Canonical PostgreSQL-backed Variational public market snapshot.

Only the minute snapshot job, or the strict long-hold entry freshness gate, may
refresh the upstream public endpoint. All other consumers read this persisted row.
Swap funding is intentionally outside this module and remains browser-collected.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from .config import Settings
from .models import (
    VariationalListingCurrent,
    VariationalMarketSnapshotCurrent,
    VariationalStatsCurrent,
    VariationalStatsSnapshot,
)
from .providers import (
    ProviderSnapshot,
    ProviderUnavailable,
    VariationalPublicProvider,
    VariationalStats,
)

SNAPSHOT_KEY = "current"
SNAPSHOT_ID = "variational-market-current"
LOCK_KEY = "carryscope:variational:market-snapshot"


def _id(prefix: str, *parts: object) -> str:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode()).hexdigest()[:40]
    return f"{prefix}-{digest}"


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _age_seconds(retrieved_at: datetime, now: datetime) -> float:
    return max(0.0, (_utc(now) - _utc(retrieved_at)).total_seconds())


def _from_row(
    row: VariationalMarketSnapshotCurrent,
    *,
    now: datetime,
    fresh_seconds: int,
    max_stale_seconds: int,
) -> ProviderSnapshot:
    age = _age_seconds(row.retrieved_at, now)
    if age > max_stale_seconds:
        raise ProviderUnavailable("PERSISTED_VARIATIONAL_SNAPSHOT_EXPIRED")
    payload = row.payload
    return ProviderSnapshot(
        payload=payload,
        stats=VariationalStats.model_validate(payload),
        retrieved_at=_utc(row.retrieved_at),
        source_response_at=_utc(row.source_response_at) if row.source_response_at else None,
        response_headers={str(key): str(value) for key, value in row.response_headers.items()},
        content_hash=row.content_hash,
        schema_fingerprint=row.schema_fingerprint,
        cache_status="FRESH" if age <= fresh_seconds else "STALE",
        stale_reason=None if age <= fresh_seconds else "PERSISTED_SNAPSHOT_OLDER_THAN_FRESH_TTL",
        upstream_rate_limit_count=row.upstream_rate_limit_count,
        upstream_request_count=row.upstream_request_count,
    )


def read_variational_market_snapshot(
    settings: Settings,
    *,
    database_url: str | None = None,
    fresh_seconds: int | None = None,
    max_stale_seconds: int | None = None,
    now: datetime | None = None,
) -> ProviderSnapshot:
    """Read the latest validated snapshot without contacting Variational."""

    engine = create_engine(
        database_url or settings.database_url,
        pool_pre_ping=True,
        poolclass=NullPool,
    )
    try:
        with Session(engine) as session:
            row = session.scalar(
                select(VariationalMarketSnapshotCurrent).where(
                    VariationalMarketSnapshotCurrent.singleton_key == SNAPSHOT_KEY
                )
            )
            if row is None:
                raise ProviderUnavailable("PERSISTED_VARIATIONAL_SNAPSHOT_UNAVAILABLE")
            return _from_row(
                row,
                now=now or datetime.now(UTC),
                fresh_seconds=fresh_seconds or settings.variational_cache_seconds,
                max_stale_seconds=max_stale_seconds or settings.variational_stale_max_seconds,
            )
    finally:
        engine.dispose()


def _persist(session: Session, snapshot: ProviderSnapshot) -> None:
    current = session.scalar(
        select(VariationalMarketSnapshotCurrent).where(
            VariationalMarketSnapshotCurrent.singleton_key == SNAPSHOT_KEY
        )
    )
    snapshot_values: dict[str, Any] = {
        "payload": snapshot.payload,
        "source_response_at": snapshot.source_response_at,
        "retrieved_at": snapshot.retrieved_at,
        "response_headers": snapshot.response_headers,
        "content_hash": snapshot.content_hash,
        "schema_fingerprint": snapshot.schema_fingerprint,
        "upstream_rate_limit_count": snapshot.upstream_rate_limit_count,
        "upstream_request_count": snapshot.upstream_request_count,
        "updated_at": snapshot.retrieved_at,
    }
    if current is None:
        session.add(
            VariationalMarketSnapshotCurrent(
                id=SNAPSHOT_ID,
                singleton_key=SNAPSHOT_KEY,
                **snapshot_values,
            )
        )
    else:
        for key, value in snapshot_values.items():
            setattr(current, key, value)

    stats = snapshot.stats
    minute = snapshot.retrieved_at.replace(second=0, microsecond=0)
    loss_size = Decimal(str(stats.loss_refund.get("pool_size") or "0"))
    refunded = Decimal(str(stats.loss_refund.get("refunded_24h") or "0"))
    stats_values: dict[str, Any] = {
        "timestamp": minute,
        "official_tvl": stats.tvl,
        "official_total_oi": stats.open_interest,
        "volume_24h": stats.total_volume_24h,
        "cumulative_volume": stats.cumulative_volume,
        "num_markets": stats.num_markets,
        "loss_refund_pool_size": loss_size,
        "loss_refunded_24h": refunded,
        "content_hash": snapshot.content_hash,
    }
    stats_current = session.scalar(
        select(VariationalStatsCurrent).where(VariationalStatsCurrent.singleton_key == SNAPSHOT_KEY)
    )
    if stats_current is None:
        session.add(
            VariationalStatsCurrent(
                id="variational-stats-current",
                singleton_key=SNAPSHOT_KEY,
                updated_at=snapshot.retrieved_at,
                **stats_values,
            )
        )
    else:
        for key, value in stats_values.items():
            setattr(stats_current, key, value)
        stats_current.updated_at = snapshot.retrieved_at
    if session.scalar(
        select(VariationalStatsSnapshot.id).where(
            VariationalStatsSnapshot.timestamp == minute,
            VariationalStatsSnapshot.content_hash == snapshot.content_hash,
        )
    ) is None:
        session.add(
            VariationalStatsSnapshot(
                id=_id("stats", minute, snapshot.content_hash),
                **stats_values,
            )
        )

    for listing in stats.listings:
        quote_payload: dict[str, Any] = {}
        if listing.quotes:
            for level in ("base", "size_1k", "size_100k", "size_1m"):
                quote = getattr(listing.quotes, level)
                quote_payload[level] = (
                    None if quote is None else {"bid": str(quote.bid), "ask": str(quote.ask)}
                )
        listing_values: dict[str, Any] = {
            "timestamp": minute,
            "ticker": listing.ticker,
            "name": listing.name,
            "mark_price": listing.mark_price,
            "volume_24h": listing.volume_24h,
            "long_oi": listing.open_interest.long_open_interest,
            "short_oi": listing.open_interest.short_open_interest,
            "funding_rate": listing.funding_rate,
            "funding_interval_s": listing.funding_interval_s,
            "base_spread_bps": listing.base_spread_bps,
            "quote_updated_at": listing.quotes.updated_at if listing.quotes else None,
            "quotes": quote_payload,
        }
        row = session.scalar(
            select(VariationalListingCurrent).where(
                VariationalListingCurrent.ticker == listing.ticker
            )
        )
        if row is None:
            session.add(
                VariationalListingCurrent(
                    id=_id("listing-current", listing.ticker),
                    updated_at=snapshot.retrieved_at,
                    **listing_values,
                )
            )
        else:
            for key, value in listing_values.items():
                setattr(row, key, value)
            row.updated_at = snapshot.retrieved_at


def capture_variational_market_snapshot(
    settings: Settings,
    *,
    provider: VariationalPublicProvider | None = None,
    refresh_if_older_than_seconds: int | None = None,
    now: datetime | None = None,
) -> tuple[ProviderSnapshot, bool]:
    """Refresh under one cross-process lock, with a second freshness check."""

    clock_now = now or datetime.now(UTC)
    freshness = (
        settings.variational_cache_seconds
        if refresh_if_older_than_seconds is None
        else refresh_if_older_than_seconds
    )
    engine = create_engine(
        settings.database_ingest_url,
        pool_pre_ping=True,
        poolclass=NullPool,
    )
    try:
        with Session(engine) as session, session.begin():
            if engine.dialect.name == "postgresql":
                session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                    {"key": LOCK_KEY},
                )
            current = session.scalar(
                select(VariationalMarketSnapshotCurrent).where(
                    VariationalMarketSnapshotCurrent.singleton_key == SNAPSHOT_KEY
                )
            )
            if current is not None and _age_seconds(current.retrieved_at, clock_now) < freshness:
                return (
                    _from_row(
                        current,
                        now=clock_now,
                        fresh_seconds=settings.variational_cache_seconds,
                        max_stale_seconds=settings.variational_stale_max_seconds,
                    ),
                    False,
                )
            snapshot = (provider or VariationalPublicProvider(settings)).snapshot(force=True)
            _persist(session, snapshot)
            return snapshot, True
    finally:
        engine.dispose()


def current_or_refresh_for_entry(
    settings: Settings,
    *,
    provider: VariationalPublicProvider | None = None,
    now: datetime | None = None,
) -> ProviderSnapshot:
    """Return an entry-grade snapshot, refreshing once under the shared lock if stale."""

    snapshot, _ = capture_variational_market_snapshot(
        settings,
        provider=provider,
        refresh_if_older_than_seconds=settings.long_hold_source_time_tolerance_seconds,
        now=now,
    )
    return snapshot
