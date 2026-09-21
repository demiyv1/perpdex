"""Add long-hold Swap experiment accounts and immutable cost ledger."""

import sqlalchemy as sa
from alembic import op

revision = "0003_long_hold_experiment"
down_revision = "0002_swap_schedule_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("cohort_legs")}
    additions = {
        "initial_cash_usd": sa.Numeric(38, 8),
        "initial_margin_usd": sa.Numeric(38, 8),
        "actual_leverage": sa.Numeric(18, 8),
        "configured_leverage_limit": sa.Numeric(18, 8),
        "opened_at": sa.DateTime(timezone=True),
        "entry_mark": sa.Numeric(38, 18),
        "entry_vwap": sa.Numeric(38, 18),
        "execution_evidence_status": sa.String(48),
    }
    for name, kind in additions.items():
        if name not in columns:
            op.add_column("cohort_legs", sa.Column(name, kind, nullable=True))

    if not inspector.has_table("simulation_cost_events"):
        op.create_table(
            "simulation_cost_events",
            sa.Column("leg_id", sa.String(64), sa.ForeignKey("cohort_legs.id"), nullable=False),
            sa.Column("venue", sa.String(32), nullable=False),
            sa.Column("side", sa.String(16), nullable=False),
            sa.Column("event_type", sa.String(32), nullable=False),
            sa.Column("source_event_identity", sa.String(255), nullable=False),
            sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=False),
            sa.Column("period_start", sa.DateTime(timezone=True)),
            sa.Column("period_end", sa.DateTime(timezone=True)),
            sa.Column("raw_rate", sa.Numeric(38, 18)),
            sa.Column("period_seconds", sa.Integer()),
            sa.Column("position_quantity", sa.Numeric(38, 18)),
            sa.Column("reference_price", sa.Numeric(38, 18)),
            sa.Column("notional_usd", sa.Numeric(38, 8)),
            sa.Column("signed_cashflow_usd", sa.Numeric(38, 8)),
            sa.Column("cost_usd", sa.Numeric(38, 8)),
            sa.Column("calculation_version", sa.String(64), nullable=False),
            sa.Column("raw_response_id", sa.String(64), sa.ForeignKey("raw_api_responses.id")),
            sa.Column("evidence", sa.JSON(), nullable=False),
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "event_type IN ('ENTRY_SLIPPAGE','TRADING_FEE','FUNDING_PAYMENT','DATA_GAP','CORRECTION')",
                name="ck_simulation_cost_event_type",
            ),
            sa.UniqueConstraint("venue", "source_event_identity", "calculation_version"),
        )
        op.create_index(
            "ix_simulation_cost_event_leg_time",
            "simulation_cost_events",
            ["leg_id", "event_timestamp"],
        )
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE simulation_cohorts DROP CONSTRAINT IF EXISTS ck_cohort_type")
        op.create_check_constraint(
            "ck_cohort_type",
            "simulation_cohorts",
            "cohort_type IN ('LISTING_COHORT','ROLLING_30D','LONG_HOLD_SWAP_EXPERIMENT')",
        )
        op.execute(
            "CREATE TRIGGER simulation_cost_events_immutable BEFORE UPDATE OR DELETE ON simulation_cost_events FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation()"
        )
        op.execute(
            "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_readonly') THEN GRANT SELECT ON simulation_cost_events TO carryscope_readonly; END IF; IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_compute') THEN GRANT SELECT, INSERT ON simulation_cost_events TO carryscope_compute; END IF; IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_backup') THEN GRANT SELECT ON simulation_cost_events TO carryscope_backup; END IF; END $$;"
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
