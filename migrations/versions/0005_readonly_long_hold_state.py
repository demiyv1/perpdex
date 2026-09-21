"""Grant the public API role read access to long-hold state rows.

Revision ID: 0005_readonly_long_hold_state
Revises: 0004_long_hold_v2
"""

from alembic import op

revision = "0005_readonly_long_hold_state"
down_revision = "0004_long_hold_v2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        """
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_readonly') THEN
            GRANT SELECT ON cohort_daily_states TO carryscope_readonly;
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
