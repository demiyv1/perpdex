"""Add independently verifiable OLP monitor P0 storage."""

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0010_olp_monitor_p0"
down_revision = "0009_platform_metrics"
branch_labels = None
depends_on = None


def audit_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    ]


def create(name: str, *columns: Any) -> None:
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns, *audit_columns())


def create_index(name: str, table: str, columns: list[str]) -> None:
    existing = {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}
    if name not in existing:
        op.create_index(name, table, columns)


def upgrade() -> None:
    create(
        "wallet_registry",
        sa.Column("address", sa.String(128), nullable=False),
        sa.Column("chain", sa.String(32), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("confidence", sa.String(16), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("chain", "address", name="uq_wallet_registry_chain_address"),
        sa.CheckConstraint(
            "role IN ('core_olp','loss_refund','treasury','hedging_wallet','oracle',"
            "'factory','settlement_pool','counterparty','unknown')",
            name="ck_wallet_registry_role",
        ),
    )
    create(
        "address_labels",
        sa.Column("address", sa.String(128), nullable=False),
        sa.Column("chain", sa.String(32), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("source", sa.String(128), nullable=False),
        sa.Column("confidence", sa.String(16), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.UniqueConstraint("chain", "address", "label", "source", name="uq_address_label"),
    )
    create(
        "settlement_pools",
        sa.Column("pool_address", sa.String(42), nullable=False),
        sa.Column("pool_uuid_decimal", sa.Numeric(39, 0), nullable=False),
        sa.Column("pool_uuid_string", sa.String(36), nullable=False),
        sa.Column("creator_address", sa.String(42), nullable=False),
        sa.Column("created_block", sa.BigInteger(), nullable=False),
        sa.Column("created_tx", sa.String(66), nullable=False),
        sa.Column("block_hash", sa.String(66), nullable=False),
        sa.Column("chain_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("initial_other_addresses", sa.JSON(), nullable=False),
        sa.Column("creation_rfq_uuid_decimal", sa.Numeric(39, 0)),
        sa.Column("creation_rfq_uuid_string", sa.String(36)),
        sa.Column("creation_parent_quote_uuid_decimal", sa.Numeric(39, 0)),
        sa.Column("creation_parent_quote_uuid_string", sa.String(36)),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("pool_address", name="uq_settlement_pool_address"),
        sa.UniqueConstraint("pool_uuid_decimal", name="uq_settlement_pool_uuid"),
    )
    create_index("ix_settlement_pool_created_block", "settlement_pools", ["created_block"])
    create(
        "settlement_pool_parties",
        sa.Column("pool_address", sa.String(42), nullable=False),
        sa.Column("party_address", sa.String(42), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("first_seen_block", sa.BigInteger(), nullable=False),
        sa.Column("first_seen_tx", sa.String(66), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("pool_address", "party_address", name="uq_settlement_pool_party"),
    )
    create_index("ix_settlement_pool_party_pool", "settlement_pool_parties", ["pool_address"])
    create(
        "olp_indexer_checkpoints",
        sa.Column("stream", sa.String(64), nullable=False),
        sa.Column("next_block", sa.BigInteger(), nullable=False),
        sa.Column("last_confirmed_block", sa.BigInteger()),
        sa.Column("last_confirmed_block_hash", sa.String(66)),
        sa.Column("chunk_size", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("parser_version", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error", sa.JSON()),
        sa.UniqueConstraint("stream", name="uq_olp_indexer_stream"),
    )
    create(
        "olp_snapshot_runs",
        sa.Column("snapshot_type", sa.String(32), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("block_number", sa.BigInteger(), nullable=False),
        sa.Column("block_hash", sa.String(66), nullable=False),
        sa.Column("expected_count", sa.Integer(), nullable=False),
        sa.Column("observed_count", sa.Integer(), nullable=False),
        sa.Column("changed_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("total_usdc", sa.Numeric(40, 18)),
        sa.Column("failure_reason", sa.String(128)),
        sa.UniqueConstraint("snapshot_type", "block_number", name="uq_olp_snapshot_run"),
    )
    create_index("ix_olp_snapshot_run_time", "olp_snapshot_runs", ["snapshot_type", "captured_at"])
    create(
        "pool_current_balances",
        sa.Column("pool_address", sa.String(42), nullable=False),
        sa.Column("snapshot_run_id", sa.String(64), sa.ForeignKey("olp_snapshot_runs.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("block_number", sa.BigInteger(), nullable=False),
        sa.Column("amount_raw", sa.Numeric(78, 0), nullable=False),
        sa.Column("usdc_balance", sa.Numeric(40, 18), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("pool_address", name="uq_pool_current_balance"),
    )
    create(
        "pool_balance_snapshots",
        sa.Column("snapshot_run_id", sa.String(64), sa.ForeignKey("olp_snapshot_runs.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("block_number", sa.BigInteger(), nullable=False),
        sa.Column("block_hash", sa.String(66), nullable=False),
        sa.Column("pool_address", sa.String(42), nullable=False),
        sa.Column("amount_raw", sa.Numeric(78, 0), nullable=False),
        sa.Column("usdc_balance", sa.Numeric(40, 18), nullable=False),
        sa.UniqueConstraint("pool_address", "block_number", name="uq_pool_balance_snapshot"),
    )
    create_index("ix_pool_balance_snapshot_time", "pool_balance_snapshots", ["timestamp"])
    create_index("ix_pool_balance_snapshot_pool_time", "pool_balance_snapshots", ["pool_address", "timestamp"])
    create(
        "wallet_balance_snapshots",
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("block_number", sa.BigInteger(), nullable=False),
        sa.Column("block_hash", sa.String(66), nullable=False),
        sa.Column("wallet_address", sa.String(128), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("amount_raw", sa.Numeric(78, 0), nullable=False),
        sa.Column("usdc_balance", sa.Numeric(40, 18), nullable=False),
        sa.UniqueConstraint("wallet_address", "block_number", name="uq_wallet_balance_snapshot"),
    )
    create_index("ix_wallet_balance_snapshot_time", "wallet_balance_snapshots", ["wallet_address", "timestamp"])
    create(
        "clearing_events",
        sa.Column("chain_id", sa.BigInteger(), nullable=False),
        sa.Column("block_number", sa.BigInteger(), nullable=False),
        sa.Column("block_hash", sa.String(66), nullable=False),
        sa.Column("block_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tx_hash", sa.String(66), nullable=False),
        sa.Column("log_index", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(48), nullable=False),
        sa.Column("pool_address", sa.String(42)),
        sa.Column("party_one", sa.String(42)),
        sa.Column("party_two", sa.String(42)),
        sa.Column("party_one_amount_raw", sa.Numeric(78, 0)),
        sa.Column("party_two_amount_raw", sa.Numeric(78, 0)),
        sa.Column("party_one_amount", sa.Numeric(40, 18)),
        sa.Column("party_two_amount", sa.Numeric(40, 18)),
        sa.Column("pool_uuid_decimal", sa.Numeric(39, 0)),
        sa.Column("pool_uuid_string", sa.String(36)),
        sa.Column("rfq_uuid_decimal", sa.Numeric(39, 0)),
        sa.Column("rfq_uuid_string", sa.String(36)),
        sa.Column("parent_quote_uuid_decimal", sa.Numeric(39, 0)),
        sa.Column("parent_quote_uuid_string", sa.String(36)),
        sa.Column("source_address", sa.String(42), nullable=False),
        sa.Column("reconciled", sa.Boolean()),
        sa.Column("reconciliation_difference_raw", sa.Numeric(78, 0)),
        sa.Column("parser_version", sa.String(64), nullable=False),
        sa.Column("raw_json", sa.JSON(), nullable=False),
        sa.UniqueConstraint("chain_id", "tx_hash", "log_index", name="uq_clearing_event_log"),
    )
    create_index("ix_clearing_event_time", "clearing_events", ["event_type", "block_timestamp"])
    create_index("ix_clearing_event_pool_time", "clearing_events", ["pool_address", "block_timestamp"])
    create(
        "erc20_flows",
        sa.Column("chain_id", sa.BigInteger(), nullable=False),
        sa.Column("block_number", sa.BigInteger(), nullable=False),
        sa.Column("block_hash", sa.String(66), nullable=False),
        sa.Column("block_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tx_hash", sa.String(66), nullable=False),
        sa.Column("log_index", sa.Integer(), nullable=False),
        sa.Column("from_address", sa.String(42), nullable=False),
        sa.Column("to_address", sa.String(42), nullable=False),
        sa.Column("amount_raw", sa.Numeric(78, 0), nullable=False),
        sa.Column("amount_usdc", sa.Numeric(40, 18), nullable=False),
        sa.Column("from_role", sa.String(32), nullable=False),
        sa.Column("to_role", sa.String(32), nullable=False),
        sa.UniqueConstraint("chain_id", "tx_hash", "log_index", name="uq_erc20_flow_log"),
    )
    create_index("ix_erc20_flow_time", "erc20_flows", ["block_timestamp"])
    create_index("ix_erc20_flow_addresses", "erc20_flows", ["from_address", "to_address"])

    stats_columns = [
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("official_tvl", sa.Numeric(40, 18), nullable=False),
        sa.Column("official_total_oi", sa.Numeric(40, 18), nullable=False),
        sa.Column("volume_24h", sa.Numeric(40, 18), nullable=False),
        sa.Column("cumulative_volume", sa.Numeric(40, 18), nullable=False),
        sa.Column("num_markets", sa.Integer(), nullable=False),
        sa.Column("loss_refund_pool_size", sa.Numeric(40, 18), nullable=False),
        sa.Column("loss_refunded_24h", sa.Numeric(40, 18), nullable=False),
        sa.Column("content_hash", sa.String(128), nullable=False),
    ]
    create(
        "variational_stats_current",
        *stats_columns,
        sa.Column("singleton_key", sa.String(16), nullable=False, unique=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    create(
        "variational_stats_snapshots",
        *[
            sa.Column(column.name, column.type, nullable=column.nullable)
            for column in stats_columns
        ],
        sa.UniqueConstraint("content_hash", "timestamp", name="uq_variational_stats_snapshot"),
    )
    create_index("ix_variational_stats_snapshot_time", "variational_stats_snapshots", ["timestamp"])

    def listing_columns() -> list[sa.Column]:
        return [
            sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ticker", sa.String(128), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("mark_price", sa.Numeric(40, 18)),
            sa.Column("volume_24h", sa.Numeric(40, 18), nullable=False),
            sa.Column("long_oi", sa.Numeric(40, 18), nullable=False),
            sa.Column("short_oi", sa.Numeric(40, 18), nullable=False),
            sa.Column("funding_rate", sa.Numeric(40, 18)),
            sa.Column("funding_interval_s", sa.BigInteger()),
            sa.Column("base_spread_bps", sa.Numeric(40, 18)),
            sa.Column("quote_updated_at", sa.DateTime(timezone=True)),
            sa.Column("quotes", sa.JSON(), nullable=False),
        ]

    create(
        "variational_listing_current",
        *listing_columns(),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("ticker", name="uq_variational_listing_current"),
    )
    create(
        "variational_listing_snapshots",
        *listing_columns(),
        sa.UniqueConstraint("ticker", "timestamp", name="uq_variational_listing_snapshot"),
    )
    create_index("ix_variational_listing_snapshot_time", "variational_listing_snapshots", ["ticker", "timestamp"])
    create(
        "olp_metric_snapshots",
        sa.Column("metric_key", sa.String(64), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(40, 18)),
        sa.Column("block_number", sa.BigInteger()),
        sa.Column("source_classification", sa.String(32), nullable=False),
        sa.Column("completeness", sa.String(32), nullable=False),
        sa.Column("calculation_version", sa.String(64), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.UniqueConstraint("metric_key", "timestamp", "calculation_version", name="uq_olp_metric"),
    )
    create_index("ix_olp_metric_time", "olp_metric_snapshots", ["metric_key", "timestamp"])
    create(
        "olp_anomalies",
        sa.Column("dedupe_key", sa.String(255), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("entity", sa.String(255), nullable=False),
        sa.Column("expected", sa.Text()),
        sa.Column("actual", sa.Text()),
        sa.Column("tx_hash", sa.String(66)),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("resolved", sa.Boolean(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("dedupe_key", name="uq_olp_anomaly_dedupe"),
    )
    create_index("ix_olp_anomaly_status_time", "olp_anomalies", ["resolved", "timestamp"])

    now = datetime.now(UTC)
    wallet = sa.table(
        "wallet_registry",
        sa.column("id"), sa.column("address"), sa.column("chain"), sa.column("role"),
        sa.column("label"), sa.column("source"), sa.column("confidence"),
        sa.column("created_at"), sa.column("updated_at"),
    )
    rows = [
        ("core-olp", "0x74bbbb0e7f0bad6938509dd4b556a39a4db1f2cd", "arbitrum", "core_olp", "Core OLP Vault", "configuration", "official"),
        ("loss-refund", "0xc47756133753280c37b227c24782984e021c4544", "arbitrum", "loss_refund", "Loss Refund Pool", "configuration", "official"),
        ("treasury", "0x5e91b40467fb8902c46a7b6cb90482363188d645", "arbitrum", "treasury", "Protocol Treasury", "configuration", "official"),
        ("factory", "0x0f820b9afc270d658a9fd7d16b1bdc45b70f074c", "arbitrum", "factory", "Settlement Pool Factory", "configuration", "official"),
        ("oracle", "0x84be56470d45b7f6629a66a219a38681f6ba6172", "arbitrum", "oracle", "Variational Oracle", "configuration", "official"),
        ("identified-evm-hedge", "0x327aea20163f61421d85b8147781b8676763b467", "arbitrum", "hedging_wallet", "Identified Hedging Wallet", "defillama", "medium"),
        ("identified-solana-hedge", "7TqJDVSiterQsyFnJ4cgEFGKMk1TCWCc9Az9UtHcK575", "solana", "hedging_wallet", "Identified Hedging Wallet", "defillama", "medium"),
    ]
    op.bulk_insert(wallet, [{"id": key, "address": address, "chain": chain, "role": role, "label": label, "source": source, "confidence": confidence, "created_at": now, "updated_at": now} for key, address, chain, role, label, source, confidence in rows])
    labels = sa.table(
        "address_labels",
        sa.column("id"), sa.column("address"), sa.column("chain"), sa.column("label"),
        sa.column("category"), sa.column("source"), sa.column("confidence"),
        sa.column("notes"), sa.column("created_at"),
    )
    op.bulk_insert(labels, [{"id": f"label-{key}", "address": address, "chain": chain, "label": label, "category": role, "source": "DefiLlama" if source == "defillama" else "Variational docs / deployment configuration", "confidence": confidence, "notes": "Identified external wallet; not presented as official Variational confirmation." if source == "defillama" else None, "created_at": now} for key, address, chain, role, label, source, confidence in rows])

    if op.get_bind().dialect.name == "postgresql":
        immutable = [
            "pool_balance_snapshots", "wallet_balance_snapshots", "clearing_events",
            "erc20_flows", "variational_stats_snapshots", "variational_listing_snapshots",
            "olp_metric_snapshots",
        ]
        for table in immutable:
            op.execute(f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation()")
        all_tables = [
            "wallet_registry", "address_labels", "settlement_pools", "settlement_pool_parties",
            "olp_indexer_checkpoints", "olp_snapshot_runs", "pool_current_balances",
            "pool_balance_snapshots", "wallet_balance_snapshots", "clearing_events", "erc20_flows",
            "variational_stats_current", "variational_stats_snapshots", "variational_listing_current",
            "variational_listing_snapshots", "olp_metric_snapshots", "olp_anomalies",
        ]
        for table in all_tables:
            op.execute(
                "DO $$ BEGIN "
                f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_readonly') THEN GRANT SELECT ON {table} TO carryscope_readonly; END IF; "
                f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_backup') THEN GRANT SELECT ON {table} TO carryscope_backup; END IF; "
                f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_ingest') THEN GRANT SELECT, INSERT, UPDATE ON {table} TO carryscope_ingest; END IF; "
                f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_compute') THEN GRANT SELECT ON {table} TO carryscope_compute; END IF; "
                "END $$;"
            )
        op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_compute') THEN GRANT INSERT ON olp_metric_snapshots TO carryscope_compute; GRANT SELECT, INSERT, UPDATE ON olp_anomalies TO carryscope_compute; END IF; END $$;")
        for table in immutable:
            op.execute(
                "DO $$ BEGIN "
                f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_ingest') THEN REVOKE UPDATE, DELETE ON {table} FROM carryscope_ingest; END IF; "
                "END $$;"
            )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
