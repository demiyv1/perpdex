from sqlalchemy import create_engine, inspect

from carryscope.models import Base


def test_schema_can_be_created_from_empty_database() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    tables = set(inspect(engine).get_table_names())
    assert {
        "raw_api_responses",
        "market_observations",
        "funding_events",
        "simulation_cohorts",
        "cost_checkpoints",
        "cohort_final_results",
        "execution_evidence",
        "experiment_job_runs",
        "experiment_source_captures",
        "experiment_readiness_snapshots",
        "validation_results",
        "wallet_registry",
        "address_labels",
        "settlement_pools",
        "settlement_pool_parties",
        "olp_indexer_checkpoints",
        "olp_snapshot_runs",
        "pool_current_balances",
        "pool_balance_snapshots",
        "wallet_balance_snapshots",
        "clearing_events",
        "erc20_flows",
        "olp_reconciliation_results",
        "variational_stats_current",
        "variational_stats_snapshots",
        "variational_listing_current",
        "variational_listing_snapshots",
        "olp_metric_snapshots",
        "olp_settlement_daily_snapshots",
        "olp_anomalies",
    } <= tables
    engine.dispose()
