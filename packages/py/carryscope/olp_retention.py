"""Bounded retention for the public OLP core-ledger event window."""

from __future__ import annotations

from typing import Any

from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.orm import Session

from .config import Settings
from .models import ClearingEvent, OLPReconciliationResult

CORE_EVENT_TYPES = ("pool_created", "olp_to_pool_transfer")
RETENTION_LOCK = 478392606


def _sqlite_prune(engine: Any, retain_rows: int) -> dict[str, int | str]:
    with Session(engine) as session:
        total_before = int(
            session.scalar(
                select(func.count())
                .select_from(ClearingEvent)
                .where(ClearingEvent.event_type.in_(CORE_EVENT_TYPES))
            )
            or 0
        )
        expired_ids = list(
            session.scalars(
                select(ClearingEvent.id)
                .where(ClearingEvent.event_type.in_(CORE_EVENT_TYPES))
                .order_by(
                    ClearingEvent.block_number.desc(),
                    ClearingEvent.log_index.desc(),
                    ClearingEvent.id.desc(),
                )
                .offset(retain_rows)
            )
        )
        if not expired_ids:
            return {
                "status": "NOOP",
                "retention_rows": retain_rows,
                "rows_before": total_before,
                "events_deleted": 0,
                "reconciliations_deleted": 0,
                "rows_after": total_before,
            }
        reconciliations = session.execute(
            delete(OLPReconciliationResult).where(
                OLPReconciliationResult.clearing_event_id.in_(expired_ids)
            )
        ).rowcount
        events = session.execute(
            delete(ClearingEvent).where(ClearingEvent.id.in_(expired_ids))
        ).rowcount
        session.commit()
        return {
            "status": "PRUNED",
            "retention_rows": retain_rows,
            "rows_before": total_before,
            "events_deleted": int(events or 0),
            "reconciliations_deleted": int(reconciliations or 0),
            "rows_after": total_before - int(events or 0),
        }


def prune_olp_core_events(
    settings: Settings,
    *,
    retain_rows: int | None = None,
) -> dict[str, int | str]:
    """Keep only the newest bounded core-ledger rows and their reconciliation evidence."""

    limit = retain_rows if retain_rows is not None else settings.olp_core_event_retention_rows
    if limit < 1:
        raise ValueError("retain_rows must be positive")
    engine = create_engine(settings.database_migrator_url)
    try:
        if engine.dialect.name != "postgresql":
            return _sqlite_prune(engine, limit)
        with engine.begin() as connection:
            locked = bool(
                connection.scalar(
                    text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                    {"lock_id": RETENTION_LOCK},
                )
            )
            if not locked:
                return {
                    "status": "LOCKED",
                    "retention_rows": limit,
                    "rows_before": 0,
                    "events_deleted": 0,
                    "reconciliations_deleted": 0,
                    "rows_after": 0,
                }
            connection.execute(text("SET LOCAL carryscope.olp_event_retention = 'on'"))
            row = connection.execute(
                text(
                    """
                    WITH expired AS MATERIALIZED (
                        SELECT id
                        FROM clearing_events
                        WHERE event_type IN ('pool_created', 'olp_to_pool_transfer')
                        ORDER BY block_number DESC, log_index DESC, id DESC
                        OFFSET :retain_rows
                    ),
                    before_count AS (
                        SELECT count(*)::bigint AS value
                        FROM clearing_events
                        WHERE event_type IN ('pool_created', 'olp_to_pool_transfer')
                    ),
                    deleted_reconciliations AS (
                        DELETE FROM olp_reconciliation_results
                        WHERE clearing_event_id IN (SELECT id FROM expired)
                        RETURNING id
                    ),
                    deleted_events AS (
                        DELETE FROM clearing_events
                        WHERE id IN (SELECT id FROM expired)
                          AND (SELECT count(*) FROM deleted_reconciliations) >= 0
                        RETURNING id
                    )
                    SELECT
                        (SELECT value FROM before_count) AS rows_before,
                        (SELECT count(*) FROM deleted_events) AS events_deleted,
                        (SELECT count(*) FROM deleted_reconciliations) AS reconciliations_deleted
                    """
                ),
                {"retain_rows": limit},
            ).one()
            before = int(row.rows_before)
            deleted = int(row.events_deleted)
            return {
                "status": "PRUNED" if deleted else "NOOP",
                "retention_rows": limit,
                "rows_before": before,
                "events_deleted": deleted,
                "reconciliations_deleted": int(row.reconciliations_deleted),
                "rows_after": before - deleted,
            }
    finally:
        engine.dispose()
