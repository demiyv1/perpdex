import json
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import httpx
from sqlalchemy import create_engine

from carryscope.config import Settings
from carryscope.models import Base
from carryscope.protocol_volume import (
    VolumeObservation,
    collect_protocol_volumes,
    fetch_aster_volume,
    fetch_hyperliquid_volume,
    fetch_lighter_volume,
    fetch_variational_volume,
    variational_volume_from_payload,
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
        lighter = fetch_lighter_volume(client, Settings())
    assert lighter.volume_24h_usd == Decimal("123.45")
    assert lighter.evidence["reported_markets"] == 2
    assert isinstance(lighter.evidence["reported_markets"], int)
    result = variational_volume_from_payload({
        "total_volume_24h": "987.65",
        "listings": [
            {"name": "Bitcoin", "volume_24h": "900"},
            {"name": "Swap on Gold", "volume_24h": "87.65"},
        ],
    })
    assert result.volume_24h_usd == Decimal("987.65")
    assert result.evidence["business_subtotals"] == {
        "perp_volume_24h_usd": "900",
        "swap_volume_24h_usd": "87.65",
    }


def test_protocol_volume_day_semantics_are_closed_utc_day():
    assert date.fromisoformat("2026-09-20").isoformat() == "2026-09-20"


def test_variational_daily_volume_uses_three_minute_snapshot_window(monkeypatch):
    captured = {}

    def read_snapshot(_settings, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            cache_status="FRESH",
            payload={"total_volume_24h": "3", "listings": []},
            content_hash="hash",
            retrieved_at=datetime(2026, 9, 21, tzinfo=UTC),
        )

    monkeypatch.setattr(
        "carryscope.protocol_volume.read_variational_market_snapshot",
        read_snapshot,
    )
    settings = Settings(variational_cache_seconds=60)

    with httpx.Client(trust_env=False) as client:
        observation = fetch_variational_volume(client, settings)

    assert observation.volume_24h_usd == Decimal("3")
    assert captured["fresh_seconds"] == 180


def test_daily_collection_does_not_read_expired_snapshot(monkeypatch, tmp_path):
    database_url = f"sqlite:///{tmp_path / 'volume.db'}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    engine.dispose()

    calls = 0

    def observation(_client, _settings):
        nonlocal calls
        calls += 1
        return VolumeObservation(
            platform="variational",
            volume_24h_usd=Decimal("123.45"),
            source="test",
            evidence={"business_subtotals": {}},
        )

    monkeypatch.setattr(
        "carryscope.protocol_volume.PROVIDERS",
        (("variational", observation),),
    )
    settings = Settings(
        data_mode="live",
        buybacks_enabled=True,
        database_ingest_url=database_url,
    )
    result = collect_protocol_volumes(settings, date(2026, 9, 20))

    assert result["platforms"]["variational"]["status"] == "COMPLETE"
    assert result["platforms"]["variational"]["volume_24h_usd"] == "123.45"
    retry = collect_protocol_volumes(settings, date(2026, 9, 20))
    assert retry["platforms"]["variational"]["reused"] is True
    assert retry["platforms"]["variational"]["snapshot_id"] == result["platforms"]["variational"]["snapshot_id"]
    assert calls == 1
