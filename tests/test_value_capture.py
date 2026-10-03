import json
import os
import subprocess
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from carryscope.buyback_aster import WALLET, capture_aster, collect_aster
from carryscope.config import Settings
from carryscope.models import (
    Base,
    BuybackCaptureRun,
    BuybackRunRawEvidence,
    PlatformMetricDailySnapshot,
    ProtocolVaultDailySnapshot,
    ProtocolVolumeDailySnapshot,
    VariationalListingSnapshot,
)
from carryscope.repository import DatabaseRepository
from carryscope.value_capture import annualized_reference_amount, overview, per_billion


def test_ratio_missing_invalid_and_negative_treasury_change():
    assert per_billion("-500", "2000000000", aligned=True) == "-250.00000000"
    for volume in (None, "0", "-1", "NaN", "Infinity"):
        assert per_billion("10", volume, aligned=True) is None
    assert per_billion("10", "100", aligned=False) is None


def test_annualized_reference_requires_a_complete_window():
    complete = [{"capture": "10"} for _ in range(7)]
    assert annualized_reference_amount(complete, 7) == "3650"
    assert annualized_reference_amount(complete[:6], 7) is None
    complete[-1]["capture"] = None
    assert annualized_reference_amount(complete, 7) is None


def test_aster_saturation_private_and_rpc_errors():
    day = date(2026, 9, 20)
    start = int(datetime(2026, 9, 20, tzinfo=UTC).timestamp() * 1000)
    fills = [{"symbol": "ASTERUSDT", "side": "BUY", "price": "0.7", "qty": "10",
              "time": start + i * 1000} for i in range(1001)]
    privacy = "disabled"

    def handle(request):
        body = json.loads(request.content)
        address, _, lo, hi, _ = body["params"]
        assert address == WALLET
        return httpx.Response(200, json={"id": body["id"], "result": {
            "address": address, "startTime": lo, "endTime": hi, "accountPrivacy": privacy,
            "fills": [f for f in fills if lo <= f["time"] <= hi][:1000]}})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = capture_aster(client, day, now=datetime(2026, 9, 22, tzinfo=UTC))
        assert result["status"] == "COMPLETE"
        assert result["summary"]["purchase_count"] == 1001
        assert result["summary"]["payment"] == "7007.0"
        privacy = "enabled"
        assert capture_aster(client, day)["status"] == "PARTIAL"
        with pytest.raises(ValueError, match="closed UTC"):
            capture_aster(client, day, now=datetime(2026, 9, 20, tzinfo=UTC))
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"error": {}}))) as client:
        with pytest.raises(ValueError, match="RPC error"):
            capture_aster(client, day)


def test_aster_collector_persists_failed_attempt(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'aster-failure.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)

    def fail(*args, **kwargs):
        raise ValueError("upstream unavailable")

    monkeypatch.setattr("carryscope.buyback_aster.capture_aster", fail)
    settings = Settings(data_mode="live", buybacks_enabled=True, database_ingest_url=url)
    with pytest.raises(ValueError, match="upstream unavailable"):
        collect_aster(settings, date(2026, 9, 20))
    with Session(engine) as session:
        run = session.query(BuybackCaptureRun).one()
        assert run.platform == "aster"
        assert run.status == "FAILED"
        assert run.reason == "ValueError"
    engine.dispose()


def test_aster_collector_separates_raw_fills_from_permanent_manifest(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'aster-retention.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    timestamp = int(datetime(2026, 9, 20, 1, tzinfo=UTC).timestamp() * 1000)

    def captured(*args, **kwargs):
        return {
            "status": "COMPLETE",
            "summary": {"payment": "7", "quantity": "10", "purchase_count": 1},
            "evidence": {
                "source": "https://example.invalid",
                "methodology_version": "test",
                "fills": [{"symbol": "ASTERUSDT", "time": timestamp}],
            },
        }

    monkeypatch.setattr("carryscope.buyback_aster.capture_aster", captured)
    settings = Settings(data_mode="live", buybacks_enabled=True, database_ingest_url=url)
    result = collect_aster(settings, date(2026, 9, 20))
    with Session(engine) as session:
        run = session.get(BuybackCaptureRun, result["run_id"])
        assert run is not None
        assert "fills" not in run.source_evidence
        assert run.raw_evidence_sha256
        raw = session.get(BuybackRunRawEvidence, run.id)
        assert raw is not None
        assert raw.raw_evidence["fills"][0]["symbol"] == "ASTERUSDT"
    engine.dispose()


def test_four_platform_window_cumulative_buybacks_and_volume(tmp_path):
    url = f"sqlite:///{tmp_path / 'metrics.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        session.add(BuybackCaptureRun(
            id="h1", platform="hyperliquid", day_utc="2026-09-20", status="COMPLETE",
            summary={"payments_by_asset": {
                "hypercore:0x6d1e7cde53ba9467b783cb7c530ce054": "125.5"
            }}, source_evidence={}, event_ids=[]))
        session.add(BuybackCaptureRun(
            id="a1", platform="aster", day_utc="2026-09-20", status="COMPLETE",
            summary={"payment": "75.25"}, source_evidence={}, event_ids=[]))
        session.add(BuybackCaptureRun(
            id="l1", platform="lighter", day_utc="2026-09-20", status="COMPLETE",
            summary={"payment": "42.125", "quantity": "10", "purchase_count": 1},
            source_evidence={"confirmation_basis": "PUBLIC_L2_EXECUTED_TRADES"},
            event_ids=[]))
        for platform in ("hyperliquid", "aster", "lighter", "variational"):
            evidence = {}
            if platform == "variational":
                evidence = {"business_subtotals": {
                    "perp_volume_24h_usd": "750000000",
                    "swap_volume_24h_usd": "250000000",
                }}
            session.add(ProtocolVolumeDailySnapshot(
                id=f"p-{platform}", platform=platform, day_utc="2026-09-20",
                status="COMPLETE", volume_24h_usd=1_000_000_000,
                captured_at=datetime(2026, 9, 21, 0, 10, tzinfo=UTC),
                source="test", source_evidence=evidence))
        for day, balance, hour in [(18, 1000, 13), (19, 2000, 0), (20, 1900, 0), (21, 2500, 0)]:
            session.add(ProtocolVaultDailySnapshot(id=f"v{day}",
                snapshot_date_utc=datetime(2026, 9, day, tzinfo=UTC),
                retrieved_at=datetime(2026, 9, day, hour, 0, 15, tzinfo=UTC),
                balance_usdc=balance, source_block_number=day, wallet_address="wallet",
                token_contract="usdc", chain="arbitrum", source="test", data_quality="PASS",
                calculation_version="v1"))
            session.add(PlatformMetricDailySnapshot(id=f"m{day}",
                snapshot_date_utc=datetime(2026, 9, day, tzinfo=UTC),
                retrieved_at=datetime(2026, 9, day, 0, 0, 14, tzinfo=UTC),
                total_volume_24h_usd=1_000_000_000, user_open_interest_usd=1,
                market_count=1, source_content_hash="hash", source="test", data_quality="PASS",
                calculation_version="v1"))
    repository = DatabaseRepository(Settings(database_url=url, data_mode="live"))
    vault_history = repository.protocol_vault_history(30)
    assert vault_history[0]["positive_change_usdc"] is None
    assert [Decimal(point["positive_change_usdc"]) for point in vault_history[1:]] == [
        Decimal("1000"),
        Decimal("0"),
        Decimal("600"),
    ]
    assert all(
        point["positive_change_calculation_version"]
        == "protocol-vault-positive-change-v1"
        for point in vault_history
    )
    result = overview(repository, today=date(2026, 9, 22))
    assert len(result["platforms"]) == 4
    assert result["days"] == 90
    assert all(len(p["series"]) == 90 for p in result["platforms"])
    assert result["platforms"][0]["cumulative_buyback"] == "125.5"
    assert result["platforms"][1]["cumulative_buyback"] == "75.25"
    assert result["platforms"][2]["cumulative_buyback"] == "42.125"
    assert result["platforms"][2]["data_status"] == "OBSERVED"
    assert Decimal(result["platforms"][3]["cumulative_buyback"]) == Decimal("1600")
    assert result["platforms"][3]["annualized_reference_7d"] is None
    assert result["platforms"][3]["annualized_reference_30d"] is None
    assert all(p["volume_available_days"] >= 1 for p in result["platforms"])
    var = {p["day"]: p for p in result["platforms"][3]["series"]}
    assert var["2026-09-20"]["volume"] == "1000000000.000000000000000000"
    assert Decimal(var["2026-09-20"]["capture"]) == Decimal("600")
    assert Decimal(var["2026-09-20"]["per_billion"]) == Decimal("600")
    assert var["2026-09-20"]["reason"] == "VARIATIONAL_TREASURY_INCREASE_100_PERCENT_MODEL"
    assert var["2026-09-20"]["estimated"] is True
    assert float(var["2026-09-20"]["balance"]) == 2500
    assert Decimal(var["2026-09-19"]["capture"]) == Decimal("0")
    assert var["2026-09-21"]["capture"] is None
    business = {row["day"]: row for row in result["variational_business"]["series"]}
    point = business["2026-09-20"]
    assert Decimal(point["perp_volume"]) == Decimal("750000000")
    assert Decimal(point["swap_volume"]) == Decimal("250000000")
    assert Decimal(point["daily_treasury_increase"]) == Decimal("600")
    assert Decimal(point["reference_buyback"]) == Decimal("600")
    assert Decimal(point["treasury_income"]) == Decimal("600")
    assert Decimal(point["income_per_billion"]) == Decimal("600")
    assert "perp_reference_capture" not in point
    assert "swap_reference_capture" not in point
    assert result["variational_business"]["reference_rate"] == "1.00"
    assert (
        result["variational_business"]["business_value_basis"]
        == "VOLUME_ONLY_NO_BUYBACK_ALLOCATION"
    )


def test_variational_business_recovers_split_from_near_boundary_listing_snapshot(
    tmp_path,
):
    url = f"sqlite:///{tmp_path / 'listing-recovery.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        for ticker, name, volume in (
            ("BTC", "BTC", 700_000_000),
            ("XAUS", "Swap on XAU", 300_000_000),
        ):
            session.add(
                VariationalListingSnapshot(
                    id=f"listing-{ticker}",
                    timestamp=datetime(2026, 9, 20, 0, 3, tzinfo=UTC),
                    ticker=ticker,
                    name=name,
                    mark_price=1,
                    volume_24h=volume,
                    long_oi=1,
                    short_oi=1,
                    funding_rate=None,
                    funding_interval_s=None,
                    base_spread_bps=None,
                    quote_updated_at=None,
                    quotes={},
                )
            )
        session.add(
            VariationalListingSnapshot(
                id="listing-too-late",
                timestamp=datetime(2026, 9, 19, 4, tzinfo=UTC),
                ticker="ETH",
                name="ETH",
                mark_price=1,
                volume_24h=1,
                long_oi=1,
                short_oi=1,
                funding_rate=None,
                funding_interval_s=None,
                base_spread_bps=None,
                quote_updated_at=None,
                quotes={},
            )
        )
        session.add_all(
            [
                ProtocolVaultDailySnapshot(
                    id="vault-start",
                    snapshot_date_utc=datetime(2026, 9, 19, tzinfo=UTC),
                    retrieved_at=datetime(2026, 9, 19, 0, 1, tzinfo=UTC),
                    balance_usdc=1_000,
                    source_block_number=1,
                    wallet_address="wallet",
                    token_contract="usdc",
                    chain="arbitrum",
                    source="test",
                    data_quality="PASS",
                    calculation_version="v1",
                ),
                ProtocolVaultDailySnapshot(
                    id="vault-end",
                    snapshot_date_utc=datetime(2026, 9, 20, tzinfo=UTC),
                    retrieved_at=datetime(2026, 9, 20, 0, 1, tzinfo=UTC),
                    balance_usdc=1_500,
                    source_block_number=2,
                    wallet_address="wallet",
                    token_contract="usdc",
                    chain="arbitrum",
                    source="test",
                    data_quality="PASS",
                    calculation_version="v1",
                ),
            ]
        )
    repository = DatabaseRepository(Settings(database_url=url, data_mode="live"))
    result = overview(repository, today=date(2026, 9, 21))
    business = {row["day"]: row for row in result["variational_business"]["series"]}
    recovered = business["2026-09-19"]
    assert Decimal(recovered["perp_volume"]) == Decimal("700000000")
    assert Decimal(recovered["swap_volume"]) == Decimal("300000000")
    assert Decimal(recovered["treasury_income"]) == Decimal("500")
    assert Decimal(recovered["income_per_billion"]) == Decimal("500")
    assert recovered["volume_source"] == "VARIATIONAL_LISTING_SNAPSHOT_RECOVERY"
    assert recovered["volume_snapshot_delay_seconds"] == 180
    assert recovered["volume_market_count"] == 2
    assert recovered["missing_fields"] == []
    assert business["2026-09-18"]["perp_volume"] is None
    engine.dispose()


@pytest.mark.parametrize("command", ["id", "status; id", "status\nid", "cat /etc/passwd", "internal-sftp", "status --help"])
def test_monitor_rejects_unapproved_commands(command):
    script = Path(__file__).parents[1] / "infra/security/carryscope-monitor-read"
    result = subprocess.run(["/bin/sh", str(script)], capture_output=True,
                            env={**os.environ, "SSH_ORIGINAL_COMMAND": command})
    assert result.returncode == 64
    assert result.stdout == b""
