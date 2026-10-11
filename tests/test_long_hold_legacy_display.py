from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from carryscope.api import _venue_cost_totals
from carryscope.config import Settings
from carryscope.long_hold import cost_events_csv
from carryscope.models import (
    Base,
    CanonicalAsset,
    CohortDailyState,
    CohortLeg,
    ExecutionEvidence,
    SimulationCohort,
    SimulationCostEvent,
)
from carryscope.repository import DatabaseRepository

EVENT_TIME = datetime(2026, 9, 14, 18, 27, 31, tzinfo=UTC)


def test_legacy_entry_is_na_in_current_costs_but_preserved_for_audit(tmp_path: object) -> None:
    url = f"sqlite+pysqlite:///{tmp_path}/legacy-entry.sqlite"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            CanonicalAsset(
                id="variational:UKOILP",
                canonical_identity="variational:UKOILP",
                symbol="UKOILP",
                name="UK Oil",
                asset_class="COMMODITY",
            )
        )
        session.add(
            SimulationCohort(
                id="long-hold-v4-ukoilp",
                canonical_asset_id="variational:UKOILP",
                cohort_type="LONG_HOLD_SWAP_EXPERIMENT",
                run_class="TEST",
                start_date_utc=EVENT_TIME,
                scheduled_entry_at=EVENT_TIME,
                actual_entry_at=EVENT_TIME,
                status="ACTIVE",
                data_confidence="PARTIALLY_VERIFIED",
                calculation_version="long-hold-v4",
            )
        )
        for side, entry_vwap, raw_cost in (
            ("LONG", Decimal("102.500"), Decimal("195.160")),
            ("SHORT", Decimal("102.484"), Decimal("-39.032")),
        ):
            leg_id = f"long-hold-v4-ukoilp-variational-{side.lower()}"
            session.add(
                CohortLeg(
                    id=leg_id,
                    cohort_id="long-hold-v4-ukoilp",
                    venue="Variational",
                    side=side,
                    source_market_id="UKOILP",
                    target_notional_usd=Decimal("1000000"),
                    initial_cash_usd=Decimal("1000000"),
                    initial_margin_usd=Decimal("1000000"),
                    opened_at=EVENT_TIME,
                    entry_reference_price=Decimal("102.480"),
                    entry_mark=Decimal("102.480"),
                    entry_vwap=entry_vwap,
                    execution_evidence_status="PASS",
                    position_quantity=Decimal("9758"),
                    status="ACTIVE",
                )
            )
            session.flush()
            session.add(
                SimulationCostEvent(
                    id=f"legacy-entry-{side.lower()}",
                    leg_id=leg_id,
                    venue="Variational",
                    side=side,
                    event_type="ENTRY_SLIPPAGE",
                    source_event_identity=f"entry-{side.lower()}",
                    event_timestamp=EVENT_TIME,
                    position_quantity=Decimal("9758"),
                    reference_price=Decimal("102.480"),
                    notional_usd=Decimal("1000038.872"),
                    signed_cashflow_usd=-raw_cost,
                    cost_usd=raw_cost,
                    calculation_version="long-hold-v4",
                    evidence={"status": "PASS"},
                )
            )
        short_leg_id = "long-hold-v4-ukoilp-variational-short"
        session.add(
            ExecutionEvidence(
                id="short-entry-evidence",
                leg_id=short_leg_id,
                evidence_kind="OBSERVED_INDICATIVE",
                source_timestamp=EVENT_TIME,
                reference_mark=Decimal("102.480"),
                vwap=Decimal("102.484"),
                filled_quantity=Decimal("9758"),
                filled_notional=Decimal("1000077.904"),
                execution_cost_usd=Decimal("-39.032"),
                liquidity_status="COMPLETE",
                consumed_levels=[],
            )
        )
        session.add_all(
            [
                SimulationCostEvent(
                    id="short-fee",
                    leg_id=short_leg_id,
                    venue="Variational",
                    side="SHORT",
                    event_type="TRADING_FEE",
                    source_event_identity="short-fee",
                    event_timestamp=EVENT_TIME,
                    cost_usd=Decimal("5"),
                    signed_cashflow_usd=Decimal("-5"),
                    calculation_version="long-hold-v4",
                    evidence={"status": "PASS"},
                ),
                SimulationCostEvent(
                    id="short-funding",
                    leg_id=short_leg_id,
                    venue="Variational",
                    side="SHORT",
                    event_type="FUNDING_PAYMENT",
                    source_event_identity="short-funding",
                    event_timestamp=EVENT_TIME,
                    cost_usd=Decimal("100"),
                    signed_cashflow_usd=Decimal("-100"),
                    calculation_version="long-hold-v4",
                    evidence={"status": "PASS"},
                ),
                CohortDailyState(
                    id="short-state",
                    cohort_id="long-hold-v4-ukoilp",
                    leg_id=short_leg_id,
                    state_date=EVENT_TIME,
                    days_elapsed=0,
                    values={"unrealized_pnl_usd": "0", "simulated_equity_usd": "999934.032"},
                    calculation_version="long-hold-v4",
                ),
            ]
        )
        session.commit()

    repository = DatabaseRepository(Settings(data_mode="live", database_url=url))
    positions = repository.long_hold_positions("long-hold-v4-ukoilp")
    short = next(item for item in positions if item["side"] == "SHORT")
    assert short["entry_data_status"] == "LEGACY_METHODOLOGY"
    assert short["entry_execution_cost_usd"] is None
    assert short["entry_execution_cost_bp"] is None
    assert short["entry_total_cost_usd"] is None
    assert short["cumulative_entry_slippage_usd"] is None
    assert short["cumulative_execution_cost_usd"] is None
    assert short["total_cost_usd"] is None
    assert short["total_cost_status"] == "PARTIAL"
    assert short["cumulative_funding_cost_usd"] == "100.00000000"
    assert short["entry_trading_fee_usd"] == "5.00000000"

    audit = short["legacy_entry_audit"]
    assert audit["signed_price_deviation_usd"] == "-39.03200000"
    assert Decimal(audit["signed_price_deviation_bp"]).quantize(Decimal("0.00001")) == Decimal(
        "-0.39032"
    )
    assert Decimal(audit["reference_price"]).quantize(Decimal("0.001")) == Decimal("102.480")
    assert Decimal(audit["execution_price"]).quantize(Decimal("0.001")) == Decimal("102.484")
    assert audit["event_timestamp_utc"].startswith("2026-09-14T18:27:31")
    assert audit["metric_semantics"] == "HISTORICAL_SIGNED_PRICE_DEVIATION"

    series = repository.long_hold_series("long-hold-v4-ukoilp")
    point = next(item for item in series if item["leg_id"] == short_leg_id)
    assert point["cumulative_cost_usd"] is None
    assert point["cumulative_cost_status"] == "PARTIAL"
    assert point["cumulative_funding_cost_usd"] == "100.00000000"
    assert point["cumulative_cashflow_usd"] == "-65.96800000"

    totals = _venue_cost_totals(positions)
    assert totals[0]["cumulative_entry_slippage_usd"] is None
    assert totals[0]["total_cost_usd"] is None
    assert totals[0]["completeness"] == "PARTIAL"
    assert totals[0]["na_reason"] == "LEGACY_ENTRY_COST_NOT_COMPARABLE"

    events = repository.long_hold_cost_events("long-hold-v4-ukoilp")
    raw_entry = next(item for item in events if item["event_id"] == "legacy-entry-short")
    assert raw_entry["cost_usd"] == "-39.03200000"
    assert Decimal(raw_entry["cost_bp"]).quantize(Decimal("0.00001")) == Decimal("-0.39032")
    assert Decimal(raw_entry["execution_price"]).quantize(Decimal("0.001")) == Decimal("102.484")
    assert raw_entry["methodology_status"] == "LEGACY_METHODOLOGY"
    assert raw_entry["metric_semantics"] == "HISTORICAL_SIGNED_PRICE_DEVIATION"
    csv_text = cost_events_csv(events)
    assert "-39.03200000" in csv_text
    assert "-0.39032" in csv_text
    assert "HISTORICAL_SIGNED_PRICE_DEVIATION" in csv_text

    with Session(engine) as session:
        original = session.scalar(
            select(SimulationCostEvent).where(SimulationCostEvent.id == "legacy-entry-short")
        )
        assert original is not None
        assert original.cost_usd == Decimal("-39.03200000")
        assert original.calculation_version == "long-hold-v4"

    repository.engine.dispose()
    engine.dispose()
