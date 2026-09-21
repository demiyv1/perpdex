from decimal import Decimal

from carryscope.enums import TestResult as ResultStatus
from carryscope.reconciliation import ReconciliationCheck, evaluate_f1_gate


def test_f1_gate_blocks_any_non_pass_must_check() -> None:
    checks = [
        ReconciliationCheck("entry", ResultStatus.PASS, True, "ENTRY", True),
        ReconciliationCheck("exit", ResultStatus.PASS, True, "EXIT", True),
        ReconciliationCheck("carry", ResultStatus.NOT_TESTED, True, "CARRY", False),
    ]
    result = evaluate_f1_gate(checks)
    assert result.allowed_to_enter_phase_g is False
    assert "carry:NOT_TESTED" in result.reasons
    assert "EVIDENCE_CARRY_UNREADABLE" in result.reasons


def test_f1_gate_requires_sub_cent_amount_accuracy() -> None:
    checks = [
        ReconciliationCheck("entry", ResultStatus.PASS, True, "ENTRY", True),
        ReconciliationCheck("exit", ResultStatus.PASS, True, "EXIT", True),
        ReconciliationCheck(
            "carry",
            ResultStatus.PASS,
            True,
            "CARRY",
            True,
            observed_usd=Decimal("10.01"),
            expected_usd=Decimal("10.00"),
        ),
    ]
    assert evaluate_f1_gate(checks).allowed_to_enter_phase_g is False


def test_f1_gate_allows_only_complete_evidence_backed_pass() -> None:
    checks = [
        ReconciliationCheck("entry", ResultStatus.PASS, True, "ENTRY", True),
        ReconciliationCheck("exit", ResultStatus.PASS, True, "EXIT", True),
        ReconciliationCheck(
            "carry",
            ResultStatus.PASS,
            True,
            "CARRY",
            True,
            observed_usd=Decimal("10.009"),
            expected_usd=Decimal("10.00"),
        ),
    ]
    assert evaluate_f1_gate(checks).allowed_to_enter_phase_g is True
