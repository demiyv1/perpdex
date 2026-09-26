"""Add direct block indexes for OLP timestamp integrity work."""

from alembic import op

revision = "0020_olp_timestamp_indexes"
down_revision = "0019_olp_tvl_scope_v4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_clearing_event_block_number",
        "clearing_events",
        ["block_number"],
    )
    op.create_index(
        "ix_erc20_flow_block_number",
        "erc20_flows",
        ["block_number"],
    )
    op.create_index(
        "ix_settlement_pool_party_first_seen_block",
        "settlement_pool_parties",
        ["first_seen_block"],
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
