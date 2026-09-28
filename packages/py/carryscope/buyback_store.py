"""Atomic append-only capture manifests. Public readers never contact a provider."""

import hashlib
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import Engine, create_engine, delete, select, text
from sqlalchemy.orm import Session

from .buyback_hyperliquid import METHOD, BuybackCapture, HyperliquidBuybackProvider
from .buybacks import aggregate_buyback_day
from .config import Settings
from .models import (
    BuybackCaptureRun,
    BuybackExecution,
    BuybackExecutionRawEvidence,
    BuybackRunRawEvidence,
    LighterBuybackDailyCoverage,
    PlatformMetricDailySnapshot,
    ProtocolVaultDailySnapshot,
    ProtocolVolumeDailySnapshot,
)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _decimal_or_none(value: object) -> Decimal | None:
    if value is None:
        return None
    parsed = Decimal(str(value))
    return parsed if parsed.is_finite() else None


def persist_capture_run(
    session: Session,
    *,
    platform: str,
    day: date,
    status: str,
    summary: dict[str, Any],
    source_evidence: dict[str, Any],
    event_ids: list[str],
    raw_evidence: dict[str, Any] | None,
    retention_days: int = 90,
) -> BuybackCaptureRun:
    """Persist one deduplicated manifest and its separately-retained raw payload."""
    raw_sha = _digest(raw_evidence) if raw_evidence is not None else None
    capture_hash = _digest({
        "platform": platform,
        "day_utc": day.isoformat(),
        "status": status,
        "summary": summary,
        "event_ids": event_ids,
        "raw_evidence_sha256": raw_sha,
    })
    prior = session.scalar(select(BuybackCaptureRun).where(
        BuybackCaptureRun.platform == platform,
        BuybackCaptureRun.day_utc == day.isoformat(),
        BuybackCaptureRun.capture_hash == capture_hash,
    ))
    if prior is not None:
        return prior
    run = BuybackCaptureRun(
        id=uuid.uuid4().hex,
        platform=platform,
        day_utc=day.isoformat(),
        status=status,
        summary=summary,
        source_evidence=source_evidence,
        event_ids=event_ids,
        capture_hash=capture_hash,
        raw_evidence_sha256=raw_sha,
    )
    session.add(run)
    session.flush()
    if raw_evidence is not None and raw_sha is not None:
        session.add(BuybackRunRawEvidence(
            run_id=run.id,
            day_utc=day.isoformat(),
            raw_evidence=raw_evidence,
            raw_evidence_sha256=raw_sha,
            retain_until=datetime.now(UTC) + timedelta(days=retention_days),
        ))
    session.flush()
    return run


def persist_capture(
    session: Session,
    capture: BuybackCapture,
    *,
    retention_days: int = 90,
) -> BuybackCaptureRun:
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
            raw_sha = _digest(raw)
            session.add(BuybackExecution(
                id=identity, platform=event.platform,
                execution_key=execution_key, occurred_at=event.occurred_at,
                normalized=normalized,
                raw_fill=None,
                raw_fill_sha256=raw_sha,
                provider_trade_id=str(raw["tid"]) if raw.get("tid") is not None else None,
                provider_hash=str(raw["hash"]) if raw.get("hash") is not None else None,
                execution_price=_decimal_or_none(raw.get("px")),
                fee_quantity=_decimal_or_none(raw.get("fee")),
                fee_asset=str(raw["feeToken"]) if raw.get("feeToken") is not None else None,
            ))
            session.flush()
            session.add(BuybackExecutionRawEvidence(
                execution_id=identity,
                occurred_at=event.occurred_at,
                raw_fill=raw,
                raw_fill_sha256=raw_sha,
                retain_until=datetime.now(UTC) + timedelta(days=retention_days),
            ))
            session.flush()
        elif session.get(BuybackExecutionRawEvidence, identity) is None:
            session.add(BuybackExecutionRawEvidence(
                execution_id=identity,
                occurred_at=event.occurred_at,
                raw_fill=raw,
                raw_fill_sha256=_digest(raw),
                retain_until=datetime.now(UTC) + timedelta(days=retention_days),
            ))
            session.flush()
        ids.append(identity)
    summary = aggregate_buyback_day(
        capture.events, platform="hyperliquid", day_utc=capture.day, coverage=capture.coverage,
    ).model_dump(mode="json")
    summary["warnings"] = capture.warnings
    source_evidence = dict(capture.source_evidence)
    preceding_fill = source_evidence.pop("preceding_fill", None)
    if preceding_fill is not None:
        source_evidence["preceding_fill_sha256"] = _digest(preceding_fill)
    return persist_capture_run(
        session,
        platform="hyperliquid",
        day=capture.day,
        status=capture.coverage,
        summary=summary,
        source_evidence=source_evidence,
        event_ids=ids,
        raw_evidence={"preceding_fill": preceding_fill} if preceding_fill is not None else None,
        retention_days=retention_days,
    )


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
                with httpx.Client(
                    timeout=httpx.Timeout(25, connect=5), trust_env=False
                ) as client:
                    capture = HyperliquidBuybackProvider(
                        client, info_url=settings.hyperliquid_info_url
                    ).capture(day)
                run = persist_capture(
                    session, capture, retention_days=settings.buyback_raw_retention_days
                )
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
            raw_by_id = {row.execution_id: row for row in session.scalars(
                select(BuybackExecutionRawEvidence).where(
                    BuybackExecutionRawEvidence.execution_id.in_(ids)
                )
            )}
            return {
                "run_id": run.id, "day_utc": run.day_utc, "coverage": run.status,
                "captured_at": _stamp(run.created_at),
                "source_evidence": run.source_evidence,
                "items": [self._execution_document(by_id[key], raw_by_id.get(key)) for key in ids],
                "next_offset": offset + limit if offset + limit < len(run.event_ids) else None,
                "total": len(run.event_ids),
            }

    def evidence(self, event_id: str) -> dict[str, Any] | None:
        with Session(self.engine) as session:
            row = session.get(BuybackExecution, event_id)
            if row is None:
                return None
            raw = session.get(BuybackExecutionRawEvidence, event_id)
            return {
                "id": row.id,
                "content_sha256": row.id,
                "raw_fill_sha256": row.raw_fill_sha256,
                "provider_trade_id": row.provider_trade_id,
                "provider_hash": row.provider_hash,
                "provider_hash_status": self._provider_hash_status(row.provider_hash),
                "normalized": row.normalized,
                "raw_fill": raw.raw_fill if raw is not None else None,
                "raw_evidence_status": "AVAILABLE" if raw is not None else "PRUNED",
                "recorded_at": _stamp(row.created_at),
            }

    @staticmethod
    def _provider_hash_status(value: str | None) -> str:
        if value is None:
            return "NOT_PROVIDED"
        normalized = value.lower().removeprefix("0x")
        return "ZERO_HASH_FROM_PROVIDER" if normalized and set(normalized) == {"0"} else "AVAILABLE"

    @classmethod
    def _execution_document(
        cls,
        row: BuybackExecution,
        raw: BuybackExecutionRawEvidence | None,
    ) -> dict[str, Any]:
        return {
            "id": row.id,
            **row.normalized,
            "execution_price": str(row.execution_price) if row.execution_price is not None else None,
            "fee_quantity": str(row.fee_quantity) if row.fee_quantity is not None else None,
            "fee_asset": row.fee_asset,
            "provider_trade_id": row.provider_trade_id,
            "provider_hash": row.provider_hash,
            "provider_hash_status": cls._provider_hash_status(row.provider_hash),
            "raw_fill_sha256": row.raw_fill_sha256,
            "raw_fill": raw.raw_fill if raw is not None else None,
            "raw_evidence_status": "AVAILABLE" if raw is not None else "PRUNED",
        }


def prune_buyback_raw_evidence(
    settings: Settings,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Keep the secondary value-capture workspace inside a bounded local window."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    cutoff_day = now.date() - timedelta(days=settings.value_capture_retention_days)
    cutoff_at = datetime.combine(cutoff_day, datetime.min.time(), UTC)
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True)
    try:
        with Session(engine) as session, session.begin():
            if engine.dialect.name == "postgresql" and not session.scalar(
                text("SELECT pg_try_advisory_xact_lock(478392602)")
            ):
                return {"status": "LOCKED"}
            if engine.dialect.name == "postgresql":
                session.execute(text("SET LOCAL carryscope.value_capture_retention = 'on'"))
            executions = session.execute(delete(BuybackExecutionRawEvidence).where(
                (BuybackExecutionRawEvidence.retain_until <= now)
                | (BuybackExecutionRawEvidence.occurred_at < cutoff_at)
            )).rowcount
            runs = session.execute(delete(BuybackRunRawEvidence).where(
                (BuybackRunRawEvidence.retain_until <= now)
                | (BuybackRunRawEvidence.day_utc < cutoff_day.isoformat())
            )).rowcount
            capture_runs = session.execute(delete(BuybackCaptureRun).where(
                BuybackCaptureRun.day_utc < cutoff_day.isoformat()
            )).rowcount
            normalized_executions = session.execute(delete(BuybackExecution).where(
                BuybackExecution.occurred_at < cutoff_at
            )).rowcount
            volume_snapshots = session.execute(delete(ProtocolVolumeDailySnapshot).where(
                ProtocolVolumeDailySnapshot.day_utc < cutoff_day.isoformat()
            )).rowcount
            vault_snapshots = session.execute(delete(ProtocolVaultDailySnapshot).where(
                ProtocolVaultDailySnapshot.snapshot_date_utc < cutoff_at
            )).rowcount
            platform_snapshots = session.execute(delete(PlatformMetricDailySnapshot).where(
                PlatformMetricDailySnapshot.snapshot_date_utc < cutoff_at
            )).rowcount
            lighter_coverage = session.execute(delete(LighterBuybackDailyCoverage).where(
                LighterBuybackDailyCoverage.day_utc < cutoff_day.isoformat()
            )).rowcount
        return {
            "status": "COMPLETE",
            "raw_retention_days": settings.buyback_raw_retention_days,
            "value_capture_retention_days": settings.value_capture_retention_days,
            "cutoff": _stamp(cutoff_at),
            "execution_raw_deleted": executions,
            "run_raw_deleted": runs,
            "capture_runs_deleted": capture_runs,
            "normalized_executions_deleted": normalized_executions,
            "protocol_volume_snapshots_deleted": volume_snapshots,
            "protocol_vault_snapshots_deleted": vault_snapshots,
            "platform_metric_snapshots_deleted": platform_snapshots,
            "lighter_daily_coverage_deleted": lighter_coverage,
            "rolling_ledger_records_deleted": capture_runs + normalized_executions,
            "offsite_archive_required": False,
        }
    finally:
        engine.dispose()
