"""Add immutable daily protocol vault balance snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0008_protocol_vault"
down_revision = "0007_listing_events_append_only"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("protocol_vault_daily_snapshots"):
        op.create_table(
            "protocol_vault_daily_snapshots",
            sa.Column("snapshot_date_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("balance_usdc", sa.Numeric(38, 6), nullable=False),
            sa.Column("source_block_number", sa.BigInteger(), nullable=False),
            sa.Column("wallet_address", sa.String(42), nullable=False),
            sa.Column("token_contract", sa.String(42), nullable=False),
            sa.Column("chain", sa.String(32), nullable=False),
            sa.Column("source", sa.String(64), nullable=False),
            sa.Column("data_quality", sa.String(32), nullable=False),
            sa.Column("calculation_version", sa.String(64), nullable=False),
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("snapshot_date_utc", name="uq_protocol_vault_snapshot_date"),
        )
        op.create_index(
            "ix_protocol_vault_snapshot_date",
            "protocol_vault_daily_snapshots",
            ["snapshot_date_utc"],
        )
    if bind.dialect.name == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS protocol_vault_daily_snapshots_immutable "
            "ON protocol_vault_daily_snapshots"
        )
        op.execute(
            "CREATE TRIGGER protocol_vault_daily_snapshots_immutable BEFORE UPDATE OR DELETE "
            "ON protocol_vault_daily_snapshots FOR EACH ROW "
            "EXECUTE FUNCTION carryscope_reject_mutation()"
        )
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_readonly') THEN "
            "GRANT SELECT ON protocol_vault_daily_snapshots TO carryscope_readonly; END IF; "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_ingest') THEN "
            "GRANT SELECT, INSERT ON protocol_vault_daily_snapshots TO carryscope_ingest; END IF; "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_backup') THEN "
            "GRANT SELECT ON protocol_vault_daily_snapshots TO carryscope_backup; END IF; "
            "END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
