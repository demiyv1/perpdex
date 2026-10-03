"""Official trailing-24h protocol volume sampled after each UTC boundary."""

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

import httpx
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from .config import Settings
from .models import ProtocolVolumeDailySnapshot
from .variational_snapshot import read_variational_market_snapshot

METHOD = "protocol-volume-utc-boundary-v1"
HYPERLIQUID_SOURCE = (
    "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint"
)
ASTER_SOURCE = "https://github.com/asterdex/api-docs"
LIGHTER_SOURCE = "https://github.com/elliottech/lighter-python"
VARIATIONAL_SOURCE = "https://docs.variational.io/technical-documentation/api"
VARIATIONAL_DAILY_SNAPSHOT_FRESH_SECONDS = 180


@dataclass(frozen=True)
class VolumeObservation:
    platform: str
    volume_24h_usd: Decimal
    source: str
    evidence: dict[str, Any]


def _decimal(value: object, *, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"invalid {field}") from error
    if not result.is_finite() or result < 0:
        raise ValueError(f"invalid {field}")
    return result


def _json(response: httpx.Response) -> Any:
    response.raise_for_status()
    return json.loads(response.content, parse_float=Decimal, parse_int=Decimal)


def _sum_field(rows: object, field: str) -> Decimal:
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("unexpected volume rows")
    with localcontext() as context:
        context.prec = 80
        return sum((_decimal(row.get(field), field=field) for row in rows), Decimal(0))


def fetch_hyperliquid_volume(
    client: httpx.Client, settings: Settings
) -> VolumeObservation:
    if not settings.hyperliquid_info_url:
        raise ValueError("HYPERLIQUID_INFO_URL is required")
    totals: dict[str, str] = {}
    with localcontext() as context:
        context.prec = 80
        total = Decimal(0)
        for request_type in ("metaAndAssetCtxs", "spotMetaAndAssetCtxs"):
            payload = _json(
                client.post(settings.hyperliquid_info_url, json={"type": request_type})
            )
            if not isinstance(payload, list) or len(payload) != 2:
                raise ValueError(f"unexpected Hyperliquid {request_type} response")
            contexts = payload[1]
            subtotal = _sum_field(contexts, "dayNtlVlm")
            totals[request_type] = str(subtotal)
            total += subtotal
    return VolumeObservation(
        platform="hyperliquid",
        volume_24h_usd=total,
        source=HYPERLIQUID_SOURCE,
        evidence={
            "endpoint": settings.hyperliquid_info_url,
            "requests": ["metaAndAssetCtxs", "spotMetaAndAssetCtxs"],
            "subtotals": totals,
            "window": "TRAILING_24H_SAMPLED_AFTER_UTC_BOUNDARY",
            "methodology_version": METHOD,
        },
    )


def fetch_aster_volume(client: httpx.Client, settings: Settings) -> VolumeObservation:
    endpoints = {
        "futures": f"{settings.aster_futures_api_base.rstrip('/')}/ticker/24hr",
        "spot": f"{settings.aster_spot_api_base.rstrip('/')}/ticker/24hr",
    }
    subtotals: dict[str, str] = {}
    with localcontext() as context:
        context.prec = 80
        total = Decimal(0)
        for market_type, endpoint in endpoints.items():
            subtotal = _sum_field(_json(client.get(endpoint)), "quoteVolume")
            subtotals[market_type] = str(subtotal)
            total += subtotal
    return VolumeObservation(
        platform="aster",
        volume_24h_usd=total,
        source=ASTER_SOURCE,
        evidence={
            "endpoints": endpoints,
            "subtotals": subtotals,
            "quote_assets": ["USDT"],
            "window": "TRAILING_24H_SAMPLED_AFTER_UTC_BOUNDARY",
            "methodology_version": METHOD,
        },
    )


def fetch_lighter_volume(client: httpx.Client, settings: Settings) -> VolumeObservation:
    endpoint = f"{settings.lighter_api_base.rstrip('/')}/exchangeStats"
    payload = _json(client.get(endpoint))
    if not isinstance(payload, dict) or payload.get("code") != 200:
        raise ValueError("unexpected Lighter exchangeStats response")
    return VolumeObservation(
        platform="lighter",
        volume_24h_usd=_decimal(payload.get("daily_usd_volume"), field="daily_usd_volume"),
        source=LIGHTER_SOURCE,
        evidence={
            "endpoint": endpoint,
            # json.loads(parse_int=Decimal) preserves numeric precision, but
            # evidence must remain JSON-serializable for PostgreSQL JSONB.
            "reported_markets": int(_decimal(payload.get("total"), field="total")),
            "window": "TRAILING_24H_SAMPLED_AFTER_UTC_BOUNDARY",
            "methodology_version": METHOD,
        },
    )


def fetch_variational_volume(
    _client: httpx.Client, settings: Settings
) -> VolumeObservation:
    snapshot = read_variational_market_snapshot(
        settings,
        database_url=settings.database_ingest_url,
        # The daily value-capture job runs near a minute-snapshot boundary.
        # Keep this separate from the 60-second entry-execution gate so a
        # harmless systemd scheduling race cannot discard the UTC-day sample.
        fresh_seconds=max(
            settings.variational_cache_seconds,
            VARIATIONAL_DAILY_SNAPSHOT_FRESH_SECONDS,
        ),
    )
    if snapshot.cache_status != "FRESH":
        raise ValueError("Variational canonical snapshot is stale")
    return variational_volume_from_payload(
        snapshot.payload,
        content_hash=snapshot.content_hash,
        retrieved_at=snapshot.retrieved_at,
    )


def variational_volume_from_payload(
    payload: object,
    *,
    content_hash: str | None = None,
    retrieved_at: datetime | None = None,
) -> VolumeObservation:
    if not isinstance(payload, dict):
        raise ValueError("unexpected Variational metadata response")
    listings = payload.get("listings")
    if not isinstance(listings, list) or not all(isinstance(row, dict) for row in listings):
        raise ValueError("unexpected Variational listings response")
    with localcontext() as context:
        context.prec = 80
        swap_volume = Decimal(0)
        perp_volume = Decimal(0)
        for listing in listings:
            amount = _decimal(listing.get("volume_24h"), field="listings.volume_24h")
            if str(listing.get("name", "")).startswith("Swap on "):
                swap_volume += amount
            else:
                perp_volume += amount
    return VolumeObservation(
        platform="variational",
        volume_24h_usd=_decimal(payload.get("total_volume_24h"), field="total_volume_24h"),
        source=VARIATIONAL_SOURCE,
        evidence={
            "source": "POSTGRES_CANONICAL_SNAPSHOT",
            "snapshot_content_hash": content_hash,
            "snapshot_retrieved_at": retrieved_at.isoformat() if retrieved_at else None,
            "business_subtotals": {
                "perp_volume_24h_usd": str(perp_volume),
                "swap_volume_24h_usd": str(swap_volume),
            },
            "classification_basis": "SWAP_NAME_PREFIX_ELSE_PERP",
            "window": "TRAILING_24H_SAMPLED_AFTER_UTC_BOUNDARY",
            "methodology_version": METHOD,
        },
    )


PROVIDERS: tuple[
    tuple[str, Callable[[httpx.Client, Settings], VolumeObservation]], ...
] = (
    ("hyperliquid", fetch_hyperliquid_volume),
    ("aster", fetch_aster_volume),
    ("lighter", fetch_lighter_volume),
    ("variational", fetch_variational_volume),
)


def collect_protocol_volumes(settings: Settings, day: date) -> dict[str, Any]:
    if not settings.buybacks_enabled or settings.data_mode != "live":
        raise ValueError("protocol volume capture requires live mode and explicit enablement")
    if datetime.combine(day, datetime.min.time(), UTC) + timedelta(days=1, minutes=5) > datetime.now(UTC):
        raise ValueError("closed UTC day required")
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True)
    outcomes: dict[str, Any] = {}
    lock_connection = engine.connect()
    try:
        if engine.dialect.name == "postgresql" and not lock_connection.scalar(
            text("SELECT pg_try_advisory_lock(478392603)")
        ):
            return {"day": day.isoformat(), "platforms": {}, "status": "LOCKED"}
        with httpx.Client(timeout=httpx.Timeout(30, connect=5), trust_env=False) as client:
            for platform, fetch in PROVIDERS:
                captured_at = datetime.now(UTC)
                with Session(engine) as session:
                    existing = session.scalar(
                        select(ProtocolVolumeDailySnapshot).where(
                            ProtocolVolumeDailySnapshot.platform == platform,
                            ProtocolVolumeDailySnapshot.day_utc == day.isoformat(),
                            ProtocolVolumeDailySnapshot.status == "COMPLETE",
                        )
                    )
                if existing is not None:
                    outcomes[platform] = {
                        "status": "COMPLETE",
                        "volume_24h_usd": str(existing.volume_24h_usd),
                        "snapshot_id": existing.id,
                        "reused": True,
                    }
                    continue
                try:
                    observation = fetch(client, settings)
                    snapshot_id = uuid.uuid4().hex
                    row = ProtocolVolumeDailySnapshot(
                        id=snapshot_id,
                        platform=platform,
                        day_utc=day.isoformat(),
                        status="COMPLETE",
                        volume_24h_usd=observation.volume_24h_usd,
                        captured_at=captured_at,
                        source=observation.source,
                        source_evidence=observation.evidence,
                    )
                    with Session(engine) as session, session.begin():
                        session.add(row)
                    outcomes[platform] = {
                        "status": "COMPLETE",
                        "volume_24h_usd": str(observation.volume_24h_usd),
                        "snapshot_id": snapshot_id,
                    }
                except Exception as error:
                    reason = type(error).__name__
                    with Session(engine) as session:
                        prior_failure = session.scalar(
                            select(ProtocolVolumeDailySnapshot).where(
                                ProtocolVolumeDailySnapshot.platform == platform,
                                ProtocolVolumeDailySnapshot.day_utc == day.isoformat(),
                                ProtocolVolumeDailySnapshot.status == "FAILED",
                                ProtocolVolumeDailySnapshot.reason == reason,
                            ).order_by(ProtocolVolumeDailySnapshot.created_at.desc())
                        )
                    if prior_failure is not None:
                        outcomes[platform] = {
                            "status": "FAILED",
                            "reason": reason,
                            "snapshot_id": prior_failure.id,
                            "reused": True,
                        }
                        continue
                    snapshot_id = uuid.uuid4().hex
                    row = ProtocolVolumeDailySnapshot(
                        id=snapshot_id,
                        platform=platform,
                        day_utc=day.isoformat(),
                        status="FAILED",
                        volume_24h_usd=None,
                        captured_at=captured_at,
                        source=dict(PROVIDERS)[platform].__name__,
                        source_evidence={"methodology_version": METHOD},
                        reason=reason,
                    )
                    with Session(engine) as session, session.begin():
                        session.add(row)
                    outcomes[platform] = {
                        "status": "FAILED",
                        "reason": reason,
                        "snapshot_id": snapshot_id,
                    }
    finally:
        if engine.dialect.name == "postgresql":
            lock_connection.execute(text("SELECT pg_advisory_unlock(478392603)"))
        lock_connection.close()
        engine.dispose()
    return {"day": day.isoformat(), "platforms": outcomes}
