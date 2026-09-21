"""Append corrected Variational point-settlement funding events.

Revision ID: 0006_variational_points_fix
Revises: 0005_readonly_long_hold_state
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0006_variational_points_fix"
down_revision = "0005_readonly_long_hold_state"
branch_labels = None
depends_on = None

OLD_VERSION = "long-hold-v4"
NEW_VERSION = "variational-points-cashflow-v2"


def _replacement_id(leg_id: str, source_identity: str) -> str:
    value = f"funding:{leg_id}:{source_identity}:{NEW_VERSION}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, value))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("simulation_cost_events"):
        return

    events = sa.Table("simulation_cost_events", sa.MetaData(), autoload_with=bind)
    rows = list(
        bind.execute(
            sa.select(events).where(
                events.c.venue == "Variational",
                events.c.event_type == "FUNDING_PAYMENT",
                events.c.calculation_version == OLD_VERSION,
            )
        ).mappings()
    )

    replacements: list[dict[str, Any]] = []
    for row in rows:
        evidence = dict(row["evidence"] or {})
        if evidence.get("rate_unit") != "PRICE_POINTS_PER_POSITION_UNIT":
            continue
        replacement_id = _replacement_id(row["leg_id"], row["source_event_identity"])
        if bind.execute(sa.select(events.c.id).where(events.c.id == replacement_id)).first():
            continue
        evidence.update(
            {
                "sign_convention": "positive_is_cashflow",
                "correction_reason": "VARIATIONAL_POINTS_SIGN_SEMANTICS",
                "corrected_from_event_id": row["id"],
                "corrected_from_calculation_version": OLD_VERSION,
            }
        )
        replacement = dict(row)
        replacement.update(
            {
                "id": replacement_id,
                "created_at": datetime.now(UTC),
                "signed_cashflow_usd": (
                    -row["signed_cashflow_usd"] if row["signed_cashflow_usd"] is not None else None
                ),
                "cost_usd": -row["cost_usd"] if row["cost_usd"] is not None else None,
                "calculation_version": NEW_VERSION,
                "supersedes_event_id": row["id"],
                "evidence": evidence,
            }
        )
        replacements.append(replacement)

    if replacements:
        bind.execute(sa.insert(events), replacements)


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
