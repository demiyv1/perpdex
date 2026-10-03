"""Add previous-UTC-day user-source Pool funding totals."""

import sqlalchemy as sa
from alembic import op

revision = "0028_olp_daily_user_deposits"
down_revision = "0027_core_olp_external"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "olp_settlement_daily_snapshots",
        sa.Column("user_deposit_usdc", sa.Numeric(40, 18), nullable=True),
    )
    op.add_column(
        "olp_settlement_daily_snapshots",
        sa.Column("user_deposit_source_addresses", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
