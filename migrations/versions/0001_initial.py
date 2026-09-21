"""Create CarryScope append-only research schema."""

from alembic import op

from carryscope.models import Base

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        """
        CREATE OR REPLACE FUNCTION carryscope_reject_mutation()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'immutable table % does not allow %', TG_TABLE_NAME, TG_OP;
        END;
        $$;
        """
    )
    for table_name in ("raw_api_responses", "cost_checkpoints", "cohort_final_results"):
        op.execute(
            f"""
            CREATE TRIGGER {table_name}_immutable
            BEFORE UPDATE OR DELETE ON {table_name}
            FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation();
            """
        )

    op.execute(
        """
        CREATE VIEW carryscope_public_assets_v1 WITH (security_barrier=true) AS
        SELECT a.id, a.symbol, a.name, a.asset_class, a.created_at,
               m.status AS mapping_status, m.confidence, m.mapping_version
        FROM canonical_assets a
        LEFT JOIN LATERAL (
          SELECT status, confidence, mapping_version
          FROM asset_mappings
          WHERE canonical_asset_id = a.id
          ORDER BY created_at DESC
          LIMIT 1
        ) m ON true;

        CREATE VIEW carryscope_public_markets_v1 WITH (security_barrier=true) AS
        SELECT id, canonical_asset_id, platform, source_market_id, symbol, name,
               instrument_type, classification_basis, classification_status,
               market_status, first_seen_at, last_seen_at
        FROM market_registry;

        CREATE VIEW carryscope_public_observations_v1 WITH (security_barrier=true) AS
        SELECT id, market_id, source_timestamp, retrieved_at, mark_price,
               long_open_interest, short_open_interest, aggregate_open_interest,
               volume_24h, raw_funding_rate, metrics, data_quality, calculation_version
        FROM market_observations;

        CREATE VIEW carryscope_public_cohorts_v1 WITH (security_barrier=true) AS
        SELECT c.id, c.canonical_asset_id, c.cohort_type, c.run_class,
               c.start_date_utc, c.scheduled_entry_at, c.actual_entry_at,
               c.scheduled_end_at, c.status, c.data_confidence,
               e.eligible_for_comparison, e.reasons AS ineligibility_reasons,
               e.evaluation_version
        FROM simulation_cohorts c
        LEFT JOIN LATERAL (
          SELECT eligible_for_comparison, reasons, evaluation_version
          FROM cohort_eligibility
          WHERE cohort_id = c.id
          ORDER BY created_at DESC
          LIMIT 1
        ) e ON true;

        CREATE VIEW carryscope_public_evidence_v1 WITH (security_barrier=true) AS
        SELECT e.id, l.cohort_id, e.leg_id, e.evidence_kind, e.source_timestamp,
               e.reference_mark, e.vwap, e.filled_quantity, e.filled_notional,
               e.execution_cost_usd, e.liquidity_status, e.consumed_levels
        FROM execution_evidence e
        JOIN cohort_legs l ON l.id = e.leg_id;
        """
    )

    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'carryscope_readonly') THEN
            GRANT SELECT ON canonical_assets, market_registry, asset_mappings,
              market_observations, listing_events, simulation_cohorts,
              cohort_eligibility, cohort_legs, execution_evidence,
              scheduled_opportunities, ingest_runs, alerts TO carryscope_readonly;
            GRANT SELECT ON carryscope_public_assets_v1, carryscope_public_markets_v1,
              carryscope_public_observations_v1, carryscope_public_cohorts_v1,
              carryscope_public_evidence_v1 TO carryscope_readonly;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'carryscope_backup') THEN
            GRANT SELECT ON ALL TABLES IN SCHEMA public TO carryscope_backup;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'carryscope_ingest') THEN
            GRANT SELECT, INSERT ON ingest_runs, raw_api_responses, source_schema_versions,
              schema_change_events, market_registry, market_observations, snapshot_runs,
              daily_snapshots, funding_events, listing_events, alerts TO carryscope_ingest;
            GRANT SELECT, INSERT ON canonical_assets TO carryscope_ingest;
            GRANT UPDATE ON market_registry TO carryscope_ingest;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'carryscope_compute') THEN
            GRANT SELECT ON ALL TABLES IN SCHEMA public TO carryscope_compute;
            GRANT INSERT, UPDATE ON calculation_runs, scheduled_opportunities,
              simulation_cohorts, cohort_legs, execution_evidence, cohort_daily_states,
              cohort_eligibility, alerts, asset_mappings, asset_mapping_audits,
              funding_schema_registry, funding_transform_rules TO carryscope_compute;
            GRANT INSERT ON cost_checkpoints, cohort_final_results, validation_results
              TO carryscope_compute;
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError(
        "Destructive downgrade is disabled; restore a backup or apply forward repair"
    )
