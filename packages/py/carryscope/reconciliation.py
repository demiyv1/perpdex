from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .enums import TestResult

REQUIRED_EVIDENCE_KINDS = frozenset({"ENTRY", "EXIT", "CARRY"})


@dataclass(frozen=True)
class ReconciliationCheck:
    check_id: str
    result: TestResult
    must: bool
    evidence_kind: str | None = None
    evidence_readable: bool = False
    observed_usd: Decimal | None = None
    expected_usd: Decimal | None = None

    @property
    def amount_within_tolerance(self) -> bool:
        if self.observed_usd is None or self.expected_usd is None:
            return True
        return abs(self.observed_usd - self.expected_usd) < Decimal("0.01")


@dataclass(frozen=True)
class F1GateResult:
    allowed_to_enter_phase_g: bool
    reasons: tuple[str, ...]


def evaluate_f1_gate(checks: list[ReconciliationCheck]) -> F1GateResult:
    reasons: list[str] = []
    readable_kinds = {
        check.evidence_kind
        for check in checks
        if check.evidence_kind is not None and check.evidence_readable
    }
    for check in checks:
        if check.must and check.result != TestResult.PASS:
            reasons.append(f"{check.check_id}:{check.result.value}")
        if not check.amount_within_tolerance:
            reasons.append(f"{check.check_id}:AMOUNT_ERROR_GTE_USD_0_01")
    for kind in sorted(REQUIRED_EVIDENCE_KINDS - readable_kinds):
        reasons.append(f"EVIDENCE_{kind}_UNREADABLE")
    return F1GateResult(allowed_to_enter_phase_g=not reasons, reasons=tuple(reasons))


def checks_from_manifest(document: dict[str, Any]) -> list[ReconciliationCheck]:
    checks: list[ReconciliationCheck] = []
    for row in document.get("checks", []):
        checks.append(
            ReconciliationCheck(
                check_id=str(row["check_id"]),
                result=TestResult(str(row["result"])),
                must=bool(row.get("must", True)),
                evidence_kind=row.get("evidence_kind"),
                evidence_readable=bool(row.get("evidence_readable", False)),
                observed_usd=(
                    Decimal(str(row["observed_usd"]))
                    if row.get("observed_usd") is not None
                    else None
                ),
                expected_usd=(
                    Decimal(str(row["expected_usd"]))
                    if row.get("expected_usd") is not None
                    else None
                ),
            )
        )
    return checks
