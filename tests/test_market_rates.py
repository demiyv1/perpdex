from datetime import UTC, datetime

from carryscope.repository import swap_holding_rate_projection

NOW = datetime(2026, 9, 17, 0, 0, tzinfo=UTC)


def test_browser_swap_rate_uses_positive_cost_display_contract() -> None:
    projection = swap_holding_rate_projection(
        {
            "browser_observation": {
                "observed_at": NOW.isoformat(),
                "rate_status": "DISPLAYED_UPCOMING",
                "long_cost_rate": "0.0008",
                "short_cost_rate": "-0.0003",
                "long_direction": "PAY",
                "short_direction": "RECEIVE",
                "long_apr_percent": "29.20",
                "short_apr_percent": "10.95",
                "interval_label": "Daily",
                "settlement_verified": False,
                "na_reason": "WAITING_VARIATIONAL_APPLIED_EVENT",
            }
        },
        capture_status="PARTIAL",
        retrieved_at=NOW,
        source_timestamp=None,
    )

    assert projection is not None
    assert projection["rate_type"] == "SWAP_FINANCING"
    assert projection["long_rate"] == "0.292"
    assert projection["short_rate"] == "-0.1095"
    assert projection["long_rate_direction"] == "PAY"
    assert projection["short_rate_direction"] == "RECEIVE"
    assert projection["rate_unit"] == "SIGNED_ANNUAL_COST_DECIMAL_DISPLAYED_APR"
    assert projection["rate_period_label"] == "Annualized APR · Daily settlement"
    assert projection["rate_validation_status"] == "PARTIAL"


def test_applied_swap_rate_converts_source_cashflow_sign_to_cost_sign() -> None:
    projection = swap_holding_rate_projection(
        {
            "latest_applied": {
                "basis": "rates",
                "long_rate": "-0.0462",
                "short_rate": "0.0262",
                "apply_time": "2026-09-16T21:05:00Z",
            }
        },
        capture_status="PASS",
        retrieved_at=NOW,
        source_timestamp=NOW,
    )

    assert projection is not None
    assert projection["long_rate"] == "0.0462"
    assert projection["short_rate"] == "-0.0262"
    assert projection["long_rate_direction"] == "PAY"
    assert projection["short_rate_direction"] == "RECEIVE"
    assert projection["rate_event_stage"] == "LATEST_APPLIED"
    assert projection["rate_period_label"] == "Annualized · Daily settlement · ACT/360"
    assert projection["rate_settlement_verified"] is True
    assert projection["rate_na_reason"] is None


def test_points_rate_keeps_unit_separate_from_percentage() -> None:
    projection = swap_holding_rate_projection(
        {
            "upcoming": {
                "basis": "points",
                "long_points": "0.145188",
                "short_points": "-0.145188",
                "apply_time": "2026-09-17T21:05:00Z",
            }
        },
        capture_status="PASS",
        retrieved_at=NOW,
        source_timestamp=None,
    )

    assert projection is not None
    assert projection["long_rate"] == "-0.145188"
    assert projection["short_rate"] == "0.145188"
    assert projection["rate_unit"] == "SIGNED_COST_PRICE_POINTS_PER_POSITION_UNIT"
    assert projection["rate_event_stage"] == "UPCOMING"
    assert projection["rate_period_label"] == "NOT_ANNUALIZED · Daily price points"
    assert projection["rate_na_reason"] == "UPCOMING_NOT_YET_APPLIED"
