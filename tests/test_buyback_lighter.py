from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from carryscope.buyback_lighter import (
    CURSOR_ID,
    LighterBuybackProvider,
    LighterPoll,
    finalize_lighter_day,
    poll_lighter_once,
)
from carryscope.buybacks import BuybackEvent
from carryscope.config import Settings
from carryscope.models import (
    Base,
    BuybackCaptureRun,
    BuybackExecution,
    LighterBuybackCursor,
    LighterBuybackDailyCoverage,
)

ACCOUNT = 281474976496476
MARKET = 2049
DAY = date(2026, 9, 20)


def trade(
    trade_id: int,
    *,
    bid: int = 100,
    ask: int = 200,
    timestamp: int = 1_795_000_000_000,
    price: str = "4.0000",
    size: str = "2.50",
) -> dict[str, object]:
    return {
        "trade_id": trade_id,
        "trade_id_str": str(trade_id),
        "tx_hash": f"lighter-{trade_id}",
        "type": "trade",
        "market_id": MARKET,
        "market_kind": "spot",
        "size": size,
        "price": price,
        "ask_account_id": ask,
        "bid_account_id": bid,
        "block_height": trade_id,
        "timestamp": timestamp + trade_id,
    }


def provider(rows: list[dict[str, object]]) -> LighterBuybackProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/systemConfig"):
            return httpx.Response(200, json={"code": 200, "fee_collector_account_index": ACCOUNT})
        if request.url.path.endswith("/accountsByL1Address"):
            assert request.url.params["l1_address"] == "0x" + "0" * 40
            return httpx.Response(200, json={"code": 200, "sub_accounts": [{
                "index": ACCOUNT, "account_type": 5, "l1_address": "0x" + "0" * 40,
            }]})
        if request.url.path.endswith("/orderBooks"):
            return httpx.Response(200, json={"code": 200, "order_books": [{
                "symbol": "LIT/USDC", "market_id": MARKET, "market_type": "spot",
                "status": "active", "base_asset_id": 2, "quote_asset_id": 3,
            }]})
        if request.url.path.endswith("/recentTrades"):
            assert request.url.params["market_id"] == str(MARKET)
            assert request.url.params["limit"] == "100"
            return httpx.Response(200, json={"code": 200, "trades": rows})
        raise AssertionError(request.url)

    return LighterBuybackProvider(
        httpx.Client(transport=httpx.MockTransport(handler)),
        base_url="https://mainnet.zklighter.elliot.ai/api/v1",
    )


def buyback_event(at: datetime, trade_id: str = "12") -> tuple[BuybackEvent, dict[str, object]]:
    raw = trade(int(trade_id), bid=ACCOUNT, timestamp=int(at.timestamp() * 1000) - int(trade_id))
    event = BuybackEvent(
        platform="lighter",
        network="lighter-l2",
        transaction_id=str(raw["tx_hash"]),
        execution_index=trade_id,
        event_type="PURCHASE",
        occurred_at=at,
        token_id="lighter-l2:asset:2:LIT",
        quantity=Decimal("2.5"),
        payment_asset_id="lighter-l2:asset:3:USDC",
        payment_quantity=Decimal("10"),
        evidence_uri="https://mainnet.zklighter.elliot.ai/api/v1/recentTrades",
        attribution_evidence=f"fee_collector_account_index={ACCOUNT}",
        methodology_version="lighter-l2-public-ledger-v1",
        finalized=True,
    )
    return event, raw


def test_public_ledger_resolves_system_account_and_counts_only_bid_side() -> None:
    rows = [
        trade(13),
        trade(12, bid=ACCOUNT),
        trade(11, ask=ACCOUNT),
        trade(10),
    ]
    result = provider(rows).poll("10")
    assert result.cursor_linked is True
    assert result.gap is False
    assert result.new_count == 3
    assert len(result.events) == 1
    assert result.events[0].execution_index == "12"
    assert result.events[0].payment_quantity == Decimal("10.00000")
    assert result.events[0].transaction_id == "lighter-12"
    assert result.warnings == ["FEE_COLLECTOR_SELL_OBSERVED"]
    gap = provider(rows).poll("9")
    assert gap.gap is True
    assert gap.new_count == 4


def test_sampler_stores_only_matched_trades_and_finalizes_complete_day(
    tmp_path, monkeypatch
) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'lighter.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    start = datetime.combine(DAY, datetime.min.time(), UTC)
    first_event, first_raw = buyback_event(start + timedelta(hours=12))
    with Session(engine) as session, session.begin():
        session.add(LighterBuybackCursor(
            id=CURSOR_ID,
            market_id=MARKET,
            fee_collector_account_index=Decimal(ACCOUNT),
            last_seen_trade_id="10",
            last_seen_timestamp=start - timedelta(seconds=1),
            last_success_at=start - timedelta(seconds=1),
            config_hash="config",
        ))

    polls = iter([
        LighterPoll(
            account_index=ACCOUNT,
            market_id=MARKET,
            config_hash="config",
            newest_trade_id="12",
            newest_timestamp=first_event.occurred_at,
            cursor_linked=True,
            bootstrap=False,
            gap=False,
            source_count=3,
            new_count=2,
            events=[first_event],
            raw_fills=[first_raw],
            warnings=[],
        ),
        LighterPoll(
            account_index=ACCOUNT,
            market_id=MARKET,
            config_hash="config",
            newest_trade_id="12",
            newest_timestamp=first_event.occurred_at,
            cursor_linked=True,
            bootstrap=False,
            gap=False,
            source_count=100,
            new_count=0,
            events=[],
            raw_fills=[],
            warnings=[],
        ),
    ])
    monkeypatch.setattr(LighterBuybackProvider, "poll", lambda self, cursor: next(polls))
    settings = Settings(
        data_mode="live",
        buybacks_enabled=True,
        database_ingest_url=url,
        buyback_raw_retention_days=90,
    )
    first = poll_lighter_once(settings, now=start + timedelta(seconds=30))
    second = poll_lighter_once(settings, now=start + timedelta(days=1, seconds=-30))
    assert first["matched_purchases"] == 1
    assert second["matched_purchases"] == 0
    finalized = finalize_lighter_day(
        settings, DAY, now=start + timedelta(days=1, minutes=10)
    )
    assert finalized["status"] == "COMPLETE"
    assert Decimal(finalized["summary"]["payment"]) == Decimal("10")
    assert finalized["summary"]["purchase_count"] == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(BuybackExecution)) == 1
        coverage = session.get(LighterBuybackDailyCoverage, DAY.isoformat())
        assert coverage is not None and coverage.successful_polls == 2
        run = session.scalar(select(BuybackCaptureRun).where(
            BuybackCaptureRun.platform == "lighter"
        ))
        assert run is not None and run.status == "COMPLETE"
        assert run.source_evidence["storage_scope"].endswith("ONLY")
    engine.dispose()
