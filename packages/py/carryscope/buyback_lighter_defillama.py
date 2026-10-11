"""Daily, bounded Lighter buyback snapshot from DefiLlama Holders Revenue."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from .buyback_store import persist_capture_run
from .config import Settings
from .models import BuybackCaptureRun

ENDPOINT = "https://api.llama.fi/summary/fees/lighter-perps?dataType=dailyHoldersRevenue"
SOURCE_PAGE = "https://defillama.com/protocol/lighter-perps"
ADAPTER_SOURCE = (
    "https://github.com/DefiLlama/dimension-adapters/blob/master/fees/lighterv2/index.ts"
)
METHOD = "lighter-defillama-daily-holders-revenue-v1"
METRIC = "dailyHoldersRevenue"
LOCK = 478392605
MAX_HISTORY_POINTS = 180
MIN_TIMESTAMP = int(datetime(2020, 1, 1, tzinfo=UTC).timestamp())


def _amount(value: object, field: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"invalid {field}")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"invalid {field}") from error
    if not parsed.is_finite() or parsed < 0:
        raise ValueError(f"invalid {field}")
    return str(parsed)


def _timestamp_seconds(value: object, now: datetime) -> int:
    if isinstance(value, bool):
        raise ValueError("invalid totalDataChart timestamp")
    try:
        parsed = int(str(value))
    except (TypeError, ValueError) as error:
        raise ValueError("invalid totalDataChart timestamp") from error
    if str(parsed) != str(value):
        raise ValueError("invalid totalDataChart timestamp")
    if parsed >= 1_000_000_000_000:
        if parsed % 1000:
            raise ValueError("invalid millisecond totalDataChart timestamp")
        parsed //= 1000
    maximum = int((now + timedelta(days=1)).timestamp())
    if parsed < MIN_TIMESTAMP or parsed > maximum:
        raise ValueError("totalDataChart timestamp outside accepted range")
    return parsed


def normalize_payload(payload: object, *, now: datetime | None = None) -> dict[str, Any]:
    """Validate and compact one upstream response without retaining the raw body."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    if not isinstance(payload, dict):
        raise ValueError("invalid DefiLlama response")
    if payload.get("name") != "Lighter Perps" or payload.get("slug") != "lighter-perps":
        raise ValueError("unexpected DefiLlama protocol identity")

    latest_fetch_ok = payload.get("latestFetchIsOk")
    if latest_fetch_ok is False:
        raise ValueError("DefiLlama latest fetch is not healthy")
    if latest_fetch_ok is not None and not isinstance(latest_fetch_ok, bool):
        raise ValueError("invalid latestFetchIsOk")

    chart = payload.get("totalDataChart")
    if not isinstance(chart, list) or not chart:
        raise ValueError("missing totalDataChart")
    normalized_chart: list[dict[str, str]] = []
    previous_timestamp: int | None = None
    for point in chart:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("invalid totalDataChart point")
        timestamp = _timestamp_seconds(point[0], now)
        if previous_timestamp is not None and timestamp <= previous_timestamp:
            raise ValueError("totalDataChart dates are not strictly increasing")
        previous_timestamp = timestamp
        amount = _amount(point[1], "totalDataChart amount")
        if amount is None:
            raise ValueError("missing totalDataChart amount")
        normalized_chart.append(
            {
                "day": datetime.fromtimestamp(timestamp, UTC).date().isoformat(),
                "amount_usd": amount,
            }
        )

    retained_chart = normalized_chart[-MAX_HISTORY_POINTS:]
    source_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "source": "DEFILLAMA_DAILY_HOLDERS_REVENUE",
        "metric": METRIC,
        "name": "Lighter Perps",
        "slug": "lighter-perps",
        "latest_fetch_is_ok": latest_fetch_ok,
        "total_24h_usd": _amount(payload.get("total24h"), "total24h"),
        "total_7d_usd": _amount(payload.get("total7d"), "total7d"),
        "total_30d_usd": _amount(payload.get("total30d"), "total30d"),
        "total_all_time_usd": _amount(payload.get("totalAllTime"), "totalAllTime"),
        "daily_chart": retained_chart,
        "history_points_retained": len(retained_chart),
        "history_points_source": len(normalized_chart),
        "history_first_day": normalized_chart[0]["day"],
        "source_latest_day": normalized_chart[-1]["day"],
        "source_timestamp_unit": "UNIX_SECONDS_UTC",
        "source_content_sha256": source_hash,
    }


def fetch_snapshot(client: httpx.Client, *, now: datetime | None = None) -> dict[str, Any]:
    response = client.get(ENDPOINT, headers={"Accept": "application/json"})
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as error:
        raise ValueError("invalid DefiLlama JSON") from error
    snapshot = normalize_payload(payload, now=now)
    snapshot["safe_response_metadata"] = {
        key: response.headers.get(key)
        for key in ("date", "last-modified", "content-type")
        if response.headers.get(key)
    }
    return snapshot


def _latest_good_snapshot(session: Session) -> BuybackCaptureRun | None:
    rows = session.scalars(
        select(BuybackCaptureRun)
        .where(
            BuybackCaptureRun.platform == "lighter",
            BuybackCaptureRun.status == "COMPLETE",
        )
        .order_by(BuybackCaptureRun.created_at.desc(), BuybackCaptureRun.id.desc())
        .limit(32)
    )
    return next(
        (
            row
            for row in rows
            if (row.summary or {}).get("source") == "DEFILLAMA_DAILY_HOLDERS_REVENUE"
        ),
        None,
    )


def collect_lighter_defillama(
    settings: Settings,
    requested_day: date,
    *,
    now: datetime | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Fetch at most twice, then atomically append one compact daily snapshot."""
    if not settings.buybacks_enabled or settings.data_mode != "live":
        raise ValueError("Lighter buybacks require live mode and explicit enablement")
    now = (now or datetime.now(UTC)).astimezone(UTC)
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True)
    try:
        result: dict[str, Any] | None = None
        deferred_error: Exception | None = None
        with Session(engine) as session, session.begin():
            if engine.dialect.name == "postgresql" and not session.scalar(
                text(f"SELECT pg_try_advisory_xact_lock({LOCK})")
            ):
                return {"status": "LOCKED", "day": requested_day.isoformat()}

            start = datetime.combine(now.date(), datetime.min.time(), UTC)
            end = start + timedelta(days=1)
            attempts_today = session.scalars(
                select(BuybackCaptureRun)
                .where(
                    BuybackCaptureRun.platform == "lighter",
                    BuybackCaptureRun.created_at >= start,
                    BuybackCaptureRun.created_at < end,
                )
                .order_by(BuybackCaptureRun.created_at.desc())
            )
            prior_attempt = next(
                (
                    row
                    for row in attempts_today
                    if (row.source_evidence or {}).get("methodology_version") == METHOD
                ),
                None,
            )
            if prior_attempt is not None:
                return {
                    "status": "ALREADY_ATTEMPTED",
                    "run_id": prior_attempt.id,
                    "day": prior_attempt.day_utc,
                    "previous_status": prior_attempt.status,
                    "requests": 0,
                }

            snapshot: dict[str, Any] | None = None
            requests = 0
            with httpx.Client(
                timeout=httpx.Timeout(8.0, connect=5.0),
                follow_redirects=False,
                trust_env=False,
                transport=transport,
            ) as client:
                for attempt in range(2):
                    requests += 1
                    try:
                        snapshot = fetch_snapshot(client, now=now)
                        deferred_error = None
                        break
                    except Exception as error:
                        deferred_error = error
                        if attempt == 0:
                            sleep(1.0)

            if snapshot is None:
                session.add(
                    BuybackCaptureRun(
                        id=uuid.uuid4().hex,
                        platform="lighter",
                        day_utc=requested_day.isoformat(),
                        status="FAILED",
                        summary={},
                        source_evidence={
                            "source": ENDPOINT,
                            "metric": METRIC,
                            "methodology_version": METHOD,
                            "requests": requests,
                        },
                        event_ids=[],
                        reason=(
                            type(deferred_error).__name__
                            if deferred_error is not None
                            else "UnknownError"
                        ),
                    )
                )
            else:
                source_day = date.fromisoformat(snapshot["source_latest_day"])
                previous = _latest_good_snapshot(session)
                if previous is not None:
                    previous_day = date.fromisoformat(previous.summary["source_latest_day"])
                    if source_day < previous_day:
                        deferred_error = ValueError("DefiLlama source date regressed")
                if deferred_error is not None:
                    session.add(
                        BuybackCaptureRun(
                            id=uuid.uuid4().hex,
                            platform="lighter",
                            day_utc=requested_day.isoformat(),
                            status="FAILED",
                            summary={},
                            source_evidence={
                                "source": ENDPOINT,
                                "metric": METRIC,
                                "methodology_version": METHOD,
                                "requests": requests,
                            },
                            event_ids=[],
                            reason=type(deferred_error).__name__,
                        )
                    )
                else:
                    response_metadata = snapshot.pop("safe_response_metadata", {})
                    run = persist_capture_run(
                        session,
                        platform="lighter",
                        day=source_day,
                        status="COMPLETE",
                        summary=snapshot,
                        source_evidence={
                            "source": ENDPOINT,
                            "source_page": SOURCE_PAGE,
                            "adapter_source": ADAPTER_SOURCE,
                            "metric": METRIC,
                            "confirmation_basis": "LIT_TREASURY_MARKET_BUYBACK_USD",
                            "burn_status": "NOT_MEASURED",
                            "methodology_version": METHOD,
                            "fetched_at": now.isoformat(),
                            "requests": requests,
                            "safe_response_metadata": response_metadata,
                        },
                        event_ids=[],
                        raw_evidence=None,
                        retention_days=settings.buyback_raw_retention_days,
                    )
                    result = {
                        "status": run.status,
                        "run_id": run.id,
                        "day": run.day_utc,
                        "requests": requests,
                        "summary": run.summary,
                    }
        if deferred_error is not None:
            raise deferred_error
        if result is None:
            raise RuntimeError("DefiLlama collection failed")
        return result
    finally:
        engine.dispose()
