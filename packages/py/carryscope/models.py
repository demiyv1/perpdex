from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class AuditMixin:
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class BuybackExecution(AuditMixin, Base):
    __tablename__ = "buyback_executions"
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    execution_key: Mapped[str] = mapped_column(String(255), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    normalized: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    # Deprecated compatibility column. Raw provider payloads live in the
    # separately-retained BuybackExecutionRawEvidence table from migration 0021.
    raw_fill: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    raw_fill_sha256: Mapped[str | None] = mapped_column(String(64))
    provider_trade_id: Mapped[str | None] = mapped_column(String(255))
    provider_hash: Mapped[str | None] = mapped_column(String(255))
    execution_price: Mapped[Decimal | None] = mapped_column(Numeric(78, 36))
    fee_quantity: Mapped[Decimal | None] = mapped_column(Numeric(78, 36))
    fee_asset: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        UniqueConstraint("platform", "execution_key", name="uq_buyback_execution_identity"),
    )


class BuybackCaptureRun(AuditMixin, Base):
    __tablename__ = "buyback_capture_runs"
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    day_utc: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    source_evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    event_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    capture_hash: Mapped[str | None] = mapped_column(String(64))
    raw_evidence_sha256: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        Index("ix_buyback_run_day", "platform", "day_utc", "created_at"),
        UniqueConstraint("platform", "day_utc", "capture_hash", name="uq_buyback_capture_identity"),
        CheckConstraint(
            "status IN ('COMPLETE','PARTIAL','UNKNOWN','FAILED')", name="ck_buyback_run_status"
        ),
    )


class BuybackExecutionRawEvidence(Base):
    """Time-limited provider payload for the bounded value-capture window."""

    __tablename__ = "buyback_execution_raw_evidence"
    execution_id: Mapped[str] = mapped_column(ForeignKey("buyback_executions.id"), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_fill: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    raw_fill_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    retain_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    __table_args__ = (Index("ix_buyback_raw_retain_until", "retain_until"),)


class BuybackRunRawEvidence(Base):
    """Time-limited capture-level payload such as Aster's disjoint-window fills."""

    __tablename__ = "buyback_run_raw_evidence"
    run_id: Mapped[str] = mapped_column(ForeignKey("buyback_capture_runs.id"), primary_key=True)
    day_utc: Mapped[str] = mapped_column(String(10), nullable=False)
    raw_evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    raw_evidence_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    retain_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    __table_args__ = (Index("ix_buyback_run_raw_retain_until", "retain_until"),)


class LighterBuybackCursor(Base):
    """Mutable singleton cursor for the bounded Lighter public-ledger sampler."""

    __tablename__ = "lighter_buyback_cursor"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    market_id: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_collector_account_index: Mapped[Decimal] = mapped_column(Numeric(39, 0), nullable=False)
    last_seen_trade_id: Mapped[str | None] = mapped_column(String(64))
    last_seen_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(255))
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class LighterBuybackDailyCoverage(Base):
    """One compact mutable coverage row per UTC day; no full-market fills are retained."""

    __tablename__ = "lighter_buyback_daily_coverage"
    day_utc: Mapped[str] = mapped_column(String(10), primary_key=True)
    first_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    successful_polls: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_polls: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    gap_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bootstrap: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    first_trade_id: Mapped[str | None] = mapped_column(String(64))
    last_trade_id: Mapped[str | None] = mapped_column(String(64))
    matched_purchase_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ProtocolVolumeDailySnapshot(AuditMixin, Base):
    """Append-only trailing-24h volume sampled after a UTC day boundary."""

    __tablename__ = "protocol_volume_daily_snapshots"
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    day_utc: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    volume_24h_usd: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    source_evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    __table_args__ = (
        Index("ix_protocol_volume_day", "platform", "day_utc", "created_at"),
        CheckConstraint(
            "status IN ('COMPLETE','PARTIAL','UNKNOWN','FAILED')",
            name="ck_protocol_volume_status",
        ),
    )


class CanonicalAsset(AuditMixin, Base):
    __tablename__ = "canonical_assets"
    canonical_identity: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(64), nullable=False)


class MarketRegistry(AuditMixin, Base):
    __tablename__ = "market_registry"
    __table_args__ = (
        UniqueConstraint("platform", "source_market_id"),
        CheckConstraint(
            "instrument_type IN ('SWAP','PERP','PERPETUAL_FUTURE','UNKNOWN')",
            name="ck_market_instrument_type",
        ),
        CheckConstraint(
            "classification_status IN ('PASS','FAIL','PARTIAL','NOT_TESTED')",
            name="ck_market_classification_status",
        ),
    )
    canonical_asset_id: Mapped[str | None] = mapped_column(ForeignKey("canonical_assets.id"))
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    source_market_id: Mapped[str] = mapped_column(String(255), nullable=False)
    symbol: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    instrument_type: Mapped[str] = mapped_column(String(64), default="UNKNOWN", nullable=False)
    classification_basis: Mapped[str] = mapped_column(
        String(64), default="NOT_CLASSIFIED", nullable=False
    )
    classification_status: Mapped[str] = mapped_column(
        String(32), default="NOT_TESTED", nullable=False
    )
    market_status: Mapped[str] = mapped_column(String(64), default="UNKNOWN", nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AssetMapping(AuditMixin, Base):
    __tablename__ = "asset_mappings"
    __table_args__ = (
        CheckConstraint(
            "status IN ('VERIFIED','AUTO_VERIFIED','MANUAL_VERIFIED','PROBABLE_MATCH',"
            "'NEEDS_REVIEW','COMPARISON_UNAVAILABLE')",
            name="ck_asset_mapping_status",
        ),
    )
    canonical_asset_id: Mapped[str] = mapped_column(
        ForeignKey("canonical_assets.id"), nullable=False
    )
    source_market_id: Mapped[str] = mapped_column(ForeignKey("market_registry.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(48), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    mapping_version: Mapped[str] = mapped_column(String(64), nullable=False)


class AssetMappingAudit(AuditMixin, Base):
    __tablename__ = "asset_mapping_audits"
    mapping_id: Mapped[str] = mapped_column(ForeignKey("asset_mappings.id"), nullable=False)
    previous_value: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    new_value: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    operator: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class IngestRun(AuditMixin, Base):
    __tablename__ = "ingest_runs"
    __table_args__ = (UniqueConstraint("job_type", "scheduled_at"),)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    rows_written: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source_watermark: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class RawApiResponse(AuditMixin, Base):
    __tablename__ = "raw_api_responses"
    __table_args__ = (UniqueConstraint("platform", "request_identity", "content_hash"),)
    ingest_run_id: Mapped[str] = mapped_column(ForeignKey("ingest_runs.id"), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint_label: Mapped[str] = mapped_column(String(128), nullable=False)
    request_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    data_quality: Mapped[str] = mapped_column(String(32), default="UNVERIFIED", nullable=False)


class SourceSchemaVersion(AuditMixin, Base):
    __tablename__ = "source_schema_versions"
    __table_args__ = (UniqueConstraint("platform", "endpoint_label", "fingerprint"),)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint_label: Mapped[str] = mapped_column(String(128), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    schema_document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), default="UNVERIFIED", nullable=False)


class SchemaChangeEvent(AuditMixin, Base):
    __tablename__ = "schema_change_events"
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint_label: Mapped[str] = mapped_column(String(128), nullable=False)
    previous_schema_id: Mapped[str | None] = mapped_column(ForeignKey("source_schema_versions.id"))
    current_schema_id: Mapped[str] = mapped_column(
        ForeignKey("source_schema_versions.id"), nullable=False
    )
    change_set: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="OPEN", nullable=False)


class SwapScheduleDocumentCheck(AuditMixin, Base):
    __tablename__ = "swap_schedule_document_checks"
    __table_args__ = (
        UniqueConstraint("scheduled_at"),
        CheckConstraint(
            "result IN ('PASS','FAIL','PARTIAL','NOT_TESTED')",
            name="ck_swap_schedule_document_check_result",
        ),
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_url: Mapped[str] = mapped_column(String(512), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    content_hash: Mapped[str | None] = mapped_column(String(128))
    schedule_fingerprint: Mapped[str | None] = mapped_column(String(128))
    parser_version: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    response_headers: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_reason: Mapped[str | None] = mapped_column(String(128))


class SwapScheduleVersion(AuditMixin, Base):
    __tablename__ = "swap_schedule_versions"
    __table_args__ = (
        UniqueConstraint("api_ticker", "document_hash", "parser_version", "market_set_hash"),
        CheckConstraint(
            "validation_status IN ('PASS','FAIL','PARTIAL','NOT_TESTED')",
            name="ck_swap_schedule_version_validation",
        ),
        Index("ix_swap_schedule_version_latest", "api_ticker", "document_retrieved_at"),
    )
    api_ticker: Mapped[str] = mapped_column(String(128), nullable=False)
    document_market: Mapped[str | None] = mapped_column(String(128))
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    windows: Mapped[list[list[int]] | None] = mapped_column(JSON)
    display_schedule: Mapped[str | None] = mapped_column(String(255))
    source_url: Mapped[str] = mapped_column(String(512), nullable=False)
    document_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    document_retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(64), nullable=False)
    market_set_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    match_basis: Mapped[str | None] = mapped_column(String(64))
    validation_status: Mapped[str] = mapped_column(String(16), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(128))


class MarketObservation(AuditMixin, Base):
    __tablename__ = "market_observations"
    __table_args__ = (
        UniqueConstraint("market_id", "raw_response_id", "calculation_version"),
        Index("ix_market_observation_time", "market_id", "source_timestamp"),
    )
    market_id: Mapped[str] = mapped_column(ForeignKey("market_registry.id"), nullable=False)
    raw_response_id: Mapped[str] = mapped_column(ForeignKey("raw_api_responses.id"), nullable=False)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    mark_price: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    long_open_interest: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    short_open_interest: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    aggregate_open_interest: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    volume_24h: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    raw_funding_rate: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    data_quality: Mapped[str] = mapped_column(String(32), nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)


class SnapshotRun(AuditMixin, Base):
    __tablename__ = "snapshot_runs"
    __table_args__ = (
        CheckConstraint("status IN ('COMPLETE','INCOMPLETE','FAILED')", name="ck_snapshot_status"),
    )
    snapshot_date_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), unique=True, nullable=False
    )
    target_snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expected_markets: Mapped[int] = mapped_column(Integer, nullable=False)
    captured_markets: Mapped[int] = mapped_column(Integer, nullable=False)
    missing_markets: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    stale_markets: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)


class DailySnapshot(AuditMixin, Base):
    __tablename__ = "daily_snapshots"
    __table_args__ = (UniqueConstraint("market_id", "snapshot_date_utc", "correction_version"),)
    snapshot_run_id: Mapped[str] = mapped_column(ForeignKey("snapshot_runs.id"), nullable=False)
    market_id: Mapped[str] = mapped_column(ForeignKey("market_registry.id"), nullable=False)
    snapshot_date_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    values: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    correction_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    supersedes_id: Mapped[str | None] = mapped_column(ForeignKey("daily_snapshots.id"))


class FundingSchemaRegistry(AuditMixin, Base):
    __tablename__ = "funding_schema_registry"
    __table_args__ = (
        UniqueConstraint("platform", "market_id", "schema_version"),
        CheckConstraint(
            "direction_model IN ('EXPLICIT_BILATERAL','VERIFIED_SYMMETRIC',"
            "'SINGLE_RATE_AMBIGUOUS','NOT_APPLICABLE','MANUAL_VERIFIED')",
            name="ck_funding_direction_model",
        ),
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    market_id: Mapped[str] = mapped_column(ForeignKey("market_registry.id"), nullable=False)
    instrument_type: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_funding_fields: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    funding_period_seconds: Mapped[int | None] = mapped_column(Integer)
    direction_model: Mapped[str] = mapped_column(
        String(64), default="SINGLE_RATE_AMBIGUOUS", nullable=False
    )
    validation_status: Mapped[str] = mapped_column(String(32), default="UNVERIFIED", nullable=False)
    validation_evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)
    transform_version: Mapped[str | None] = mapped_column(String(64))


class FundingTransformRule(AuditMixin, Base):
    __tablename__ = "funding_transform_rules"
    registry_id: Mapped[str] = mapped_column(
        ForeignKey("funding_schema_registry.id"), nullable=False
    )
    transform_version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    rule: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class FundingEvent(AuditMixin, Base):
    __tablename__ = "funding_events"
    __table_args__ = (UniqueConstraint("platform", "source_event_identity"),)
    market_id: Mapped[str] = mapped_column(ForeignKey("market_registry.id"), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    source_event_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    raw_rate: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    reference_price: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    raw_response_id: Mapped[str] = mapped_column(ForeignKey("raw_api_responses.id"), nullable=False)
    data_quality: Mapped[str] = mapped_column(String(32), nullable=False)


class ListingEvent(AuditMixin, Base):
    __tablename__ = "listing_events"
    market_id: Mapped[str] = mapped_column(ForeignKey("market_registry.id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    first_valid_tradable_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_response_id: Mapped[str] = mapped_column(ForeignKey("raw_api_responses.id"), nullable=False)


class CalculationRun(AuditMixin, Base):
    __tablename__ = "calculation_runs"
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    code_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    input_watermark: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)


class ScheduledOpportunity(AuditMixin, Base):
    __tablename__ = "scheduled_opportunities"
    __table_args__ = (
        UniqueConstraint("canonical_asset_id", "scheduled_date", "venue", "side", "run_class"),
        CheckConstraint(
            "run_class IN ('PRODUCTION','MANUAL_BOOTSTRAP','TEST')",
            name="ck_opportunity_run_class",
        ),
    )
    canonical_asset_id: Mapped[str] = mapped_column(
        ForeignKey("canonical_assets.id"), nullable=False
    )
    scheduled_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    venue: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    run_class: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(96))


class SimulationCohort(AuditMixin, Base):
    __tablename__ = "simulation_cohorts"
    __table_args__ = (
        UniqueConstraint("canonical_asset_id", "cohort_type", "start_date_utc", "run_class"),
        CheckConstraint(
            "cohort_type IN ('LISTING_COHORT','ROLLING_30D','LONG_HOLD_SWAP_EXPERIMENT')",
            name="ck_cohort_type",
        ),
        CheckConstraint(
            "run_class IN ('PRODUCTION','MANUAL_BOOTSTRAP','TEST')",
            name="ck_cohort_run_class",
        ),
        CheckConstraint(
            "status IN ('OPPORTUNITY','WAITING','ACTIVE','MATURITY','COMPLETED',"
            "'INCOMPLETE','FAILED','PAUSED')",
            name="ck_cohort_status",
        ),
        CheckConstraint(
            "data_confidence IN ('VERIFIED','PARTIALLY_VERIFIED','UNVERIFIED','STALE','MISSING')",
            name="ck_cohort_confidence",
        ),
        Index(
            "uq_long_hold_production_asset",
            "canonical_asset_id",
            unique=True,
            postgresql_where=text(
                "cohort_type = 'LONG_HOLD_SWAP_EXPERIMENT' AND run_class = 'PRODUCTION'"
            ),
            sqlite_where=text(
                "cohort_type = 'LONG_HOLD_SWAP_EXPERIMENT' AND run_class = 'PRODUCTION'"
            ),
        ),
    )
    canonical_asset_id: Mapped[str] = mapped_column(
        ForeignKey("canonical_assets.id"), nullable=False
    )
    cohort_type: Mapped[str] = mapped_column(String(32), nullable=False)
    run_class: Mapped[str] = mapped_column(String(32), nullable=False)
    start_date_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_entry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_entry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    data_confidence: Mapped[str] = mapped_column(String(32), nullable=False)
    status_reason: Mapped[str | None] = mapped_column(String(128))
    calculation_version: Mapped[str | None] = mapped_column(String(64))


class CohortLeg(AuditMixin, Base):
    __tablename__ = "cohort_legs"
    __table_args__ = (UniqueConstraint("cohort_id", "venue", "side"),)
    cohort_id: Mapped[str] = mapped_column(ForeignKey("simulation_cohorts.id"), nullable=False)
    venue: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    source_market_id: Mapped[str | None] = mapped_column(String(255))
    settlement_currency: Mapped[str | None] = mapped_column(String(16))
    contract_multiplier: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    target_notional_usd: Mapped[Decimal] = mapped_column(Numeric(38, 8), nullable=False)
    initial_cash_usd: Mapped[Decimal | None] = mapped_column(Numeric(38, 8))
    initial_margin_usd: Mapped[Decimal | None] = mapped_column(Numeric(38, 8))
    actual_leverage: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    configured_leverage_limit: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    entry_reference_price: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    entry_mark: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    entry_vwap: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    execution_evidence_status: Mapped[str | None] = mapped_column(String(48))
    position_quantity: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    status: Mapped[str] = mapped_column(String(48), nullable=False)


class SimulationCostEvent(AuditMixin, Base):
    __tablename__ = "simulation_cost_events"
    __table_args__ = (
        UniqueConstraint(
            "leg_id",
            "source_event_identity",
            "calculation_version",
            name="uq_simulation_cost_event_leg_source_version",
        ),
        CheckConstraint(
            "event_type IN ('ENTRY_SLIPPAGE','TRADING_FEE','FUNDING_PAYMENT',"
            "'DIVIDEND_CASH_ADJUSTMENT','DATA_GAP','CORRECTION')",
            name="ck_simulation_cost_event_type",
        ),
        Index("ix_simulation_cost_event_leg_time", "leg_id", "event_timestamp"),
    )
    leg_id: Mapped[str] = mapped_column(ForeignKey("cohort_legs.id"), nullable=False)
    venue: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_event_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_rate: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    period_seconds: Mapped[int | None] = mapped_column(Integer)
    position_quantity: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    reference_price: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    notional_usd: Mapped[Decimal | None] = mapped_column(Numeric(38, 8))
    signed_cashflow_usd: Mapped[Decimal | None] = mapped_column(Numeric(38, 8))
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(38, 8))
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_response_id: Mapped[str | None] = mapped_column(ForeignKey("raw_api_responses.id"))
    supersedes_event_id: Mapped[str | None] = mapped_column(ForeignKey("simulation_cost_events.id"))
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ExperimentJobRun(AuditMixin, Base):
    __tablename__ = "experiment_job_runs"
    __table_args__ = (
        UniqueConstraint("job_type", "scheduled_at"),
        CheckConstraint(
            "status IN ('COMPLETE','BLOCKED','PARTIAL','FAILED')",
            name="ck_experiment_job_run_status",
        ),
    )
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    rows_written: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(128))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ExperimentSourceCapture(AuditMixin, Base):
    __tablename__ = "experiment_source_captures"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "source_kind",
            "source_key",
            "retrieved_at",
            name="uq_experiment_source_capture_time",
        ),
        Index(
            "ix_experiment_source_capture_latest",
            "provider",
            "source_kind",
            "source_key",
            "retrieved_at",
        ),
        CheckConstraint(
            "status IN ('PASS','FAIL','PARTIAL','NOT_TESTED')",
            name="ck_experiment_source_capture_status",
        ),
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(64), nullable=False)
    source_key: Mapped[str] = mapped_column(String(255), nullable=False)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    schema_fingerprint: Mapped[str | None] = mapped_column(String(128))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_reason: Mapped[str | None] = mapped_column(String(128))


class ExperimentReadinessSnapshot(AuditMixin, Base):
    __tablename__ = "experiment_readiness_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "canonical_asset_id",
            "observed_at",
            "calculation_version",
            name="uq_experiment_readiness_asset_time_version",
        ),
        Index(
            "ix_experiment_readiness_latest",
            "canonical_asset_id",
            "observed_at",
        ),
    )
    canonical_asset_id: Mapped[str] = mapped_column(
        ForeignKey("canonical_assets.id"), nullable=False
    )
    variational_ticker: Mapped[str] = mapped_column(String(128), nullable=False)
    tradexyz_market: Mapped[str | None] = mapped_column(String(255))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(128))
    gates: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)


class ExecutionEvidence(AuditMixin, Base):
    __tablename__ = "execution_evidence"
    __table_args__ = (
        CheckConstraint(
            "liquidity_status IN ('COMPLETE','ENTRY_LIQUIDITY_INSUFFICIENT',"
            "'EXIT_LIQUIDITY_INSUFFICIENT','STALE','MISSING')",
            name="ck_execution_liquidity_status",
        ),
    )
    leg_id: Mapped[str] = mapped_column(ForeignKey("cohort_legs.id"), nullable=False)
    evidence_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    source_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reference_mark: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    vwap: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    filled_quantity: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    filled_notional: Mapped[Decimal | None] = mapped_column(Numeric(38, 8))
    execution_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(38, 8))
    liquidity_status: Mapped[str] = mapped_column(String(64), nullable=False)
    consumed_levels: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    raw_response_id: Mapped[str | None] = mapped_column(ForeignKey("raw_api_responses.id"))


class CohortDailyState(AuditMixin, Base):
    __tablename__ = "cohort_daily_states"
    __table_args__ = (UniqueConstraint("cohort_id", "leg_id", "state_date", "calculation_version"),)
    cohort_id: Mapped[str] = mapped_column(ForeignKey("simulation_cohorts.id"), nullable=False)
    leg_id: Mapped[str] = mapped_column(ForeignKey("cohort_legs.id"), nullable=False)
    state_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    days_elapsed: Mapped[int] = mapped_column(Integer, nullable=False)
    values: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)


class CostCheckpoint(AuditMixin, Base):
    __tablename__ = "cost_checkpoints"
    __table_args__ = (UniqueConstraint("leg_id", "horizon_days", "calculation_version"),)
    leg_id: Mapped[str] = mapped_column(ForeignKey("cohort_legs.id"), nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cost_layers: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    supersedes_id: Mapped[str | None] = mapped_column(ForeignKey("cost_checkpoints.id"))


class CohortFinalResult(AuditMixin, Base):
    __tablename__ = "cohort_final_results"
    __table_args__ = (UniqueConstraint("leg_id", "calculation_version"),)
    leg_id: Mapped[str] = mapped_column(ForeignKey("cohort_legs.id"), nullable=False)
    finalized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cost_layers: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    supersedes_id: Mapped[str | None] = mapped_column(ForeignKey("cohort_final_results.id"))


class CohortEligibility(AuditMixin, Base):
    __tablename__ = "cohort_eligibility"
    __table_args__ = (UniqueConstraint("cohort_id", "evaluation_version"),)
    cohort_id: Mapped[str] = mapped_column(ForeignKey("simulation_cohorts.id"), nullable=False)
    eligible_for_comparison: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    evaluation_version: Mapped[str] = mapped_column(String(64), nullable=False)


class Alert(AuditMixin, Base):
    __tablename__ = "alerts"
    dedupe_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    component: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class ValidationResult(AuditMixin, Base):
    __tablename__ = "validation_results"
    __table_args__ = (
        UniqueConstraint("check_id", "environment", "execution_id"),
        CheckConstraint(
            "result IN ('PASS','FAIL','PARTIAL','NOT_TESTED')",
            name="ck_validation_result",
        ),
    )
    check_id: Mapped[str] = mapped_column(String(128), nullable=False)
    environment: Mapped[str] = mapped_column(String(32), nullable=False)
    execution_id: Mapped[str] = mapped_column(String(128), nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class ProtocolVaultDailySnapshot(AuditMixin, Base):
    """Immutable UTC-day observation of the protocol wallet's native USDC balance."""

    __tablename__ = "protocol_vault_daily_snapshots"
    __table_args__ = (
        UniqueConstraint("snapshot_date_utc", name="uq_protocol_vault_snapshot_date"),
        Index("ix_protocol_vault_snapshot_date", "snapshot_date_utc"),
    )
    snapshot_date_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    balance_usdc: Mapped[Decimal] = mapped_column(Numeric(38, 6), nullable=False)
    source_block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    wallet_address: Mapped[str] = mapped_column(String(42), nullable=False)
    token_contract: Mapped[str] = mapped_column(String(42), nullable=False)
    chain: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    data_quality: Mapped[str] = mapped_column(String(32), nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)


class PlatformMetricDailySnapshot(AuditMixin, Base):
    """Immutable UTC-day observation of public platform-wide metrics."""

    __tablename__ = "platform_metric_daily_snapshots"
    __table_args__ = (
        UniqueConstraint("snapshot_date_utc", name="uq_platform_metric_snapshot_date"),
        Index("ix_platform_metric_snapshot_date", "snapshot_date_utc"),
    )
    snapshot_date_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    user_open_interest_usd: Mapped[Decimal] = mapped_column(Numeric(38, 8), nullable=False)
    total_volume_24h_usd: Mapped[Decimal] = mapped_column(Numeric(38, 8), nullable=False)
    market_count: Mapped[int] = mapped_column(Integer, nullable=False)
    source_content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    data_quality: Mapped[str] = mapped_column(String(32), nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)


class WalletRegistry(AuditMixin, Base):
    __tablename__ = "wallet_registry"
    __table_args__ = (
        UniqueConstraint("chain", "address", name="uq_wallet_registry_chain_address"),
        CheckConstraint(
            "role IN ('core_olp','loss_refund','treasury','hedging_wallet','oracle',"
            "'factory','settlement_pool','counterparty','unknown')",
            name="ck_wallet_registry_role",
        ),
    )
    address: Mapped[str] = mapped_column(String(128), nullable=False)
    chain: Mapped[str] = mapped_column(String(32), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AddressLabel(AuditMixin, Base):
    __tablename__ = "address_labels"
    __table_args__ = (
        UniqueConstraint("chain", "address", "label", "source", name="uq_address_label"),
        CheckConstraint(
            "confidence IN ('official','high','medium','low')",
            name="ck_address_label_confidence",
        ),
    )
    address: Mapped[str] = mapped_column(String(128), nullable=False)
    chain: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(128), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class SettlementPool(AuditMixin, Base):
    __tablename__ = "settlement_pools"
    __table_args__ = (
        UniqueConstraint("pool_address", name="uq_settlement_pool_address"),
        UniqueConstraint("pool_uuid_decimal", name="uq_settlement_pool_uuid"),
        Index("ix_settlement_pool_created_block", "created_block"),
        Index("ix_settlement_pool_created_tx", "created_tx"),
    )
    pool_address: Mapped[str] = mapped_column(String(42), nullable=False)
    pool_uuid_decimal: Mapped[Decimal] = mapped_column(Numeric(39, 0), nullable=False)
    pool_uuid_string: Mapped[str] = mapped_column(String(36), nullable=False)
    creator_address: Mapped[str] = mapped_column(String(42), nullable=False)
    created_block: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_tx: Mapped[str] = mapped_column(String(66), nullable=False)
    block_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    chain_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    initial_other_addresses: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    creation_rfq_uuid_decimal: Mapped[Decimal | None] = mapped_column(Numeric(39, 0))
    creation_rfq_uuid_string: Mapped[str | None] = mapped_column(String(36))
    creation_parent_quote_uuid_decimal: Mapped[Decimal | None] = mapped_column(Numeric(39, 0))
    creation_parent_quote_uuid_string: Mapped[str | None] = mapped_column(String(36))
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SettlementPoolParty(AuditMixin, Base):
    __tablename__ = "settlement_pool_parties"
    __table_args__ = (
        UniqueConstraint("pool_address", "party_address", name="uq_settlement_pool_party"),
        Index("ix_settlement_pool_party_pool", "pool_address"),
        Index("ix_settlement_pool_party_address", "party_address"),
        Index("ix_settlement_pool_party_first_seen_tx", "first_seen_tx"),
        Index("ix_settlement_pool_party_first_seen_block", "first_seen_block"),
    )
    pool_address: Mapped[str] = mapped_column(String(42), nullable=False)
    party_address: Mapped[str] = mapped_column(String(42), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    first_seen_block: Mapped[int] = mapped_column(BigInteger, nullable=False)
    first_seen_tx: Mapped[str] = mapped_column(String(66), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OLPIndexerCheckpoint(AuditMixin, Base):
    __tablename__ = "olp_indexer_checkpoints"
    __table_args__ = (UniqueConstraint("stream", name="uq_olp_indexer_stream"),)
    stream: Mapped[str] = mapped_column(String(64), nullable=False)
    next_block: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_confirmed_block: Mapped[int | None] = mapped_column(BigInteger)
    last_confirmed_block_hash: Mapped[str | None] = mapped_column(String(66))
    chunk_size: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(64), nullable=False)
    coverage_start_block: Mapped[int | None] = mapped_column(BigInteger)
    coverage_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class OLPSnapshotRun(AuditMixin, Base):
    __tablename__ = "olp_snapshot_runs"
    __table_args__ = (
        UniqueConstraint("snapshot_type", "block_number", name="uq_olp_snapshot_run"),
        Index("ix_olp_snapshot_run_time", "snapshot_type", "captured_at"),
    )
    snapshot_type: Mapped[str] = mapped_column(String(32), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    expected_count: Mapped[int] = mapped_column(Integer, nullable=False)
    observed_count: Mapped[int] = mapped_column(Integer, nullable=False)
    changed_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    total_usdc: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    failure_reason: Mapped[str | None] = mapped_column(String(128))


class PoolCurrentBalance(AuditMixin, Base):
    __tablename__ = "pool_current_balances"
    __table_args__ = (UniqueConstraint("pool_address", name="uq_pool_current_balance"),)
    pool_address: Mapped[str] = mapped_column(String(42), nullable=False)
    snapshot_run_id: Mapped[str] = mapped_column(ForeignKey("olp_snapshot_runs.id"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    usdc_balance: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PoolBalanceSnapshot(AuditMixin, Base):
    __tablename__ = "pool_balance_snapshots"
    __table_args__ = (
        UniqueConstraint("pool_address", "block_number", name="uq_pool_balance_snapshot"),
        Index("ix_pool_balance_snapshot_time", "timestamp"),
        Index("ix_pool_balance_snapshot_pool_time", "pool_address", "timestamp"),
    )
    snapshot_run_id: Mapped[str] = mapped_column(ForeignKey("olp_snapshot_runs.id"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    pool_address: Mapped[str] = mapped_column(String(42), nullable=False)
    amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    usdc_balance: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)


class WalletBalanceSnapshot(AuditMixin, Base):
    __tablename__ = "wallet_balance_snapshots"
    __table_args__ = (
        UniqueConstraint("wallet_address", "block_number", name="uq_wallet_balance_snapshot"),
        Index("ix_wallet_balance_snapshot_time", "wallet_address", "timestamp"),
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    wallet_address: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    usdc_balance: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)


class ClearingEvent(AuditMixin, Base):
    __tablename__ = "clearing_events"
    __table_args__ = (
        UniqueConstraint("chain_id", "tx_hash", "log_index", name="uq_clearing_event_log"),
        Index("ix_clearing_event_time", "event_type", "block_timestamp"),
        Index("ix_clearing_event_pool_time", "pool_address", "block_timestamp"),
        Index("ix_clearing_event_tx_hash", "tx_hash"),
        Index("ix_clearing_event_party_one", "party_one"),
        Index("ix_clearing_event_party_two", "party_two"),
        Index("ix_clearing_event_block_number", "block_number"),
    )
    chain_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    block_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    tx_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    log_index: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    pool_address: Mapped[str | None] = mapped_column(String(42))
    party_one: Mapped[str | None] = mapped_column(String(42))
    party_two: Mapped[str | None] = mapped_column(String(42))
    party_one_amount_raw: Mapped[Decimal | None] = mapped_column(Numeric(78, 0))
    party_two_amount_raw: Mapped[Decimal | None] = mapped_column(Numeric(78, 0))
    party_one_amount: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    party_two_amount: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    pool_uuid_decimal: Mapped[Decimal | None] = mapped_column(Numeric(39, 0))
    pool_uuid_string: Mapped[str | None] = mapped_column(String(36))
    rfq_uuid_decimal: Mapped[Decimal | None] = mapped_column(Numeric(39, 0))
    rfq_uuid_string: Mapped[str | None] = mapped_column(String(36))
    parent_quote_uuid_decimal: Mapped[Decimal | None] = mapped_column(Numeric(39, 0))
    parent_quote_uuid_string: Mapped[str | None] = mapped_column(String(36))
    source_address: Mapped[str] = mapped_column(String(42), nullable=False)
    reconciled: Mapped[bool | None] = mapped_column(Boolean)
    reconciliation_difference_raw: Mapped[Decimal | None] = mapped_column(Numeric(78, 0))
    parser_version: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class ERC20Flow(AuditMixin, Base):
    __tablename__ = "erc20_flows"
    __table_args__ = (
        UniqueConstraint("chain_id", "tx_hash", "log_index", name="uq_erc20_flow_log"),
        Index("ix_erc20_flow_time", "block_timestamp"),
        Index("ix_erc20_flow_addresses", "from_address", "to_address"),
        Index("ix_erc20_flow_block_number", "block_number"),
    )
    chain_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    block_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    tx_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    log_index: Mapped[int] = mapped_column(Integer, nullable=False)
    from_address: Mapped[str] = mapped_column(String(42), nullable=False)
    to_address: Mapped[str] = mapped_column(String(42), nullable=False)
    amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    amount_usdc: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    from_role: Mapped[str] = mapped_column(String(32), nullable=False)
    to_role: Mapped[str] = mapped_column(String(32), nullable=False)


class CoreOLPExternalFlow(AuditMixin, Base):
    """Compact USDC flow where exactly one endpoint is the official Core OLP Vault.

    Settlement Pool counterparties are deliberately excluded so the high-volume
    Pool ledger is not duplicated.  The transaction hash and log index remain the
    canonical on-chain evidence; no receipt or raw log payload is retained here.
    """

    __tablename__ = "core_olp_external_flows"
    __table_args__ = (
        UniqueConstraint("chain_id", "tx_hash", "log_index", name="uq_core_olp_external_flow"),
        Index("ix_core_olp_external_flow_time", "block_timestamp"),
        Index("ix_core_olp_external_flow_counterparty", "counterparty_address"),
        CheckConstraint(
            "direction IN ('INFLOW','OUTFLOW')", name="ck_core_olp_external_flow_direction"
        ),
    )
    chain_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    block_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    tx_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    log_index: Mapped[int] = mapped_column(Integer, nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    counterparty_address: Mapped[str] = mapped_column(String(42), nullable=False)
    counterparty_role: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    amount_usdc: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)


class OLPReconciliationResult(AuditMixin, Base):
    __tablename__ = "olp_reconciliation_results"
    __table_args__ = (
        UniqueConstraint(
            "clearing_event_id",
            "calculation_version",
            name="uq_olp_reconciliation_event_version",
        ),
        Index("ix_olp_reconciliation_tx", "chain_id", "tx_hash", "log_index"),
        Index("ix_olp_reconciliation_status", "status", "created_at"),
        CheckConstraint(
            "status IN ('PASS','FAIL')",
            name="ck_olp_reconciliation_status",
        ),
        CheckConstraint(
            "reconciliation_path IN ('DIRECT','VIA_VARIATIONAL_ORACLE','UNMATCHED')",
            name="ck_olp_reconciliation_path",
        ),
    )
    clearing_event_id: Mapped[str] = mapped_column(ForeignKey("clearing_events.id"), nullable=False)
    chain_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tx_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    log_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    reconciliation_path: Mapped[str] = mapped_column(String(48), nullable=False)
    expected_amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    matched_amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    direct_amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    source_to_oracle_amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    oracle_to_pool_amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    difference_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    receipt_status: Mapped[str | None] = mapped_column(String(16))
    receipt_to: Mapped[str | None] = mapped_column(String(42))
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class VariationalStatsCurrent(AuditMixin, Base):
    __tablename__ = "variational_stats_current"
    singleton_key: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    official_tvl: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    official_total_oi: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    volume_24h: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    cumulative_volume: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    num_markets: Mapped[int] = mapped_column(Integer, nullable=False)
    loss_refund_pool_size: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    loss_refunded_24h: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class VariationalMarketSnapshotCurrent(AuditMixin, Base):
    """Latest validated public market response shared by every application process."""

    __tablename__ = "variational_market_snapshot_current"
    singleton_key: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    source_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    response_headers: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    schema_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    upstream_rate_limit_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    upstream_request_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class VariationalStatsSnapshot(AuditMixin, Base):
    __tablename__ = "variational_stats_snapshots"
    __table_args__ = (
        UniqueConstraint("content_hash", "timestamp", name="uq_variational_stats_snapshot"),
        Index("ix_variational_stats_snapshot_time", "timestamp"),
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    official_tvl: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    official_total_oi: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    volume_24h: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    cumulative_volume: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    num_markets: Mapped[int] = mapped_column(Integer, nullable=False)
    loss_refund_pool_size: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    loss_refunded_24h: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)


class VariationalListingCurrent(AuditMixin, Base):
    __tablename__ = "variational_listing_current"
    __table_args__ = (UniqueConstraint("ticker", name="uq_variational_listing_current"),)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ticker: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    mark_price: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    volume_24h: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    long_oi: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    short_oi: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    funding_rate: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    funding_interval_s: Mapped[int | None] = mapped_column(BigInteger)
    base_spread_bps: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    quote_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quotes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class VariationalListingSnapshot(AuditMixin, Base):
    __tablename__ = "variational_listing_snapshots"
    __table_args__ = (
        UniqueConstraint("ticker", "timestamp", name="uq_variational_listing_snapshot"),
        Index("ix_variational_listing_snapshot_time", "ticker", "timestamp"),
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ticker: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    mark_price: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    volume_24h: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    long_oi: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    short_oi: Mapped[Decimal] = mapped_column(Numeric(40, 18), nullable=False)
    funding_rate: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    funding_interval_s: Mapped[int | None] = mapped_column(BigInteger)
    base_spread_bps: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    quote_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quotes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class OLPMetricSnapshot(AuditMixin, Base):
    __tablename__ = "olp_metric_snapshots"
    __table_args__ = (
        UniqueConstraint("metric_key", "timestamp", "calculation_version", name="uq_olp_metric"),
        Index("ix_olp_metric_time", "metric_key", "timestamp"),
    )
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    value: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    block_number: Mapped[int | None] = mapped_column(BigInteger)
    source_classification: Mapped[str] = mapped_column(String(32), nullable=False)
    completeness: Mapped[str] = mapped_column(String(32), nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class OLPUserDepositEvent(AuditMixin, Base):
    """Compact evidence for a verified or unresolved ordinary depositUSDC call."""

    __tablename__ = "olp_user_deposit_events"
    __table_args__ = (
        UniqueConstraint(
            "chain_id",
            "tx_hash",
            "event_log_index",
            name="uq_olp_user_deposit_event",
        ),
        Index("ix_olp_user_deposit_time", "block_timestamp"),
        Index(
            "ix_olp_user_deposit_classification_time",
            "classification",
            "block_timestamp",
        ),
        Index("ix_olp_user_deposit_pool_time", "pool_address", "block_timestamp"),
        Index("ix_olp_user_deposit_address_time", "depositor_address", "block_timestamp"),
        CheckConstraint(
            "classification IN ('VERIFIED_USER_SIDE','UNCLASSIFIED')",
            name="ck_olp_user_deposit_classification",
        ),
        CheckConstraint(
            "quality_status IN ('PASS','FAIL')",
            name="ck_olp_user_deposit_quality_status",
        ),
    )
    chain_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    block_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    block_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    tx_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    event_log_index: Mapped[int] = mapped_column(Integer, nullable=False)
    transfer_log_index: Mapped[int | None] = mapped_column(Integer)
    pool_address: Mapped[str] = mapped_column(String(42), nullable=False)
    pool_uuid_decimal: Mapped[Decimal] = mapped_column(Numeric(39, 0), nullable=False)
    depositor_address: Mapped[str] = mapped_column(String(42), nullable=False)
    transaction_sender: Mapped[str] = mapped_column(String(42), nullable=False)
    call_selector: Mapped[str] = mapped_column(String(10), nullable=False)
    call_amount_raw: Mapped[Decimal] = mapped_column(Numeric(78, 0), nullable=False)
    transfer_amount_raw: Mapped[Decimal | None] = mapped_column(Numeric(78, 0))
    amount_usdc: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(16), nullable=False)
    na_reason: Mapped[str | None] = mapped_column(String(64))
    parser_version: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class OLPSettlementDailySnapshot(AuditMixin, Base):
    """Finalized activity and funding totals for one complete UTC settlement day."""

    __tablename__ = "olp_settlement_daily_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "day_utc",
            "calculation_version",
            name="uq_olp_settlement_daily_snapshot",
        ),
        Index("ix_olp_settlement_daily_day", "day_utc"),
        CheckConstraint(
            "completeness IN ('PASS','PARTIAL','NOT_TESTED')",
            name="ck_olp_settlement_daily_completeness",
        ),
    )
    day_utc: Mapped[str] = mapped_column(String(10), nullable=False)
    window_start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    new_pool_addresses: Mapped[int] = mapped_column(Integer, nullable=False)
    active_pool_addresses: Mapped[int] = mapped_column(Integer, nullable=False)
    user_deposit_usdc: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    user_deposit_source_addresses: Mapped[int | None] = mapped_column(Integer)
    user_deposit_event_count: Mapped[int | None] = mapped_column(Integer)
    user_deposit_unclassified_usdc: Mapped[Decimal | None] = mapped_column(Numeric(40, 18))
    user_deposit_unclassified_source_addresses: Mapped[int | None] = mapped_column(Integer)
    user_deposit_coverage: Mapped[str | None] = mapped_column(String(64))
    completeness: Mapped[str] = mapped_column(String(16), nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    source_checkpoint_evidence: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OLPAnomaly(AuditMixin, Base):
    __tablename__ = "olp_anomalies"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_olp_anomaly_dedupe"),
        Index("ix_olp_anomaly_status_time", "resolved", "timestamp"),
    )
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity: Mapped[str] = mapped_column(String(255), nullable=False)
    expected: Mapped[str | None] = mapped_column(Text)
    actual: Mapped[str | None] = mapped_column(Text)
    tx_hash: Mapped[str | None] = mapped_column(String(66))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OLPArchiveManifest(AuditMixin, Base):
    """Immutable receipt for a verified off-table OLP evidence archive."""

    __tablename__ = "olp_archive_manifests"
    __table_args__ = (
        UniqueConstraint("dataset", "cutoff_at", "sha256", name="uq_olp_archive_manifest"),
        Index("ix_olp_archive_manifest_dataset_time", "dataset", "created_at"),
        CheckConstraint(
            "status IN ('VERIFIED_LOCAL','VERIFIED_OFFSITE','RESTORE_VERIFIED')",
            name="ck_olp_archive_manifest_status",
        ),
    )
    dataset: Mapped[str] = mapped_column(String(64), nullable=False)
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    row_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    archive_format: Mapped[str] = mapped_column(String(32), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
