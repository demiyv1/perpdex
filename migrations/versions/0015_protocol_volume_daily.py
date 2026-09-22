"""Append-only official protocol volume observations at the UTC boundary."""

from alembic import op

from carryscope.models import ProtocolVolumeDailySnapshot

revision = "0015_protocol_volume_daily"
down_revision = "0014_buyback_identity_guard"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    table = ProtocolVolumeDailySnapshot.__table__
    table.create(bind, checkfirst=True)
    if bind.dialect.name != "postgresql":
        return
    name = table.name
    op.execute(f"DROP TRIGGER IF EXISTS {name}_immutable ON {name}")
    op.execute(
        f"CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} "
        "FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation()"
    )
    for role, privileges in (
        ("carryscope_readonly", "SELECT"),
        ("carryscope_backup", "SELECT"),
        ("carryscope_ingest", "SELECT, INSERT"),
    ):
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') "
            f"THEN REVOKE ALL ON {name} FROM {role}; "
            f"GRANT {privileges} ON {name} TO {role}; END IF; END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
