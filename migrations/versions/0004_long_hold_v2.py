"""Add the event-sourced long-hold experiment V2 foundation."""

import sqlalchemy as sa
from alembic import op

revision = "0004_long_hold_v2"
down_revision = "0003_long_hold_experiment"
branch_labels = None
depends_on = None


def _column_names(inspector: sa.Inspector, table: str) -> set[str]:
    return {str(column["name"]) for column in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    cohort_columns = _column_names(inspector, "simulation_cohorts")
    if "status_reason" not in cohort_columns:
        op.add_column("simulation_cohorts", sa.Column("status_reason", sa.String(128)))
    if "calculation_version" not in cohort_columns:
        op.add_column("simulation_cohorts", sa.Column("calculation_version", sa.String(64)))

    leg_columns = _column_names(inspector, "cohort_legs")
    leg_additions = {
        "source_market_id": sa.String(255),
        "settlement_currency": sa.String(16),
        "contract_multiplier": sa.Numeric(38, 18),
        "entry_reference_price": sa.Numeric(38, 18),
    }
    for name, kind in leg_additions.items():
        if name not in leg_columns:
            op.add_column("cohort_legs", sa.Column(name, kind))

    event_columns = _column_names(inspector, "simulation_cost_events")
    if "supersedes_event_id" not in event_columns:
        op.add_column(
            "simulation_cost_events",
            sa.Column(
                "supersedes_event_id",
                sa.String(64),
                sa.ForeignKey("simulation_cost_events.id"),
            ),
        )

    inspector = sa.inspect(bind)
    for constraint in inspector.get_unique_constraints("simulation_cost_events"):
        columns = tuple(constraint.get("column_names") or ())
        if columns == ("venue", "source_event_identity", "calculation_version"):
            name = constraint.get("name")
            if name:
                op.drop_constraint(str(name), "simulation_cost_events", type_="unique")
    if not any(
        set(constraint.get("column_names") or ())
        == {"leg_id", "source_event_identity", "calculation_version"}
        for constraint in sa.inspect(bind).get_unique_constraints("simulation_cost_events")
    ):
        op.create_unique_constraint(
            "uq_simulation_cost_event_leg_source_version",
            "simulation_cost_events",
            ["leg_id", "source_event_identity", "calculation_version"],
        )

    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE simulation_cost_events DROP CONSTRAINT IF EXISTS "
            "ck_simulation_cost_event_type"
        )
        op.create_check_constraint(
            "ck_simulation_cost_event_type",
            "simulation_cost_events",
            "event_type IN ('ENTRY_SLIPPAGE','TRADING_FEE','FUNDING_PAYMENT',"
            "'DIVIDEND_CASH_ADJUSTMENT','DATA_GAP','CORRECTION')",
        )

    if not inspector.has_table("experiment_job_runs"):
        op.create_table(
            "experiment_job_runs",
            sa.Column("job_type", sa.String(64), nullable=False),
            sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("rows_written", sa.Integer(), nullable=False),
            sa.Column("reason", sa.String(128)),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("job_type", "scheduled_at"),
            sa.CheckConstraint(
                "status IN ('COMPLETE','BLOCKED','PARTIAL','FAILED')",
                name="ck_experiment_job_run_status",
            ),
        )

    if not inspector.has_table("experiment_source_captures"):
        op.create_table(
            "experiment_source_captures",
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("source_kind", sa.String(64), nullable=False),
            sa.Column("source_key", sa.String(255), nullable=False),
            sa.Column("source_timestamp", sa.DateTime(timezone=True)),
            sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("content_hash", sa.String(128), nullable=False),
            sa.Column("schema_fingerprint", sa.String(128)),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("error_reason", sa.String(128)),
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "provider",
                "source_kind",
                "source_key",
                "retrieved_at",
                name="uq_experiment_source_capture_time",
            ),
            sa.CheckConstraint(
                "status IN ('PASS','FAIL','PARTIAL','NOT_TESTED')",
                name="ck_experiment_source_capture_status",
            ),
        )
        op.create_index(
            "ix_experiment_source_capture_latest",
            "experiment_source_captures",
            ["provider", "source_kind", "source_key", "retrieved_at"],
        )

    if not inspector.has_table("experiment_readiness_snapshots"):
        op.create_table(
            "experiment_readiness_snapshots",
            sa.Column(
                "canonical_asset_id",
                sa.String(64),
                sa.ForeignKey("canonical_assets.id"),
                nullable=False,
            ),
            sa.Column("variational_ticker", sa.String(128), nullable=False),
            sa.Column("tradexyz_market", sa.String(255)),
            sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(64), nullable=False),
            sa.Column("reason", sa.String(128)),
            sa.Column("gates", sa.JSON(), nullable=False),
            sa.Column("evidence", sa.JSON(), nullable=False),
            sa.Column("calculation_version", sa.String(64), nullable=False),
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "canonical_asset_id",
                "observed_at",
                "calculation_version",
                name="uq_experiment_readiness_asset_time_version",
            ),
        )
        op.create_index(
            "ix_experiment_readiness_latest",
            "experiment_readiness_snapshots",
            ["canonical_asset_id", "observed_at"],
        )

    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("simulation_cohorts")}
    if "uq_long_hold_production_asset" not in indexes:
        op.create_index(
            "uq_long_hold_production_asset",
            "simulation_cohorts",
            ["canonical_asset_id"],
            unique=True,
            postgresql_where=sa.text(
                "cohort_type = 'LONG_HOLD_SWAP_EXPERIMENT' AND run_class = 'PRODUCTION'"
            ),
            sqlite_where=sa.text(
                "cohort_type = 'LONG_HOLD_SWAP_EXPERIMENT' AND run_class = 'PRODUCTION'"
            ),
        )

    if bind.dialect.name == "postgresql":
        for table_name in (
            "experiment_job_runs",
            "experiment_source_captures",
            "experiment_readiness_snapshots",
            "cohort_daily_states",
        ):
            op.execute(f"DROP TRIGGER IF EXISTS {table_name}_immutable ON {table_name}")
            op.execute(
                f"CREATE TRIGGER {table_name}_immutable BEFORE UPDATE OR DELETE ON {table_name} "
                "FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation()"
            )
        op.execute(
            """
            DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_readonly') THEN
                GRANT SELECT ON experiment_job_runs, experiment_source_captures,
                  experiment_readiness_snapshots TO carryscope_readonly;
              END IF;
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_compute') THEN
                GRANT SELECT, INSERT ON experiment_job_runs, experiment_source_captures,
                  experiment_readiness_snapshots TO carryscope_compute;
              END IF;
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='carryscope_backup') THEN
                GRANT SELECT ON experiment_job_runs, experiment_source_captures,
                  experiment_readiness_snapshots TO carryscope_backup;
              END IF;
            END $$;
            """
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
