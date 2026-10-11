"""Bounded retention for the public OLP core-ledger event window."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.orm import Session

from .config import Settings
from .models import (
    ClearingEvent,
    CoreOLPExternalFlow,
    OLPReconciliationResult,
    OLPUserDepositEvent,
)

CORE_EVENT_TYPES = ("pool_created", "olp_to_pool_transfer")
RETENTION_LOCK = 478392606


def _sqlite_prune(
    engine: Any,
    retain_rows: int,
    external_retain_rows: int,
    user_deposit_retention_days: int,
) -> dict[str, int | str]:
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
        reconciliations = 0
        events = 0
        if expired_ids:
            reconciliations = session.execute(
                delete(OLPReconciliationResult).where(
                    OLPReconciliationResult.clearing_event_id.in_(expired_ids)
                )
            ).rowcount
            events = session.execute(
                delete(ClearingEvent).where(ClearingEvent.id.in_(expired_ids))
            ).rowcount

        external_before = int(
            session.scalar(select(func.count()).select_from(CoreOLPExternalFlow)) or 0
        )
        expired_external_ids = list(
            session.scalars(
                select(CoreOLPExternalFlow.id)
                .order_by(
                    CoreOLPExternalFlow.block_number.desc(),
                    CoreOLPExternalFlow.log_index.desc(),
                    CoreOLPExternalFlow.id.desc(),
                )
                .offset(external_retain_rows)
            )
        )
        external_deleted = 0
        if expired_external_ids:
            external_deleted = session.execute(
                delete(CoreOLPExternalFlow).where(CoreOLPExternalFlow.id.in_(expired_external_ids))
            ).rowcount
        user_deposit_cutoff = datetime.now(UTC) - timedelta(days=user_deposit_retention_days)
        user_deposits_before = int(
            session.scalar(select(func.count()).select_from(OLPUserDepositEvent)) or 0
        )
        user_deposits_deleted = int(
            session.execute(
                delete(OLPUserDepositEvent).where(
                    OLPUserDepositEvent.block_timestamp < user_deposit_cutoff
                )
            ).rowcount
            or 0
        )
        session.commit()
        event_deleted_count = int(events or 0)
        external_deleted_count = int(external_deleted or 0)
        return {
            "status": "PRUNED"
            if event_deleted_count or external_deleted_count or user_deposits_deleted
            else "NOOP",
            "retention_rows": retain_rows,
            "rows_before": total_before,
            "events_deleted": event_deleted_count,
            "reconciliations_deleted": int(reconciliations or 0),
            "rows_after": total_before - event_deleted_count,
            "external_flow_retention_rows": external_retain_rows,
            "external_flows_before": external_before,
            "external_flows_deleted": external_deleted_count,
            "external_flows_after": external_before - external_deleted_count,
            "user_deposit_retention_days": user_deposit_retention_days,
            "user_deposits_before": user_deposits_before,
            "user_deposits_deleted": user_deposits_deleted,
            "user_deposits_after": user_deposits_before - user_deposits_deleted,
        }


def prune_olp_core_events(
    settings: Settings,
    *,
    retain_rows: int | None = None,
    external_retain_rows: int | None = None,
    user_deposit_retention_days: int | None = None,
) -> dict[str, int | str]:
    """Bound the public core ledger and compact Core OLP external-flow evidence."""

    limit = retain_rows if retain_rows is not None else settings.olp_core_event_retention_rows
    external_limit = (
        external_retain_rows
        if external_retain_rows is not None
        else settings.olp_external_flow_retention_rows
    )
    deposit_days = (
        user_deposit_retention_days
        if user_deposit_retention_days is not None
        else settings.olp_user_deposit_retention_days
    )
    if limit < 1 or external_limit < 1 or deposit_days < 1:
        raise ValueError("retention row limits must be positive")
    engine = create_engine(settings.database_migrator_url)
    try:
        if engine.dialect.name != "postgresql":
            return _sqlite_prune(engine, limit, external_limit, deposit_days)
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
                    "external_flow_retention_rows": external_limit,
                    "external_flows_before": 0,
                    "external_flows_deleted": 0,
                    "external_flows_after": 0,
                    "user_deposit_retention_days": deposit_days,
                    "user_deposits_before": 0,
                    "user_deposits_deleted": 0,
                    "user_deposits_after": 0,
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
            external_row = connection.execute(
                text(
                    """
                    WITH expired AS MATERIALIZED (
                        SELECT id
                        FROM core_olp_external_flows
                        ORDER BY block_number DESC, log_index DESC, id DESC
                        OFFSET :retain_rows
                    ),
                    before_count AS (
                        SELECT count(*)::bigint AS value
                        FROM core_olp_external_flows
                    ),
                    deleted_flows AS (
                        DELETE FROM core_olp_external_flows
                        WHERE id IN (SELECT id FROM expired)
                        RETURNING id
                    )
                    SELECT
                        (SELECT value FROM before_count) AS rows_before,
                        (SELECT count(*) FROM deleted_flows) AS rows_deleted
                    """
                ),
                {"retain_rows": external_limit},
            ).one()
            external_before = int(external_row.rows_before)
            external_deleted = int(external_row.rows_deleted)
            deposit_row = connection.execute(
                text(
                    """
                    WITH before_count AS (
                        SELECT count(*)::bigint AS value
                        FROM olp_user_deposit_events
                    ),
                    deleted_events AS (
                        DELETE FROM olp_user_deposit_events
                        WHERE block_timestamp < :cutoff
                        RETURNING id
                    )
                    SELECT
                        (SELECT value FROM before_count) AS rows_before,
                        (SELECT count(*) FROM deleted_events) AS rows_deleted
                    """
                ),
                {"cutoff": datetime.now(UTC) - timedelta(days=deposit_days)},
            ).one()
            deposit_before = int(deposit_row.rows_before)
            deposit_deleted = int(deposit_row.rows_deleted)
            return {
                "status": "PRUNED" if deleted or external_deleted or deposit_deleted else "NOOP",
                "retention_rows": limit,
                "rows_before": before,
                "events_deleted": deleted,
                "reconciliations_deleted": int(row.reconciliations_deleted),
                "rows_after": before - deleted,
                "external_flow_retention_rows": external_limit,
                "external_flows_before": external_before,
                "external_flows_deleted": external_deleted,
                "external_flows_after": external_before - external_deleted,
                "user_deposit_retention_days": deposit_days,
                "user_deposits_before": deposit_before,
                "user_deposits_deleted": deposit_deleted,
                "user_deposits_after": deposit_before - deposit_deleted,
            }
    finally:
        engine.dispose()
