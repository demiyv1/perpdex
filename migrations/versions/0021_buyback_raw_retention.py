"""Separate permanent buyback ledger fields from 90-day raw provider payloads."""

import hashlib
import json
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import sqlalchemy as sa
from alembic import op

from carryscope.models import BuybackExecutionRawEvidence, BuybackRunRawEvidence

revision = "0021_buyback_raw_retention"
down_revision = "0020_olp_timestamp_indexes"
branch_labels = None
depends_on = None


def _digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def _decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _drop_immutable_triggers() -> None:
    op.execute("DROP TRIGGER IF EXISTS buyback_executions_immutable ON buyback_executions")
    op.execute("DROP TRIGGER IF EXISTS buyback_capture_runs_immutable ON buyback_capture_runs")


def _restore_immutable_triggers() -> None:
    for name in ("buyback_executions", "buyback_capture_runs"):
        op.execute(
            f"CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} "
            "FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation()"
        )


def upgrade() -> None:
    bind = op.get_bind()
    op.add_column("buyback_executions", sa.Column("raw_fill_sha256", sa.String(64)))
    op.add_column("buyback_executions", sa.Column("provider_trade_id", sa.String(255)))
    op.add_column("buyback_executions", sa.Column("provider_hash", sa.String(255)))
    op.add_column("buyback_executions", sa.Column("execution_price", sa.Numeric(78, 36)))
    op.add_column("buyback_executions", sa.Column("fee_quantity", sa.Numeric(78, 36)))
    op.add_column("buyback_executions", sa.Column("fee_asset", sa.String(64)))
    op.alter_column("buyback_executions", "raw_fill", existing_type=sa.JSON(), nullable=True)
    op.add_column("buyback_capture_runs", sa.Column("capture_hash", sa.String(64)))
    op.add_column("buyback_capture_runs", sa.Column("raw_evidence_sha256", sa.String(64)))

    BuybackExecutionRawEvidence.__table__.create(bind, checkfirst=True)
    BuybackRunRawEvidence.__table__.create(bind, checkfirst=True)

    if bind.dialect.name == "postgresql":
        _drop_immutable_triggers()

    execution = sa.table(
        "buyback_executions",
        sa.column("id", sa.String()),
        sa.column("occurred_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("raw_fill", sa.JSON()),
        sa.column("raw_fill_sha256", sa.String()),
        sa.column("provider_trade_id", sa.String()),
        sa.column("provider_hash", sa.String()),
        sa.column("execution_price", sa.Numeric()),
        sa.column("fee_quantity", sa.Numeric()),
        sa.column("fee_asset", sa.String()),
    )
    for row in bind.execute(sa.select(
        execution.c.id,
        execution.c.occurred_at,
        execution.c.created_at,
        execution.c.raw_fill,
    )).mappings():
        raw = row["raw_fill"]
        if not isinstance(raw, dict):
            raise RuntimeError(f"invalid retained buyback raw payload: {row['id']}")
        digest = _digest(raw)
        bind.execute(sa.insert(BuybackExecutionRawEvidence.__table__).values(
            execution_id=row["id"],
            occurred_at=row["occurred_at"],
            raw_fill=raw,
            raw_fill_sha256=digest,
            retain_until=row["created_at"] + timedelta(days=90),
            created_at=row["created_at"],
        ))
        bind.execute(sa.update(execution).where(execution.c.id == row["id"]).values(
            raw_fill=None,
            raw_fill_sha256=digest,
            provider_trade_id=str(raw["tid"]) if raw.get("tid") is not None else None,
            provider_hash=str(raw["hash"]) if raw.get("hash") is not None else None,
            execution_price=_decimal(raw.get("px")),
            fee_quantity=_decimal(raw.get("fee")),
            fee_asset=str(raw["feeToken"]) if raw.get("feeToken") is not None else None,
        ))

    run = sa.table(
        "buyback_capture_runs",
        sa.column("id", sa.String()),
        sa.column("day_utc", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("source_evidence", sa.JSON()),
        sa.column("raw_evidence_sha256", sa.String()),
    )
    for row in bind.execute(sa.select(
        run.c.id,
        run.c.day_utc,
        run.c.created_at,
        run.c.source_evidence,
    )).mappings():
        source = row["source_evidence"]
        if not isinstance(source, dict):
            continue
        clean_source = dict(source)
        raw_evidence: dict[str, Any] = {}
        if "fills" in clean_source:
            raw_evidence["fills"] = clean_source.pop("fills")
        if "preceding_fill" in clean_source:
            preceding_fill = clean_source.pop("preceding_fill")
            raw_evidence["preceding_fill"] = preceding_fill
            if preceding_fill is not None:
                clean_source["preceding_fill_sha256"] = _digest(preceding_fill)
        if not raw_evidence:
            continue
        digest = _digest(raw_evidence)
        bind.execute(sa.insert(BuybackRunRawEvidence.__table__).values(
            run_id=row["id"],
            day_utc=row["day_utc"],
            raw_evidence=raw_evidence,
            raw_evidence_sha256=digest,
            retain_until=row["created_at"] + timedelta(days=90),
            created_at=row["created_at"],
        ))
        bind.execute(sa.update(run).where(run.c.id == row["id"]).values(
            source_evidence=clean_source,
            raw_evidence_sha256=digest,
        ))

    op.create_unique_constraint(
        "uq_buyback_capture_identity",
        "buyback_capture_runs",
        ["platform", "day_utc", "capture_hash"],
    )

    if bind.dialect.name == "postgresql":
        _restore_immutable_triggers()
        for table in ("buyback_execution_raw_evidence", "buyback_run_raw_evidence"):
            for role, privileges in (
                ("carryscope_readonly", "SELECT"),
                ("carryscope_backup", "SELECT"),
                ("carryscope_ingest", "SELECT, INSERT, DELETE"),
            ):
                op.execute(
                    f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') "
                    f"THEN REVOKE ALL ON {table} FROM {role}; "
                    f"GRANT {privileges} ON {table} TO {role}; END IF; END $$;"
                )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
