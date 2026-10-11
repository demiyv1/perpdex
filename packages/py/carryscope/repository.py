import base64
from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from .config import Settings
from .fixtures import AS_OF, ASSETS, COHORTS, EVIDENCE, LISTINGS, MARKETS, OBSERVATIONS, clone
from .formulas import netting_metrics, ranking_allowed
from .long_hold import (
    EXPERIMENT_VERSION,
    stability_metrics,
    variational_bilateral_quote_analysis,
    waiting_experiments,
)
from .market_data import LONG_HOLD_ENTRY_COST_CALCULATION_VERSION
from .models import (
    Alert,
    AssetMapping,
    CanonicalAsset,
    CohortDailyState,
    CohortEligibility,
    CohortLeg,
    ExecutionEvidence,
    ExperimentJobRun,
    ExperimentReadinessSnapshot,
    ExperimentSourceCapture,
    IngestRun,
    ListingEvent,
    MarketObservation,
    MarketRegistry,
    PlatformMetricDailySnapshot,
    ProtocolVaultDailySnapshot,
    ScheduledOpportunity,
    SimulationCohort,
    SimulationCostEvent,
    SwapScheduleDocumentCheck,
    SwapScheduleVersion,
)
from .providers import classify_variational_instrument
from .trading_hours import SWAP_SCHEDULES, SwapSchedule, evaluate_trading_status


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


def _decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        return max(0, int(base64.urlsafe_b64decode(padded).decode()))
    except (ValueError, UnicodeDecodeError):
        raise ValueError("invalid cursor") from None


def paginate(items: Iterable[dict[str, Any]], cursor: str | None, limit: int) -> dict[str, Any]:
    records = list(items)
    offset = _decode_cursor(cursor)
    selected = records[offset : offset + limit]
    next_offset = offset + len(selected)
    return {
        "items": clone(selected),
        "page": {
            "limit": limit,
            "next_cursor": _encode_cursor(next_offset) if next_offset < len(records) else None,
            "has_more": next_offset < len(records),
        },
    }


def _effective_cost_events(
    events: list[SimulationCostEvent],
) -> list[SimulationCostEvent]:
    """Return the current ledger view while retaining superseded rows for audit APIs."""
    superseded_ids = {
        event.supersedes_event_id for event in events if event.supersedes_event_id is not None
    }
    return [event for event in events if event.id not in superseded_ids]


def _entry_methodology_status(event: SimulationCostEvent | None) -> str:
    if event is None:
        return "NOT_TESTED"
    if event.calculation_version == LONG_HOLD_ENTRY_COST_CALCULATION_VERSION:
        return "VALID"
    return "LEGACY_METHODOLOGY"


def _entry_cost_bp(
    event: SimulationCostEvent | None,
    position_quantity: Decimal | None,
    reference_price: Decimal | None,
) -> Decimal | None:
    if event is None:
        return None
    raw_bp = (event.evidence or {}).get("execution_cost_bp")
    try:
        parsed = Decimal(str(raw_bp)) if raw_bp is not None else None
    except (ArithmeticError, ValueError):
        parsed = None
    if parsed is not None:
        return parsed
    reference_notional = (
        position_quantity * reference_price
        if position_quantity is not None and reference_price is not None
        else None
    )
    if reference_notional is None or reference_notional <= 0 or event.cost_usd is None:
        return None
    return event.cost_usd / reference_notional * Decimal("10000")


def _legacy_entry_audit(
    event: SimulationCostEvent | None,
    leg: CohortLeg,
    cost_bp: Decimal | None,
) -> dict[str, Any] | None:
    if _entry_methodology_status(event) != "LEGACY_METHODOLOGY" or event is None:
        return None
    return {
        "event_id": event.id,
        "event_timestamp_utc": _scalar(event.event_timestamp),
        "position_quantity": _scalar(event.position_quantity or leg.position_quantity),
        "reference_price": _scalar(event.reference_price or leg.entry_reference_price),
        "execution_price": _scalar(leg.entry_vwap),
        "signed_price_deviation_usd": _scalar(event.cost_usd),
        "signed_price_deviation_bp": _scalar(cost_bp),
        "signed_cashflow_usd": _scalar(event.signed_cashflow_usd),
        "calculation_version": event.calculation_version,
        "methodology_status": "LEGACY_METHODOLOGY",
        "metric_semantics": "HISTORICAL_SIGNED_PRICE_DEVIATION",
        "na_reason": "SAME_SNAPSHOT_REFERENCE_QUOTE_UNAVAILABLE",
    }


def _latest_readiness_snapshots(session: Session) -> list[ExperimentReadinessSnapshot]:
    """Read one latest readiness row per asset without loading the append-only history."""
    latest_times = (
        select(
            ExperimentReadinessSnapshot.canonical_asset_id.label("canonical_asset_id"),
            func.max(ExperimentReadinessSnapshot.observed_at).label("observed_at"),
        )
        .group_by(ExperimentReadinessSnapshot.canonical_asset_id)
        .subquery()
    )
    rows = list(
        session.scalars(
            select(ExperimentReadinessSnapshot)
            .join(
                latest_times,
                (
                    ExperimentReadinessSnapshot.canonical_asset_id
                    == latest_times.c.canonical_asset_id
                )
                & (ExperimentReadinessSnapshot.observed_at == latest_times.c.observed_at),
            )
            .order_by(
                ExperimentReadinessSnapshot.canonical_asset_id,
                ExperimentReadinessSnapshot.created_at.desc(),
            )
        )
    )
    latest: dict[str, ExperimentReadinessSnapshot] = {}
    for row in rows:
        latest.setdefault(row.canonical_asset_id, row)
    return list(latest.values())


def _latest_experiment_job_runs(session: Session) -> list[ExperimentJobRun]:
    """Read one latest run per job type from the append-only operational ledger."""
    latest_times = (
        select(
            ExperimentJobRun.job_type.label("job_type"),
            func.max(ExperimentJobRun.scheduled_at).label("scheduled_at"),
        )
        .group_by(ExperimentJobRun.job_type)
        .subquery()
    )
    rows = list(
        session.scalars(
            select(ExperimentJobRun)
            .join(
                latest_times,
                (ExperimentJobRun.job_type == latest_times.c.job_type)
                & (ExperimentJobRun.scheduled_at == latest_times.c.scheduled_at),
            )
            .order_by(ExperimentJobRun.job_type, ExperimentJobRun.created_at.desc())
        )
    )
    latest: dict[str, ExperimentJobRun] = {}
    for row in rows:
        latest.setdefault(row.job_type, row)
    return list(latest.values())


def _variational_quote_analysis(evidence: Any) -> dict[str, str] | None:
    if not isinstance(evidence, dict):
        return None
    event = evidence.get("variational_funding_event")
    if not isinstance(event, dict):
        return None
    basis = str(event.get("basis", "")).casefold()
    field_pair = (
        ("long_rate", "short_rate") if basis == "rates" else ("long_points", "short_points")
    )
    long_raw = event.get(field_pair[0])
    short_raw = event.get(field_pair[1])
    if long_raw is None or short_raw is None:
        return None
    try:
        analysis = variational_bilateral_quote_analysis(
            Decimal(str(long_raw)), Decimal(str(short_raw)), basis
        )
    except (ValueError, TypeError):
        return None
    analysis.update(
        {
            "source_event_stage": str(evidence.get("variational_funding_event_stage") or "UNKNOWN"),
            "trade_date": str(event.get("trade_date") or ""),
            "apply_time": str(event.get("apply_time") or ""),
        }
    )
    return analysis


class FixtureRepository:
    def platform_metric_history(self, days: int = 30) -> list[dict[str, Any]]:
        return []

    def protocol_vault_history(self, days: int = 30) -> list[dict[str, Any]]:
        return []

    def swap_schedules(self) -> dict[str, SwapSchedule]:
        return dict(SWAP_SCHEDULES)

    def swap_schedule_health(self) -> dict[str, Any]:
        return {
            "last_document_sync": None,
            "document_freshness": "NOT_TESTED",
            "parser_status": "NOT_TESTED",
            "auto_verified_count": 0,
            "unresolved_tickers": [],
            "active_version": "BUNDLED_VERIFIED_V1",
        }

    def long_hold_health(self) -> dict[str, Any]:
        return {
            "overall": "NOT_TESTED",
            "last_job_at": None,
            "jobs": {},
            "candidate_count": 6,
            "ready_count": 0,
            "blocked_reasons": ["FIXTURE_ONLY"],
            "calculation_version": EXPERIMENT_VERSION,
        }

    def summary(self) -> dict[str, Any]:
        gross = sum(float(m.get("gross_oi", 0)) for m in MARKETS if m["platform"] == "Variational")
        return {
            "swap_count": 3,
            "gross_oi_usd": f"{gross:.0f}",
            "user_net_exposure_usd": "270000",
            "natural_netting_ratio": "0.9440",
            "volume_24h_usd": "12840000",
            "verified_mappings": 1,
            "ranking": None,
            "ranking_status": "INSUFFICIENT_SAMPLE_SIZE",
            "alerts": ["FIXTURE_DATA", "FUNDING_SCHEMA_UNVERIFIED", "PRODUCTION_LAUNCH_BLOCKED"],
        }

    def assets(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for asset in ASSETS:
            market = next(
                (
                    item
                    for item in MARKETS
                    if item["asset_id"] == asset["id"] and item["platform"] == "Variational"
                ),
                None,
            )
            if market is None:
                continue
            instrument_type, _, classification_status = classify_variational_instrument(
                market["name"]
            )
            long_oi = Decimal(market["long_oi"])
            short_oi = Decimal(market["short_oi"])
            metrics = netting_metrics(long_oi, short_oi)
            result.append(
                {
                    **clone(asset),
                    "platform": "Variational",
                    "market_count": 1,
                    "instrument_type": instrument_type,
                    "classification_status": classification_status,
                    "mark_price": market["mark"],
                    "long_open_interest": market["long_oi"],
                    "short_open_interest": market["short_oi"],
                    "gross_open_interest": market["gross_oi"],
                    **_net_oi_fields(metrics),
                    "volume_24h": None,
                    "freshness": market["freshness"],
                    "updated_at": None,
                    "na_reason": "FIXTURE_ONLY_NO_LIVE_VALIDATION",
                }
            )
        return result

    def asset(self, asset_id: str) -> dict[str, Any] | None:
        asset = next((a for a in ASSETS if a["id"] == asset_id), None)
        if not asset:
            return None
        return {**clone(asset), "markets": [clone(m) for m in MARKETS if m["asset_id"] == asset_id]}

    def markets(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for market in MARKETS:
            instrument_type, basis, classification_status = classify_variational_instrument(
                market["name"]
            )
            long_oi = Decimal(market["long_oi"]) if market.get("long_oi") is not None else None
            short_oi = Decimal(market["short_oi"]) if market.get("short_oi") is not None else None
            metrics = (
                netting_metrics(long_oi, short_oi)
                if long_oi is not None and short_oi is not None
                else None
            )
            row = {
                **clone(market),
                "instrument_type": instrument_type,
                "classification_basis": basis,
                "classification_status": classification_status,
                "market_status": market["status"],
                "mark_price": market["mark"],
                "long_open_interest": market.get("long_oi"),
                "short_open_interest": market.get("short_oi"),
                "gross_open_interest": market.get("gross_oi"),
                **_net_oi_fields(metrics),
                "raw_funding_rate": None,
                "funding_interval_seconds": None,
                "funding_direction_model": "SINGLE_RATE_AMBIGUOUS",
                "base_spread_bps": None,
                "quotes": {"base": None, "size_1k": None, "size_100k": None, "size_1m": None},
                "quote_updated_at": None,
                "na_reason": "FIXTURE_ONLY_NO_LIVE_VALIDATION",
                **evaluate_trading_status(
                    ticker=str(market["symbol"]),
                    instrument_type=instrument_type,
                    now=AS_OF,
                    quote_updated_at=None,
                ).as_public_fields(),
            }
            result.append(row)
        return result

    def observations(self) -> list[dict[str, Any]]:
        return clone(OBSERVATIONS)

    def listings(self) -> list[dict[str, Any]]:
        return clone(LISTINGS)

    def cohorts(self) -> list[dict[str, Any]]:
        return clone(COHORTS)

    def cohort(self, cohort_id: str) -> dict[str, Any] | None:
        return clone(next((c for c in COHORTS if c["id"] == cohort_id), None))

    def evidence(self, cohort_id: str) -> list[dict[str, Any]]:
        return clone(EVIDENCE.get(cohort_id, []))

    def long_hold_experiments(self) -> list[dict[str, Any]]:
        return clone(waiting_experiments())

    def long_hold_experiment(
        self, experiment_id: str, *, include_series: bool = True
    ) -> dict[str, Any] | None:
        record = clone(
            next((item for item in waiting_experiments() if item["id"] == experiment_id), None)
        )
        if record is not None and not include_series:
            record["series"] = []
            record["series_deferred"] = True
        return record

    def long_hold_positions(self, experiment_id: str) -> list[dict[str, Any]]:
        experiment = self.long_hold_experiment(experiment_id)
        return experiment["legs"] if experiment else []

    def long_hold_series(
        self, experiment_id: str, *, compact: bool = False
    ) -> list[dict[str, Any]]:
        return []

    def long_hold_cost_events(self, experiment_id: str) -> list[dict[str, Any]]:
        return []

    def rolling_stats(self) -> dict[str, Any]:
        eligible = [c for c in COHORTS if c["cohort_type"] == "ROLLING_30D" and c["eligibility"]]
        n = len(eligible)
        return {
            "active": 5,
            "completed": 0,
            "eligible": n,
            "incomplete": 3,
            "test_manual": 8,
            "sample_size": n,
            "ranking_allowed": ranking_allowed(n),
            "status": "INSUFFICIENT_SAMPLE_SIZE" if not ranking_allowed(n) else "AVAILABLE",
            "long_win_rate": None,
            "short_win_rate": None,
            "median_all_in_advantage_usd": None,
            "na_reason": "FIXTURE cohorts are TEST and funding direction is unverified",
        }

    def reliability(self) -> dict[str, Any]:
        return {
            "numerator": 0,
            "denominator": 0,
            "rate": None,
            "failure_reasons": {"FUNDING_SCHEMA_UNVERIFIED": 8},
            "na_reason": "No valid scheduled production opportunities in fixture mode",
        }

    def data_health(self) -> dict[str, Any]:
        return {
            "overall": "NOT_TESTED",
            "sources": [
                {"name": "Variational", "status": "NOT_TESTED", "reason": "fixture adapter"},
                {"name": "TradeXYZ", "status": "NOT_TESTED", "reason": "fixture adapter"},
                {
                    "name": "Funding direction",
                    "status": "PAUSED",
                    "reason": "SINGLE_RATE_AMBIGUOUS",
                },
                {
                    "name": "Backup restore",
                    "status": "NOT_TESTED",
                    "reason": "no VPS or object storage",
                },
            ],
            "open_alerts": ["FIXTURE_DATA", "FUNDING_SCHEMA_UNVERIFIED", "SOAK_TEST_NOT_RUN"],
        }


fixture_repository = FixtureRepository()


def _scalar(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _net_oi_fields(metrics: Any | None) -> dict[str, Any]:
    if metrics is None:
        return {
            "user_net_exposure": None,
            "net_open_interest_signed": None,
            "net_open_interest_abs": None,
            "net_open_interest_direction": "UNKNOWN",
            "net_open_interest_ratio": None,
            "natural_netting_ratio": None,
        }
    return {
        "user_net_exposure": _scalar(metrics.user_net_oi),
        "net_open_interest_signed": _scalar(metrics.user_net_oi),
        "net_open_interest_abs": _scalar(metrics.net_exposure_abs),
        "net_open_interest_direction": metrics.net_exposure_direction.value,
        "net_open_interest_ratio": _scalar(metrics.net_exposure_ratio),
        "natural_netting_ratio": _scalar(metrics.natural_netting_ratio),
    }


def _decimal_or_none(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (ValueError, TypeError):
        return None
    return parsed if parsed.is_finite() else None


def _cost_direction(value: Decimal | None) -> str:
    if value is None:
        return "UNKNOWN"
    if value > 0:
        return "PAY"
    if value < 0:
        return "RECEIVE"
    return "BALANCED"


def swap_holding_rate_projection(
    payload: dict[str, Any],
    *,
    capture_status: str,
    retrieved_at: datetime,
    source_timestamp: datetime | None,
) -> dict[str, Any] | None:
    """Normalize a Swap rate capture to a positive-cost public display contract."""
    browser = payload.get("browser_observation")
    if isinstance(browser, dict):
        long_cost = _decimal_or_none(browser.get("long_cost_rate"))
        short_cost = _decimal_or_none(browser.get("short_cost_rate"))
        if long_cost is None or short_cost is None:
            return None
        long_apr = _decimal_or_none(browser.get("long_apr_percent"))
        short_apr = _decimal_or_none(browser.get("short_apr_percent"))
        if long_apr is not None and short_apr is not None:
            long_cost = long_apr / Decimal("100") * (
                Decimal("-1")
                if str(browser.get("long_direction", "")).upper() == "RECEIVE"
                else Decimal("1")
            )
            short_cost = short_apr / Decimal("100") * (
                Decimal("-1")
                if str(browser.get("short_direction", "")).upper() == "RECEIVE"
                else Decimal("1")
            )
            rate_unit = "SIGNED_ANNUAL_COST_DECIMAL_DISPLAYED_APR"
            rate_period_label = "Annualized APR · Daily settlement"
        else:
            rate_unit = "SIGNED_DAILY_COST_DECIMAL"
            rate_period_label = "Daily rate · NOT_ANNUALIZED"
        return {
            "rate_type": "SWAP_FINANCING",
            "raw_rate": None,
            "long_rate": str(long_cost),
            "short_rate": str(short_cost),
            "long_rate_direction": str(
                browser.get("long_direction") or _cost_direction(long_cost)
            ).upper(),
            "short_rate_direction": str(
                browser.get("short_direction") or _cost_direction(short_cost)
            ).upper(),
            "rate_unit": rate_unit,
            "rate_period_seconds": 86400,
            "rate_period_label": rate_period_label,
            "rate_event_stage": str(browser.get("rate_status") or "DISPLAYED_UPCOMING"),
            "rate_source_timestamp": browser.get("observed_at") or _scalar(source_timestamp),
            "rate_retrieved_at": _scalar(retrieved_at),
            "rate_validation_status": capture_status,
            "rate_na_reason": browser.get("na_reason") or "WAITING_VARIATIONAL_APPLIED_EVENT",
            "rate_source": "VARIATIONAL_PUBLIC_SWAP_PAGE",
            "rate_settlement_verified": bool(browser.get("settlement_verified", False)),
            "rate_sign_convention": "POSITIVE_IS_COST_NEGATIVE_IS_INCOME",
        }

    stage = "UPCOMING" if isinstance(payload.get("upcoming"), dict) else "LATEST_APPLIED"
    event = payload.get("upcoming") or payload.get("latest_applied")
    if not isinstance(event, dict):
        return None
    basis = str(event.get("basis", "")).casefold()
    if basis == "rates":
        source_long = _decimal_or_none(event.get("long_rate"))
        source_short = _decimal_or_none(event.get("short_rate"))
        unit = "SIGNED_ANNUAL_COST_DECIMAL_ACT_360"
        period_seconds = 86400
        period_label = "Annualized · Daily settlement · ACT/360"
    elif basis == "points":
        source_long = _decimal_or_none(event.get("long_points"))
        source_short = _decimal_or_none(event.get("short_points"))
        unit = "SIGNED_COST_PRICE_POINTS_PER_POSITION_UNIT"
        period_seconds = 86400
        period_label = "NOT_ANNUALIZED · Daily price points"
    else:
        return None
    if source_long is None or source_short is None:
        return None
    # The official endpoint uses the position holder's cashflow sign. Public Markets
    # uses the opposite, cost-oriented sign so positive always means PAY.
    long_cost = -source_long
    short_cost = -source_short
    return {
        "rate_type": "SWAP_FINANCING",
        "raw_rate": None,
        "long_rate": str(long_cost),
        "short_rate": str(short_cost),
        "long_rate_direction": _cost_direction(long_cost),
        "short_rate_direction": _cost_direction(short_cost),
        "rate_unit": unit,
        "rate_period_seconds": period_seconds,
        "rate_period_label": period_label,
        "rate_event_stage": stage,
        "rate_source_timestamp": event.get("apply_time") or _scalar(source_timestamp),
        "rate_retrieved_at": _scalar(retrieved_at),
        "rate_validation_status": capture_status,
        "rate_na_reason": None if stage == "LATEST_APPLIED" else "UPCOMING_NOT_YET_APPLIED",
        "rate_source": "VARIATIONAL_SWAP_FUNDING_ENDPOINT",
        "rate_settlement_verified": stage == "LATEST_APPLIED",
        "rate_sign_convention": "POSITIVE_IS_COST_NEGATIVE_IS_INCOME",
    }


class DatabaseRepository:
    """Read-only projection over persisted live data; it never falls back to fixture rows."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        connect_args: dict[str, Any] = {}
        if settings.database_url.startswith("postgresql"):
            connect_args["options"] = f"-c statement_timeout={settings.query_timeout_ms}"
        self.engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            connect_args=connect_args,
        )

    def ping(self) -> None:
        with self.engine.connect() as connection:
            connection.execute(select(1))

    def platform_metric_history(self, days: int = 30) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(PlatformMetricDailySnapshot)
                    .order_by(PlatformMetricDailySnapshot.snapshot_date_utc.desc())
                    .limit(days)
                )
            )
        rows.reverse()
        return [
            {
                "snapshot_date_utc": _scalar(row.snapshot_date_utc),
                "retrieved_at": _scalar(row.retrieved_at),
                "user_open_interest_usd": _scalar(row.user_open_interest_usd),
                "total_volume_24h_usd": _scalar(row.total_volume_24h_usd),
                "market_count": row.market_count,
                "source_content_hash": row.source_content_hash,
                "source": row.source,
                "data_quality": row.data_quality,
                "calculation_version": row.calculation_version,
            }
            for row in rows
        ]

    def protocol_vault_history(self, days: int = 30) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(ProtocolVaultDailySnapshot)
                    .order_by(ProtocolVaultDailySnapshot.snapshot_date_utc.desc())
                    .limit(days)
                )
            )
        rows.reverse()
        result: list[dict[str, Any]] = []
        previous: Decimal | None = None
        for row in rows:
            change = row.balance_usdc - previous if previous is not None else None
            positive_change = max(change, Decimal("0")) if change is not None else None
            result.append(
                {
                    "snapshot_date_utc": _scalar(row.snapshot_date_utc),
                    "retrieved_at": _scalar(row.retrieved_at),
                    "balance_usdc": _scalar(row.balance_usdc),
                    "change_usdc": _scalar(change),
                    "positive_change_usdc": _scalar(positive_change),
                    "positive_change_calculation_version": (
                        "protocol-vault-positive-change-v1"
                    ),
                    "source_block_number": row.source_block_number,
                    "wallet_address": row.wallet_address,
                    "token_contract": row.token_contract,
                    "chain": row.chain,
                    "source": row.source,
                    "data_quality": row.data_quality,
                    "calculation_version": row.calculation_version,
                }
            )
            previous = row.balance_usdc
        return result

    def _latest_schedule_versions(self, session: Session) -> dict[str, SwapScheduleVersion]:
        rows = list(
            session.scalars(
                select(SwapScheduleVersion).order_by(
                    SwapScheduleVersion.api_ticker,
                    SwapScheduleVersion.document_retrieved_at.desc(),
                    SwapScheduleVersion.created_at.desc(),
                )
            )
        )
        latest: dict[str, SwapScheduleVersion] = {}
        for row in rows:
            latest.setdefault(row.api_ticker, row)
        return latest

    def swap_schedules(self) -> dict[str, SwapSchedule]:
        registry = dict(SWAP_SCHEDULES)
        with Session(self.engine) as session:
            latest = self._latest_schedule_versions(session)
        for ticker, row in latest.items():
            if (
                row.validation_status != "PASS"
                or row.windows is None
                or row.display_schedule is None
            ):
                registry.pop(ticker, None)
                continue
            registry[ticker] = SwapSchedule(
                windows=tuple((int(window[0]), int(window[1])) for window in row.windows),
                label=row.display_schedule,
                document_market=row.document_market,
                source_url=row.source_url,
                verified_at=_scalar(row.document_retrieved_at),
                match_basis="AUTO_VERIFIED_DOCUMENT",
                document_hash=row.document_hash,
                status_basis="VARIATIONAL_OFFICIAL_DOCUMENT",
                version=f"{row.parser_version}:{row.document_hash[:12]}",
            )
        return registry

    def swap_schedule_health(self) -> dict[str, Any]:
        with Session(self.engine) as session:
            latest_check = session.scalar(
                select(SwapScheduleDocumentCheck).order_by(
                    SwapScheduleDocumentCheck.retrieved_at.desc()
                )
            )
            latest = self._latest_schedule_versions(session)
        unresolved = sorted(
            ticker for ticker, row in latest.items() if row.validation_status != "PASS"
        )
        checked_at = latest_check.retrieved_at if latest_check is not None else None
        if checked_at is not None and checked_at.tzinfo is None:
            checked_at = checked_at.replace(tzinfo=UTC)
        age = datetime.now(UTC) - checked_at.astimezone(UTC) if checked_at else None
        return {
            "last_document_sync": _scalar(latest_check.retrieved_at) if latest_check else None,
            "document_freshness": (
                "FRESH" if age is not None and age.total_seconds() <= 86400 else "STALE"
            )
            if latest_check
            else "NOT_TESTED",
            "parser_status": latest_check.result if latest_check else "NOT_TESTED",
            "auto_verified_count": sum(row.validation_status == "PASS" for row in latest.values()),
            "unresolved_tickers": unresolved,
            "active_version": (
                latest_check.schedule_fingerprint if latest_check else "BUNDLED_VERIFIED_V1"
            ),
        }

    def summary(self) -> dict[str, Any]:
        with Session(self.engine) as session:
            swap_count = session.scalar(select(func.count()).select_from(MarketRegistry)) or 0
            verified = (
                session.scalar(
                    select(func.count())
                    .select_from(AssetMapping)
                    .where(
                        AssetMapping.status.in_(["VERIFIED", "AUTO_VERIFIED", "MANUAL_VERIFIED"])
                    )
                )
                or 0
            )
            open_alerts = list(
                session.scalars(
                    select(Alert.dedupe_key).where(Alert.status == "OPEN").order_by(Alert.severity)
                )
            )
        return {
            "swap_count": swap_count,
            "gross_oi_usd": None,
            "user_net_exposure_usd": None,
            "natural_netting_ratio": None,
            "volume_24h_usd": None,
            "verified_mappings": verified,
            "ranking": None,
            "ranking_status": "INSUFFICIENT_SAMPLE_SIZE",
            "alerts": open_alerts,
            "na_reason": "DERIVED_SUMMARY_NOT_AVAILABLE",
        }

    def latest_swap_holding_rates(self, symbols: Iterable[str]) -> dict[str, dict[str, Any]]:
        requested = sorted({symbol for symbol in symbols if symbol})
        if not requested:
            return {}
        with Session(self.engine) as session:
            captures = list(
                session.scalars(
                    select(ExperimentSourceCapture)
                    .where(
                        ExperimentSourceCapture.provider == "Variational",
                        ExperimentSourceCapture.source_kind == "SWAP_FUNDING",
                        ExperimentSourceCapture.source_key.in_(requested),
                        ExperimentSourceCapture.status.in_(["PASS", "PARTIAL"]),
                    )
                    .order_by(
                        ExperimentSourceCapture.source_key,
                        ExperimentSourceCapture.retrieved_at.desc(),
                    )
                )
            )
        result: dict[str, dict[str, Any]] = {}
        for capture in captures:
            if capture.source_key in result:
                continue
            projection = swap_holding_rate_projection(
                capture.payload,
                capture_status=capture.status,
                retrieved_at=capture.retrieved_at,
                source_timestamp=capture.source_timestamp,
            )
            if projection is not None:
                result[capture.source_key] = projection
        return result

    def assets(self) -> list[dict[str, Any]]:
        markets_by_asset = {
            item["asset_id"]: item for item in self.markets() if item.get("asset_id")
        }
        with Session(self.engine) as session:
            assets = list(session.scalars(select(CanonicalAsset).order_by(CanonicalAsset.symbol)))
            result: list[dict[str, Any]] = []
            for asset in assets:
                mapping = session.scalar(
                    select(AssetMapping)
                    .where(AssetMapping.canonical_asset_id == asset.id)
                    .order_by(AssetMapping.created_at.desc())
                )
                market = markets_by_asset.get(asset.id, {})
                result.append(
                    {
                        "id": asset.id,
                        "name": asset.name,
                        "symbol": asset.symbol,
                        "asset_class": asset.asset_class,
                        "platform": market.get("platform"),
                        "market_count": 1 if market else 0,
                        "instrument_type": market.get("instrument_type", "UNKNOWN"),
                        "classification_status": market.get("classification_status", "NOT_TESTED"),
                        "mark_price": market.get("mark_price"),
                        "long_open_interest": market.get("long_open_interest"),
                        "short_open_interest": market.get("short_open_interest"),
                        "gross_open_interest": market.get("gross_open_interest"),
                        "user_net_exposure": market.get("user_net_exposure"),
                        "net_open_interest_signed": market.get("net_open_interest_signed"),
                        "net_open_interest_abs": market.get("net_open_interest_abs"),
                        "net_open_interest_direction": market.get(
                            "net_open_interest_direction", "UNKNOWN"
                        ),
                        "net_open_interest_ratio": market.get("net_open_interest_ratio"),
                        "natural_netting_ratio": market.get("natural_netting_ratio"),
                        "volume_24h": market.get("volume_24h"),
                        "raw_funding_rate": market.get("raw_funding_rate"),
                        "funding_interval_seconds": market.get("funding_interval_seconds"),
                        "funding_direction_model": market.get(
                            "funding_direction_model", "SINGLE_RATE_AMBIGUOUS"
                        ),
                        "mapping_status": mapping.status if mapping else "NEEDS_REVIEW",
                        "confidence": _scalar(mapping.confidence) if mapping else None,
                        "freshness": market.get("freshness", "STALE_PERSISTED"),
                        "updated_at": market.get("quote_updated_at"),
                        "oi_updated_at": market.get("oi_updated_at"),
                        "na_reason": market.get("na_reason", "NO_PERSISTED_OBSERVATION"),
                    }
                )
            return result

    def asset(self, asset_id: str) -> dict[str, Any] | None:
        asset = next((item for item in self.assets() if item["id"] == asset_id), None)
        if asset is None:
            return None
        asset["markets"] = [item for item in self.markets() if item["asset_id"] == asset_id]
        return asset

    def markets(self) -> list[dict[str, Any]]:
        schedules = self.swap_schedules()
        with Session(self.engine) as session:
            rows = list(session.scalars(select(MarketRegistry).order_by(MarketRegistry.platform)))
            result: list[dict[str, Any]] = []
            for row in rows:
                observation = session.scalar(
                    select(MarketObservation)
                    .where(MarketObservation.market_id == row.id)
                    .order_by(MarketObservation.retrieved_at.desc())
                )
                long_oi = observation.long_open_interest if observation else None
                short_oi = observation.short_open_interest if observation else None
                metrics = (
                    netting_metrics(long_oi, short_oi)
                    if long_oi is not None and short_oi is not None
                    else None
                )
                stored_metrics = observation.metrics if observation else {}
                quotes = stored_metrics.get("quotes") if stored_metrics else None
                quote_updated_at = quotes.get("updated_at") if quotes else None
                freshness = "STALE_PERSISTED" if observation else "QUOTE_UNAVAILABLE"
                trading_status = evaluate_trading_status(
                    ticker=row.source_market_id,
                    instrument_type=row.instrument_type,
                    now=datetime.now(UTC),
                    quote_updated_at=quote_updated_at,
                    schedules=schedules,
                )
                result.append(
                    {
                        "id": row.id,
                        "asset_id": row.canonical_asset_id,
                        "platform": row.platform,
                        "source_market_id": row.source_market_id,
                        "name": row.name,
                        "symbol": row.symbol,
                        "instrument_type": row.instrument_type,
                        "classification_basis": row.classification_basis,
                        "classification_status": row.classification_status,
                        "market_status": row.market_status,
                        "status": row.market_status,
                        "mark_price": _scalar(observation.mark_price) if observation else None,
                        "mark": _scalar(observation.mark_price) if observation else None,
                        "long_open_interest": _scalar(long_oi),
                        "short_open_interest": _scalar(short_oi),
                        "gross_open_interest": _scalar(metrics.gross_oi) if metrics else None,
                        **_net_oi_fields(metrics),
                        "volume_24h": _scalar(observation.volume_24h) if observation else None,
                        "raw_funding_rate": (
                            _scalar(observation.raw_funding_rate) if observation else None
                        ),
                        "funding_interval_seconds": stored_metrics.get("funding_interval_seconds"),
                        "funding_direction_model": stored_metrics.get(
                            "funding_direction_model", "SINGLE_RATE_AMBIGUOUS"
                        ),
                        "base_spread_bps": stored_metrics.get("base_spread_bps"),
                        "quotes": quotes
                        or {"base": None, "size_1k": None, "size_100k": None, "size_1m": None},
                        "quote_updated_at": quote_updated_at,
                        "oi_updated_at": (
                            _scalar(observation.retrieved_at) if observation else None
                        ),
                        "retrieved_at": _scalar(observation.retrieved_at) if observation else None,
                        "freshness": freshness,
                        "na_reason": "UPSTREAM_UNAVAILABLE_USING_PERSISTED_OBSERVATION",
                        **trading_status.as_public_fields(),
                    }
                )
            return result

    def observations(self) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(MarketObservation).order_by(MarketObservation.source_timestamp.desc())
                )
            )
            return [
                {
                    "id": row.id,
                    "market_id": row.market_id,
                    "timestamp": _scalar(row.source_timestamp),
                    "metric": "mark_price",
                    "value": _scalar(row.mark_price),
                    "confidence": row.data_quality,
                    "calculation_version": row.calculation_version,
                }
                for row in rows
            ]

    def listings(self) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(ListingEvent).order_by(
                        ListingEvent.detected_at.desc(),
                        ListingEvent.created_at.desc(),
                        ListingEvent.id.desc(),
                    )
                )
            )
            markets = {
                market.id: market
                for market in session.scalars(
                    select(MarketRegistry).where(MarketRegistry.platform == "Variational")
                )
            }
            latest_mapping: dict[str, AssetMapping] = {}
            for mapping in session.scalars(
                select(AssetMapping).order_by(AssetMapping.created_at.desc())
            ):
                latest_mapping.setdefault(mapping.canonical_asset_id, mapping)
            result: list[dict[str, Any]] = []
            for row in rows:
                market = markets.get(row.market_id)
                if market is None:
                    continue
                row_mapping = latest_mapping.get(market.canonical_asset_id or "")
                result.append(
                    {
                        "id": row.id,
                        "market_id": row.market_id,
                        "event": row.event_type,
                        "detected_at": _scalar(row.detected_at),
                        "tradable_at": _scalar(row.first_valid_tradable_at),
                        "symbol": market.symbol,
                        "name": market.name,
                        "platform": market.platform,
                        "instrument_type": market.instrument_type,
                        "market_status": market.market_status,
                        "first_seen_at": _scalar(market.first_seen_at),
                        "last_seen_at": _scalar(market.last_seen_at),
                        "mapping_status": (
                            row_mapping.status if row_mapping is not None else "NEEDS_REVIEW"
                        ),
                        "evidence_status": "PASS",
                        "official_listing_status": "NOT_TESTED",
                        "validation_status": "PARTIAL",
                        "event_scope": "CARRYSCOPE_MONITORING",
                        "calculation_version": "listing-monitor-v1",
                        "raw_response_id": row.raw_response_id,
                        "na_reason": "OFFICIAL_LISTING_TIME_UNAVAILABLE",
                    }
                )
            return result

    def cohorts(self) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(SimulationCohort).order_by(SimulationCohort.start_date_utc.desc())
                )
            )
            result: list[dict[str, Any]] = []
            for row in rows:
                eligibility = session.scalar(
                    select(CohortEligibility)
                    .where(CohortEligibility.cohort_id == row.id)
                    .order_by(CohortEligibility.created_at.desc())
                )
                result.append(
                    {
                        "id": row.id,
                        "asset_id": row.canonical_asset_id,
                        "cohort_type": row.cohort_type,
                        "run_class": row.run_class,
                        "start": _scalar(row.start_date_utc),
                        "status": row.status,
                        "eligibility": (
                            eligibility.eligible_for_comparison if eligibility else False
                        ),
                        "ineligibility_reasons": eligibility.reasons
                        if eligibility
                        else ["NOT_EVALUATED"],
                        "confidence": row.data_confidence,
                    }
                )
            return result

    def cohort(self, cohort_id: str) -> dict[str, Any] | None:
        cohort = next((item for item in self.cohorts() if item["id"] == cohort_id), None)
        if cohort is None:
            return None
        with Session(self.engine) as session:
            legs = list(session.scalars(select(CohortLeg).where(CohortLeg.cohort_id == cohort_id)))
        cohort["legs"] = {
            f"{leg.venue}_{leg.side}": {
                "status": leg.status,
                "position_quantity": _scalar(leg.position_quantity),
                "target_notional_usd": _scalar(leg.target_notional_usd),
            }
            for leg in legs
        }
        return cohort

    def evidence(self, cohort_id: str) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            leg_ids = list(
                session.scalars(select(CohortLeg.id).where(CohortLeg.cohort_id == cohort_id))
            )
            if not leg_ids:
                return []
            rows = list(
                session.scalars(
                    select(ExecutionEvidence)
                    .where(ExecutionEvidence.leg_id.in_(leg_ids))
                    .order_by(ExecutionEvidence.source_timestamp)
                )
            )
            return [
                {
                    "id": row.id,
                    "leg_id": row.leg_id,
                    "kind": row.evidence_kind,
                    "source_timestamp": _scalar(row.source_timestamp),
                    "reference_mark": _scalar(row.reference_mark),
                    "vwap": _scalar(row.vwap),
                    "quantity": _scalar(row.filled_quantity),
                    "notional_usd": _scalar(row.filled_notional),
                    "execution_cost_usd": _scalar(row.execution_cost_usd),
                    "liquidity_status": row.liquidity_status,
                    "consumed_levels": row.consumed_levels,
                }
                for row in rows
            ]

    def long_hold_experiments(self) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            cohorts = list(
                session.scalars(
                    select(SimulationCohort)
                    .where(SimulationCohort.cohort_type == "LONG_HOLD_SWAP_EXPERIMENT")
                    .order_by(SimulationCohort.created_at)
                )
            )
            assets = {item.id: item for item in session.scalars(select(CanonicalAsset))}
            result: list[dict[str, Any]] = []
            active_asset_ids: set[str] = set()
            active_items_by_asset: dict[str, dict[str, Any]] = {}
            for cohort in cohorts:
                asset = assets.get(cohort.canonical_asset_id)
                active_asset_ids.add(cohort.canonical_asset_id)
                state_rows = list(
                    session.scalars(
                        select(CohortDailyState).where(CohortDailyState.cohort_id == cohort.id)
                    )
                )
                legs_by_day: dict[str, set[str]] = {}
                for state in state_rows:
                    day = state.state_date.date().isoformat()
                    legs_by_day.setdefault(day, set()).add(state.leg_id)
                complete_days = sum(len(leg_ids) == 4 for leg_ids in legs_by_day.values())
                item: dict[str, Any] = {
                    "id": cohort.id,
                    "asset": asset.symbol if asset else cohort.canonical_asset_id,
                    "variational_market": asset.symbol if asset else cohort.canonical_asset_id,
                    "type": cohort.cohort_type,
                    "status": cohort.status,
                    "opened_at": _scalar(cohort.actual_entry_at),
                    "experiment_na_reason": cohort.status_reason
                    or (
                        None if cohort.status == "ACTIVE" else "EXPERIMENT_PREREQUISITES_INCOMPLETE"
                    ),
                    "calculation_version": cohort.calculation_version or EXPERIMENT_VERSION,
                    "data_confidence": cohort.data_confidence,
                    "notice": "模拟实验、未发生真实交易",
                    "sample_size": complete_days,
                    "conclusion_allowed": complete_days >= self.settings.long_hold_preliminary_days,
                    "comparison_allowed": complete_days >= self.settings.long_hold_comparison_days,
                    "phase": "VALIDATED_EXPERIMENT",
                }
                result.append(item)
                active_items_by_asset[cohort.canonical_asset_id] = item
            readiness_rows = _latest_readiness_snapshots(session)
            for row in readiness_rows:
                asset_id = row.canonical_asset_id
                if asset_id in active_asset_ids:
                    active_item = active_items_by_asset.get(asset_id)
                    if active_item is not None:
                        active_item.update(
                            {
                                "tradexyz_market": row.tradexyz_market,
                                "gates": row.gates,
                                "evidence": row.evidence,
                                "readiness_observed_at": _scalar(row.observed_at),
                            }
                        )
                    continue
                asset = assets.get(asset_id)
                result.append(
                    {
                        "id": f"prestart-{row.variational_ticker.lower()}",
                        "asset": asset.symbol if asset else row.variational_ticker,
                        "variational_market": row.variational_ticker,
                        "tradexyz_market": row.tradexyz_market,
                        "type": "LONG_HOLD_SWAP_EXPERIMENT",
                        "status": row.status,
                        "opened_at": None,
                        "experiment_na_reason": row.reason,
                        "calculation_version": row.calculation_version,
                        "data_confidence": "UNVERIFIED",
                        "notice": "预采集阶段，尚未创建模拟持仓",
                        "sample_size": 0,
                        "conclusion_allowed": False,
                        "comparison_allowed": False,
                        "phase": "PRESTART_CAPTURE",
                        "gates": row.gates,
                        "evidence": row.evidence,
                        "readiness_observed_at": _scalar(row.observed_at),
                    }
                )
            result.sort(
                key=lambda item: (
                    0 if item.get("status") == "ACTIVE" else 1,
                    str(item["asset"]),
                )
            )
            return result

    def long_hold_experiment(
        self, experiment_id: str, *, include_series: bool = True
    ) -> dict[str, Any] | None:
        summary = next(
            (item for item in self.long_hold_experiments() if item["id"] == experiment_id), None
        )
        if summary is None:
            return None
        summary["variational_funding_quote_analysis"] = _variational_quote_analysis(
            summary.get("evidence")
        )
        if summary.get("phase") == "PRESTART_CAPTURE":
            summary["legs"] = []
            summary["series"] = []
            summary["cost_event_count"] = 0
        else:
            summary["legs"] = self.long_hold_positions(experiment_id)
            summary["series"] = self.long_hold_series(experiment_id) if include_series else []
            summary["series_deferred"] = not include_series
            summary["cost_event_count"] = (
                len(self.long_hold_cost_events(experiment_id)) if include_series else None
            )
            if not include_series:
                return summary
            daily_by_leg: dict[str, dict[str, Decimal]] = {}
            for point in summary["series"]:
                value = point.get("cumulative_funding_cost_usd")
                if value is None:
                    continue
                day = str(point["timestamp"])[:10]
                daily_by_leg.setdefault(str(point["leg_id"]), {})[day] = Decimal(str(value))
            statistics: dict[str, Any] = {}
            day_sets = [set(values) for values in daily_by_leg.values()]
            overlapping_days = set.intersection(*day_sets) if day_sets else set()
            union_days = set.union(*day_sets) if day_sets else set()
            for leg_id, values in daily_by_leg.items():
                ordered = [values[day] for day in sorted(overlapping_days)]
                increments = [
                    ordered[index] - ordered[index - 1] for index in range(1, len(ordered))
                ]
                statistics[leg_id] = asdict(stability_metrics(increments))
            coverage = (
                Decimal(len(overlapping_days)) / Decimal(len(union_days))
                if union_days
                else Decimal("0")
            )
            summary["stability"] = {
                "basis": "OVERLAPPING_COMPLETE_DAILY_FUNDING_COST_INCREMENTS",
                "overlapping_days": len(overlapping_days),
                "coverage_ratio": str(coverage),
                "legs": statistics,
                "preliminary_allowed": len(overlapping_days)
                >= self.settings.long_hold_preliminary_days,
                "comparison_allowed": len(overlapping_days)
                >= self.settings.long_hold_comparison_days
                and coverage >= Decimal("0.95"),
            }
        return summary

    def long_hold_positions(self, experiment_id: str) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            legs = list(
                session.scalars(
                    select(CohortLeg)
                    .where(CohortLeg.cohort_id == experiment_id)
                    .order_by(CohortLeg.venue, CohortLeg.side)
                )
            )
            result = []
            for leg in legs:
                events = list(
                    session.scalars(
                        select(SimulationCostEvent).where(SimulationCostEvent.leg_id == leg.id)
                    )
                )
                effective_events = _effective_cost_events(events)
                effective_entry = next(
                    (
                        event
                        for event in sorted(
                            effective_events,
                            key=lambda item: item.created_at,
                            reverse=True,
                        )
                        if event.event_type == "ENTRY_SLIPPAGE"
                    ),
                    None,
                )
                entry_methodology_status = _entry_methodology_status(effective_entry)
                funding = sum(
                    (
                        event.cost_usd or Decimal("0")
                        for event in effective_events
                        if event.event_type == "FUNDING_PAYMENT"
                    ),
                    Decimal("0"),
                )
                recorded_entry_slippage = sum(
                    (
                        event.cost_usd or Decimal("0")
                        for event in effective_events
                        if event.event_type == "ENTRY_SLIPPAGE"
                    ),
                    Decimal("0"),
                )
                trading_fees = sum(
                    (
                        event.cost_usd or Decimal("0")
                        for event in effective_events
                        if event.event_type == "TRADING_FEE"
                    ),
                    Decimal("0"),
                )
                comparable_entry_slippage: Decimal | None = (
                    recorded_entry_slippage if entry_methodology_status == "VALID" else None
                )
                comparable_execution: Decimal | None = (
                    comparable_entry_slippage + trading_fees
                    if comparable_entry_slippage is not None
                    else None
                )
                latest_state = session.scalar(
                    select(CohortDailyState)
                    .where(CohortDailyState.leg_id == leg.id)
                    .order_by(CohortDailyState.state_date.desc())
                )
                latest_funding = next(
                    (
                        event
                        for event in sorted(
                            effective_events,
                            key=lambda item: item.event_timestamp,
                            reverse=True,
                        )
                        if event.event_type == "FUNDING_PAYMENT"
                    ),
                    None,
                )
                entry_evidence = session.scalar(
                    select(ExecutionEvidence)
                    .where(ExecutionEvidence.leg_id == leg.id)
                    .order_by(ExecutionEvidence.source_timestamp.desc())
                )
                entry_reference = (
                    effective_entry.reference_price
                    if effective_entry and effective_entry.reference_price is not None
                    else leg.entry_reference_price
                )
                # V2 stores the reference notional explicitly. Legacy events stored
                # filled notional, so derive their comparison denominator from the
                # immutable fixed quantity and recorded reference instead.
                entry_reference_notional = (
                    effective_entry.notional_usd
                    if effective_entry
                    and effective_entry.calculation_version
                    == LONG_HOLD_ENTRY_COST_CALCULATION_VERSION
                    and effective_entry.notional_usd is not None
                    else (
                        leg.position_quantity * entry_reference
                        if leg.position_quantity is not None and entry_reference is not None
                        else None
                    )
                )
                recorded_entry_cost_bp = _entry_cost_bp(
                    effective_entry,
                    leg.position_quantity,
                    entry_reference,
                )
                legacy_entry_audit = _legacy_entry_audit(
                    effective_entry,
                    leg,
                    recorded_entry_cost_bp,
                )
                latest_cashflow = latest_funding.signed_cashflow_usd if latest_funding else None
                latest_direction = (
                    "RECEIVE"
                    if latest_cashflow is not None and latest_cashflow > 0
                    else "PAY"
                    if latest_cashflow is not None and latest_cashflow < 0
                    else "BALANCED"
                    if latest_cashflow == 0
                    else "UNKNOWN"
                )
                result.append(
                    {
                        "id": leg.id,
                        "venue": leg.venue,
                        "side": leg.side,
                        "market": leg.source_market_id,
                        "status": leg.status,
                        "opened_at": _scalar(leg.opened_at),
                        "initial_cash_usd": _scalar(leg.initial_cash_usd),
                        "initial_margin_usd": _scalar(leg.initial_margin_usd),
                        "target_notional_usd": _scalar(leg.target_notional_usd),
                        "actual_leverage": _scalar(leg.actual_leverage),
                        "configured_leverage_limit": _scalar(leg.configured_leverage_limit),
                        "position_quantity": _scalar(leg.position_quantity),
                        "settlement_currency": leg.settlement_currency,
                        "contract_multiplier": _scalar(leg.contract_multiplier),
                        "entry_reference_price": _scalar(leg.entry_reference_price),
                        "entry_mark": _scalar(leg.entry_mark),
                        "entry_vwap": _scalar(leg.entry_vwap),
                        "entry_cost_reference_price": _scalar(entry_reference),
                        "entry_reference_notional_usd": _scalar(entry_reference_notional),
                        "entry_execution_cost_usd": _scalar(
                            effective_entry.cost_usd
                            if effective_entry and entry_methodology_status == "VALID"
                            else None
                        ),
                        "entry_execution_cost_bp": _scalar(
                            recorded_entry_cost_bp if entry_methodology_status == "VALID" else None
                        ),
                        "entry_trading_fee_usd": _scalar(trading_fees),
                        "entry_total_cost_usd": _scalar(
                            (effective_entry.cost_usd or Decimal("0")) + trading_fees
                            if effective_entry and entry_methodology_status == "VALID"
                            else None
                        ),
                        "entry_quote_time": _scalar(
                            entry_evidence.source_timestamp if entry_evidence else None
                        ),
                        "entry_data_status": entry_methodology_status,
                        "entry_calculation_version": (
                            effective_entry.calculation_version if effective_entry else None
                        ),
                        "entry_reference_price_source": (
                            effective_entry.evidence.get("reference_price_source")
                            if effective_entry
                            else None
                        ),
                        "entry_cost_na_reason": (
                            "SAME_SNAPSHOT_REFERENCE_QUOTE_UNAVAILABLE"
                            if entry_methodology_status == "LEGACY_METHODOLOGY"
                            else None
                        ),
                        "legacy_entry_audit": legacy_entry_audit,
                        "cumulative_funding_cost_usd": _scalar(funding),
                        "cumulative_entry_slippage_usd": _scalar(comparable_entry_slippage),
                        "cumulative_trading_fee_usd": _scalar(trading_fees),
                        "cumulative_execution_cost_usd": _scalar(comparable_execution),
                        "total_cost_usd": _scalar(
                            funding + comparable_execution
                            if comparable_execution is not None
                            else None
                        ),
                        "total_cost_status": (
                            "VALID" if comparable_execution is not None else "PARTIAL"
                        ),
                        "total_cost_na_reason": (
                            None
                            if comparable_execution is not None
                            else "LEGACY_ENTRY_COST_NOT_COMPARABLE"
                        ),
                        "current_funding_rate": _scalar(latest_funding.raw_rate)
                        if latest_funding
                        else None,
                        "current_funding_cashflow_direction": latest_direction,
                        "current_funding_cashflow_usd": _scalar(latest_cashflow),
                        "current_funding_cost_usd": _scalar(
                            latest_funding.cost_usd if latest_funding else None
                        ),
                        "funding_period": latest_funding.period_seconds if latest_funding else None,
                        "simulated_equity_usd": (
                            latest_state.values.get("simulated_equity_usd")
                            if latest_state
                            else None
                        ),
                        "hypothetical_negative_equity": bool(
                            latest_state and latest_state.values.get("hypothetical_negative_equity")
                        ),
                        "evidence_status": leg.execution_evidence_status or "NOT_TESTED",
                    }
                )
            return result

    def long_hold_series(
        self, experiment_id: str, *, compact: bool = False
    ) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(CohortDailyState)
                    .where(CohortDailyState.cohort_id == experiment_id)
                    .order_by(CohortDailyState.state_date)
                )
            )
            leg_ids = {row.leg_id for row in rows}
            legs = (
                {
                    leg.id: leg
                    for leg in session.scalars(
                        select(CohortLeg).where(CohortLeg.id.in_(leg_ids))
                    )
                }
                if not compact
                else {}
            )
            events = list(
                session.scalars(
                    select(SimulationCostEvent)
                    .where(SimulationCostEvent.leg_id.in_(leg_ids))
                    .order_by(SimulationCostEvent.event_timestamp)
                )
            ) if leg_ids else []
        events_by_leg: dict[str, list[SimulationCostEvent]] = {}
        for event in _effective_cost_events(events):
            events_by_leg.setdefault(event.leg_id, []).append(event)
        cursors: dict[str, int] = {}
        cumulative_costs: dict[str, Decimal] = {}
        cumulative_cashflows: dict[str, Decimal] = {}
        cumulative_funding_costs: dict[str, Decimal] = {}
        legacy_entry_by_leg: dict[str, bool] = {}
        result: list[dict[str, Any]] = []
        for row in rows:
            leg_events = events_by_leg.get(row.leg_id, [])
            cursor = cursors.get(row.leg_id, 0)
            total_cost = cumulative_costs.get(row.leg_id, Decimal("0"))
            cashflow = cumulative_cashflows.get(row.leg_id, Decimal("0"))
            funding_cost = cumulative_funding_costs.get(row.leg_id, Decimal("0"))
            has_legacy_entry = legacy_entry_by_leg.get(row.leg_id, False)
            while (
                cursor < len(leg_events)
                and leg_events[cursor].event_timestamp <= row.state_date
            ):
                event = leg_events[cursor]
                total_cost += event.cost_usd or Decimal("0")
                cashflow += event.signed_cashflow_usd or Decimal("0")
                if event.event_type == "FUNDING_PAYMENT":
                    funding_cost += event.cost_usd or Decimal("0")
                if (
                    event.event_type == "ENTRY_SLIPPAGE"
                    and _entry_methodology_status(event) == "LEGACY_METHODOLOGY"
                ):
                    has_legacy_entry = True
                cursor += 1
            cursors[row.leg_id] = cursor
            cumulative_costs[row.leg_id] = total_cost
            cumulative_cashflows[row.leg_id] = cashflow
            cumulative_funding_costs[row.leg_id] = funding_cost
            legacy_entry_by_leg[row.leg_id] = has_legacy_entry
            if compact:
                result.append(
                    {
                        "leg_id": row.leg_id,
                        "timestamp": _scalar(row.state_date),
                        "cumulative_funding_cost_usd": _scalar(funding_cost),
                    }
                )
                continue
            comparable_cost: Decimal | None = None if has_legacy_entry else total_cost
            leg = legs.get(row.leg_id)
            pnl = row.values.get("unrealized_pnl_usd")
            equity = (
                leg.initial_cash_usd + Decimal(str(pnl)) + cashflow
                if leg is not None and leg.initial_cash_usd is not None and pnl is not None
                else None
            )
            result.append(
                {
                    "id": row.id,
                    "leg_id": row.leg_id,
                    "timestamp": _scalar(row.state_date),
                    **row.values,
                    "cumulative_cost_usd": _scalar(comparable_cost),
                    "cumulative_cost_status": "PARTIAL" if has_legacy_entry else "VALID",
                    "cumulative_cost_na_reason": (
                        "LEGACY_ENTRY_COST_NOT_COMPARABLE" if has_legacy_entry else None
                    ),
                    "cumulative_cashflow_usd": _scalar(cashflow),
                    "cumulative_funding_cost_usd": _scalar(funding_cost),
                    "simulated_equity_usd": _scalar(equity),
                    "hypothetical_negative_equity": equity < 0 if equity is not None else None,
                    "series_basis": "RESTATED_EFFECTIVE_LEDGER",
                    "series_calculation_version": "effective-ledger-series-v1",
                    "recorded_values": dict(row.values),
                    "calculation_version": row.calculation_version,
                }
            )
        return result

    def long_hold_cost_events(self, experiment_id: str) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            legs = list(
                session.scalars(select(CohortLeg).where(CohortLeg.cohort_id == experiment_id))
            )
            leg_ids = [leg.id for leg in legs]
            if not leg_ids:
                return []
            rows = list(
                session.scalars(
                    select(SimulationCostEvent)
                    .where(SimulationCostEvent.leg_id.in_(leg_ids))
                    .order_by(SimulationCostEvent.event_timestamp, SimulationCostEvent.id)
                )
            )
        legs_by_id = {leg.id: leg for leg in legs}
        superseded_by = {
            row.supersedes_event_id: row.id for row in rows if row.supersedes_event_id is not None
        }
        result: list[dict[str, Any]] = []
        for row in rows:
            leg = legs_by_id[row.leg_id]
            methodology_status = (
                _entry_methodology_status(row)
                if row.event_type == "ENTRY_SLIPPAGE"
                else "NOT_APPLICABLE"
            )
            cost_bp = (
                _entry_cost_bp(
                    row, row.position_quantity or leg.position_quantity, row.reference_price
                )
                if row.event_type == "ENTRY_SLIPPAGE"
                else None
            )
            result.append(
                {
                    "event_id": row.id,
                    "experiment_id": experiment_id,
                    "leg_id": row.leg_id,
                    "venue": row.venue,
                    "side": row.side,
                    "event_type": row.event_type,
                    "source_event_identity": row.source_event_identity,
                    "event_timestamp_utc": _scalar(row.event_timestamp),
                    "period_start_utc": _scalar(row.period_start),
                    "period_end_utc": _scalar(row.period_end),
                    "raw_rate": _scalar(row.raw_rate),
                    "period_seconds": row.period_seconds,
                    "position_quantity": _scalar(row.position_quantity),
                    "reference_price": _scalar(row.reference_price),
                    "notional_usd": _scalar(row.notional_usd),
                    "signed_cashflow_usd": _scalar(row.signed_cashflow_usd),
                    "cost_usd": _scalar(row.cost_usd),
                    "calculation_version": row.calculation_version,
                    "raw_response_id": row.raw_response_id,
                    "supersedes_event_id": row.supersedes_event_id,
                    "superseded_by_event_id": superseded_by.get(row.id),
                    "is_effective": row.id not in superseded_by,
                    "evidence_status": row.evidence.get("status", "NOT_TESTED"),
                    "execution_price": _scalar(leg.entry_vwap)
                    if row.event_type == "ENTRY_SLIPPAGE"
                    else None,
                    "cost_bp": _scalar(cost_bp),
                    "methodology_status": methodology_status,
                    "metric_semantics": (
                        "HISTORICAL_SIGNED_PRICE_DEVIATION"
                        if methodology_status == "LEGACY_METHODOLOGY"
                        else "DIRECTIONAL_ENTRY_EXECUTION_COST"
                        if methodology_status == "VALID"
                        else None
                    ),
                }
            )
        return result

    def long_hold_health(self) -> dict[str, Any]:
        with Session(self.engine) as session:
            latest_job = session.scalar(
                select(ExperimentJobRun)
                .order_by(ExperimentJobRun.scheduled_at.desc())
                .limit(1)
            )
            latest_by_job = {
                row.job_type: row for row in _latest_experiment_job_runs(session)
            }
            latest_assets = {
                row.canonical_asset_id: row for row in _latest_readiness_snapshots(session)
            }
        expected_jobs = {
            "experiment-discover",
            "experiment-open",
            "experiment-variational-funding",
            "experiment-funding",
            "experiment-value",
            "experiment-reconcile",
        }
        latest_statuses = {row.status for row in latest_by_job.values()}
        if not latest_by_job:
            overall = "NOT_TESTED"
        elif "FAILED" in latest_statuses:
            overall = "FAIL"
        elif set(latest_by_job) != expected_jobs or latest_statuses & {"BLOCKED", "PARTIAL"}:
            overall = "PARTIAL"
        else:
            overall = "PASS"
        return {
            "overall": overall,
            "last_job_at": _scalar(latest_job.finished_at) if latest_job else None,
            "jobs": {
                name: {
                    "status": row.status,
                    "reason": row.reason,
                    "scheduled_at": _scalar(row.scheduled_at),
                    "rows_written": row.rows_written,
                }
                for name, row in latest_by_job.items()
            },
            "candidate_count": len(latest_assets),
            "ready_count": sum(row.status == "READY" for row in latest_assets.values()),
            "blocked_reasons": sorted(
                {row.reason for row in latest_assets.values() if row.reason is not None}
            ),
            "calculation_version": EXPERIMENT_VERSION,
        }

    def rolling_stats(self) -> dict[str, Any]:
        records = [item for item in self.cohorts() if item["cohort_type"] == "ROLLING_30D"]
        eligible = [item for item in records if item["eligibility"]]
        n = len(eligible)
        return {
            "active": sum(item["status"] == "ACTIVE" for item in records),
            "completed": sum(item["status"] == "COMPLETED" for item in records),
            "eligible": n,
            "incomplete": sum(item["status"] in {"INCOMPLETE", "FAILED"} for item in records),
            "sample_size": n,
            "ranking_allowed": ranking_allowed(n),
            "status": "AVAILABLE" if ranking_allowed(n) else "INSUFFICIENT_SAMPLE_SIZE",
            "long_win_rate": None,
            "short_win_rate": None,
            "median_all_in_advantage_usd": None,
            "na_reason": None if ranking_allowed(n) else "SAMPLE_SIZE_BELOW_10",
        }

    def reliability(self) -> dict[str, Any]:
        with Session(self.engine) as session:
            opportunities = list(session.scalars(select(ScheduledOpportunity)))
        denominator = len(opportunities)
        numerator = sum(item.status == "COMPLETED" for item in opportunities)
        failure_reasons: dict[str, int] = {}
        for item in opportunities:
            if item.failure_reason:
                failure_reasons[item.failure_reason] = (
                    failure_reasons.get(item.failure_reason, 0) + 1
                )
        return {
            "numerator": numerator,
            "denominator": denominator,
            "rate": str(Decimal(numerator) / Decimal(denominator)) if denominator else None,
            "failure_reasons": failure_reasons,
            "na_reason": None if denominator else "NO_SCHEDULED_PRODUCTION_OPPORTUNITIES",
        }

    def data_health(self) -> dict[str, Any]:
        with Session(self.engine) as session:
            last_run = session.scalar(select(IngestRun).order_by(IngestRun.scheduled_at.desc()))
            last_observation_success = session.scalar(
                select(IngestRun)
                .where(
                    IngestRun.job_type == "observation",
                    IngestRun.status.in_(("COMPLETE", "FIXTURE_COMPLETE")),
                )
                .order_by(IngestRun.scheduled_at.desc())
            )
            last_observation_failure = session.scalar(
                select(IngestRun)
                .where(IngestRun.job_type == "observation", IngestRun.status == "FAILED")
                .order_by(IngestRun.scheduled_at.desc())
            )
            alerts = list(session.scalars(select(Alert).where(Alert.status == "OPEN")))
        now = datetime.now(UTC)
        observation_time = (
            last_observation_success.finished_at or last_observation_success.scheduled_at
            if last_observation_success
            else None
        )
        if observation_time and observation_time.tzinfo is None:
            observation_time = observation_time.replace(tzinfo=UTC)
        observation_age = (now - observation_time).total_seconds() if observation_time else None
        observation_status = (
            "PASS"
            if observation_age is not None and observation_age <= 7200
            else "PARTIAL"
            if observation_time
            else "NOT_TESTED"
        )
        open_alerts = [item.dedupe_key for item in alerts]
        if observation_status != "PASS":
            open_alerts.append("OBSERVATION_PIPELINE_STALE")
        return {
            "overall": "PENDING" if last_run else "NOT_TESTED",
            "last_ingest": _scalar(last_run.finished_at) if last_run else None,
            "sources": [],
            "open_alerts": sorted(set(open_alerts)),
            "observation_pipeline": {
                "status": observation_status,
                "last_success_at": _scalar(observation_time),
                "last_failure_at": (
                    _scalar(last_observation_failure.finished_at)
                    if last_observation_failure
                    else None
                ),
                "age_seconds": str(observation_age) if observation_age is not None else None,
                "stale_after_seconds": 7200,
                "schema_parser_status": ("PASS" if observation_status == "PASS" else "PARTIAL"),
            },
            "na_reason": None if last_run else "NO_LIVE_INGEST_EVIDENCE",
        }


def repository_for(settings: Settings) -> FixtureRepository | DatabaseRepository:
    if settings.data_mode == "fixture":
        return fixture_repository
    return DatabaseRepository(settings)
