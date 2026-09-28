import pytest
from pydantic import ValidationError

from carryscope.config import Settings


def test_production_rejects_fixture_mode() -> None:
    with pytest.raises(ValidationError, match="Production launch blocked"):
        Settings(app_env="production", data_mode="fixture")


def test_public_olp_event_window_cannot_exceed_database_retention() -> None:
    with pytest.raises(ValueError, match="PUBLIC_ROWS"):
        Settings(
            olp_core_event_retention_rows=10_000,
            olp_core_event_public_rows=20_000,
        )


def test_staging_can_render_fixture_with_clear_label() -> None:
    settings = Settings(app_env="staging", data_mode="fixture")
    assert settings.data_mode == "fixture"


def test_production_requires_variational_market_schema_evidence() -> None:
    with pytest.raises(ValidationError, match="VARIATIONAL_MARKET_SCHEMA_VERIFIED"):
        Settings(
            app_env="production",
            data_mode="live",
            hyperliquid_info_url="https://example.test/info",
        )


def test_funding_direction_gate_is_independent_from_market_schema() -> None:
    settings = Settings(
        app_env="production",
        data_mode="live",
        variational_market_schema_verified=True,
        variational_funding_direction_verified=False,
        hyperliquid_info_url="https://example.test/info",
    )
    assert settings.variational_funding_direction_verified is False


def test_olp_log_batch_limit_is_configurable_and_bounded() -> None:
    assert Settings().olp_log_max_chunks_per_stream == 12
    assert Settings(olp_log_max_chunks_per_stream=48).olp_log_max_chunks_per_stream == 48
    with pytest.raises(ValidationError):
        Settings(olp_log_max_chunks_per_stream=0)
    with pytest.raises(ValidationError):
        Settings(olp_log_max_chunks_per_stream=97)


def test_olp_backfill_work_limits_are_bounded() -> None:
    settings = Settings(
        olp_backfill_balance_interval_seconds=1800,
        olp_reconcile_max_events_per_run=500,
        olp_rpc_batch_size=100,
        olp_protocol_log_chunk_max=2500,
    )
    assert settings.olp_backfill_balance_interval_seconds == 1800
    assert settings.olp_reconcile_max_events_per_run == 500
    assert settings.olp_rpc_batch_size == 100
    assert settings.olp_protocol_log_chunk_max == 2500
    with pytest.raises(ValidationError):
        Settings(olp_backfill_balance_interval_seconds=299)
    with pytest.raises(ValidationError):
        Settings(olp_reconcile_max_events_per_run=2001)
    with pytest.raises(ValidationError):
        Settings(olp_rpc_batch_size=201)
    with pytest.raises(ValidationError):
        Settings(olp_protocol_log_chunk_max=20_001)


def test_olp_pool_balance_history_defaults_to_aggregate_only() -> None:
    assert Settings().olp_pool_balance_history_enabled is False
    assert Settings(olp_pool_balance_history_enabled=True).olp_pool_balance_history_enabled is True


def test_olp_multicall_retry_limits_are_bounded() -> None:
    settings = Settings(
        olp_multicall_batch_attempts=6,
        olp_multicall_retry_base_seconds=2.5,
        olp_multicall_batch_pause_seconds=0.1,
    )
    assert settings.olp_multicall_batch_attempts == 6
    assert settings.olp_multicall_retry_base_seconds == 2.5
    assert settings.olp_multicall_batch_pause_seconds == 0.1
    with pytest.raises(ValidationError):
        Settings(olp_multicall_batch_attempts=9)
