"""Add append-only OLP transfer reconciliation results."""

import sqlalchemy as sa
from alembic import op

revision = "0011_olp_reconciliation"
down_revision = "0010_olp_monitor_p0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("olp_reconciliation_results"):
        op.create_table(
            "olp_reconciliation_results",
            sa.Column("clearing_event_id", sa.String(64), sa.ForeignKey("clearing_events.id"), nullable=False),
            sa.Column("chain_id", sa.BigInteger(), nullable=False),
            sa.Column("tx_hash", sa.String(66), nullable=False),
            sa.Column("log_index", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("reconciliation_path", sa.String(48), nullable=False),
            sa.Column("expected_amount_raw", sa.Numeric(78, 0), nullable=False),
            sa.Column("matched_amount_raw", sa.Numeric(78, 0), nullable=False),
            sa.Column("direct_amount_raw", sa.Numeric(78, 0), nullable=False),
            sa.Column("source_to_oracle_amount_raw", sa.Numeric(78, 0), nullable=False),
            sa.Column("oracle_to_pool_amount_raw", sa.Numeric(78, 0), nullable=False),
            sa.Column("difference_raw", sa.Numeric(78, 0), nullable=False),
            sa.Column("receipt_status", sa.String(16)),
            sa.Column("receipt_to", sa.String(42)),
            sa.Column("calculation_version", sa.String(64), nullable=False),
            sa.Column("evidence", sa.JSON(), nullable=False),
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "clearing_event_id",
                "calculation_version",
                name="uq_olp_reconciliation_event_version",
            ),
            sa.CheckConstraint(
                "status IN ('PASS','FAIL')",
                name="ck_olp_reconciliation_status",
            ),
            sa.CheckConstraint(
                "reconciliation_path IN ('DIRECT','VIA_VARIATIONAL_ORACLE','UNMATCHED')",
                name="ck_olp_reconciliation_path",
            ),
        )
    existing = {
        item["name"]
        for item in sa.inspect(op.get_bind()).get_indexes("olp_reconciliation_results")
    }
    if "ix_olp_reconciliation_tx" not in existing:
        op.create_index(
            "ix_olp_reconciliation_tx",
            "olp_reconciliation_results",
            ["chain_id", "tx_hash", "log_index"],
        )
    if "ix_olp_reconciliation_status" not in existing:
        op.create_index(
            "ix_olp_reconciliation_status",
            "olp_reconciliation_results",
            ["status", "created_at"],
        )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER olp_reconciliation_results_immutable "
            "BEFORE UPDATE OR DELETE ON olp_reconciliation_results "
            "FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation()"
        )
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_readonly') "
            "THEN GRANT SELECT ON olp_reconciliation_results TO carryscope_readonly; END IF; "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_backup') "
            "THEN GRANT SELECT ON olp_reconciliation_results TO carryscope_backup; END IF; "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_ingest') "
            "THEN GRANT SELECT, INSERT ON olp_reconciliation_results TO carryscope_ingest; END IF; "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_compute') "
            "THEN GRANT SELECT ON olp_reconciliation_results TO carryscope_compute; END IF; "
            "END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
