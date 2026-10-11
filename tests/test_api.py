import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import carryscope.api as api_module
from carryscope.api import app
from carryscope.config import Settings
from carryscope.providers import VariationalPublicProvider

client = TestClient(app)


PUBLIC_ENDPOINTS = [
    "/health/live",
    "/health/ready",
    "/api/v1/summary",
    "/api/v1/platform-stats",
    "/api/v1/platform-stats/history",
    "/api/v1/protocol-vault",
    "/api/v1/assets",
    "/api/v1/assets/asset-brent",
    "/api/v1/markets",
    "/api/v1/swap-costs",
    "/api/v1/observations",
    "/api/v1/listings",
    "/api/v1/netting",
    "/api/v1/funding/status",
    "/api/v1/cohorts",
    "/api/v1/cohorts/listing-brent",
    "/api/v1/cohorts/listing-brent/evidence",
    "/api/v1/rolling/stats",
    "/api/v1/rolling/reliability",
    "/api/v1/data-health",
    "/api/v1/methodology",
    "/api/v1/experiments/long-hold",
    "/api/v1/experiments/long-hold/health",
    "/api/v1/experiments/long-hold/long-hold-xaus",
    "/api/v1/experiments/long-hold/long-hold-xaus/positions",
    "/api/v1/experiments/long-hold/long-hold-xaus/series",
    "/api/v1/experiments/long-hold/long-hold-xaus/cost-events",
    "/api/v1/experiments/long-hold/long-hold-xaus/cost-events.csv",
]


def test_all_public_endpoints_are_readable() -> None:
    for endpoint in PUBLIC_ENDPOINTS:
        response = client.get(endpoint)
        assert response.status_code == 200, endpoint
        if endpoint.startswith("/api/") and not endpoint.endswith(".csv"):
            assert response.json()["meta"]["notice"] == "演示数据，非真实市场状态或研究结论"
            assert response.json()["meta"]["validation_status"] == "NOT_TESTED"


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_public_api_rejects_writes(method: str) -> None:
    response = client.request(method, "/api/v1/assets", json={"symbol": "NOPE"})
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "READ_ONLY_API"


def test_openapi_has_no_write_operations() -> None:
    for operations in client.get("/openapi.json").json()["paths"].values():
        assert not ({"post", "put", "patch", "delete"} & set(operations))


def test_long_hold_compact_series_keeps_only_chart_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    detail_calls: list[bool] = []

    def fake_detail(experiment_id: str, *, include_series: bool = True) -> dict[str, str]:
        assert experiment_id == "study"
        detail_calls.append(include_series)
        return {"id": experiment_id}

    monkeypatch.setattr(api_module.repository, "long_hold_experiment", fake_detail)
    compact_calls: list[bool] = []

    def fake_series(experiment_id: str, *, compact: bool = False) -> list[dict[str, object]]:
        compact_calls.append(compact)
        return [
            {
                "leg_id": f"{experiment_id}-leg",
                "timestamp": "2026-10-12T00:00:00Z",
                "cumulative_funding_cost_usd": "12.34",
            }
        ]

    monkeypatch.setattr(
        api_module.repository,
        "long_hold_series",
        fake_series,
    )

    response = client.get("/api/v1/experiments/long-hold/study/series?compact=true")

    assert response.status_code == 200
    assert detail_calls == [False]
    assert compact_calls == [True]
    assert response.json()["data"] == [
        {
            "leg_id": "study-leg",
            "timestamp": "2026-10-12T00:00:00Z",
            "cumulative_funding_cost_usd": "12.34",
        }
    ]


def test_olp_monitor_is_read_only_and_explicitly_backfilling_in_fixture_mode() -> None:
    overview = client.get("/api/v1/olp/overview")
    assert overview.status_code == 200
    assert overview.json()["data"]["publication_status"] == "BACKFILLING"
    assert overview.json()["meta"]["validation_status"] == "NOT_TESTED"
    methodology = client.get("/api/v1/olp/methodology")
    assert methodology.status_code == 200
    assert set(methodology.json()["data"]["source_classes"]) == {
        "ONCHAIN_VERIFIED",
        "OFFICIAL_API",
        "DERIVED",
        "EXPERIMENTAL",
    }
    assert methodology.json()["data"]["formulas"]["verified_tvl"] == "settlement_pool_tvl"
    assert (
        methodology.json()["data"]["formulas"]["core_olp_vault"]
        == "reported_separately_and_excluded_from_verified_tvl"
    )
    assert "/api/v1/olp/loss-refund" not in client.get("/openapi.json").json()["paths"]
    assert client.post("/api/v1/olp/overview").status_code == 405
    assert client.get("/api/v1/olp/settlements", params={"event_type": "pool_created"}).status_code == 200
    assert client.get("/api/v1/olp/settlements", params={"event_type": "olp_to_pool_transfer"}).status_code == 200
    bounded = client.get("/api/v1/olp/settlements", params={"search": "0xabc"}).json()["data"]
    assert bounded["page"]["public_window_rows"] == 10_000
    assert bounded["page"]["retention_rows"] == 100_000
    assert client.get("/api/v1/olp/settlements", params={"event_type": "unknown"}).status_code == 422


def test_head_options_and_parameter_bounds() -> None:
    head = client.head("/api/v1/summary")
    assert head.status_code == 200
    assert head.content == b""
    options = client.options("/api/v1/summary")
    assert options.status_code == 204
    invalid = client.get("/api/v1/assets", params={"limit": 101})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"


def test_cursor_pagination_and_invalid_cursor() -> None:
    first = client.get("/api/v1/assets", params={"limit": 1})
    page = first.json()["data"]["page"]
    assert page["has_more"] is True
    second = client.get("/api/v1/assets", params={"limit": 1, "cursor": page["next_cursor"]})
    assert second.json()["data"]["items"][0]["id"] != first.json()["data"]["items"][0]["id"]
    assert client.get("/api/v1/markets", params={"cursor": "bad"}).status_code == 400


def test_recent_listing_events_match_full_tracker_prefix() -> None:
    recent = client.get("/api/v1/listings", params={"platform": "Variational", "limit": 5})
    full = client.get("/api/v1/listings", params={"platform": "Variational", "limit": 100})

    assert recent.status_code == 200
    assert full.status_code == 200
    recent_rows = recent.json()["data"]["items"]
    full_rows = full.json()["data"]["items"]
    assert [
        (row["id"], row["detected_at"], row["tradable_at"]) for row in recent_rows
    ] == [
        (row["id"], row["detected_at"], row["tradable_at"])
        for row in full_rows[: len(recent_rows)]
    ]


def test_listing_market_view_merges_discovery_and_quote_milestones() -> None:
    records = [
        {
            "id": "quote-event",
            "market_id": "variational:SOFI",
            "event": "FIRST_VALID_TRADABLE",
            "detected_at": "2026-09-30T21:02:33+00:00",
            "tradable_at": "2026-09-30T21:01:19+00:00",
            "first_seen_at": "2026-09-30T20:10:18+00:00",
            "raw_response_id": "quote-raw",
            "symbol": "SOFI",
        },
        {
            "id": "discovery-event",
            "market_id": "variational:SOFI",
            "event": "FIRST_SEEN_BY_CARRYSCOPE",
            "detected_at": "2026-09-30T20:10:18+00:00",
            "tradable_at": None,
            "first_seen_at": "2026-09-30T20:10:18+00:00",
            "raw_response_id": "discovery-raw",
            "symbol": "SOFI",
        },
    ]

    rows = api_module._listing_market_milestones(records)

    assert len(rows) == 1
    assert rows[0]["detected_at"] == "2026-09-30T20:10:18+00:00"
    assert rows[0]["tradable_at"] == "2026-09-30T21:01:19+00:00"
    assert rows[0]["tradable_confirmed_at"] == "2026-09-30T21:02:33+00:00"
    assert rows[0]["first_observed_event"] == "FIRST_SEEN_BY_CARRYSCOPE"
    assert rows[0]["latest_event"] == "FIRST_VALID_TRADABLE"
    assert rows[0]["event_count"] == 2
    assert rows[0]["raw_response_id"] == "discovery-raw"
    assert rows[0]["quote_raw_response_id"] == "quote-raw"


def test_listing_market_view_is_unique_and_exposes_time_semantics() -> None:
    response = client.get("/api/v1/listings", params={"view": "markets", "limit": 100})

    assert response.status_code == 200
    payload = response.json()
    market_ids = [row["market_id"] for row in payload["data"]["items"]]
    assert len(market_ids) == len(set(market_ids))
    assert payload["meta"]["response_view"] == "markets"
    assert payload["meta"]["time_semantics"] == {
        "detected_at": "SYSTEM_FIRST_OBSERVED_AT",
        "tradable_at": "PROVIDER_QUOTE_SOURCE_AT",
        "tradable_confirmed_at": "CARRYSCOPE_CAPTURE_CONFIRMED_AT",
    }
    assert client.get("/api/v1/listings", params={"view": "invalid"}).status_code == 422


def test_listing_market_scope_separates_current_from_historical() -> None:
    records = [
        {"market_id": "variational:BTC", "market_status": "OBSERVED"},
        {"market_id": "variational:BTC", "market_status": "OBSERVED"},
        {"market_id": "variational:OLD", "market_status": "NO_LONGER_OBSERVED"},
        {"market_id": "variational:PENDING", "market_status": "MISSING_PENDING"},
    ]

    scope = api_module._listing_market_scope(
        records,
        current_market_ids={"variational:BTC", "variational:NEW"},
    )

    assert scope == {
        "current_market_count": 2,
        "historical_market_count": 4,
        "current_not_observed_market_count": 2,
        "market_status_counts": {
            "OBSERVED": 1,
            "NO_LONGER_OBSERVED": 1,
            "MISSING_PENDING": 1,
        },
    }


def test_etag_returns_not_modified() -> None:
    first = client.get("/api/v1/summary")
    second = client.get("/api/v1/summary", headers={"If-None-Match": first.headers["etag"]})
    assert second.status_code == 304
    assert second.content == b""


def test_evidence_does_not_expose_sensitive_fields() -> None:
    response = client.get("/api/v1/cohorts/listing-brent/evidence")
    serialized = response.text.lower()
    assert "authorization" not in serialized
    assert "cookie" not in serialized
    assert "api_key" not in serialized


def test_sample_threshold_blocks_fixture_ranking() -> None:
    summary = client.get("/api/v1/summary").json()["data"]
    stats = client.get("/api/v1/rolling/stats").json()["data"]
    assert summary["ranking"] is None
    assert stats["ranking_allowed"] is False


def test_long_hold_fixture_is_explicitly_waiting_and_csv_is_downloadable() -> None:
    experiments = client.get("/api/v1/experiments/long-hold").json()["data"]["items"]
    assert len(experiments) == 6
    assert all(item["status"] == "WAITING_VARIATIONAL_RATE_SOURCE" for item in experiments)
    detail = client.get("/api/v1/experiments/long-hold/long-hold-xaus").json()["data"]
    assert len(detail["legs"]) == 4
    assert all(leg["opened_at"] is None for leg in detail["legs"])
    assert all("cumulative_entry_slippage_usd" in leg for leg in detail["legs"])
    assert all("cumulative_trading_fee_usd" in leg for leg in detail["legs"])
    assert len(detail["venue_cost_totals"]) == 2
    assert all(item["completeness"] == "PARTIAL" for item in detail["venue_cost_totals"])
    assert all(item["total_cost_usd"] is None for item in detail["venue_cost_totals"])
    csv_response = client.get("/api/v1/experiments/long-hold/long-hold-xaus/cost-events.csv")
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")
    assert csv_response.text.startswith("event_id,experiment_id,leg_id")
    assert (
        "superseded_by_event_id,is_effective,evidence_status" in csv_response.text.splitlines()[0]
    )


def test_live_market_routes_support_aggregate_and_strict_swap_views(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "variational_live_stats.json").read_text(
            encoding="utf-8"
        )
    )
    settings = Settings(data_mode="live")
    provider = VariationalPublicProvider(
        settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload, request=request)
        ),
        clock=lambda: datetime(2026, 9, 12, 0, 15, tzinfo=UTC),
    )
    monkeypatch.setattr(api_module, "settings", settings)
    monkeypatch.setattr(api_module, "live_market_provider", provider)

    monkeypatch.setattr(
        api_module,
        "_persisted_olp_vault_snapshot",
        lambda: {
            "balance_usdc": Decimal("12223955.135637"),
            "block_number": 506_098_837,
            "retrieved_at": datetime(2026, 9, 12, 0, 16, tzinfo=UTC),
            "wallet_address": "0x74bbbb0e7f0bad6938509dd4b556a39a4db1f2cd",
            "source": "ARBITRUM_RPC_PERSISTED_SNAPSHOT",
            "cache_status": "FRESH",
            "stale_reason": None,
        },
    )

    platform_response = client.get("/api/v1/platform-stats")
    assert platform_response.status_code == 200
    platform = platform_response.json()["data"]
    assert platform["user_open_interest_usd"] == "220000.125"
    assert platform["reported_total_open_interest_usd"] == "220000.125"
    assert platform["olp_counterparty_open_interest_usd"] == "0.000"
    assert platform["total_volume_24h_usd"] == "1234567.8901"
    assert platform["protocol_tvl_usd"] == "500000.00"
    assert platform["protocol_tvl_scope"] == "SETTLEMENT_POOLS_ONLY"
    assert platform["olp_capacity_usd"] is None
    assert platform["olp_capacity_na_reason"] == "OFFICIAL_PUBLIC_API_FIELD_UNAVAILABLE"
    assert platform["olp_vault_balance_usdc"] == "12223955.135637"
    assert platform["olp_vault_balance_label"] == "Arbitrum OLP金库余额（不包含正在对冲部分）"
    assert platform["olp_vault_block_number"] == 506_098_837
    assert platform["olp_vault_data_status"] == "FRESH"
    assert platform["olp_vault_source"] == "ARBITRUM_RPC_PERSISTED_SNAPSHOT"

    assets_response = client.get(
        "/api/v1/assets",
        params={"platform": "Variational", "search": "test", "limit": 10},
    )
    assert assets_response.status_code == 200
    assert assets_response.json()["meta"]["data_mode"] == "live"
    asset = assets_response.json()["data"]["items"][0]
    assert asset["symbol"] == "XTESTS"
    assert asset["long_open_interest"] == "120000.125"
    assert asset["short_open_interest"] == "100000"
    assert asset["net_open_interest_direction"] == "LONG"
    assert asset["net_open_interest_signed"] == asset["user_net_exposure"]
    assert asset["rate_type"] == "SWAP_FINANCING"
    assert asset["long_rate"] is None
    assert asset["rate_na_reason"] == "SWAP_FINANCING_CAPTURE_UNAVAILABLE"

    all_assets = client.get(
        "/api/v1/assets",
        params={"platform": "Variational", "sort": "short_oi", "limit": 10},
    )
    assert all_assets.status_code == 200
    assert all_assets.json()["meta"]["sample_size"] == 4
    assert len(all_assets.json()["data"]["items"]) == 4

    net_sorted = client.get(
        "/api/v1/assets",
        params={"platform": "Variational", "sort": "net_oi", "limit": 10},
    )
    assert net_sorted.status_code == 200
    assert net_sorted.json()["data"]["items"][0]["symbol"] == "XTESTS"

    swaps_response = client.get(
        "/api/v1/markets",
        params={"platform": "Variational", "instrument_type": "SWAP", "limit": 10},
    )
    assert swaps_response.status_code == 200
    swaps = swaps_response.json()["data"]["items"]
    assert [item["symbol"] for item in swaps] == ["XTESTS"]
    assert swaps[0]["classification_basis"] == "NAME_PREFIX"
    assert swaps[0]["na_reason"] == "QUOTE_UNAVAILABLE"
    assert swaps[0]["trading_status"] == "UNKNOWN"
    assert swaps[0]["trading_status_reason"] == "UNMAPPED_SWAP_SCHEDULE"

    swap_costs_response = client.get("/api/v1/swap-costs")
    assert swap_costs_response.status_code == 200
    assert swap_costs_response.headers["cache-control"].startswith("public, max-age=30")
    swap_costs = swap_costs_response.json()
    assert swap_costs["meta"]["sample_size"] == 1
    assert [item["symbol"] for item in swap_costs["data"]["items"]] == ["XTESTS"]
    assert "indicative_execution_100k" in swap_costs["data"]["items"][0]

    perps_response = client.get(
        "/api/v1/markets",
        params={"platform": "Variational", "search": "BTC", "limit": 10},
    )
    assert perps_response.status_code == 200
    perp = perps_response.json()["data"]["items"][0]
    assert perp["rate_type"] == "PERP_FUNDING"
    assert perp["raw_rate"] == "0.0001"
    assert perp["rate_period_seconds"] == 3600
    assert perp["rate_period_label"] == "1h interval · NOT_ANNUALIZED"
    assert perp["long_rate"] is None
    assert perp["rate_na_reason"] == "FUNDING_DIRECTION_UNVERIFIED"
    execution = perp["indicative_execution_100k"]
    assert execution["reference_notional_usd"] == "100000"
    reference = (Decimal("100000") + Decimal("100001")) / Decimal("2")
    assert Decimal(execution["reference_price"]) == reference
    assert execution["reference_price_source"] == "VARIATIONAL_SIZE_1K_QUOTE_MIDPOINT"
    assert execution["reference_quote_time_skew_seconds"] == "0"
    assert execution["calculation_version"] == "variational-100k-directional-quote-cost-v1"
    long_entry = execution["long_entry"]
    short_entry = execution["short_entry"]
    quantity = Decimal("100000") / reference
    assert Decimal(long_entry["execution_price"]) == Decimal("100006")
    assert Decimal(long_entry["execution_cost_usd"]) == (
        (Decimal("100006") - reference) * quantity
    )
    assert Decimal(short_entry["execution_price"]) == Decimal("99995")
    assert Decimal(short_entry["execution_cost_usd"]) == (
        (reference - Decimal("99995")) * quantity
    )
    assert Decimal(execution["round_trip"]["spread_cost_usd"]) == (
        (Decimal("100006") - Decimal("99995")) * quantity
    )
    swap_execution = swap_costs["data"]["items"][0]
    assert swap_execution["indicative_execution_100k"] is None
    assert swap_execution["indicative_execution_100k_na_reason"] == "MARKET_STATUS_UNKNOWN"

    unknown_status = client.get(
        "/api/v1/markets",
        params={
            "platform": "Variational",
            "instrument_type": "SWAP",
            "trading_status": "UNKNOWN",
            "limit": 10,
        },
    )
    assert unknown_status.status_code == 200
    assert [item["symbol"] for item in unknown_status.json()["data"]["items"]] == ["XTESTS"]

    assert (
        client.get("/api/v1/markets", params={"trading_status": "NOT_APPLICABLE"}).status_code
        == 422
    )


def test_swap_costs_auto_includes_future_swap_without_ticker_allowlist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A newly classified Swap must appear without a code or deploy-time change."""

    records = [
        {
            "id": "market-xaus",
            "platform": "Variational",
            "symbol": "XAUS",
            "name": "Swap on Gold Spot",
            "instrument_type": "SWAP",
            "trading_status": "OPEN",
        },
        {
            "id": "market-future",
            "platform": "Variational",
            "symbol": "FUTURES",
            "name": "Swap on Future Verified Asset",
            "instrument_type": "SWAP",
            "trading_status": "UNKNOWN",
            "trading_status_reason": "UNMAPPED_SWAP_SCHEDULE",
            "indicative_execution_100k": None,
        },
        {
            "id": "market-uniswap",
            "platform": "Variational",
            "symbol": "UNI",
            "name": "Uniswap",
            "instrument_type": "UNKNOWN",
        },
    ]
    monkeypatch.setattr(
        api_module,
        "_market_source",
        lambda kind: (
            records,
            {
                "data_mode": "live",
                "retrieved_at": "2026-10-07T00:00:00+00:00",
                "validation_status": "PARTIAL",
            },
        ),
    )

    response = client.get("/api/v1/swap-costs")

    assert response.status_code == 200
    payload = response.json()
    assert payload["meta"]["sample_size"] == 2
    assert [item["symbol"] for item in payload["data"]["items"]] == ["FUTURES", "XAUS"]
    future = payload["data"]["items"][0]
    assert future["trading_status"] == "UNKNOWN"
    assert future["trading_status_reason"] == "UNMAPPED_SWAP_SCHEDULE"
    assert future["indicative_execution_100k"] is None
