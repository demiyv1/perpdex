from datetime import UTC, datetime
from decimal import Decimal

import pytest

from carryscope.browser_funding import parse_visible_funding
from carryscope.providers import ProviderUnavailable

TEXT = "Longs Pay 4.62% APR\nShorts Receive 2.62% APR\nFunding Interval: Daily*"


def test_visible_rates_are_signed_observations_not_settlements():
    result = parse_visible_funding(
        "US100S", "0.0128% / 0.0073% / 08:49:23", TEXT, datetime.now(UTC)
    )
    assert Decimal(result["long_cost_rate"]) == Decimal("0.000128")
    assert Decimal(result["short_cost_rate"]) == Decimal("-0.000073")
    assert result["settlement_verified"] is False
    assert result["apply_time"] is None
    assert result["close_price"] is None
    assert result["rate_status"] == "DISPLAYED_UPCOMING"


@pytest.mark.parametrize(
    "text",
    [
        TEXT.replace("Daily", "Hourly"),
        TEXT.replace("Shorts Receive", "Shorts"),
        TEXT + "\nLongs Pay 4.62% APR",
    ],
)
def test_missing_or_ambiguous_semantics_fail_closed(text):
    with pytest.raises(ProviderUnavailable):
        parse_visible_funding("US100S", "0.0128% / 0.0073% / 08:49:23", text, datetime.now(UTC))


@pytest.mark.parametrize(
    "button", ["-0.0128% / 0.0073% / 08:49:23", "0.0128% / 0.0073% / 08:69:23", "N/A"]
)
def test_invalid_display_fails_closed(button):
    with pytest.raises(ProviderUnavailable):
        parse_visible_funding("US100S", button, TEXT, datetime.now(UTC))
