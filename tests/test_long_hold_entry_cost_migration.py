from datetime import UTC, datetime
from decimal import Decimal
from importlib import import_module

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from carryscope.models import (
    Base,
    CanonicalAsset,
    CohortLeg,
    ExecutionEvidence,
    SimulationCohort,
    SimulationCostEvent,
)

NOW = datetime(2026, 9, 14, 14, 0, tzinfo=UTC)
migration = import_module("migrations.versions.0030_long_hold_directional_entry_cost_v2")


def test_migration_appends_trade_xyz_corrections_without_rewriting_history(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path}/migration.sqlite")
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
            SimulationCohort(
                id="long-hold-v4-xaus",
                canonical_asset_id="variational:XAUS",
                cohort_type="LONG_HOLD_SWAP_EXPERIMENT",
                run_class="PRODUCTION",
                start_date_utc=NOW,
                scheduled_entry_at=NOW,
                actual_entry_at=NOW,
                status="ACTIVE",
                data_confidence="PARTIALLY_VERIFIED",
                calculation_version="long-hold-v4",
            )
        )
        session.flush()
        for side, vwap in (("LONG", Decimal("100.10")), ("SHORT", Decimal("99.90"))):
            leg_id = f"xyz-{side.lower()}"
            session.add(
                CohortLeg(
                    id=leg_id,
                    cohort_id="long-hold-v4-xaus",
                    venue="TradeXYZ",
                    side=side,
                    source_market_id="xyz:GOLD",
                    target_notional_usd=Decimal("1000000"),
                    position_quantity=Decimal("10000"),
                    status="ACTIVE",
                )
            )
            session.flush()
            session.add(
                ExecutionEvidence(
                    id=f"evidence-{side.lower()}",
                    leg_id=leg_id,
                    evidence_kind="L2_SIMULATED_FILL",
                    source_timestamp=NOW,
                    reference_mark=Decimal("101"),
                    vwap=vwap,
                    filled_quantity=Decimal("10000"),
                    filled_notional=vwap * Decimal("10000"),
                    execution_cost_usd=Decimal("9000"),
                    liquidity_status="COMPLETE",
                    consumed_levels=[
                        {"price": str(vwap), "quantity": "10000"}
                    ],
                )
            )
            session.add(
                SimulationCostEvent(
                    id=f"old-{side.lower()}",
                    leg_id=leg_id,
                    venue="TradeXYZ",
                    side=side,
                    event_type="ENTRY_SLIPPAGE",
                    source_event_identity=f"long-hold-v4-xaus:ENTRY:{side}",
                    event_timestamp=NOW,
                    position_quantity=Decimal("10000"),
                    reference_price=Decimal("101"),
                    notional_usd=Decimal("1010000"),
                    signed_cashflow_usd=Decimal("-9000"),
                    cost_usd=Decimal("9000"),
                    calculation_version="long-hold-v4",
                    evidence={"original": True},
                )
            )
        session.commit()

    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        monkeypatch.setattr(migration, "op", Operations(context))
        migration.upgrade()

    with Session(engine) as session:
        events = list(
            session.scalars(
                select(SimulationCostEvent).order_by(SimulationCostEvent.created_at)
            )
        )
        originals = [event for event in events if event.calculation_version == "long-hold-v4"]
        replacements = [
            event for event in events if event.calculation_version == migration.NEW_VERSION
        ]
        assert len(originals) == 2
        assert len(replacements) == 2
        assert {event.supersedes_event_id for event in replacements} == {
            "old-long",
            "old-short",
        }
        assert {event.reference_price for event in replacements} == {Decimal("100")}
        assert {event.cost_usd for event in replacements} == {Decimal("1000")}
        assert {
            Decimal(event.evidence["execution_cost_bp"]).quantize(Decimal("0.01"))
            for event in replacements
        } == {Decimal("10.00")}
        assert all(event.evidence == {"original": True} for event in originals)
    engine.dispose()
