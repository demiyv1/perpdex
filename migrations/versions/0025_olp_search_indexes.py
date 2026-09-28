"""Add exact-match indexes for public OLP ledger search."""

from alembic import op

revision = "0025_olp_search_indexes"
down_revision = "0024_olp_event_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_settlement_pool_created_tx",
        "settlement_pools",
        ["created_tx"],
    )
    op.create_index(
        "ix_settlement_pool_party_address",
        "settlement_pool_parties",
        ["party_address"],
    )
    op.create_index(
        "ix_settlement_pool_party_first_seen_tx",
        "settlement_pool_parties",
        ["first_seen_tx"],
    )
    op.create_index(
        "ix_clearing_event_tx_hash",
        "clearing_events",
        ["tx_hash"],
    )
    op.create_index(
        "ix_clearing_event_party_one",
        "clearing_events",
        ["party_one"],
    )
    op.create_index(
        "ix_clearing_event_party_two",
        "clearing_events",
        ["party_two"],
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
