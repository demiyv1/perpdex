"""Add indexes used by incremental OLP reconciliation."""

from alembic import op


revision = "0018_olp_reconciliation_indexes"
down_revision = "0017_olp_archive_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_clearing_event_type_block_log "
        "ON clearing_events (event_type, block_number, log_index)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_olp_reconciliation_version_event "
        "ON olp_reconciliation_results (calculation_version, clearing_event_id)"
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
