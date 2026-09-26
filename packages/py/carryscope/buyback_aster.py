"""Bounded daily spot-fill snapshots from Aster's documented public RPC."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from typing import Any

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from .buyback_store import persist_capture_run
from .config import Settings
from .models import BuybackCaptureRun

WALLET = "0xa0edBaBcb48034e368de286b49F9603C7AfA1b60"
URL = "https://tapi.asterdex.com/info"
SOURCE = "https://docs.asterdex.com/usdaster-token/tokenomics"
METHOD = "aster-public-fills-v1"


def capture_aster(client: httpx.Client, day: date, *, now: datetime | None = None) -> dict[str, Any]:
    start = datetime.combine(day, datetime.min.time(), UTC)
    end = start + timedelta(days=1)
    if end + timedelta(minutes=5) > (now or datetime.now(UTC)):
        raise ValueError("closed UTC day required")
    requests = 0
    private = False

    def scan(lo: int, hi: int) -> list[dict[str, Any]]:
        nonlocal requests, private
        requests += 1
        if requests > 40:
            raise ValueError("Aster request budget exhausted")
        response = client.post(URL, json={"jsonrpc": "2.0", "id": requests,
            "method": "aster_spotUserFills", "params": [WALLET, None, lo, hi, "latest"]})
        response.raise_for_status()
        payload = response.json()
        if payload.get("error") or payload.get("id") != requests:
            raise ValueError("Aster RPC error")
        result = payload["result"]
        if (result["address"].lower() != WALLET.lower()
                or result["startTime"] != lo or result["endTime"] != hi):
            raise ValueError("Aster query window mismatch")
        if result.get("accountPrivacy") != "disabled":
            private = True
        fills = result["fills"]
        if not isinstance(fills, list) or any(not lo <= f["time"] <= hi for f in fills):
            raise ValueError("Aster fills outside window")
        if len(fills) >= 1000:
            if lo == hi:
                raise ValueError("Aster saturated millisecond")
            mid = (lo + hi) // 2
            return scan(lo, mid) + scan(mid + 1, hi)
        return fills

    fills = scan(int(start.timestamp() * 1000), int(end.timestamp() * 1000) - 1)
    quantity, payment = Decimal(0), Decimal(0)
    unsupported = False
    count = 0
    with localcontext() as ctx:
        ctx.prec = 80
        for fill in fills:
            if fill["symbol"] != "ASTERUSDT" or fill["side"] != "BUY":
                unsupported = True
                continue
            price, size = Decimal(fill["price"]), Decimal(fill["qty"])
            if not price.is_finite() or not size.is_finite() or price <= 0 or size <= 0:
                raise ValueError("invalid Aster execution amount")
            quantity += size
            payment += price * size
            count += 1
    return {"status": "PARTIAL" if private or unsupported else "COMPLETE",
        "summary": {"payment": str(payment), "quantity": str(quantity), "purchase_count": count,
                    "unit": "USDT", "private": private, "unsupported": unsupported},
        "evidence": {"source": URL, "attribution": SOURCE, "wallet": WALLET,
            "methodology_version": METHOD, "requests": requests,
            "fills": fills, "confirmation_basis": "OFFICIAL_API_WINDOW_ONLY",
            "identity_notice": "API has no execution IDs; preserve the full disjoint-window snapshot, not fabricated transaction hashes."}}


def collect_aster(settings: Settings, day: date) -> dict[str, Any]:
    if not settings.buybacks_enabled or settings.data_mode != "live":
        raise ValueError("buybacks require live mode and explicit enablement")
    engine = create_engine(settings.database_ingest_url)
    try:
        try:
            with httpx.Client(timeout=httpx.Timeout(25, connect=5), trust_env=False) as client:
                data = capture_aster(client, day)
            with Session(engine) as session, session.begin():
                source_evidence = dict(data["evidence"])
                fills = source_evidence.pop("fills")
                run = persist_capture_run(
                    session,
                    platform="aster",
                    day=day,
                    status=data["status"],
                    summary=data["summary"],
                    source_evidence=source_evidence,
                    event_ids=[],
                    raw_evidence={"fills": fills},
                    retention_days=settings.buyback_raw_retention_days,
                )
                return {"status": run.status, "run_id": run.id, "summary": run.summary}
        except Exception as error:
            with Session(engine) as session, session.begin():
                session.add(
                    BuybackCaptureRun(
                        id=uuid.uuid4().hex,
                        platform="aster",
                        day_utc=day.isoformat(),
                        status="FAILED",
                        summary={},
                        source_evidence={
                            "source": URL,
                            "wallet": WALLET,
                            "methodology_version": METHOD,
                        },
                        event_ids=[],
                        reason=type(error).__name__,
                    )
                )
            raise
    finally:
        engine.dispose()
