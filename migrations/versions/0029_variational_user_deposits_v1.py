"""Add compact, verified Variational ordinary user-deposit evidence."""

import sqlalchemy as sa
from alembic import op

from carryscope.models import OLPUserDepositEvent

revision = "0029_variational_user_deposits"
down_revision = "0028_olp_daily_user_deposits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    OLPUserDepositEvent.__table__.create(bind, checkfirst=True)
    daily_columns = {
        column["name"] for column in sa.inspect(bind).get_columns("olp_settlement_daily_snapshots")
    }
    for name, column_type in (
        ("user_deposit_event_count", sa.Integer()),
        ("user_deposit_unclassified_usdc", sa.Numeric(40, 18)),
        ("user_deposit_unclassified_source_addresses", sa.Integer()),
        ("user_deposit_coverage", sa.String(64)),
    ):
        if name not in daily_columns:
            op.add_column(
                "olp_settlement_daily_snapshots",
                sa.Column(name, column_type, nullable=True),
            )
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        "DROP TRIGGER IF EXISTS olp_user_deposit_events_immutable ON olp_user_deposit_events"
    )
    op.execute(
        "CREATE TRIGGER olp_user_deposit_events_immutable "
        "BEFORE UPDATE OR DELETE ON olp_user_deposit_events "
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
            f"THEN REVOKE ALL ON olp_user_deposit_events FROM {role}; "
            f"GRANT {privileges} ON olp_user_deposit_events TO {role}; END IF; END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
