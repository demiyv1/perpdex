"""Add immutable daily platform OI and volume snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0009_platform_metrics"
down_revision = "0008_protocol_vault"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("platform_metric_daily_snapshots"):
        op.create_table(
            "platform_metric_daily_snapshots",
            sa.Column("snapshot_date_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("user_open_interest_usd", sa.Numeric(38, 8), nullable=False),
            sa.Column("total_volume_24h_usd", sa.Numeric(38, 8), nullable=False),
            sa.Column("market_count", sa.Integer(), nullable=False),
            sa.Column("source_content_hash", sa.String(128), nullable=False),
            sa.Column("source", sa.String(64), nullable=False),
            sa.Column("data_quality", sa.String(32), nullable=False),
            sa.Column("calculation_version", sa.String(64), nullable=False),
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("snapshot_date_utc", name="uq_platform_metric_snapshot_date"),
        )
        op.create_index(
            "ix_platform_metric_snapshot_date",
            "platform_metric_daily_snapshots",
            ["snapshot_date_utc"],
        )
    if bind.dialect.name == "postgresql":
        # Recover the last 30 UTC-day points from retained raw evidence. For a day with
        # multiple captures, select the response retrieved closest to UTC midnight.
        op.execute(
            """
            WITH ranked AS (
              SELECT raw.*,
                     date_trunc('day', raw.retrieved_at) AS snapshot_date,
                     row_number() OVER (
                       PARTITION BY date_trunc('day', raw.retrieved_at)
                       ORDER BY abs(extract(epoch FROM (
                         raw.retrieved_at - date_trunc('day', raw.retrieved_at)
                       ))), raw.retrieved_at
                     ) AS rank_in_day
              FROM raw_api_responses AS raw
              WHERE raw.endpoint_label = 'daily-snapshot-source'
                AND raw.data_quality = 'PASS'
                AND raw.retrieved_at >= date_trunc('day', now()) - interval '29 days'
            )
            INSERT INTO platform_metric_daily_snapshots (
              id, snapshot_date_utc, retrieved_at, user_open_interest_usd,
              total_volume_24h_usd, market_count, source_content_hash, source,
              data_quality, calculation_version, created_at
            )
            SELECT
              'platform-metric-' || to_char(snapshot_date, 'YYYYMMDD'),
              snapshot_date,
              retrieved_at,
              (
                SELECT sum(
                  (listing->'open_interest'->>'long_open_interest')::numeric +
                  (listing->'open_interest'->>'short_open_interest')::numeric
                )
                FROM jsonb_array_elements(payload::jsonb->'listings') AS listing
              ),
              (payload::jsonb->>'total_volume_24h')::numeric,
              jsonb_array_length(payload::jsonb->'listings'),
              content_hash,
              'VARIATIONAL_METADATA_STATS',
              'PASS',
              'platform-metrics-daily-v1',
              now()
            FROM ranked
            WHERE rank_in_day = 1
            ON CONFLICT (snapshot_date_utc) DO NOTHING
            """
        )
        op.execute(
            "CREATE TRIGGER platform_metric_daily_snapshots_immutable BEFORE UPDATE OR DELETE "
            "ON platform_metric_daily_snapshots FOR EACH ROW "
            "EXECUTE FUNCTION carryscope_reject_mutation()"
        )
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_readonly') THEN "
            "GRANT SELECT ON platform_metric_daily_snapshots TO carryscope_readonly; END IF; "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_ingest') THEN "
            "GRANT SELECT, INSERT ON platform_metric_daily_snapshots TO carryscope_ingest; END IF; "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_backup') THEN "
            "GRANT SELECT ON platform_metric_daily_snapshots TO carryscope_backup; END IF; "
            "END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
