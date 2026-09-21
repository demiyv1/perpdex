from decimal import Decimal

import pytest

from carryscope.formulas import (
    BookLevel,
    ExecutionPhase,
    NetExposureDirection,
    PositionSide,
    advantage,
    all_in_cost,
    consume_l2,
    execution_cost,
    funding_event_cash_cost,
    netting_metrics,
    quantize_usd,
    ranking_allowed,
)


def test_netting_metrics_and_zero_denominator() -> None:
    metrics = netting_metrics(Decimal("2410000"), Decimal("2290000"))
    assert metrics.gross_oi == Decimal("4700000")
    assert metrics.user_net_oi == Decimal("120000")
    assert metrics.net_exposure_abs == Decimal("120000")
    assert metrics.net_exposure_direction == NetExposureDirection.LONG
    assert metrics.natural_netting_ratio == Decimal("1") - Decimal("120000") / Decimal("4700000")
    assert netting_metrics(Decimal("0"), Decimal("0")).net_exposure_ratio is None


@pytest.mark.parametrize(
    ("long_oi", "short_oi", "signed", "direction"),
    [
        ("100.000000000000000001", "100", "0.000000000000000001", "LONG"),
        ("50", "75.25", "-25.25", "SHORT"),
        ("10", "10", "0", "BALANCED"),
    ],
)
def test_net_exposure_direction_uses_exact_decimal_difference(
    long_oi: str,
    short_oi: str,
    signed: str,
    direction: str,
) -> None:
    metrics = netting_metrics(Decimal(long_oi), Decimal(short_oi))
    assert metrics.user_net_oi == Decimal(signed)
    assert metrics.net_exposure_direction.value == direction


def test_l2_consumes_partial_final_level() -> None:
    result = consume_l2(
        [
            BookLevel(Decimal("100"), Decimal("2")),
            BookLevel(Decimal("101"), Decimal("4")),
        ],
        Decimal("350"),
    )
    assert result.complete is True
    assert result.filled_notional == Decimal("350")
    assert result.filled_quantity == Decimal("2") + Decimal("150") / Decimal("101")
    assert result.consumed_levels[-1] == (Decimal("101"), Decimal("150") / Decimal("101"))


def test_l2_keeps_insufficient_depth_explicit() -> None:
    result = consume_l2([BookLevel(Decimal("100"), Decimal("1"))], Decimal("200"))
    assert result.complete is False
    assert result.filled_notional == Decimal("100")


@pytest.mark.parametrize(
    ("side", "phase", "mark", "vwap", "expected"),
    [
        (PositionSide.LONG, ExecutionPhase.ENTRY, "100", "101", "10"),
        (PositionSide.LONG, ExecutionPhase.EXIT, "100", "99", "10"),
        (PositionSide.SHORT, ExecutionPhase.ENTRY, "100", "99", "10"),
        (PositionSide.SHORT, ExecutionPhase.EXIT, "100", "101", "10"),
    ],
)
def test_execution_cost_uses_positive_cost_convention(
    side: PositionSide, phase: ExecutionPhase, mark: str, vwap: str, expected: str
) -> None:
    assert execution_cost(Decimal(mark), Decimal(vwap), Decimal("10"), side, phase) == Decimal(
        expected
    )


def test_exit_uses_frozen_entry_quantity() -> None:
    entry = consume_l2([BookLevel(Decimal("100"), Decimal("1000"))], Decimal("100000"))
    assert entry.filled_quantity == Decimal("1000")
    exit_fill = consume_l2([BookLevel(Decimal("125"), Decimal("1000"))], Decimal("125000"))
    assert exit_fill.filled_quantity == entry.filled_quantity


def test_funding_direction_is_never_inferred() -> None:
    assert funding_event_cash_cost(Decimal("1000"), Decimal("100"), Decimal("0.0001"), None) is None
    cash_cost = funding_event_cash_cost(
        Decimal("998.417"), Decimal("100.1585"), Decimal("0.0006556"), Decimal("-1")
    )
    assert cash_cost is not None
    assert quantize_usd(cash_cost) == Decimal("-65.56")


def test_all_in_and_advantage_signs() -> None:
    variational = all_in_cost(Decimal("20"), Decimal("-65.56"), Decimal("30"), Decimal("2"))
    tradexyz = Decimal("85")
    assert variational == Decimal("-13.56")
    assert advantage(tradexyz, variational) == Decimal("98.56")


def test_homepage_sample_gate() -> None:
    assert ranking_allowed(9) is False
    assert ranking_allowed(10) is True
