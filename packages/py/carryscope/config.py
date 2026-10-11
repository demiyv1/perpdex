from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_env: Literal["local", "ci", "staging", "production"] = "local"
    data_mode: Literal["fixture", "live"] = "fixture"
    carryscope_domain: str = "localhost"
    database_url: str = "sqlite+pysqlite:///:memory:"
    database_migrator_url: str = "sqlite+pysqlite:///:memory:"
    database_ingest_url: str = "sqlite+pysqlite:///:memory:"
    database_compute_url: str = "sqlite+pysqlite:///:memory:"
    variational_market_schema_verified: bool = False
    variational_funding_direction_verified: bool = False
    variational_base_url: str = "https://omni-client-api.prod.ap-northeast-1.variational.io"
    variational_stats_api_base: str | None = None
    variational_cache_seconds: int = 60
    variational_stale_max_seconds: int = 900
    variational_connect_timeout_seconds: float = 5.0
    variational_read_timeout_seconds: float = 15.0
    variational_max_attempts: int = 2
    variational_min_request_interval_seconds: float = 1.1
    variational_retry_jitter_seconds: float = 0.25
    arbitrum_rpc_url: str = "https://arb1.arbitrum.io/rpc"
    arbitrum_multicall3_address: str = "0xca11bde05977b3631167028862be2a173976ca11"
    arbitrum_chain_id: int = 42161
    arbitrum_safe_block_lag: int = Field(default=20, ge=12, le=256)
    olp_backfill_start_block: int = Field(default=300_692_000, ge=1)
    olp_data_scope: Literal["core", "full"] = "core"
    olp_log_chunk_initial: int = Field(default=10_000, ge=100, le=20_000)
    olp_log_chunk_max: int = Field(default=20_000, ge=1_000, le=100_000)
    olp_protocol_log_chunk_max: int = Field(default=5_000, ge=100, le=20_000)
    olp_log_max_chunks_per_stream: int = Field(default=12, ge=1, le=96)
    olp_backfill_balance_interval_seconds: int = Field(default=3_600, ge=300, le=86_400)
    olp_pool_balance_history_enabled: bool = False
    olp_reconcile_max_events_per_run: int = Field(default=250, ge=1, le=2_000)
    olp_core_event_retention_rows: int = Field(default=100_000, ge=10_000, le=1_000_000)
    olp_core_event_public_rows: int = Field(default=10_000, ge=1_000, le=100_000)
    olp_external_flow_retention_rows: int = Field(default=100_000, ge=10_000, le=1_000_000)
    olp_core_flow_backfill_blocks: int = Field(default=750_000, ge=100_000, le=20_000_000)
    olp_user_deposit_backfill_blocks: int = Field(default=1_500_000, ge=300_000, le=10_000_000)
    olp_user_deposit_retention_days: int = Field(default=35, ge=30, le=365)
    olp_user_deposit_rpc_batch_size: int = Field(default=20, ge=1, le=48)
    olp_user_deposit_rpc_pause_seconds: float = Field(default=1.5, ge=0.0, le=10.0)
    olp_user_deposit_log_chunk_max: int = Field(default=20_000, ge=1_000, le=50_000)
    olp_user_deposit_max_chunks_per_run: int = Field(default=96, ge=12, le=400)
    olp_settlement_daily_retention_days: int = Field(default=100, ge=30, le=365)
    olp_rpc_batch_size: int = Field(default=48, ge=1, le=200)
    olp_timestamp_repair_batch_size: int = Field(default=1200, ge=1, le=20000)
    olp_timestamp_repair_max_batches: int = Field(default=12, ge=1, le=100)
    olp_multicall_batch_size: int = Field(default=750, ge=50, le=1_000)
    olp_multicall_batch_attempts: int = Field(default=4, ge=1, le=8)
    olp_multicall_retry_base_seconds: float = Field(default=1.0, ge=0.1, le=30.0)
    olp_multicall_batch_pause_seconds: float = Field(default=0.05, ge=0.0, le=2.0)
    olp_vault_address: str = "0x74bbbb0e7f0bad6938509dd4b556a39a4db1f2cd"
    loss_refund_pool_address: str = "0xc47756133753280c37b227c24782984e021c4544"
    settlement_pool_factory_address: str = "0x0f820b9afc270d658a9fd7d16b1bdc45b70f074c"
    variational_oracle_address: str = "0x84be56470d45b7f6629a66a219a38681f6ba6172"
    protocol_vault_address: str = "0x5e91b40467fb8902c46a7b6cb90482363188d645"
    evm_hedging_wallet_address: str = "0x327aea20163f61421d85b8147781b8676763b467"
    solana_hedging_wallet_address: str = "7TqJDVSiterQsyFnJ4cgEFGKMk1TCWCc9Az9UtHcK575"
    olp_usdc_contract: str = "0xaf88d065e77c8cc2239327c5edb3a432268e5831"
    olp_vault_cache_seconds: int = Field(default=60, ge=30, le=3600)
    olp_vault_stale_max_seconds: int = Field(default=900, ge=60, le=86400)
    olp_vault_connect_timeout_seconds: float = Field(default=5.0, ge=1.0, le=30.0)
    olp_vault_read_timeout_seconds: float = Field(default=15.0, ge=1.0, le=60.0)
    olp_vault_max_attempts: int = Field(default=2, ge=1, le=3)
    variational_doc_connect_timeout_seconds: float = 5.0
    variational_doc_read_timeout_seconds: float = 15.0
    variational_funding_base_url: str = "https://omni.variational.io"
    variational_funding_source: Literal["http", "browser"] = "http"
    variational_funding_user_agent: str = "CarryScope/0.1 (+https://perpdex.io/methodology)"
    variational_funding_max_attempts: int = Field(default=3, ge=1, le=4)
    variational_funding_retry_base_seconds: float = Field(default=5.0, ge=1.0, le=60.0)
    variational_funding_retry_max_seconds: float = Field(default=60.0, ge=1.0, le=300.0)
    variational_funding_price_tolerance_seconds: int = Field(default=600, ge=60, le=3600)
    variational_funding_cache_seconds: int = 86400
    variational_funding_sync_grace_seconds: int = 7200
    variational_funding_sign_convention: Literal[
        "unverified", "positive_is_cost", "positive_is_cashflow"
    ] = "unverified"
    hyperliquid_info_url: str | None = "https://api.hyperliquid.xyz/info"
    aster_futures_api_base: str = "https://fapi.asterdex.com/fapi/v3"
    aster_spot_api_base: str = "https://sapi.asterdex.com/api/v3"
    lighter_api_base: str = "https://mainnet.zklighter.elliot.ai/api/v1"
    lighter_buyback_poll_seconds: int = Field(default=30, ge=10, le=120)
    lighter_buyback_recent_limit: int = Field(default=100, ge=20, le=100)
    tradexyz_expected_dex: str = "xyz"
    tradexyz_base_taker_fee_rate: Decimal = Decimal("0.00045")
    long_hold_enabled: bool = True
    buybacks_enabled: bool = False
    buyback_raw_retention_days: int = Field(default=90, ge=30, le=3650)
    value_capture_retention_days: int = Field(default=92, ge=90, le=365)
    long_hold_reference_notional_usd: Decimal = Decimal("1000000")
    long_hold_initial_cash_usd: Decimal = Decimal("1000000")
    long_hold_configured_leverage_limit: Decimal = Decimal("2")
    long_hold_source_time_tolerance_seconds: int = 60
    long_hold_quote_max_age_seconds: int = 600
    long_hold_capture_max_age_seconds: int = 3900
    long_hold_preliminary_days: int = 30
    long_hold_comparison_days: int = 90
    cors_allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    query_timeout_ms: int = 5000
    max_page_size: int = 100

    @property
    def effective_variational_stats_api_base(self) -> str:
        """New explicit setting with one-release compatibility for VARIATIONAL_BASE_URL."""
        return (self.variational_stats_api_base or self.variational_base_url).rstrip("/")

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("variational_funding_user_agent")
    @classmethod
    def safe_funding_user_agent(cls, value: str) -> str:
        if not value.strip() or "\n" in value or "\r" in value:
            raise ValueError("invalid funding User-Agent")
        return value.strip()

    @model_validator(mode="after")
    def production_guard(self) -> "Settings":
        if self.olp_core_event_public_rows > self.olp_core_event_retention_rows:
            raise ValueError(
                "OLP_CORE_EVENT_PUBLIC_ROWS cannot exceed OLP_CORE_EVENT_RETENTION_ROWS"
            )
        if self.app_env == "production":
            missing: list[str] = []
            if self.data_mode != "live":
                missing.append("DATA_MODE=live")
            if not self.variational_market_schema_verified:
                missing.append("VARIATIONAL_MARKET_SCHEMA_VERIFIED=true")
            if not self.effective_variational_stats_api_base:
                missing.append("VARIATIONAL_STATS_API_BASE")
            if not self.hyperliquid_info_url:
                missing.append("HYPERLIQUID_INFO_URL")
            if missing:
                raise ValueError("Production launch blocked: " + ", ".join(missing))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
