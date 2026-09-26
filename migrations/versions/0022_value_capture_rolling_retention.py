"""Allow the scheduled job to prune secondary protocol data outside its rolling window."""

from alembic import op

revision = "0022_value_capture_retention"
down_revision = "0021_buyback_raw_retention"
branch_labels = None
depends_on = None


TABLES = (
    "buyback_executions",
    "buyback_capture_runs",
    "protocol_volume_daily_snapshots",
    "protocol_vault_daily_snapshots",
    "platform_metric_daily_snapshots",
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        """
        CREATE OR REPLACE FUNCTION carryscope_value_capture_retention_guard()
        RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'append-only table % rejects UPDATE', TG_TABLE_NAME;
          END IF;
          IF current_setting('carryscope.value_capture_retention', true) IS DISTINCT FROM 'on' THEN
            RAISE EXCEPTION 'table % may be deleted only by the retention job', TG_TABLE_NAME;
          END IF;
          RETURN OLD;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_retention_guard ON {table}")
        op.execute(
            f"CREATE TRIGGER {table}_retention_guard BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION carryscope_value_capture_retention_guard()"
        )
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_ingest') THEN "
            f"GRANT DELETE ON {table} TO carryscope_ingest; END IF; "
            "END $$;"
        )

    op.execute("SET LOCAL carryscope.value_capture_retention = 'on'")
    op.execute(
        """
        WITH duplicates AS (
          SELECT id,
                 row_number() OVER (
                   PARTITION BY platform, day_utc
                   ORDER BY captured_at ASC, created_at ASC, id ASC
                 ) AS duplicate_rank
          FROM protocol_volume_daily_snapshots
          WHERE status = 'COMPLETE'
        )
        DELETE FROM protocol_volume_daily_snapshots
        WHERE id IN (SELECT id FROM duplicates WHERE duplicate_rank > 1)
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_protocol_volume_complete_day
        ON protocol_volume_daily_snapshots (platform, day_utc)
        WHERE status = 'COMPLETE'
        """
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
