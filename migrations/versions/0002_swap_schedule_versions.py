"""Add immutable official Swap schedule evidence and versions."""

import sqlalchemy as sa
from alembic import op

revision = "0002_swap_schedule_versions"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    checks_created_here = not inspector.has_table("swap_schedule_document_checks")
    versions_created_here = not inspector.has_table("swap_schedule_versions")
    if checks_created_here:
        op.create_table(
            "swap_schedule_document_checks",
            sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("source_url", sa.String(length=512), nullable=False),
            sa.Column("http_status", sa.Integer(), nullable=True),
            sa.Column("content_hash", sa.String(length=128), nullable=True),
            sa.Column("schedule_fingerprint", sa.String(length=128), nullable=True),
            sa.Column("parser_version", sa.String(length=64), nullable=False),
            sa.Column("result", sa.String(length=16), nullable=False),
            sa.Column("response_headers", sa.JSON(), nullable=False),
            sa.Column("error_reason", sa.String(length=128), nullable=True),
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "result IN ('PASS','FAIL','PARTIAL','NOT_TESTED')",
                name="ck_swap_schedule_document_check_result",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("scheduled_at"),
        )
    if versions_created_here:
        op.create_table(
            "swap_schedule_versions",
            sa.Column("api_ticker", sa.String(length=128), nullable=False),
            sa.Column("document_market", sa.String(length=128), nullable=True),
            sa.Column("timezone", sa.String(length=64), nullable=False),
            sa.Column("windows", sa.JSON(), nullable=True),
            sa.Column("display_schedule", sa.String(length=255), nullable=True),
            sa.Column("source_url", sa.String(length=512), nullable=False),
            sa.Column("document_hash", sa.String(length=128), nullable=False),
            sa.Column("document_retrieved_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("parser_version", sa.String(length=64), nullable=False),
            sa.Column("market_set_hash", sa.String(length=128), nullable=False),
            sa.Column("match_basis", sa.String(length=64), nullable=True),
            sa.Column("validation_status", sa.String(length=16), nullable=False),
            sa.Column("failure_reason", sa.String(length=128), nullable=True),
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "validation_status IN ('PASS','FAIL','PARTIAL','NOT_TESTED')",
                name="ck_swap_schedule_version_validation",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("api_ticker", "document_hash", "parser_version", "market_set_hash"),
        )
        op.create_index(
            "ix_swap_schedule_version_latest",
            "swap_schedule_versions",
            ["api_ticker", "document_retrieved_at"],
        )
    if bind.dialect.name != "postgresql":
        return
    for table_name in ("swap_schedule_document_checks", "swap_schedule_versions"):
        op.execute(
            f"""
            CREATE TRIGGER {table_name}_immutable
            BEFORE UPDATE OR DELETE ON {table_name}
            FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation();
            """
        )
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'carryscope_readonly') THEN
            GRANT SELECT ON swap_schedule_document_checks, swap_schedule_versions
              TO carryscope_readonly;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'carryscope_ingest') THEN
            GRANT SELECT, INSERT ON swap_schedule_document_checks, swap_schedule_versions
              TO carryscope_ingest;
            GRANT UPDATE ON alerts TO carryscope_ingest;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'carryscope_backup') THEN
            GRANT SELECT ON swap_schedule_document_checks, swap_schedule_versions
              TO carryscope_backup;
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
