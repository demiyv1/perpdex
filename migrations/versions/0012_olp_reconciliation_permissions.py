"""Tighten OLP reconciliation result table privileges."""

from alembic import op

revision = "0012_olp_recon_permissions"
down_revision = "0011_olp_reconciliation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_compute') "
            "THEN REVOKE INSERT, UPDATE, DELETE ON olp_reconciliation_results "
            "FROM carryscope_compute; END IF; "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_ingest') "
            "THEN REVOKE UPDATE, DELETE ON olp_reconciliation_results "
            "FROM carryscope_ingest; END IF; "
            "END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
