from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from carryscope.config import Settings
from carryscope.models import (
    Base,
    CanonicalAsset,
    CohortDailyState,
    CohortLeg,
    SimulationCohort,
    SimulationCostEvent,
)
from carryscope.repository import DatabaseRepository


def test_backfilled_corrections_restate_all_totals_without_mutating_snapshot(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'series.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    stamp = datetime(2026, 9, 14, 19, tzinfo=UTC)
    recorded = {
        "cumulative_cost_usd": "10",
        "cumulative_cashflow_usd": "-10",
        "unrealized_pnl_usd": "25",
        "simulated_equity_usd": "1015",
        "hypothetical_negative_equity": False,
    }
    with Session(engine) as session:
        session.add(CanonicalAsset(
            id="asset", canonical_identity="asset", symbol="A", name="A", asset_class="TEST"
        ))
        session.add(SimulationCohort(
            id="cohort", canonical_asset_id="asset", cohort_type="LONG_HOLD_SWAP_EXPERIMENT",
            run_class="TEST", start_date_utc=stamp, scheduled_entry_at=stamp,
            status="ACTIVE", data_confidence="UNVERIFIED",
        ))
        session.add(CohortLeg(
            id="leg", cohort_id="cohort", venue="TradeXYZ", side="LONG",
            target_notional_usd=Decimal("1000"), initial_cash_usd=Decimal("1000"),
            status="ACTIVE",
        ))
        session.add(CohortDailyState(
            id="state", cohort_id="cohort", leg_id="leg", state_date=stamp,
            days_elapsed=0, values=recorded, calculation_version="original",
        ))
        for identity, kind, cost, effective_at, supersedes in [
            ("fee", "TRADING_FEE", "10", stamp, None),
            ("old", "FUNDING_PAYMENT", "100", stamp, None),
            ("revision", "FUNDING_PAYMENT", "1200", stamp, "old"),
            ("future", "FUNDING_PAYMENT", "9000", stamp + timedelta(hours=1), None),
        ]:
            session.add(SimulationCostEvent(
                id=identity, leg_id="leg", venue="TradeXYZ", side="LONG", event_type=kind,
                source_event_identity=identity, event_timestamp=effective_at,
                created_at=stamp + timedelta(days=1), cost_usd=Decimal(cost),
                signed_cashflow_usd=-Decimal(cost), supersedes_event_id=supersedes,
                calculation_version="corrected",
            ))
        session.commit()
    repository = DatabaseRepository(Settings(data_mode="live", database_url=url))
    point = repository.long_hold_series("cohort")[0]
    assert Decimal(point["cumulative_funding_cost_usd"]) == Decimal("1200")
    assert Decimal(point["cumulative_cost_usd"]) == Decimal("1210")
    assert Decimal(point["cumulative_cashflow_usd"]) == Decimal("-1210")
    assert Decimal(point["simulated_equity_usd"]) == Decimal("-185")
    assert point["hypothetical_negative_equity"] is True
    assert point["recorded_values"] == recorded
    assert point["series_calculation_version"] == "effective-ledger-series-v1"
    assert repository.long_hold_series("cohort", compact=True) == [
        {
            "leg_id": "leg",
            "timestamp": point["timestamp"],
            "cumulative_funding_cost_usd": "1200.00000000",
        }
    ]
    assert repository.long_hold_series("unknown") == []
    with Session(engine) as session:
        assert session.scalar(select(CohortDailyState)).values == recorded
    repository.engine.dispose()
    engine.dispose()
