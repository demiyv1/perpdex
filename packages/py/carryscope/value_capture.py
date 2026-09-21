"""Small daily dashboard projection; no outbound requests in the read path."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .buyback_store import BuybackReader, _stamp
from .models import BuybackCaptureRun
from .repository import DatabaseRepository

PLATFORMS = [
    ("hyperliquid", "HYPE", "USDC", "BUYBACK", "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees"),
    ("aster", "ASTER", "USDT", "BUYBACK", "https://docs.asterdex.com/usdaster-token/tokenomics"),
    ("lighter", "LIT", "USDC", "BUYBACK", "https://docs.lighter.xyz/about-lighter/lit-utility"),
    ("variational", "VAR", "USDC", "TREASURY_CHANGE", "https://arbiscan.io/address/0x5e91b40467fb8902c46a7b6cb90482363188d645"),
]


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def per_billion(capture: str | None, volume: str | None, *, aligned: bool) -> str | None:
    if capture is None or volume is None or not aligned:
        return None
    with localcontext() as ctx:
        ctx.prec = 60
        numerator, denominator = Decimal(capture), Decimal(volume)
        if not numerator.is_finite() or not denominator.is_finite() or denominator <= 0:
            return None
        return str(numerator / denominator * Decimal(1_000_000_000))


def overview(repository: DatabaseRepository, *, today: date | None = None) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    dates = [(today - timedelta(days=30 - i)).isoformat() for i in range(30)]
    hype = {r["day_utc"]: r for r in BuybackReader(repository.engine).overview(30, today=today)["series"]}
    vault = repository.protocol_vault_history(365)
    volume = {r["snapshot_date_utc"][:10]: r for r in repository.platform_metric_history(30)}
    vault_by_date = {r["snapshot_date_utc"][:10]: r for r in vault}
    with Session(repository.engine) as session:
        aster = session.execute(select(
            BuybackCaptureRun.id, BuybackCaptureRun.day_utc, BuybackCaptureRun.status,
            BuybackCaptureRun.summary, BuybackCaptureRun.created_at,
        ).where(
            BuybackCaptureRun.platform == "aster", BuybackCaptureRun.day_utc >= dates[0],
            BuybackCaptureRun.day_utc < today.isoformat(),
        ).order_by(BuybackCaptureRun.created_at.desc())).all()
    platforms = []
    for platform, token, unit, kind, source in PLATFORMS:
        series = []
        for day in dates:
            row: dict[str, Any] = {"day": day, "capture": None, "balance": None,
                "volume": None, "per_billion": None, "coverage": "UNKNOWN", "run_id": None,
                "captured_at": None, "reason": "NOT_COLLECTED", "estimated": False}
            if platform == "hyperliquid":
                saved = hype[day]
                summary = saved["summary"] or {}
                payments = summary.get("payments_by_asset", {})
                row.update(capture=payments.get("hypercore:0x6d1e7cde53ba9467b783cb7c530ce054"),
                    coverage=saved["coverage"], run_id=saved["run_id"],
                    captured_at=saved["captured_at"], reason="MATCHED_VOLUME_UNAVAILABLE")
                if saved["coverage"] == "COMPLETE" and summary.get("purchase_count") == 0:
                    row["capture"] = "0"
            elif platform == "aster":
                candidates = [r for r in aster if r.day_utc == day]
                saved_run = next((r for r in candidates if r.status == "COMPLETE"), None)
                saved_run = saved_run or next((r for r in candidates if r.status != "FAILED"), None)
                if saved_run:
                    row.update(capture=saved_run.summary.get("payment"), coverage=saved_run.status,
                        run_id=saved_run.id, captured_at=_stamp(saved_run.created_at),
                        reason="MATCHED_VOLUME_UNAVAILABLE")
            elif platform == "lighter":
                row["reason"] = "PUBLIC_FILLS_REQUIRE_AUTH"
            else:
                # A snapshot at the following midnight closes this UTC day.
                end_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
                start, end = vault_by_date.get(day), vault_by_date.get(end_day)
                vol = volume.get(end_day)
                if end:
                    row.update(balance=end["balance_usdc"], captured_at=end["retrieved_at"],
                               reason="MISSING_OPENING_SNAPSHOT")
                if vol:
                    row["volume"] = vol["total_volume_24h_usd"]
                if start and end:
                    start_at = _utc(start["retrieved_at"])
                    end_at = _utc(end["retrieved_at"])
                    target = datetime.fromisoformat(end_day).replace(tzinfo=UTC)
                    aligned = (abs((end_at - start_at).total_seconds() - 86400) <= 60
                        and abs((end_at - target).total_seconds()) <= 60
                        and all(start[key] == end[key] for key in ("wallet_address", "token_contract", "chain"))
                        and end["source_block_number"] >= start["source_block_number"]
                        and start["data_quality"] == end["data_quality"] == "PASS")
                    row.update(capture=str(Decimal(end["balance_usdc"]) - Decimal(start["balance_usdc"])),
                        coverage="COMPLETE" if aligned else "PARTIAL", estimated=True,
                        reason="APPROXIMATE_DAILY_WINDOW" if aligned else "SNAPSHOT_WINDOW_MISMATCH")
                    if vol:
                        aligned = aligned and vol["data_quality"] == "PASS" and abs(
                            (_utc(vol["retrieved_at"]) - end_at).total_seconds()
                        ) <= 60
                        row["per_billion"] = per_billion(row["capture"], row["volume"], aligned=aligned)
                        if not aligned:
                            row["reason"] = "SNAPSHOT_WINDOW_MISMATCH"
            series.append(row)
        platforms.append({"id": platform, "token": token, "unit": unit, "kind": kind,
            "source": source, "series": series,
            "available_days": sum(r["capture"] is not None for r in series)})
    return {"days": 30, "schedule": "00:10 UTC", "platforms": platforms,
            "methodology_version": "value-capture-daily-v1"}
