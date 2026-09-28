"""Add compact Lighter L2 buyback cursor and daily coverage state."""

from alembic import op

from carryscope.models import LighterBuybackCursor, LighterBuybackDailyCoverage

revision = "0023_lighter_buyback"
down_revision = "0022_value_capture_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for table in (LighterBuybackCursor.__table__, LighterBuybackDailyCoverage.__table__):
        table.create(bind, checkfirst=True)
    if bind.dialect.name == "postgresql":
        for table in ("lighter_buyback_cursor", "lighter_buyback_daily_coverage"):
            for role, privileges in (
                ("carryscope_readonly", "SELECT"),
                ("carryscope_backup", "SELECT"),
                ("carryscope_ingest", "SELECT, INSERT, UPDATE, DELETE"),
            ):
                op.execute(
                    f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') "
                    f"THEN REVOKE ALL ON {table} FROM {role}; "
                    f"GRANT {privileges} ON {table} TO {role}; END IF; END $$;"
                )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
