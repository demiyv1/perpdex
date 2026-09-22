from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from carryscope.buybacks import BuybackEvent, aggregate_buyback_day

DAY = date(2026, 9, 21)


def event(**overrides):
    return BuybackEvent.model_validate({
        "platform": "test", "network": "testnet", "transaction_id": "tx",
        "execution_index": "0", "event_type": "PURCHASE",
        "occurred_at": "2026-09-21T12:00:00Z", "token_id": "testnet:token",
        "quantity": "10", "payment_asset_id": "testnet:usdc", "payment_quantity": "20",
        "usd_value": "19.98", "valuation_source": "test-price",
        "valuation_at": "2026-09-21T12:00:00Z", "evidence_uri": "urn:test:execution",
        "attribution_evidence": "urn:test:program", "methodology_version": "test-v1",
        "finalized": True, **overrides,
    })


def aggregate(events, coverage="COMPLETE"):
    return aggregate_buyback_day(events, platform="test", day_utc=DAY, coverage=coverage)


def test_repeated_purchase_transfer_and_burn_do_not_inflate_buyback():
    purchase = event()
    result = aggregate([
        purchase, purchase, event(execution_index="1", event_type="TRANSFER"),
        event(execution_index="2", event_type="BURN"),
        event(execution_index="3", event_type="ANNOUNCEMENT"),
    ])
    assert result.purchase_count == 1
    assert result.quantities_by_token == {"testnet:token": Decimal("10")}
    assert result.payments_by_asset == {"testnet:usdc": Decimal("20")}
    assert result.observed_usd_subtotal == Decimal("19.98")


def test_missing_coverage_is_not_zero_and_missing_price_is_not_stablecoin_parity():
    assert aggregate([], "UNKNOWN").observed_usd_subtotal is None
    assert aggregate([], "PARTIAL").observed_usd_subtotal is None
    assert aggregate([]).observed_usd_subtotal == 0
    result = aggregate([event(usd_value=None, valuation_source=None, valuation_at=None)])
    assert result.status == "PARTIAL"
    assert result.missing_valuation_count == 1
    assert result.observed_usd_subtotal is None


def test_unattributed_pending_and_invalid_purchases_are_not_counted():
    result = aggregate([
        event(attribution_evidence=None), event(execution_index="1", finalized=False),
        event(execution_index="2", valid=False),
    ])
    assert result.purchase_count == 0
    assert result.excluded_purchase_count == 2
    assert result.observed_usd_subtotal is None
    assert result.status == "PARTIAL"


def test_conflicts_fail_in_both_orders_and_resolved_invalidation_removes_purchase():
    old, corrected = event(), event(quantity="11")
    for batch in ([old, corrected], [corrected, old]):
        with pytest.raises(ValueError, match="unresolved execution conflict"):
            aggregate(batch)
    assert aggregate([event(valid=False)]).purchase_count == 0


def test_utc_boundaries_and_platform_filter():
    result = aggregate([
        event(occurred_at="2026-09-22T00:00:00+08:00"),
        event(execution_index="1", occurred_at="2026-09-22T00:00:00Z"),
        event(execution_index="2", platform="other"),
    ])
    assert result.purchase_count == 1
    with pytest.raises(ValidationError, match="timezone"):
        event(occurred_at=datetime(2026, 9, 21))


def test_multiple_executions_and_assets_remain_separate_without_rounding():
    result = aggregate([
        event(quantity="10000000000000000000000000000.000000000000000001"),
        event(execution_index="1", quantity="0.000000000000000001"),
        event(execution_index="2", token_id="testnet:other", quantity="3"),
    ])
    assert result.purchase_count == 3
    assert result.quantities_by_token["testnet:token"] == Decimal(
        "10000000000000000000000000000.000000000000000002"
    )
    assert result.quantities_by_token["testnet:other"] == 3


@pytest.mark.parametrize("overrides", [
    {"quantity": "NaN"}, {"quantity": "-1"}, {"payment_quantity": None},
    {"valuation_source": None}, {"valuation_at": None},
    {"occurred_at": datetime(2026, 9, 21, tzinfo=UTC), "usd_value": "Infinity"},
])
def test_invalid_evidence_amount_pairs_are_rejected(overrides):
    with pytest.raises(ValidationError):
        event(**overrides)
