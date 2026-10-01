"""Add compact Core OLP external USDC flow tracking."""

import sqlalchemy as sa
from alembic import op

from carryscope.models import CoreOLPExternalFlow

revision = "0027_core_olp_external"
down_revision = "0026_olp_settlement_daily"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    checkpoint_columns = {
        column["name"] for column in sa.inspect(bind).get_columns("olp_indexer_checkpoints")
    }
    if "coverage_start_block" not in checkpoint_columns:
        op.add_column(
            "olp_indexer_checkpoints",
            sa.Column("coverage_start_block", sa.BigInteger(), nullable=True),
        )
    if "coverage_start_at" not in checkpoint_columns:
        op.add_column(
            "olp_indexer_checkpoints",
            sa.Column("coverage_start_at", sa.DateTime(timezone=True), nullable=True),
        )
    table = CoreOLPExternalFlow.__table__
    table.create(bind, checkfirst=True)
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        "CREATE TRIGGER core_olp_external_flows_immutable "
        "BEFORE UPDATE OR DELETE ON core_olp_external_flows "
        "FOR EACH ROW EXECUTE FUNCTION carryscope_olp_event_retention_guard()"
    )
    for role, privileges in (
        ("carryscope_readonly", "SELECT"),
        ("carryscope_backup", "SELECT"),
        ("carryscope_ingest", "SELECT, INSERT"),
        ("carryscope_compute", "SELECT"),
    ):
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') "
            f"THEN REVOKE ALL ON core_olp_external_flows FROM {role}; "
            f"GRANT {privileges} ON core_olp_external_flows TO {role}; END IF; END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
