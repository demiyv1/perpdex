import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from carryscope.config import Settings
from carryscope.market_data import (
    assets_from_snapshot,
    directional_quote_cost_metrics,
    indicative_execution_metrics_100k,
    indicative_execution_na_reason_100k,
    markets_from_snapshot,
)
from carryscope.providers import (
    ProviderUnavailable,
    VariationalPublicProvider,
    VariationalStats,
    classify_variational_instrument,
    variational_validation_report,
)

FIXTURE = Path(__file__).parent / "fixtures" / "variational_live_stats.json"


def payload() -> dict[str, object]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_live_contract_accepts_decimal_strings_optional_quotes_and_unknown_fields() -> None:
    stats = VariationalStats.model_validate(payload())
    assert stats.num_markets == 4
    assert str(stats.listings[0].mark_price) == "125.5001"
    assert stats.listings[0].quotes is None
    assert stats.listings[1].quotes is not None


def test_live_contract_rejects_missing_required_fields() -> None:
    invalid = payload()
    del invalid["listings"]  # type: ignore[index]
    with pytest.raises(ValidationError):
        VariationalStats.model_validate(invalid)


def test_live_contract_rejects_listing_without_detailed_oi() -> None:
    invalid = payload()
    del invalid["listings"][0]["open_interest"]  # type: ignore[index]
    with pytest.raises(ValidationError):
        VariationalStats.model_validate(invalid)


@pytest.mark.parametrize("name", ["PancakeSwap", "Uniswap", "Swap candidate"])
def test_swap_classifier_rejects_non_prefix_names(name: str) -> None:
    assert classify_variational_instrument(name)[0] == "UNKNOWN"


def test_swap_classifier_uses_only_strict_name_prefix() -> None:
    assert classify_variational_instrument("Swap on Test Index") == (
        "SWAP",
        "NAME_PREFIX",
        "PARTIAL",
    )


def test_market_projection_preserves_missing_quote_and_ambiguous_funding() -> None:
    now = datetime(2026, 9, 12, 0, 15, tzinfo=UTC)
    provider = VariationalPublicProvider(
        Settings(data_mode="live"),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload(), request=request)
        ),
        clock=lambda: now,
    )
    snapshot = provider.snapshot()
    markets = markets_from_snapshot(snapshot, now)
    swap = next(item for item in markets if item["instrument_type"] == "SWAP")
    assert swap["quotes"]["size_100k"] is None
    assert swap["freshness"] == "QUOTE_UNAVAILABLE"
    assert swap["na_reason"] == "QUOTE_UNAVAILABLE"
    assert swap["funding_direction_model"] == "SINGLE_RATE_AMBIGUOUS"
    assert swap["gross_open_interest"] == "220000.125"
    assert swap["net_open_interest_signed"] == "20000.125"
    assert swap["net_open_interest_abs"] == "20000.125"
    assert swap["net_open_interest_direction"] == "LONG"
    assert swap["oi_updated_at"] == "2026-09-12T00:15:00Z"
    assert swap["trading_status"] == "UNKNOWN"
    assert swap["trading_status_reason"] == "UNMAPPED_SWAP_SCHEDULE"
    balanced = next(item for item in markets if item["symbol"] == "BTC")
    assert balanced["net_open_interest_direction"] == "BALANCED"
    assert balanced["net_open_interest_ratio"] is None
    assert len([item for item in markets if item["instrument_type"] == "SWAP"]) == 1
    assert len(assets_from_snapshot(snapshot, now)) == 4


def test_backend_calculates_100k_indicative_execution_metrics_with_decimal() -> None:
    quote_time = datetime(2026, 9, 12, 0, 0, tzinfo=UTC)
    result = indicative_execution_metrics_100k(
        "99.99",
        "100.01",
        "99.95",
        "100.08",
        quote_updated_at=quote_time,
    )
    assert result is not None
    assert result["reference_notional_usd"] == "100000"
    assert result["reference_price"] == "100.00"
    assert result["quote_reference_mid"] == "100.00"
    assert result["reference_price_source"] == "VARIATIONAL_SIZE_1K_QUOTE_MIDPOINT"
    assert result["quote_1k"] == {"bid": "99.99", "ask": "100.01"}
    assert result["quote_100k"] == {"bid": "99.95", "ask": "100.08"}
    long_entry = result["long_entry"]
    short_entry = result["short_entry"]
    assert Decimal(long_entry["execution_price"]) == Decimal("100.08")
    assert Decimal(short_entry["execution_price"]) == Decimal("99.95")
    assert Decimal(long_entry["position_quantity"]) == Decimal("1000")
    assert Decimal(short_entry["position_quantity"]) == Decimal("1000")
    assert Decimal(long_entry["execution_cost_usd"]) == Decimal("80")
    assert Decimal(long_entry["execution_cost_bp"]) == Decimal("8")
    assert Decimal(short_entry["execution_cost_usd"]) == Decimal("50")
    assert Decimal(short_entry["execution_cost_bp"]) == Decimal("5")
    assert Decimal(result["round_trip"]["spread_cost_usd"]) == Decimal("130")
    assert Decimal(result["round_trip"]["spread_cost_bp"]) == Decimal("13")
    assert long_entry["trading_fee_usd"] == "0"
    assert short_entry["trading_fee_usd"] == "0"
    assert result["quality_status"] == "PASS"
    assert result["calculation_version"] == "variational-100k-directional-quote-cost-v1"


def test_shared_directional_cost_matches_one_million_example() -> None:
    result = directional_quote_cost_metrics(
        "99.99",
        "100.01",
        "99.90",
        "100.12",
        position_quantity=Decimal("10000"),
        quote_updated_at=datetime(2026, 9, 12, 0, 0, tzinfo=UTC),
        calculation_version="variational-long-hold-directional-entry-cost-v2",
        reference_price_source="VARIATIONAL_SIZE_1K_QUOTE_MIDPOINT",
        target_quote_label="SIZE_1M",
    )
    assert result is not None
    assert result["reference_price"] == "100.00"
    assert result["reference_notional_usd"] == "1000000.00"
    assert Decimal(result["long_entry"]["execution_cost_usd"]) == Decimal("1200")
    assert Decimal(result["long_entry"]["execution_cost_bp"]) == Decimal("12")
    assert Decimal(result["short_entry"]["execution_cost_usd"]) == Decimal("1000")
    assert Decimal(result["short_entry"]["execution_cost_bp"]) == Decimal("10")
    assert Decimal(result["round_trip"]["spread_cost_usd"]) == Decimal("2200")
    assert Decimal(result["round_trip"]["spread_cost_bp"]) == Decimal("22")


def test_backend_directional_cost_rejects_invalid_quote_geometry() -> None:
    quote_time = datetime(2026, 9, 12, 0, 0, tzinfo=UTC)
    assert (
        indicative_execution_na_reason_100k(
            "99.99", "100.01", "100.02", "100.08", quote_updated_at=quote_time
        )
        == "INVALID_QUOTE_GEOMETRY"
    )
    assert (
        indicative_execution_na_reason_100k(
            "99.99", "100.01", "99.95", "99.98", quote_updated_at=quote_time
        )
        == "INVALID_QUOTE_GEOMETRY"
    )
    assert (
        indicative_execution_metrics_100k(
            "99.99", "100.01", "99.95", "99.98", quote_updated_at=quote_time
        )
        is None
    )
    assert (
        indicative_execution_metrics_100k(
            None, "100.01", "99.95", "100.08", quote_updated_at=quote_time
        )
        is None
    )


def test_backend_directional_cost_requires_one_quote_timestamp() -> None:
    assert (
        indicative_execution_na_reason_100k(
            "99.99",
            "100.01",
            "99.95",
            "100.08",
            quote_updated_at=None,
        )
        == "QUOTE_TIMESTAMP_UNAVAILABLE"
    )
    assert (
        indicative_execution_metrics_100k(
            "99.99",
            "100.01",
            "99.95",
            "100.08",
            quote_updated_at=None,
        )
        is None
    )


def test_provider_caches_for_sixty_seconds_and_redacts_headers() -> None:
    calls = 0
    now = datetime(2026, 9, 12, 0, 15, tzinfo=UTC)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json=payload(),
            request=request,
            headers={
                "Last-Modified": "Sat, 12 Sep 2026 00:15:00 GMT",
                "Cache-Control": "public, max-age=30",
                "Set-Cookie": "must-not-be-saved=true",
            },
        )

    provider = VariationalPublicProvider(
        Settings(data_mode="live", variational_cache_seconds=60),
        transport=httpx.MockTransport(handler),
        clock=lambda: now,
    )
    first = provider.snapshot()
    second = provider.snapshot()
    assert first is second
    assert calls == 1
    assert "set-cookie" not in first.response_headers


def test_provider_coalesces_concurrent_cache_misses() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=payload(), request=request)

    provider = VariationalPublicProvider(
        Settings(data_mode="live"),
        transport=httpx.MockTransport(handler),
    )
    with ThreadPoolExecutor(max_workers=8) as executor:
        snapshots = list(executor.map(lambda _: provider.snapshot(), range(8)))
    assert calls == 1
    assert len({item.content_hash for item in snapshots}) == 1
    assert snapshots[0].upstream_request_count == 1


def test_provider_throttles_forced_requests_per_process() -> None:
    calls = 0
    monotonic = [0.0]
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=payload(), request=request)

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        monotonic[0] += seconds

    provider = VariationalPublicProvider(
        Settings(
            data_mode="live",
            variational_max_attempts=1,
            variational_min_request_interval_seconds=1.1,
        ),
        transport=httpx.MockTransport(handler),
        monotonic=lambda: monotonic[0],
        sleeper=sleep,
    )
    provider.snapshot(force=True)
    provider.snapshot(force=True)
    assert calls == 2
    assert sleeps == [pytest.approx(1.1)]


def test_provider_honors_retry_after_and_retries_429_once() -> None:
    calls = 0
    monotonic = [0.0]
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                429,
                request=request,
                headers={"Retry-After": "2"},
            )
        return httpx.Response(200, json=payload(), request=request)

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        monotonic[0] += seconds

    provider = VariationalPublicProvider(
        Settings(
            data_mode="live",
            variational_max_attempts=2,
            variational_min_request_interval_seconds=1.1,
            variational_retry_jitter_seconds=0,
        ),
        transport=httpx.MockTransport(handler),
        monotonic=lambda: monotonic[0],
        sleeper=sleep,
        random_source=lambda: 0.0,
    )
    snapshot = provider.snapshot()
    assert calls == 2
    assert sleeps == [2.0]
    assert snapshot.upstream_rate_limit_count == 1
    assert snapshot.upstream_request_count == 2


def test_provider_returns_stale_cache_after_upstream_failure() -> None:
    calls = 0
    current = [datetime(2026, 9, 12, 0, 15, tzinfo=UTC)]

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(200, json=payload(), request=request)
        raise httpx.ConnectError("offline", request=request)

    provider = VariationalPublicProvider(
        Settings(data_mode="live", variational_cache_seconds=60),
        transport=httpx.MockTransport(handler),
        clock=lambda: current[0],
    )
    provider.snapshot()
    current[0] += timedelta(seconds=61)
    stale = provider.snapshot()
    assert stale.cache_status == "STALE"
    assert stale.stale_reason is not None


def test_provider_fails_closed_without_cache() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    provider = VariationalPublicProvider(
        Settings(data_mode="live", variational_max_attempts=1),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderUnavailable):
        provider.snapshot()


def test_validation_report_does_not_promote_swap_semantics() -> None:
    now = datetime(2026, 9, 12, 0, 15, tzinfo=UTC)
    provider = VariationalPublicProvider(
        Settings(data_mode="live"),
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload(), request=request)
        ),
        clock=lambda: now,
    )
    report = variational_validation_report(provider.snapshot(), "https://example.test")
    assert report["swap_name_prefix_count"] == 1
    assert report["validation"]["metadata_schema"] == "PASS"
    assert report["validation"]["detailed_oi_schema"] == "PASS"
    assert report["detailed_oi_listing_count"] == 4
    assert sum(report["oi_direction_counts"].values()) == 4
    assert report["upstream_request_count"] == 1
    assert report["validation"]["swap_classification"] == "PARTIAL"
    assert report["validation"]["swap_funding_direction"] == "PARTIAL"
    assert report["validation"]["swap_executable_quotes"] == "NOT_TESTED"
