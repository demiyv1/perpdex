"""Atomic append-only capture manifests. Public readers never contact a provider."""

import hashlib
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session

from .buyback_hyperliquid import METHOD, BuybackCapture, HyperliquidBuybackProvider
from .buybacks import aggregate_buyback_day
from .config import Settings
from .models import BuybackCaptureRun, BuybackExecution


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def persist_capture(session: Session, capture: BuybackCapture) -> BuybackCaptureRun:
    if len(capture.events) != len(capture.raw_fills):
        raise ValueError("execution evidence count mismatch")
    ids = []
    for event, raw in zip(capture.events, capture.raw_fills, strict=True):
        normalized = event.model_dump(mode="json")
        identity = _digest({"normalized": normalized, "raw_fill": raw})
        execution_key = "/".join(event.identity)
        prior = session.scalar(
            select(BuybackExecution).where(
                BuybackExecution.platform == event.platform,
                BuybackExecution.execution_key == execution_key,
            )
        )
        if prior is not None and prior.id != identity:
            raise ValueError(
                "stored execution conflict requires explicit correction lineage: "
                f"{event.identity}"
            )
        if session.get(BuybackExecution, identity) is None:
            session.add(BuybackExecution(
                id=identity, platform=event.platform,
                execution_key=execution_key, occurred_at=event.occurred_at,
                normalized=normalized, raw_fill=raw,
            ))
            session.flush()
        ids.append(identity)
    summary = aggregate_buyback_day(
        capture.events, platform="hyperliquid", day_utc=capture.day, coverage=capture.coverage,
    ).model_dump(mode="json")
    summary["warnings"] = capture.warnings
    run = BuybackCaptureRun(
        id=uuid.uuid4().hex, platform="hyperliquid", day_utc=capture.day.isoformat(),
        status=capture.coverage, summary=summary, source_evidence=capture.source_evidence,
        event_ids=ids,
    )
    session.add(run)
    session.flush()
    return run


def collect_buybacks(settings: Settings, day: date) -> dict[str, Any]:
    if not settings.buybacks_enabled or settings.data_mode != "live":
        raise ValueError("buybacks require BUYBACKS_ENABLED=true and DATA_MODE=live")
    if not settings.hyperliquid_info_url:
        raise ValueError("HYPERLIQUID_INFO_URL is required")
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True)
    try:
        try:
            with Session(engine) as session, session.begin():
                if engine.dialect.name == "postgresql" and not session.scalar(
                    text("SELECT pg_try_advisory_xact_lock(478392601)")
                ):
                    return {"status": "LOCKED", "day": day.isoformat()}
                with httpx.Client(timeout=httpx.Timeout(25, connect=5)) as client:
                    capture = HyperliquidBuybackProvider(
                        client, info_url=settings.hyperliquid_info_url
                    ).capture(day)
                run = persist_capture(session, capture)
                result = {"status": run.status, "run_id": run.id, "day": run.day_utc,
                          "summary": run.summary, "requests": capture.source_evidence["requests"]}
            return result
        except Exception as error:
            # A separate transaction records failure without replacing the last good day.
            with Session(engine) as session, session.begin():
                session.add(BuybackCaptureRun(
                    id=uuid.uuid4().hex, platform="hyperliquid", day_utc=day.isoformat(),
                    status="FAILED", summary={}, source_evidence={"methodology_version": METHOD},
                    event_ids=[], reason=type(error).__name__,
                ))
            raise
    finally:
        engine.dispose()


def _stamp(value: datetime) -> str:
    return value.replace(tzinfo=UTC).isoformat() if value.tzinfo is None else value.isoformat()


class BuybackReader:
    def __init__(self, engine: Engine):
        self.engine = engine

    def overview(self, days: int, *, today: date | None = None) -> dict[str, Any]:
        today = today or datetime.now(UTC).date()
        first = today - timedelta(days=days)
        with Session(self.engine) as session:
            rows = session.execute(select(
                BuybackCaptureRun.id, BuybackCaptureRun.day_utc, BuybackCaptureRun.status,
                BuybackCaptureRun.summary, BuybackCaptureRun.created_at, BuybackCaptureRun.reason,
            ).where(
                BuybackCaptureRun.platform == "hyperliquid",
                BuybackCaptureRun.day_utc >= first.isoformat(),
                BuybackCaptureRun.day_utc < today.isoformat(),
            ).order_by(BuybackCaptureRun.created_at.desc(), BuybackCaptureRun.id.desc())).all()
        series = []
        for offset in range(days):
            day = (first + timedelta(days=offset)).isoformat()
            attempts = [row for row in rows if row.day_utc == day]
            # A later retry outside the provider's retention window must not erase
            # a previously captured complete day. Keep its timestamp visible.
            good = next((row for row in attempts if row.status == "COMPLETE"), None)
            if good is None:
                good = next((row for row in attempts if row.status != "FAILED"), None)
            last = attempts[0] if attempts else None
            series.append({
                "day_utc": day, "run_id": good.id if good else None,
                "coverage": good.status if good else "UNKNOWN",
                "summary": good.summary if good else None,
                "captured_at": _stamp(good.created_at) if good else None,
                "last_attempt_status": last.status if last else "NOT_COLLECTED",
                "last_attempt_at": _stamp(last.created_at) if last else None,
                "using_previous_capture": bool(good and last and good.id != last.id),
                "reason": last.reason if last else "NOT_COLLECTED",
            })
        return {"platform": "hyperliquid", "series": series, "schedule": "00:10 UTC",
                "methodology_version": METHOD, "enabled": True}

    def events(self, run_id: str, offset: int, limit: int) -> dict[str, Any] | None:
        with Session(self.engine) as session:
            run = session.get(BuybackCaptureRun, run_id)
            if run is None:
                return None
            ids = run.event_ids[offset:offset + limit]
            by_id = {row.id: row for row in session.scalars(
                select(BuybackExecution).where(BuybackExecution.id.in_(ids))
            )}
            return {
                "run_id": run.id, "day_utc": run.day_utc, "coverage": run.status,
                "captured_at": _stamp(run.created_at),
                "source_evidence": run.source_evidence,
                "items": [{"id": key, **by_id[key].normalized, "raw_fill": by_id[key].raw_fill}
                          for key in ids],
                "next_offset": offset + limit if offset + limit < len(run.event_ids) else None,
                "total": len(run.event_ids),
            }

    def evidence(self, event_id: str) -> dict[str, Any] | None:
        with Session(self.engine) as session:
            row = session.get(BuybackExecution, event_id)
            if row is None:
                return None
            return {"id": row.id, "content_sha256": row.id, "normalized": row.normalized,
                    "raw_fill": row.raw_fill, "recorded_at": _stamp(row.created_at)}
