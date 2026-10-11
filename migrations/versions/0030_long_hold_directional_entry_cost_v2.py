"""Append evidence-backed TradeXYZ directional entry-cost corrections.

Revision ID: 0030_long_hold_entry_cost_v2
Revises: 0029_variational_user_deposits

Existing legs, source evidence and cost events remain immutable. Only historical
TradeXYZ entries with a same-timestamp Long ASK path and Short BID path can be
restated. Historical Variational entries do not retain the required 1K quote and
therefore remain on their original, explicitly legacy methodology.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0030_long_hold_entry_cost_v2"
down_revision = "0029_variational_user_deposits"
branch_labels = None
depends_on = None

OLD_VERSION = "long-hold-v4"
NEW_VERSION = "variational-long-hold-directional-entry-cost-v2"


def _decimal(value: Any) -> Decimal | None:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _first_price(levels: Any) -> Decimal | None:
    if not isinstance(levels, list) or not levels or not isinstance(levels[0], dict):
        return None
    value = _decimal(levels[0].get("price"))
    return value if value is not None and value > 0 else None


def _replacement_id(leg_id: str, source_identity: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{leg_id}:{source_identity}:{NEW_VERSION}"))


def _utc_iso(value: datetime) -> str:
    normalized = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return normalized.isoformat()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    required = {"simulation_cost_events", "cohort_legs", "execution_evidence"}
    if not all(inspector.has_table(table) for table in required):
        return

    metadata = sa.MetaData()
    events = sa.Table("simulation_cost_events", metadata, autoload_with=bind)
    legs = sa.Table("cohort_legs", metadata, autoload_with=bind)
    evidence = sa.Table("execution_evidence", metadata, autoload_with=bind)

    old_rows = list(
        bind.execute(
            sa.select(events).where(
                events.c.venue == "TradeXYZ",
                events.c.event_type == "ENTRY_SLIPPAGE",
                events.c.calculation_version == OLD_VERSION,
            )
        ).mappings()
    )
    if not old_rows:
        return

    leg_rows = {
        row["id"]: row
        for row in bind.execute(
            sa.select(legs).where(legs.c.id.in_([row["leg_id"] for row in old_rows]))
        ).mappings()
    }
    cohort_ids = {row["cohort_id"] for row in leg_rows.values()}
    cohort_legs = list(
        bind.execute(
            sa.select(legs).where(
                legs.c.cohort_id.in_(cohort_ids),
                legs.c.venue == "TradeXYZ",
            )
        ).mappings()
    )
    evidence_by_leg = {
        row["leg_id"]: row
        for row in bind.execute(
            sa.select(evidence).where(
                evidence.c.leg_id.in_([row["id"] for row in cohort_legs]),
                evidence.c.evidence_kind == "L2_SIMULATED_FILL",
            )
        ).mappings()
    }
    legs_by_cohort_side = {
        (row["cohort_id"], row["side"]): row for row in cohort_legs
    }
    already_superseded = {
        row[0]
        for row in bind.execute(
            sa.select(events.c.supersedes_event_id).where(
                events.c.supersedes_event_id.is_not(None)
            )
        )
    }

    replacements: list[dict[str, Any]] = []
    for old in old_rows:
        if old["id"] in already_superseded:
            continue
        leg = leg_rows.get(old["leg_id"])
        if leg is None:
            continue
        long_leg = legs_by_cohort_side.get((leg["cohort_id"], "LONG"))
        short_leg = legs_by_cohort_side.get((leg["cohort_id"], "SHORT"))
        if long_leg is None or short_leg is None:
            continue
        long_evidence = evidence_by_leg.get(long_leg["id"])
        short_evidence = evidence_by_leg.get(short_leg["id"])
        if long_evidence is None or short_evidence is None:
            continue
        if (
            long_evidence["liquidity_status"] != "COMPLETE"
            or short_evidence["liquidity_status"] != "COMPLETE"
            or long_evidence["source_timestamp"] != short_evidence["source_timestamp"]
        ):
            continue
        best_ask = _first_price(long_evidence["consumed_levels"])
        best_bid = _first_price(short_evidence["consumed_levels"])
        quantity = _decimal(leg["position_quantity"])
        vwap = _decimal(
            long_evidence["vwap"] if leg["side"] == "LONG" else short_evidence["vwap"]
        )
        if (
            best_bid is None
            or best_ask is None
            or quantity is None
            or quantity <= 0
            or vwap is None
            or vwap <= 0
            or best_bid > best_ask
        ):
            continue
        reference = (best_bid + best_ask) / Decimal("2")
        cost = (
            quantity * (vwap - reference)
            if leg["side"] == "LONG"
            else quantity * (reference - vwap)
        )
        if cost < 0:
            continue
        reference_notional = quantity * reference
        cost_bp = cost / reference_notional * Decimal("10000")
        replacement_id = _replacement_id(old["leg_id"], old["source_event_identity"])
        if bind.execute(sa.select(events.c.id).where(events.c.id == replacement_id)).first():
            continue

        replacement_evidence = dict(old["evidence"] or {})
        replacement_evidence.update(
            {
                "status": "PASS",
                "accounting_basis": "DIRECTIONAL_ENTRY_COST_PLUS_SEPARATE_FEE",
                "reference_price_source": "TRADE_XYZ_SAME_BOOK_BEST_BID_ASK_MIDPOINT",
                "reference_bid": str(best_bid),
                "reference_ask": str(best_ask),
                "reference_notional_usd": str(reference_notional),
                "execution_cost_bp": str(cost_bp),
                "quote_timestamp": _utc_iso(long_evidence["source_timestamp"]),
                "correction_reason": "ALIGN_DIRECTIONAL_ENTRY_COST_REFERENCE",
                "corrected_from_event_id": old["id"],
                "corrected_from_calculation_version": old["calculation_version"],
            }
        )
        replacement = dict(old)
        replacement.update(
            {
                "id": replacement_id,
                "created_at": datetime.now(UTC),
                "reference_price": reference,
                "notional_usd": reference_notional,
                "signed_cashflow_usd": -cost,
                "cost_usd": cost,
                "calculation_version": NEW_VERSION,
                "supersedes_event_id": old["id"],
                "evidence": replacement_evidence,
            }
        )
        replacements.append(replacement)

    if replacements:
        bind.execute(sa.insert(events), replacements)


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
