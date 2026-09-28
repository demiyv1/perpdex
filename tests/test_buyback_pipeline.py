import gzip
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

import carryscope.api as api_module
from carryscope.buyback_archive import export_archive, verify_archive
from carryscope.buyback_hyperliquid import (
    HYPE_ID,
    USDC_ID,
    HyperliquidBuybackProvider,
)
from carryscope.buyback_store import (
    BuybackReader,
    collect_buybacks,
    persist_capture,
    prune_buyback_raw_evidence,
)
from carryscope.config import Settings
from carryscope.models import (
    Base,
    BuybackCaptureRun,
    BuybackExecution,
    BuybackExecutionRawEvidence,
    PlatformMetricDailySnapshot,
    ProtocolVaultDailySnapshot,
    ProtocolVolumeDailySnapshot,
)
from carryscope.repository import DatabaseRepository

DAY = date(2026, 9, 20)
START = int(datetime(2026, 9, 20, tzinfo=UTC).timestamp() * 1000)
NOW = datetime(2026, 9, 22, tzinfo=UTC)
META = {
    "tokens": [{"index": 0, "tokenId": USDC_ID}, {"index": 150, "tokenId": HYPE_ID}],
    "universe": [{"name": "@107", "tokens": [150, 0], "index": 107}],
}


def test_archive_preserves_evidence_and_rejects_corruption(tmp_path):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        run_id = persist_capture(session, provider([fill(), fill(2)]).capture(DAY, now=NOW)).id
    receipt = export_archive(engine, run_id, tmp_path)
    path = tmp_path / receipt["path"].split("/")[-1]
    assert verify_archive(path, receipt["sha256"])["events"] == 2
    assert receipt["cloud_verified"] is False
    with pytest.raises(FileExistsError):
        export_archive(engine, run_id, tmp_path)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(BuybackExecution)) == 2
    with pytest.raises(ValueError, match="SHA256 mismatch"):
        verify_archive(path, "0" * 64)
    lines = gzip.decompress(path.read_bytes()).decode().splitlines()
    record = json.loads(lines[1])
    record["raw_fill"]["sz"] = "999"
    lines[1] = json.dumps(record)
    path.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode()))
    with pytest.raises(ValueError, match="evidence hash mismatch"):
        verify_archive(path, hashlib.sha256(path.read_bytes()).hexdigest())
    lines.pop(1)
    path.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode()))
    with pytest.raises(ValueError, match="membership mismatch"):
        verify_archive(path, hashlib.sha256(path.read_bytes()).hexdigest())


def fill(tid=1, timestamp=START + 1000, **overrides):
    return {"coin": "@107", "px": "92.777", "sz": "10.57", "fee": "0.0",
            "feeToken": "HYPE", "time": timestamp, "side": "B", "dir": "Buy",
            "hash": "0x" + "0" * 64, "tid": tid, **overrides}


def provider(rows, *, anchor=True, limit=2000, info_url="https://api.hyperliquid.xyz/info"):
    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/info"
        if body["type"] == "spotMeta":
            return httpx.Response(200, json=META)
        assert body["aggregateByTime"] is False
        if body["endTime"] < START:
            return httpx.Response(200, json=[fill(0, START - 1)] if anchor else [])
        selected = [row for row in rows if body["startTime"] <= row["time"] <= body["endTime"]]
        return httpx.Response(200, json=selected[:limit])
    return HyperliquidBuybackProvider(
        httpx.Client(transport=httpx.MockTransport(handler)),
        info_url=info_url,
        page_limit=limit,
        max_requests=120,
    )


def test_real_shape_zero_hashes_use_distinct_tids_and_do_not_assume_usd():
    capture = provider([fill(), fill(2)]).capture(DAY, now=NOW)
    assert capture.coverage == "COMPLETE"
    assert len({event.identity for event in capture.events}) == 2
    assert capture.events[0].payment_quantity == Decimal("980.65289")
    assert capture.events[0].usd_value is None
    assert capture.source_evidence["confirmation_basis"].startswith("OFFICIAL_API")


def test_provider_uses_configured_https_info_url():
    configured = "https://mirror.example/info"
    capture = provider([fill()], info_url=configured).capture(DAY, now=NOW)
    assert capture.source_evidence["endpoint"] == configured
    assert capture.events[0].evidence_uri == configured
    with pytest.raises(ValueError, match="HTTPS"):
        provider([fill()], info_url="http://mirror.example/info")


def test_saturated_intervals_bisect_without_dropping_same_timestamp_fills():
    rows = [fill(1, START + 100), fill(2, START + 100), fill(3, START + 50000000)]
    capture = provider(rows, limit=3).capture(DAY, now=NOW)
    assert len(capture.events) == 3
    with pytest.raises(ValueError, match="saturated millisecond"):
        provider([fill(1), fill(2)], limit=2).capture(DAY, now=NOW)


def test_retention_and_unknown_market_never_claim_full_day():
    assert provider([], anchor=False).capture(DAY, now=NOW).coverage == "UNKNOWN"
    assert provider([fill()], anchor=False).capture(DAY, now=NOW).coverage == "PARTIAL"
    capture = provider([fill(), fill(2, coin="@999")]).capture(DAY, now=NOW)
    assert capture.coverage == "PARTIAL"
    assert capture.warnings == ["UNSUPPORTED_ASSISTANCE_FUND_MARKET"]


def test_conflicts_invalid_direction_and_open_day_fail_closed():
    with pytest.raises(ValueError, match="conflicting"):
        provider([fill(), fill(sz="11")]).capture(DAY, now=NOW)
    with pytest.raises(ValueError, match="direction"):
        provider([fill(side="unknown")]).capture(DAY, now=NOW)
    with pytest.raises(ValueError, match="closed UTC"):
        provider([]).capture(NOW.date(), now=NOW)
    source = provider([fill()])
    source.max_requests = 1
    with pytest.raises(ValueError, match="budget"):
        source.capture(DAY, now=NOW)


def test_persistence_retries_conflicts_and_failed_capture_preserve_evidence(tmp_path, monkeypatch):
    url = f"sqlite+pysqlite:///{tmp_path / 'buybacks.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    capture = provider([fill()]).capture(DAY, now=NOW)
    with Session(engine) as session, session.begin():
        first = persist_capture(session, capture)
        first_id = first.id
    with Session(engine) as session, session.begin():
        retry = persist_capture(session, capture)
        retry_id = retry.id
        assert session.scalar(select(func.count()).select_from(BuybackExecution)) == 1
        assert retry_id == first_id
    corrected = provider([fill(sz="11")]).capture(DAY, now=NOW)
    with Session(engine) as session, session.begin():
        with pytest.raises(ValueError, match="explicit correction lineage"):
            persist_capture(session, corrected)
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(BuybackExecution)) == 1
    with Session(engine) as session, session.begin():
        partial = provider([fill()], anchor=False).capture(DAY, now=NOW)
        persist_capture(session, partial)
    retained = BuybackReader(engine).overview(1, today=DAY + timedelta(days=1))["series"][0]
    assert retained["run_id"] == retry_id
    assert retained["last_attempt_status"] == "PARTIAL"
    assert retained["using_previous_capture"] is True
    settings = Settings(data_mode="live", buybacks_enabled=True, database_ingest_url=url)
    def fail(*args, **kwargs):
        raise ValueError("upstream unavailable")
    monkeypatch.setattr(HyperliquidBuybackProvider, "capture", fail)
    with pytest.raises(ValueError, match="upstream"):
        collect_buybacks(settings, DAY)
    reader = BuybackReader(engine)
    day = reader.overview(1, today=DAY + timedelta(days=1))["series"][0]
    assert day["last_attempt_status"] == "FAILED"
    assert day["run_id"] == retry_id
    assert reader.events(first_id, 0, 1)["items"][0]["quantity"] == "10.57"
    evidence = reader.events(first_id, 0, 1)["items"][0]["id"]
    assert reader.evidence(evidence)["raw_fill"]["sz"] == "10.57"
    assert reader.events("missing", 0, 1) is None
    assert reader.overview(2, today=DAY + timedelta(days=1))["series"][0]["summary"] is None
    engine.dispose()


def test_raw_retention_prunes_payload_inside_rolling_ledger_window(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'retention.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        run = persist_capture(
            session,
            provider([fill()]).capture(DAY, now=NOW),
            retention_days=90,
        )
        run_id = run.id
        event_id = run.event_ids[0]
        raw = session.get(BuybackExecutionRawEvidence, event_id)
        assert raw is not None
        raw.retain_until = NOW - timedelta(seconds=1)
    settings = Settings(
        data_mode="live",
        buybacks_enabled=True,
        database_ingest_url=url,
        buyback_raw_retention_days=90,
    )
    result = prune_buyback_raw_evidence(settings, now=NOW)
    assert result["execution_raw_deleted"] == 1
    assert result["rolling_ledger_records_deleted"] == 0
    with Session(engine) as session:
        assert session.get(BuybackExecution, event_id) is not None
        assert session.get(BuybackExecutionRawEvidence, event_id) is None
    evidence = BuybackReader(engine).evidence(event_id)
    assert evidence is not None
    assert evidence["raw_fill"] is None
    assert evidence["raw_evidence_status"] == "PRUNED"
    assert evidence["raw_fill_sha256"]
    assert evidence["provider_trade_id"] == "1"
    with pytest.raises(ValueError, match="outside local retention"):
        export_archive(engine, run_id, tmp_path)
    engine.dispose()


def test_value_capture_retention_deletes_only_rows_outside_rolling_window(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'rolling-retention.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    old_at = datetime(2026, 9, 20, tzinfo=UTC)
    recent_at = datetime(2026, 12, 29, tzinfo=UTC)
    with Session(engine) as session, session.begin():
        for prefix, occurred_at in (("old", old_at), ("recent", recent_at)):
            day = occurred_at.date().isoformat()
            session.add(BuybackExecution(
                id=f"{prefix}-execution", platform="hyperliquid",
                execution_key=f"{prefix}/1", occurred_at=occurred_at,
                normalized={}, raw_fill=None,
            ))
            session.add(BuybackCaptureRun(
                id=f"{prefix}-run", platform="hyperliquid", day_utc=day,
                status="COMPLETE", summary={}, source_evidence={}, event_ids=[],
            ))
            session.add(ProtocolVolumeDailySnapshot(
                id=f"{prefix}-volume", platform="hyperliquid", day_utc=day,
                status="COMPLETE", volume_24h_usd=Decimal("1"),
                captured_at=occurred_at, source="test", source_evidence={},
            ))
            session.add(ProtocolVaultDailySnapshot(
                id=f"{prefix}-vault", snapshot_date_utc=occurred_at,
                retrieved_at=occurred_at, balance_usdc=Decimal("1"),
                source_block_number=1, wallet_address="0x0000000000000000000000000000000000000001",
                token_contract="0x0000000000000000000000000000000000000002",
                chain="arbitrum", source="test", data_quality="PASS",
                calculation_version="test",
            ))
            session.add(PlatformMetricDailySnapshot(
                id=f"{prefix}-platform", snapshot_date_utc=occurred_at,
                retrieved_at=occurred_at, user_open_interest_usd=Decimal("1"),
                total_volume_24h_usd=Decimal("1"), market_count=1,
                source_content_hash=prefix, source="test", data_quality="PASS",
                calculation_version="test",
            ))
    result = prune_buyback_raw_evidence(
        Settings(
            data_mode="live", buybacks_enabled=True,
            database_ingest_url=url, value_capture_retention_days=92,
        ),
        now=datetime(2026, 12, 31, tzinfo=UTC),
    )
    assert result["rolling_ledger_records_deleted"] == 2
    assert result["protocol_volume_snapshots_deleted"] == 1
    assert result["protocol_vault_snapshots_deleted"] == 1
    assert result["platform_metric_snapshots_deleted"] == 1
    with Session(engine) as session:
        assert session.get(BuybackExecution, "old-execution") is None
        assert session.get(BuybackCaptureRun, "old-run") is None
        assert session.get(BuybackExecution, "recent-execution") is not None
        assert session.get(BuybackCaptureRun, "recent-run") is not None
        assert session.get(ProtocolVolumeDailySnapshot, "recent-volume") is not None
        assert session.get(ProtocolVaultDailySnapshot, "recent-vault") is not None
        assert session.get(PlatformMetricDailySnapshot, "recent-platform") is not None
    engine.dispose()


def test_buyback_api_pagination_evidence_and_disabled_state(tmp_path, monkeypatch):
    url = f"sqlite+pysqlite:///{tmp_path / 'api.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        run = persist_capture(session, provider([fill(), fill(2)]).capture(DAY, now=NOW))
        run_id = run.id
    settings = Settings(data_mode="live", buybacks_enabled=True, database_url=url)
    monkeypatch.setattr(api_module, "settings", settings)
    repo = DatabaseRepository(settings)
    monkeypatch.setattr(api_module, "repository", repo)
    client = TestClient(api_module.app)
    # The fixture date is intentionally fixed; keep it inside the widest public
    # rolling window instead of coupling this contract test to wall-clock time.
    overview = client.get("/api/v1/buybacks?days=90")
    assert overview.status_code == 200
    assert overview.json()["meta"]["validation_status"] == "PARTIAL"
    assert {
        "as_of", "source_timestamp", "retrieved_at", "calculation_version",
        "sample_size", "na_reason",
    } <= overview.json()["meta"].keys()
    first = client.get(f"/api/v1/buybacks/runs/{run_id}?limit=1").json()["data"]
    assert first["next_offset"] == 1
    second = client.get(f"/api/v1/buybacks/runs/{run_id}?offset=1&limit=1").json()["data"]
    assert second["next_offset"] is None
    assert first["items"][0]["id"] != second["items"][0]["id"]
    evidence = client.get(f"/api/v1/buybacks/evidence/{first['items'][0]['id']}")
    assert evidence.json()["data"]["raw_fill"]["tid"] == 1
    assert client.get("/api/v1/buybacks/runs/missing").status_code == 404
    assert client.get("/api/v1/buybacks?days=999").status_code == 422
    assert client.post("/api/v1/buybacks").status_code == 405
    monkeypatch.setattr(api_module, "settings", Settings(buybacks_enabled=False))
    assert client.get("/api/v1/buybacks").status_code == 503
    repo.engine.dispose()
    engine.dispose()
