"""Enforce append-only listing discovery evidence on PostgreSQL."""

from alembic import op

revision = "0007_listing_events_append_only"
down_revision = "0006_variational_points_fix"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute(
        """
        DROP TRIGGER IF EXISTS listing_events_immutable ON listing_events;
        CREATE TRIGGER listing_events_immutable
        BEFORE UPDATE OR DELETE ON listing_events
        FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation();
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS listing_events_immutable ON listing_events")
