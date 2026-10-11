from decimal import Decimal

import httpx
import pytest

from carryscope.config import Settings
from carryscope.long_hold import (
    VariationalSwapFundingProvider,
    cost_events_csv,
    directional_funding_cashflow,
    funding_cost,
    indicative_execution,
    l2_execution,
    l2_reference_midpoint,
    normalized_position_quantity,
    simulated_equity,
    stability_metrics,
    variational_bilateral_quote_analysis,
    variational_swap_funding_cashflow,
    variational_swap_points_cashflow,
)
from carryscope.providers import ProviderUnavailable


def test_indicative_execution_uses_ask_for_long_and_bid_for_short() -> None:
    long = indicative_execution(Decimal("100"), Decimal("101"), "LONG")
    short = indicative_execution(Decimal("100"), Decimal("99"), "SHORT")
    assert long["execution_cost_usd"] > 0
    assert short["execution_cost_usd"] > 0
    assert long["quantity"] == Decimal("1000000") / Decimal("101")


def test_funding_sign_and_negative_equity_never_clamps() -> None:
    assert funding_cost("LONG", Decimal("10"), Decimal("100"), Decimal("0.01")) == 10
    assert funding_cost("SHORT", Decimal("10"), Decimal("100"), Decimal("0.01")) == -10
    assert (
        simulated_equity(
            Decimal("100"), Decimal("-1000"), Decimal("10"), Decimal("1"), Decimal("2")
        )
        == -913
    )


def test_stability_gate_requires_thirty_complete_days() -> None:
    short = stability_metrics([Decimal(index) for index in range(29)])
    complete = stability_metrics([Decimal(index) for index in range(30)])
    assert short.conclusion_allowed is False
    assert complete.conclusion_allowed is True
    assert complete.r_squared == 1.0


def test_funding_adapter_fails_closed_on_403() -> None:
    provider = VariationalSwapFundingProvider(
        Settings(variational_funding_max_attempts=1),
        transport=httpx.MockTransport(lambda request: httpx.Response(403, request=request)),
    )
    with pytest.raises(ProviderUnavailable, match="WAITING_VARIATIONAL_RATE_SOURCE"):
        provider.get("XAUS")


def test_funding_adapter_uses_honest_user_agent_retries_and_accepts_no_close_price() -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(403, request=request)
        return httpx.Response(
            200,
            request=request,
            json={
                "latest_applied": {
                    "apply_time": "2026-09-14T21:05:00Z",
                    "basis": "rates",
                    "long_rate": "-0.0462",
                    "short_rate": "0.0262",
                    "trade_date": "2026-09-14",
                },
                "upcoming": None,
            },
        )

    provider = VariationalSwapFundingProvider(
        Settings(
            variational_funding_max_attempts=2,
            variational_funding_retry_base_seconds=5,
            variational_retry_jitter_seconds=0,
        ),
        transport=httpx.MockTransport(handler),
        sleeper=sleeps.append,
    )
    result = provider.get("US100S")
    assert result.latest_applied is not None
    assert result.latest_applied.close_price is None
    assert requests[0].headers["user-agent"].startswith("CarryScope/")
    assert sleeps == [5]


def test_variational_swap_act_360_signed_cashflow() -> None:
    long = variational_swap_funding_cashflow(Decimal("1000000"), Decimal("-0.0462"))
    short = variational_swap_funding_cashflow(Decimal("1000000"), Decimal("0.0262"))
    assert long["cashflow_usd"] == Decimal("-128.3333333333333333333333333")
    assert long["cost_usd"] == Decimal("128.3333333333333333333333333")
    assert short["cashflow_usd"] == Decimal("72.77777777777777777777777778")
    assert short["cost_usd"] == Decimal("-72.77777777777777777777777778")


def test_variational_bilateral_rate_quote_separates_cashflow_and_implied_spread() -> None:
    analysis = variational_bilateral_quote_analysis(Decimal("-0.0462"), Decimal("0.0262"), "rates")
    assert analysis["long_cashflow_direction"] == "PAY"
    assert analysis["short_cashflow_direction"] == "RECEIVE"
    assert analysis["derived_reference_carry_value"] == "0.0362"
    assert analysis["derived_half_spread_value"] == "0.0100"
    assert analysis["derived_round_trip_spread_value"] == "0.0200"
    assert analysis["derivation_status"] == "DERIVED_NOT_OFFICIAL_FEE"


def test_variational_bilateral_points_quote_preserves_curve_carry_direction() -> None:
    analysis = variational_bilateral_quote_analysis(
        Decimal("0.145188"), Decimal("-0.145188"), "points"
    )
    assert analysis["long_cashflow_direction"] == "RECEIVE"
    assert analysis["short_cashflow_direction"] == "PAY"
    assert analysis["derived_reference_carry_value"] == "-0.145188"
    assert analysis["derived_half_spread_value"] == "0.000000"


def test_variational_swap_points_are_applied_to_fixed_quantity() -> None:
    long = variational_swap_points_cashflow(Decimal("10000"), Decimal("0.154726"))
    short = variational_swap_points_cashflow(Decimal("10000"), Decimal("-0.154726"))
    assert long == {"cashflow_usd": Decimal("1547.260000"), "cost_usd": Decimal("-1547.260000")}
    assert short == {"cashflow_usd": Decimal("-1547.260000"), "cost_usd": Decimal("1547.260000")}


def test_funding_adapter_accepts_points_basis_and_rejects_incomplete_basis() -> None:
    provider = VariationalSwapFundingProvider(
        Settings(variational_funding_max_attempts=1),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                request=request,
                json={
                    "latest_applied": {
                        "apply_time": "2026-09-14T21:05:00Z",
                        "basis": "points",
                        "long_points": "0.440498",
                        "short_points": "-0.440498",
                        "trade_date": "2026-09-14",
                        "close_price": "101.543",
                    }
                },
            )
        ),
    )
    result = provider.get("UKOILP")
    assert result.latest_applied is not None
    assert result.latest_applied.long_points == Decimal("0.440498")

    incomplete = VariationalSwapFundingProvider(
        Settings(variational_funding_max_attempts=1),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                request=request,
                json={
                    "latest_applied": {
                        "apply_time": "2026-09-14T21:05:00Z",
                        "basis": "points",
                        "long_points": "0.1",
                        "trade_date": "2026-09-14",
                    }
                },
            )
        ),
    )
    with pytest.raises(ProviderUnavailable, match="VARIATIONAL_FUNDING_SCHEMA_INVALID"):
        incomplete.get("USOILP")


def test_csv_blocks_spreadsheet_formula_injection() -> None:
    text = cost_events_csv([{"event_id": "=cmd", "experiment_id": "one"}])
    assert "'=cmd" in text


def test_csv_preserves_negative_numeric_cashflow() -> None:
    text = cost_events_csv([{"event_id": "safe", "signed_cashflow_usd": Decimal("-12.50")}])
    assert ",-12.50," in text
    assert "'-12.50" not in text


def test_common_quantity_and_l2_partial_last_level() -> None:
    quantity = normalized_position_quantity(Decimal("100"))
    assert quantity == Decimal("10000")
    book = {
        "levels": [
            [{"px": "99", "sz": "6000"}, {"px": "98", "sz": "6000"}],
            [{"px": "101", "sz": "6000"}, {"px": "102", "sz": "6000"}],
        ]
    }
    long = l2_execution(book, "LONG", quantity, Decimal("100"))
    short = l2_execution(book, "SHORT", quantity, Decimal("100"))
    assert long["consumed_levels"][-1]["quantity"] == "4000"
    assert short["consumed_levels"][-1]["quantity"] == "4000"
    assert long["quantity"] == short["quantity"]


def test_l2_directional_cost_uses_same_book_midpoint() -> None:
    book = {
        "levels": [
            [{"px": "99.90", "sz": "20000"}],
            [{"px": "100.10", "sz": "20000"}],
        ]
    }
    reference = l2_reference_midpoint(book)
    assert reference == {
        "best_bid": Decimal("99.90"),
        "best_ask": Decimal("100.10"),
        "reference_price": Decimal("100.00"),
    }
    quantity = Decimal("10000")
    assert l2_execution(book, "LONG", quantity, reference["reference_price"])[
        "execution_cost_usd"
    ] == Decimal("1000")
    assert l2_execution(book, "SHORT", quantity, reference["reference_price"])[
        "execution_cost_usd"
    ] == Decimal("1000")


def test_l2_directional_cost_rejects_invalid_geometry() -> None:
    with pytest.raises(ProviderUnavailable, match="INVALID_QUOTE_GEOMETRY"):
        l2_reference_midpoint(
            {
                "levels": [
                    [{"px": "100.10", "sz": "20000"}],
                    [{"px": "99.90", "sz": "20000"}],
                ]
            }
        )


def test_directional_rate_is_not_flipped_again_for_short() -> None:
    received = directional_funding_cashflow(
        Decimal("10"), Decimal("100"), Decimal("-0.01"), "positive_is_cost"
    )
    assert received == {"cashflow_usd": Decimal("10"), "cost_usd": Decimal("-10")}
