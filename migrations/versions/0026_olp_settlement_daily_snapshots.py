"""Add bounded UTC-day OLP settlement activity snapshots."""

from alembic import op

from carryscope.models import OLPSettlementDailySnapshot

revision = "0026_olp_settlement_daily"
down_revision = "0025_olp_search_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    table = OLPSettlementDailySnapshot.__table__
    table.create(bind, checkfirst=True)
    if bind.dialect.name != "postgresql":
        return
    name = table.name
    for role, privileges in (
        ("carryscope_readonly", "SELECT"),
        ("carryscope_backup", "SELECT"),
        ("carryscope_compute", "SELECT, INSERT, DELETE"),
    ):
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') "
            f"THEN REVOKE ALL ON {name} FROM {role}; "
            f"GRANT {privileges} ON {name} TO {role}; END IF; END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
