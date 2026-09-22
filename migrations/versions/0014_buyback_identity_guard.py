"""Reject conflicting versions of the same provider execution identity."""

from alembic import op
from sqlalchemy import inspect, text

revision = "0014_buyback_identity_guard"
down_revision = "0013_buyback_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    conflict = bind.execute(
        text(
            "SELECT platform, execution_key FROM buyback_executions "
            "GROUP BY platform, execution_key HAVING COUNT(*) > 1 LIMIT 1"
        )
    ).first()
    if conflict is not None:
        raise RuntimeError(
            "Conflicting buyback execution identities require an explicit "
            "correction migration before the identity guard can be enabled"
        )

    constraints = {
        item["name"]
        for item in inspect(bind).get_unique_constraints("buyback_executions")
    }
    if "uq_buyback_execution_identity" not in constraints:
        op.create_unique_constraint(
            "uq_buyback_execution_identity",
            "buyback_executions",
            ["platform", "execution_key"],
        )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
