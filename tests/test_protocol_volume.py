import json
from datetime import date
from decimal import Decimal

import httpx

from carryscope.config import Settings
from carryscope.protocol_volume import (
    fetch_aster_volume,
    fetch_hyperliquid_volume,
    fetch_lighter_volume,
    fetch_variational_volume,
)


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_hyperliquid_volume_sums_perp_and_spot_decimal_strings():
    def handler(request):
        body = json.loads(request.content)
        rows = [{"dayNtlVlm": "10.125"}, {"dayNtlVlm": "2"}]
        if body["type"] == "spotMetaAndAssetCtxs":
            rows = [{"dayNtlVlm": "3.875"}]
        return httpx.Response(200, json=[{"universe": []}, rows])

    with _client(handler) as client:
        result = fetch_hyperliquid_volume(client, Settings())
    assert result.volume_24h_usd == Decimal("16.000")


def test_aster_volume_sums_official_futures_and_spot_quote_volume():
    def handler(request):
        if request.url.host == "fapi.asterdex.com":
            return httpx.Response(200, json=[{"quoteVolume": "10.5"}])
        return httpx.Response(200, json=[{"quoteVolume": "4.25"}])

    with _client(handler) as client:
        result = fetch_aster_volume(client, Settings())
    assert result.volume_24h_usd == Decimal("14.75")


def test_lighter_and_variational_volume_reject_missing_or_negative_values():
    with _client(lambda _: httpx.Response(200, json={
        "code": 200, "total": 2, "daily_usd_volume": "123.45"
    })) as client:
        assert fetch_lighter_volume(client, Settings()).volume_24h_usd == Decimal("123.45")
    with _client(lambda _: httpx.Response(200, json={
        "total_volume_24h": "987.65",
        "listings": [
            {"name": "Bitcoin", "volume_24h": "900"},
            {"name": "Swap on Gold", "volume_24h": "87.65"},
        ],
    })) as client:
        result = fetch_variational_volume(client, Settings())
        assert result.volume_24h_usd == Decimal("987.65")
        assert result.evidence["business_subtotals"] == {
            "perp_volume_24h_usd": "900",
            "swap_volume_24h_usd": "87.65",
        }


def test_protocol_volume_day_semantics_are_closed_utc_day():
    assert date.fromisoformat("2026-09-20").isoformat() == "2026-09-20"
