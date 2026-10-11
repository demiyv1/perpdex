from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from carryscope.browser_funding import parse_visible_funding
from carryscope.config import Settings
from carryscope.long_hold import EXPERIMENT_VERSION, DirectionalRate, VariationalFundingEnvelope
from carryscope.long_hold_engine import (
    _funding_reference_observation,
    _next_variational_funding_sync_after,
    _variational_funding_capture_is_current,
    run_experiment_job,
)
from carryscope.market_data import LONG_HOLD_ENTRY_COST_CALCULATION_VERSION
from carryscope.models import (
    Base,
    CanonicalAsset,
    CohortDailyState,
    CohortLeg,
    ExperimentJobRun,
    ExperimentReadinessSnapshot,
    ExperimentSourceCapture,
    MarketObservation,
    MarketRegistry,
    SimulationCohort,
    SimulationCostEvent,
)
from carryscope.providers import (
    ProviderSnapshot,
    ProviderUnavailable,
    VariationalStats,
    content_hash,
    schema_fingerprint,
    variational_schema_fingerprint,
)
from carryscope.repository import DatabaseRepository


class FakeXYZ:
    def __init__(self) -> None:
        self.context_requests = 0
        self.l2_requests = 0

    def meta_and_asset_contexts(self) -> tuple[dict[str, object], list[dict[str, str]]]:
        self.context_requests += 1
        return {"universe": [{"name": "GOLD", "deployerFeeScale": "0", "szDecimals": 4}]}, [
            {"markPx": "100", "oraclePx": "100", "funding": "0.0001"}
        ]

    def perp_dex_status(self) -> dict[str, object]:
        return {"deployerFeeScale": "0", "growthMode": False}

    def market_context(self, coin: str) -> dict[str, object]:
        assert coin == "GOLD"
        return {
            "coin": coin,
            "mark_price": Decimal("100"),
            "oracle_price": Decimal("100"),
            "funding_rate": Decimal("0.0001"),
            "metadata": {"name": "GOLD", "szDecimals": 4},
        }

    def l2_book(self, coin: str) -> dict[str, object]:
        self.l2_requests += 1
        assert coin == "GOLD"
        return {
            "time": int(NOW.timestamp() * 1000),
            "levels": [
                [{"px": "99.9", "sz": "20000"}],
                [{"px": "100.1", "sz": "20000"}],
            ],
        }

    def funding_history(
        self, coin: str, start_time_ms: int, end_time_ms: int | None = None
    ) -> list[dict[str, object]]:
        return []


class BlockedFunding:
    def get(self, ticker: str) -> VariationalFundingEnvelope:
        raise ProviderUnavailable("WAITING_VARIATIONAL_RATE_SOURCE")


class ReadyFunding:
    def get(self, ticker: str) -> VariationalFundingEnvelope:
        rate = DirectionalRate(
            long_rate=Decimal("0.0002"),
            short_rate=Decimal("-0.0001"),
            basis="rates",
            trade_date="2026-09-14",
            apply_time=NOW,
            close_price=Decimal("100"),
        )
        return VariationalFundingEnvelope(upcoming=rate, latest_applied=None)


class AppliedFunding:
    def get(self, ticker: str) -> VariationalFundingEnvelope:
        rate = DirectionalRate(
            long_rate=Decimal("-0.072"),
            short_rate=Decimal("0.036"),
            basis="rates",
            trade_date="2026-09-14",
            apply_time=NOW + timedelta(minutes=5),
            close_price=None,
        )
        return VariationalFundingEnvelope(upcoming=None, latest_applied=rate)


class AppliedPointsFunding:
    def get(self, ticker: str) -> VariationalFundingEnvelope:
        event = DirectionalRate(
            long_points=Decimal("0.01"),
            short_points=Decimal("-0.01"),
            basis="points",
            trade_date="2026-09-14",
            apply_time=NOW.replace(hour=21, minute=5),
            close_price=Decimal("100"),
        )
        return VariationalFundingEnvelope(upcoming=None, latest_applied=event)


NOW = datetime(2026, 9, 14, 14, 0, tzinfo=UTC)


def test_funding_reference_falls_back_to_real_retrieval_time(tmp_path: object) -> None:
    _, engine = _database(tmp_path)
    with Session(engine) as session:
        observation = session.get(MarketObservation, "obs-xaus")
        assert observation is not None
        observation.source_timestamp = None
        observation.retrieved_at = NOW.replace(minute=4)
        session.commit()
        reference = _funding_reference_observation(
            session, "variational:XAUS", NOW.replace(minute=5), 600
        )
        assert reference is not None
        assert reference[0] == Decimal("100")
        assert reference[1] == NOW.replace(minute=4)
        assert reference[2] == "obs-xaus"


def test_variational_funding_sync_uses_et_and_skips_weekend() -> None:
    summer_before_close = datetime(2026, 9, 14, 20, 0, tzinfo=UTC)
    assert _next_variational_funding_sync_after(summer_before_close) == datetime(
        2026, 9, 14, 21, 5, tzinfo=UTC
    )
    friday_after_close = datetime(2026, 9, 18, 21, 6, tzinfo=UTC)
    assert _next_variational_funding_sync_after(friday_after_close) == datetime(
        2026, 9, 21, 21, 5, tzinfo=UTC
    )
    winter_before_close = datetime(2026, 12, 7, 21, 0, tzinfo=UTC)
    assert _next_variational_funding_sync_after(winter_before_close) == datetime(
        2026, 12, 7, 22, 5, tzinfo=UTC
    )


def test_variational_daily_capture_stays_current_until_next_weekday_sync() -> None:
    captured = datetime(2026, 9, 18, 21, 5, tzinfo=UTC)
    capture = ExperimentSourceCapture(
        id="friday-funding",
        provider="Variational",
        source_kind="SWAP_FUNDING",
        source_key="XAUS",
        source_timestamp=captured,
        retrieved_at=captured,
        status="PASS",
        content_hash="hash",
        schema_fingerprint="schema",
        payload={},
        error_reason=None,
    )
    assert _variational_funding_capture_is_current(
        capture, datetime(2026, 9, 21, 21, 4, tzinfo=UTC), 7200
    )
    assert not _variational_funding_capture_is_current(
        capture, datetime(2026, 9, 21, 23, 6, tzinfo=UTC), 7200
    )


class FakeMarket:
    def __init__(self, observed_at: datetime = NOW) -> None:
        self.observed_at = observed_at
        self.requests = 0

    def snapshot(self, *, force: bool = False) -> ProviderSnapshot:
        self.requests += 1
        payload = {
            "total_volume_24h": "1",
            "cumulative_volume": "1",
            "tvl": "1",
            "open_interest": "2",
            "num_markets": 1,
            "loss_refund": {},
            "listings": [
                {
                    "ticker": "XAUS",
                    "name": "Swap on Gold",
                    "mark_price": "100",
                    "volume_24h": "1",
                    "open_interest": {
                        "long_open_interest": "1",
                        "short_open_interest": "1",
                    },
                    "funding_rate": "0",
                    "funding_interval_s": 0,
                    "base_spread_bps": "1",
                    "quotes": {
                        "updated_at": self.observed_at.isoformat(),
                        "size_1k": {"bid": "99.99", "ask": "100.01"},
                        "size_1m": {"bid": "99.90", "ask": "100.12"},
                    },
                }
            ],
        }
        return ProviderSnapshot(
            payload=payload,
            stats=VariationalStats.model_validate(payload),
            retrieved_at=self.observed_at,
            source_response_at=self.observed_at,
            response_headers={},
            content_hash=content_hash(payload),
            schema_fingerprint=variational_schema_fingerprint(payload),
            upstream_request_count=1,
        )


def _database(tmp_path: object) -> tuple[str, object]:
    url = f"sqlite+pysqlite:///{tmp_path}/experiment.sqlite"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            CanonicalAsset(
                id="variational:XAUS",
                canonical_identity="variational:XAUS",
                symbol="XAUS",
                name="Swap on Gold",
                asset_class="COMMODITY",
            )
        )
        session.add(
            MarketRegistry(
                id="variational:XAUS",
                canonical_asset_id="variational:XAUS",
                platform="Variational",
                source_market_id="XAUS",
                symbol="XAUS",
                name="Swap on Gold",
                instrument_type="SWAP",
                classification_basis="NAME_PREFIX",
                classification_status="PARTIAL",
                market_status="OBSERVED",
                first_seen_at=NOW,
                last_seen_at=NOW,
            )
        )
        session.add(
            MarketObservation(
                id="obs-xaus",
                market_id="variational:XAUS",
                raw_response_id="raw-placeholder",
                source_timestamp=NOW,
                retrieved_at=NOW,
                mark_price=Decimal("100"),
                long_open_interest=Decimal("1"),
                short_open_interest=Decimal("1"),
                aggregate_open_interest=Decimal("2"),
                volume_24h=Decimal("1"),
                raw_funding_rate=Decimal("0"),
                metrics={
                    "trading_status": "OPEN",
                    "trading_schedule": "verified",
                    "quotes": {
                        "updated_at": NOW.isoformat(),
                        "size_1k": {"bid": "99.99", "ask": "100.01"},
                        "size_1m": {"bid": "99.90", "ask": "100.12"},
                    },
                },
                data_quality="PARTIAL",
                calculation_version="test",
            )
        )
        # SQLite tests do not enforce this FK because the production raw row is out of scope.
        session.commit()
    return url, engine


def test_repository_reads_only_latest_readiness_and_job_rows(tmp_path: object) -> None:
    url, engine = _database(tmp_path)
    with Session(engine) as session:
        session.add_all(
            [
                ExperimentReadinessSnapshot(
                    id="readiness-old",
                    canonical_asset_id="variational:XAUS",
                    variational_ticker="XAUS",
                    tradexyz_market="xyz:GOLD",
                    observed_at=NOW - timedelta(minutes=5),
                    status="WAITING",
                    reason="OLD_REASON",
                    gates={},
                    evidence={},
                    calculation_version=EXPERIMENT_VERSION,
                ),
                ExperimentReadinessSnapshot(
                    id="readiness-new",
                    canonical_asset_id="variational:XAUS",
                    variational_ticker="XAUS",
                    tradexyz_market="xyz:GOLD",
                    observed_at=NOW,
                    status="READY",
                    reason=None,
                    gates={"entry_window_ready": True},
                    evidence={"entry_execution_evidence": "PASS"},
                    calculation_version=EXPERIMENT_VERSION,
                ),
                ExperimentJobRun(
                    id="job-old",
                    job_type="experiment-open",
                    scheduled_at=NOW - timedelta(minutes=5),
                    started_at=NOW - timedelta(minutes=5),
                    finished_at=NOW - timedelta(minutes=4),
                    status="FAILED",
                    rows_written=0,
                    reason="OLD_FAILURE",
                    details={},
                ),
                ExperimentJobRun(
                    id="job-new",
                    job_type="experiment-open",
                    scheduled_at=NOW,
                    started_at=NOW,
                    finished_at=NOW + timedelta(seconds=1),
                    status="COMPLETE",
                    rows_written=1,
                    reason=None,
                    details={},
                ),
            ]
        )
        session.commit()

    repository = DatabaseRepository(Settings(data_mode="live", database_url=url))
    experiments = repository.long_hold_experiments()
    assert len(experiments) == 1
    assert experiments[0]["status"] == "READY"
    assert experiments[0]["experiment_na_reason"] is None
    assert experiments[0]["gates"] == {"entry_window_ready": True}

    health = repository.long_hold_health()
    assert health["candidate_count"] == 1
    assert health["ready_count"] == 1
    assert health["jobs"]["experiment-open"]["status"] == "COMPLETE"
    assert "OLD_REASON" not in health["blocked_reasons"]


def test_prestart_capture_is_persisted_and_blocked_is_observable(tmp_path: object) -> None:
    url, engine = _database(tmp_path)
    settings = Settings(data_mode="live", database_compute_url=url)
    xyz = FakeXYZ()
    discover = run_experiment_job(
        settings,
        "experiment-discover",
        scheduled_at=NOW,
        xyz_provider=xyz,  # type: ignore[arg-type]
    )
    assert discover["status"] == "COMPLETE"
    market = FakeMarket()
    result = run_experiment_job(
        settings,
        "experiment-open",
        scheduled_at=NOW,
        xyz_provider=xyz,  # type: ignore[arg-type]
        market_provider=market,  # type: ignore[arg-type]
    )
    assert result["status"] == "BLOCKED"
    assert result["writes"] > 1
    with Session(engine) as session:
        readiness = session.scalar(select(ExperimentReadinessSnapshot))
        assert readiness is not None
        assert readiness.reason == "WAITING_VARIATIONAL_RATE_SOURCE"
        assert readiness.evidence["variational_market_status"] == "OPEN"
        assert readiness.evidence["tradexyz_market_status"] == "AVAILABLE"
        assert market.requests == 1
        assert xyz.l2_requests == 0
        assert session.scalar(select(func.count()).select_from(ExperimentJobRun)) == 2
    engine.dispose()


def test_browser_display_is_persisted_but_cannot_open_or_charge(tmp_path: object) -> None:
    url, engine = _database(tmp_path)
    settings = Settings(
        data_mode="live", database_compute_url=url, variational_funding_source="browser"
    )

    class DisplayFunding:
        calls = 0

        def get(self, ticker: str) -> VariationalFundingEnvelope:
            self.calls += 1
            return VariationalFundingEnvelope.model_validate(
                {
                    "browser_observation": parse_visible_funding(
                        ticker,
                        "0.01% / 0.02% / 01:00:00",
                        "Longs Pay 3.6% APR\nShorts Receive 7.2% APR\nFunding Interval: Daily*",
                        NOW,
                    )
                }
            )

    run_experiment_job(settings, "experiment-discover", scheduled_at=NOW, xyz_provider=FakeXYZ())  # type: ignore[arg-type]
    provider = DisplayFunding()
    run_experiment_job(
        settings, "experiment-variational-funding", scheduled_at=NOW, funding_provider=provider
    )  # type: ignore[arg-type]
    run_experiment_job(
        settings,
        "experiment-variational-funding",
        scheduled_at=NOW + timedelta(minutes=1),
        funding_provider=provider,
    )  # type: ignore[arg-type]
    assert provider.calls == 1
    result = run_experiment_job(
        settings,
        "experiment-open",
        scheduled_at=NOW,
        xyz_provider=FakeXYZ(),
        market_provider=FakeMarket(),
    )  # type: ignore[arg-type]
    assert result["status"] == "BLOCKED"
    with Session(engine) as session:
        capture = session.scalar(
            select(ExperimentSourceCapture).where(
                ExperimentSourceCapture.source_kind == "SWAP_FUNDING"
            )
        )
        assert capture is not None and capture.status == "PARTIAL"
        readiness = session.scalar(select(ExperimentReadinessSnapshot))
        assert readiness is not None and readiness.reason == "WAITING_VARIATIONAL_APPLIED_EVENT"
        assert readiness.gates["variational_funding_available"]
        assert session.scalar(select(func.count()).select_from(CohortLeg)) == 0
        assert session.scalar(select(func.count()).select_from(SimulationCostEvent)) == 0
    engine.dispose()


def test_current_snapshot_replaces_stale_observation_for_readiness(tmp_path: object) -> None:
    url, engine = _database(tmp_path)
    with Session(engine) as session:
        observation = session.get(MarketObservation, "obs-xaus")
        assert observation is not None
        observation.retrieved_at = NOW.replace(day=13)
        observation.metrics = {"trading_status": "CLOSED", "quotes": None}
        session.commit()
    settings = Settings(data_mode="live", database_compute_url=url)
    xyz = FakeXYZ()
    run_experiment_job(
        settings,
        "experiment-discover",
        scheduled_at=NOW,
        xyz_provider=xyz,  # type: ignore[arg-type]
    )
    run_experiment_job(
        settings,
        "experiment-open",
        scheduled_at=NOW,
        xyz_provider=xyz,  # type: ignore[arg-type]
        market_provider=FakeMarket(),  # type: ignore[arg-type]
    )
    with Session(engine) as session:
        readiness = session.scalar(
            select(ExperimentReadinessSnapshot).order_by(
                ExperimentReadinessSnapshot.observed_at.desc()
            )
        )
        assert readiness is not None
        assert readiness.evidence["historical_market_observed_at"].startswith("2026-09-13")
        assert readiness.evidence["variational_market_status"] == "OPEN"
        assert readiness.gates["variational_market_open"] is True
        assert "both_markets_open" not in readiness.gates
    engine.dispose()


def test_entry_rejects_quote_older_than_sixty_seconds(tmp_path: object) -> None:
    url, engine = _database(tmp_path)
    settings = Settings(
        data_mode="live",
        database_compute_url=url,
        variational_funding_direction_verified=True,
        variational_funding_sign_convention="positive_is_cashflow",
    )
    xyz = FakeXYZ()
    run_experiment_job(
        settings,
        "experiment-discover",
        scheduled_at=NOW,
        xyz_provider=xyz,  # type: ignore[arg-type]
    )
    with Session(engine) as session:
        payload = ReadyFunding().get("XAUS").model_dump(mode="json")
        session.add(
            ExperimentSourceCapture(
                id="funding-stale-entry",
                provider="Variational",
                source_kind="SWAP_FUNDING",
                source_key="XAUS",
                source_timestamp=None,
                retrieved_at=NOW,
                status="PASS",
                content_hash=content_hash(payload),
                schema_fingerprint=schema_fingerprint(payload),
                payload=payload,
                error_reason=None,
            )
        )
        session.commit()
    result = run_experiment_job(
        settings,
        "experiment-open",
        scheduled_at=NOW.replace(minute=2),
        xyz_provider=xyz,  # type: ignore[arg-type]
        market_provider=FakeMarket(NOW),  # type: ignore[arg-type]
    )
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "STALE_VARIATIONAL_QUOTE"
    assert xyz.l2_requests == 0
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(SimulationCohort)) == 0
        readiness = session.scalar(
            select(ExperimentReadinessSnapshot).order_by(
                ExperimentReadinessSnapshot.observed_at.desc()
            )
        )
        assert readiness is not None
        assert readiness.evidence["entry_execution_evidence"] == "FAIL"
    engine.dispose()


def test_four_leg_open_is_atomic_and_uses_equal_quantity(tmp_path: object) -> None:
    url, engine = _database(tmp_path)
    settings = Settings(
        data_mode="live",
        database_compute_url=url,
        variational_funding_direction_verified=True,
        variational_funding_sign_convention="positive_is_cashflow",
    )
    run_experiment_job(
        settings,
        "experiment-discover",
        scheduled_at=NOW,
        xyz_provider=FakeXYZ(),  # type: ignore[arg-type]
    )
    with Session(engine) as session:
        payload = ReadyFunding().get("XAUS").model_dump(mode="json")
        session.add(
            ExperimentSourceCapture(
                id="funding-ready",
                provider="Variational",
                source_kind="SWAP_FUNDING",
                source_key="XAUS",
                source_timestamp=None,
                retrieved_at=NOW,
                status="PASS",
                content_hash=content_hash(payload),
                schema_fingerprint=schema_fingerprint(payload),
                payload=payload,
                error_reason=None,
            )
        )
        session.commit()
    xyz = FakeXYZ()
    result = run_experiment_job(
        settings,
        "experiment-open",
        scheduled_at=NOW,
        xyz_provider=xyz,  # type: ignore[arg-type]
        market_provider=FakeMarket(),  # type: ignore[arg-type]
    )
    assert result["status"] == "COMPLETE", result
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(SimulationCohort)) == 1
        legs = list(session.scalars(select(CohortLeg)))
        assert len(legs) == 4
        assert len({leg.position_quantity for leg in legs}) == 1
        assert {leg.position_quantity for leg in legs} == {Decimal("10000")}
        assert session.scalar(select(func.count()).select_from(SimulationCostEvent)) == 8
        entry_events = list(
            session.scalars(
                select(SimulationCostEvent).where(
                    SimulationCostEvent.event_type == "ENTRY_SLIPPAGE"
                )
            )
        )
        assert {event.calculation_version for event in entry_events} == {
            LONG_HOLD_ENTRY_COST_CALCULATION_VERSION
        }
        costs = {
            (event.venue, event.side): event.cost_usd for event in entry_events
        }
        assert costs == {
            ("Variational", "LONG"): Decimal("1200"),
            ("Variational", "SHORT"): Decimal("1000"),
            ("TradeXYZ", "LONG"): Decimal("1000"),
            ("TradeXYZ", "SHORT"): Decimal("1000"),
        }
        assert {
            (event.venue, event.side): Decimal(str(event.evidence["execution_cost_bp"]))
            for event in entry_events
        } == {
            ("Variational", "LONG"): Decimal("12"),
            ("Variational", "SHORT"): Decimal("10"),
            ("TradeXYZ", "LONG"): Decimal("10"),
            ("TradeXYZ", "SHORT"): Decimal("10"),
        }
        assert {event.reference_price for event in entry_events} == {Decimal("100")}
        assert xyz.context_requests == 1
        assert xyz.l2_requests == 1
    repository = DatabaseRepository(
        Settings(
            data_mode="live",
            database_url=url,
            database_compute_url=url,
            variational_funding_direction_verified=True,
            variational_funding_sign_convention="positive_is_cashflow",
        )
    )
    compact_detail = repository.long_hold_experiment(
        "long-hold-v4-xaus", include_series=False
    )
    assert compact_detail is not None
    assert compact_detail["series"] == []
    assert compact_detail["series_deferred"] is True
    assert len(compact_detail["legs"]) == 4
    detail = repository.long_hold_experiment("long-hold-v4-xaus")
    assert detail is not None
    assert {
        (leg["venue"], leg["side"]): leg["entry_execution_cost_usd"]
        for leg in detail["legs"]
    } == {
        ("Variational", "LONG"): "1200.00000000",
        ("Variational", "SHORT"): "1000.00000000",
        ("TradeXYZ", "LONG"): "1000.00000000",
        ("TradeXYZ", "SHORT"): "1000.00000000",
    }
    assert {leg["entry_data_status"] for leg in detail["legs"]} == {"VALID"}
    assert detail["evidence"]["variational_funding_event"]["basis"] == "rates"
    assert detail["evidence"]["variational_funding_event_stage"] == "UPCOMING"
    funding_result = run_experiment_job(
        settings,
        "experiment-variational-funding",
        scheduled_at=NOW.replace(hour=21, minute=5),
        funding_provider=AppliedFunding(),  # type: ignore[arg-type]
        xyz_provider=FakeXYZ(),  # type: ignore[arg-type]
    )
    assert funding_result["status"] == "COMPLETE", funding_result
    with Session(engine) as session:
        variational_events = list(
            session.scalars(
                select(SimulationCostEvent).where(
                    SimulationCostEvent.venue == "Variational",
                    SimulationCostEvent.event_type == "FUNDING_PAYMENT",
                )
            )
        )
        assert len(variational_events) == 2
        costs = {event.side: event.cost_usd for event in variational_events}
        assert costs["LONG"] == Decimal("200")
        assert costs["SHORT"] == Decimal("-100")
        assert {event.period_seconds for event in variational_events} == {86400}
    points_result = run_experiment_job(
        settings,
        "experiment-variational-funding",
        scheduled_at=NOW.replace(hour=21, minute=6),
        funding_provider=AppliedPointsFunding(),  # type: ignore[arg-type]
        xyz_provider=FakeXYZ(),  # type: ignore[arg-type]
    )
    assert points_result["status"] == "COMPLETE", points_result
    with Session(engine) as session:
        point_events = list(
            session.scalars(
                select(SimulationCostEvent).where(
                    SimulationCostEvent.venue == "Variational",
                    SimulationCostEvent.event_type == "FUNDING_PAYMENT",
                    SimulationCostEvent.raw_rate.in_((Decimal("0.01"), Decimal("-0.01"))),
                )
            )
        )
        assert len(point_events) == 2
        point_costs = {event.side: event.cost_usd for event in point_events}
        assert point_costs == {"LONG": Decimal("-100"), "SHORT": Decimal("100")}
        assert {event.calculation_version for event in point_events} == {
            "variational-points-cashflow-v2"
        }
        assert {event.evidence["sign_convention"] for event in point_events} == {
            "positive_is_cashflow"
        }
        assert {event.evidence["formula"] for event in point_events} == {
            "POSITION_QUANTITY * DIRECTIONAL_PRICE_POINTS"
        }
    hourly_result = run_experiment_job(
        settings,
        "experiment-funding",
        scheduled_at=NOW.replace(hour=22),
        funding_provider=BlockedFunding(),  # type: ignore[arg-type]
        xyz_provider=FakeXYZ(),  # type: ignore[arg-type]
    )
    assert hourly_result["status"] == "COMPLETE", hourly_result
    assert "variational_source_failures" not in hourly_result["details"]
    with Session(engine) as session:
        variational_long = session.scalar(
            select(CohortLeg).where(CohortLeg.venue == "Variational", CohortLeg.side == "LONG")
        )
        assert variational_long is not None
        session.add(
            CohortDailyState(
                id="funding-only-series-state",
                cohort_id=variational_long.cohort_id,
                leg_id=variational_long.id,
                state_date=NOW.replace(hour=22, minute=10),
                days_elapsed=0,
                values={"cumulative_cost_usd": "999999"},
                calculation_version=EXPERIMENT_VERSION,
            )
        )
        session.commit()
    funding_series = DatabaseRepository(
        Settings(data_mode="live", database_url=url, database_compute_url=url)
    ).long_hold_series("long-hold-v4-xaus")
    assert funding_series[0]["cumulative_funding_cost_usd"] == "100.00000000"
    assert funding_series[0]["cumulative_cost_usd"] != "999999"
    assert funding_series[0]["recorded_values"]["cumulative_cost_usd"] == "999999"
    assert funding_series[0]["series_basis"] == "RESTATED_EFFECTIVE_LEDGER"
    assert funding_series[0]["simulated_equity_usd"] is None
    engine.dispose()
