"""Add the canonical persisted Variational public-market snapshot."""

import sqlalchemy as sa
from alembic import op

revision = "0016_variational_snapshot"
down_revision = "0015_protocol_volume_daily"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("variational_market_snapshot_current"):
        op.create_table(
            "variational_market_snapshot_current",
            sa.Column("singleton_key", sa.String(16), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("source_response_at", sa.DateTime(timezone=True)),
            sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("response_headers", sa.JSON(), nullable=False),
            sa.Column("content_hash", sa.String(128), nullable=False),
            sa.Column("schema_fingerprint", sa.String(128), nullable=False),
            sa.Column("upstream_rate_limit_count", sa.Integer(), nullable=False),
            sa.Column("upstream_request_count", sa.Integer(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "singleton_key", name="uq_variational_market_snapshot_current"
            ),
        )
    if op.get_bind().dialect.name != "postgresql":
        return
    table = "variational_market_snapshot_current"
    for role, privileges in (
        ("carryscope_readonly", "SELECT"),
        ("carryscope_backup", "SELECT"),
        ("carryscope_compute", "SELECT"),
        ("carryscope_ingest", "SELECT, INSERT, UPDATE"),
    ):
        op.execute(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') "
            f"THEN REVOKE ALL ON {table} FROM {role}; "
            f"GRANT {privileges} ON {table} TO {role}; END IF; END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
