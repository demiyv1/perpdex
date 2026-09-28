"""Allow bounded OLP core-ledger retention through an explicit maintenance guard."""

from alembic import op

revision = "0024_olp_event_retention"
down_revision = "0023_lighter_buyback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        """
        CREATE OR REPLACE FUNCTION carryscope_olp_event_retention_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
          IF current_setting('carryscope.olp_event_retention', true) IS DISTINCT FROM 'on' THEN
            RAISE EXCEPTION 'table % may be deleted only by the OLP retention job', TG_TABLE_NAME;
          END IF;
          RETURN OLD;
        END;
        $$
        """
    )
    for table in ("olp_reconciliation_results", "clearing_events"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
        op.execute(
            f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION carryscope_olp_event_retention_guard()"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
