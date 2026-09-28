"""Minimal Lighter L2 public-ledger buyback sampler.

Ethereum only anchors Lighter batches; individual spot fills are therefore
attributed from Lighter's public L2 trade ledger.  The sampler persists only
protocol-account LIT/USDC purchases, a singleton cursor, and one coverage row
per UTC day.  It never stores the surrounding market-wide trade window.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any, Literal

import httpx
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from .buyback_store import _digest, persist_capture_run
from .buybacks import BuybackEvent
from .config import Settings
from .models import (
    BuybackCaptureRun,
    BuybackExecution,
    BuybackExecutionRawEvidence,
    LighterBuybackCursor,
    LighterBuybackDailyCoverage,
)

ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"
PAIR = "LIT/USDC"
NETWORK = "lighter-l2"
CURSOR_ID = "mainnet"
UTILITY_SOURCE = "https://docs.lighter.xyz/about-lighter/lit-utility"
API_SOURCE = "https://docs.lighter.xyz/trading/api"
METHOD = "lighter-l2-public-ledger-v1"
FINALIZE_GRACE = timedelta(minutes=5)
EDGE_TOLERANCE = timedelta(minutes=2)
LOCK_POLL = 478392603
LOCK_FINALIZE = 478392604


def _strict_int(value: object, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"invalid {field}")
    try:
        parsed = int(str(value))
    except (TypeError, ValueError) as error:
        raise ValueError(f"invalid {field}") from error
    if str(parsed) != str(value):
        raise ValueError(f"invalid {field}")
    return parsed


def _positive_decimal(value: object, field: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"invalid {field}") from error
    if not parsed.is_finite() or parsed <= 0:
        raise ValueError(f"invalid {field}")
    return parsed


def _timestamp_ms(value: object) -> datetime:
    parsed = _strict_int(value, "timestamp")
    return datetime.fromtimestamp(parsed / 1000, UTC)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


@dataclass(frozen=True)
class LighterPoll:
    account_index: int
    market_id: int
    config_hash: str
    newest_trade_id: str
    newest_timestamp: datetime
    cursor_linked: bool
    bootstrap: bool
    gap: bool
    source_count: int
    new_count: int
    events: list[BuybackEvent]
    raw_fills: list[dict[str, Any]]
    warnings: list[str]


class LighterBuybackProvider:
    def __init__(self, client: httpx.Client, *, base_url: str, recent_limit: int = 100):
        self.client = client
        self.base_url = base_url.rstrip("/")
        if not self.base_url.startswith("https://"):
            raise ValueError("Lighter API base must use HTTPS")
        if not 1 <= recent_limit <= 100:
            raise ValueError("Lighter recent trade limit must be between 1 and 100")
        self.recent_limit = recent_limit

    def _get(self, path: str, params: dict[str, str | int] | None = None) -> dict[str, Any]:
        response = self.client.get(f"{self.base_url}/{path.lstrip('/')}", params=params)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("code") != 200:
            raise ValueError(f"unexpected Lighter {path} response")
        return payload

    def _identity(self) -> tuple[int, int, str]:
        config = self._get("systemConfig")
        account_index = _strict_int(
            config.get("fee_collector_account_index"), "fee_collector_account_index"
        )
        accounts_payload = self._get(
            "accountsByL1Address", params={"l1_address": ZERO_ADDRESS}
        )
        accounts = accounts_payload.get("sub_accounts", accounts_payload.get("accounts"))
        if not isinstance(accounts, list):
            raise ValueError("missing zero-address system accounts")
        matches = [
            row
            for row in accounts
            if isinstance(row, dict)
            and _strict_int(row.get("index"), "account index") == account_index
            and str(row.get("l1_address", "")).lower() == ZERO_ADDRESS
        ]
        if len(matches) != 1 or _strict_int(matches[0].get("account_type"), "account_type") != 5:
            raise ValueError("fee collector is not the unique type-5 zero-address system account")

        books_payload = self._get("orderBooks")
        books = books_payload.get("order_books")
        if not isinstance(books, list):
            raise ValueError("missing Lighter markets")
        pairs = [
            row
            for row in books
            if isinstance(row, dict)
            and row.get("symbol") == PAIR
            and row.get("market_type") == "spot"
            and row.get("status") == "active"
        ]
        if len(pairs) != 1:
            raise ValueError("active LIT/USDC spot market is missing or ambiguous")
        market_id = _strict_int(pairs[0].get("market_id"), "market_id")
        identity = {
            "fee_collector_account_index": account_index,
            "fee_collector_account_type": 5,
            "fee_collector_l1_address": ZERO_ADDRESS,
            "market_id": market_id,
            "symbol": PAIR,
            "market_type": "spot",
            "base_asset_id": pairs[0].get("base_asset_id"),
            "quote_asset_id": pairs[0].get("quote_asset_id"),
        }
        return account_index, market_id, _digest(identity)

    def poll(self, cursor_trade_id: str | None) -> LighterPoll:
        account_index, market_id, config_hash = self._identity()
        payload = self._get(
            "recentTrades", params={"market_id": market_id, "limit": self.recent_limit}
        )
        rows = payload.get("trades")
        if not isinstance(rows, list) or not rows:
            raise ValueError("empty LIT/USDC recent trade window")
        if len(rows) > self.recent_limit:
            raise ValueError("Lighter recent trade limit exceeded")

        validated: list[dict[str, Any]] = []
        identities: set[str] = set()
        for raw in rows:
            if not isinstance(raw, dict):
                raise ValueError("invalid recent trade row")
            trade_id = _strict_int(raw.get("trade_id"), "trade_id")
            trade_id_str = str(raw.get("trade_id_str", trade_id))
            if trade_id_str != str(trade_id) or trade_id_str in identities:
                raise ValueError("invalid or duplicate trade identity")
            identities.add(trade_id_str)
            if (
                _strict_int(raw.get("market_id"), "trade market_id") != market_id
                or raw.get("market_kind") != "spot"
            ):
                raise ValueError("trade outside resolved LIT/USDC spot market")
            _positive_decimal(raw.get("size"), "size")
            _positive_decimal(raw.get("price"), "price")
            _strict_int(raw.get("ask_account_id"), "ask_account_id")
            _strict_int(raw.get("bid_account_id"), "bid_account_id")
            occurred_at = _timestamp_ms(raw.get("timestamp"))
            tx_hash = str(raw.get("tx_hash", "")).strip()
            if not tx_hash:
                raise ValueError("missing Lighter L2 transaction hash")
            validated.append({**raw, "_trade_id": trade_id_str, "_occurred_at": occurred_at})

        validated.sort(
            key=lambda row: (row["_occurred_at"], int(row["_trade_id"])), reverse=True
        )
        newest = validated[0]
        bootstrap = cursor_trade_id is None
        cursor_positions = [
            index for index, row in enumerate(validated) if row["_trade_id"] == cursor_trade_id
        ]
        cursor_linked = bootstrap or len(cursor_positions) == 1
        gap = not bootstrap and not cursor_linked
        if bootstrap or gap:
            unseen = validated
        else:
            unseen = validated[: cursor_positions[0]]

        events: list[BuybackEvent] = []
        raw_fills: list[dict[str, Any]] = []
        warnings: set[str] = set()
        for row in reversed(unseen):
            bid = _strict_int(row.get("bid_account_id"), "bid_account_id")
            ask = _strict_int(row.get("ask_account_id"), "ask_account_id")
            if ask == account_index:
                warnings.add("FEE_COLLECTOR_SELL_OBSERVED")
            if bid != account_index:
                continue
            if ask == account_index:
                raise ValueError("fee collector cannot be both sides of one trade")
            quantity = _positive_decimal(row.get("size"), "size")
            price = _positive_decimal(row.get("price"), "price")
            with localcontext() as context:
                context.prec = 160
                payment = quantity * price
            occurred_at = row["_occurred_at"]
            clean = {key: value for key, value in row.items() if not key.startswith("_")}
            events.append(
                BuybackEvent(
                    platform="lighter",
                    network=NETWORK,
                    transaction_id=str(row["tx_hash"]),
                    execution_index=row["_trade_id"],
                    event_type="PURCHASE",
                    occurred_at=occurred_at,
                    token_id="lighter-l2:asset:2:LIT",
                    quantity=quantity,
                    payment_asset_id="lighter-l2:asset:3:USDC",
                    payment_quantity=payment,
                    evidence_uri=(
                        f"{self.base_url}/recentTrades?market_id={market_id}"
                        f"&limit={self.recent_limit}"
                    ),
                    attribution_evidence=(
                        f"{UTILITY_SOURCE} | systemConfig.fee_collector_account_index="
                        f"{account_index} | zero-address type-5 account"
                    ),
                    methodology_version=METHOD,
                    finalized=True,
                )
            )
            raw_fills.append(clean)
        return LighterPoll(
            account_index=account_index,
            market_id=market_id,
            config_hash=config_hash,
            newest_trade_id=newest["_trade_id"],
            newest_timestamp=newest["_occurred_at"],
            cursor_linked=cursor_linked,
            bootstrap=bootstrap,
            gap=gap,
            source_count=len(validated),
            new_count=len(unseen),
            events=events,
            raw_fills=raw_fills,
            warnings=sorted(warnings),
        )


def _coverage(session: Session, day: date) -> LighterBuybackDailyCoverage:
    key = day.isoformat()
    row = session.get(LighterBuybackDailyCoverage, key)
    if row is None:
        row = LighterBuybackDailyCoverage(day_utc=key)
        session.add(row)
        session.flush()
    return row


def _persist_events(
    session: Session,
    poll: LighterPoll,
    *,
    retention_days: int,
) -> list[tuple[str, date]]:
    inserted: list[tuple[str, date]] = []
    for event, raw in zip(poll.events, poll.raw_fills, strict=True):
        normalized = event.model_dump(mode="json")
        identity = _digest({"normalized": normalized, "raw_fill": raw})
        execution_key = "/".join(event.identity)
        prior = session.scalar(
            select(BuybackExecution).where(
                BuybackExecution.platform == "lighter",
                BuybackExecution.execution_key == execution_key,
            )
        )
        if prior is not None and prior.id != identity:
            raise ValueError("stored Lighter execution conflict requires correction lineage")
        if prior is None:
            raw_hash = _digest(raw)
            session.add(
                BuybackExecution(
                    id=identity,
                    platform="lighter",
                    execution_key=execution_key,
                    occurred_at=event.occurred_at,
                    normalized=normalized,
                    raw_fill=None,
                    raw_fill_sha256=raw_hash,
                    provider_trade_id=str(raw["trade_id_str"]),
                    provider_hash=str(raw["tx_hash"]),
                    execution_price=Decimal(str(raw["price"])),
                    fee_quantity=None,
                    fee_asset=None,
                )
            )
            session.flush()
            session.add(
                BuybackExecutionRawEvidence(
                    execution_id=identity,
                    occurred_at=event.occurred_at,
                    raw_fill=raw,
                    raw_fill_sha256=raw_hash,
                    retain_until=datetime.now(UTC) + timedelta(days=retention_days),
                )
            )
            session.flush()
            inserted.append((identity, event.occurred_at.date()))
    return inserted


def _day_range(start: date, end: date) -> list[date]:
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def poll_lighter_once(settings: Settings, *, now: datetime | None = None) -> dict[str, Any]:
    if not settings.buybacks_enabled or settings.data_mode != "live":
        raise ValueError("Lighter buyback sampling requires live mode and explicit enablement")
    now = (now or datetime.now(UTC)).astimezone(UTC)
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True)
    try:
        with Session(engine) as session, session.begin():
            if engine.dialect.name == "postgresql" and not session.scalar(
                text(f"SELECT pg_try_advisory_xact_lock({LOCK_POLL})")
            ):
                return {"status": "LOCKED"}
            cursor = session.get(LighterBuybackCursor, CURSOR_ID)
            prior_trade_id = cursor.last_seen_trade_id if cursor is not None else None
            prior_success = _as_utc(cursor.last_success_at) if cursor is not None else None
            with httpx.Client(timeout=httpx.Timeout(20, connect=5), trust_env=False) as client:
                poll = LighterBuybackProvider(
                    client,
                    base_url=settings.lighter_api_base,
                    recent_limit=settings.lighter_buyback_recent_limit,
                ).poll(prior_trade_id)
            inserted_events = _persist_events(
                session, poll, retention_days=settings.buyback_raw_retention_days
            )
            if cursor is None:
                cursor = LighterBuybackCursor(
                    id=CURSOR_ID,
                    market_id=poll.market_id,
                    fee_collector_account_index=Decimal(poll.account_index),
                    config_hash=poll.config_hash,
                )
                session.add(cursor)
            elif (
                cursor.market_id != poll.market_id
                or int(cursor.fee_collector_account_index) != poll.account_index
                or cursor.config_hash != poll.config_hash
            ):
                raise ValueError("Lighter buyback identity changed; manual review required")

            coverage = _coverage(session, now.date())
            coverage.first_success_at = coverage.first_success_at or now
            coverage.last_success_at = now
            coverage.successful_polls += 1
            coverage.bootstrap = coverage.bootstrap or poll.bootstrap
            coverage.first_trade_id = coverage.first_trade_id or poll.newest_trade_id
            coverage.last_trade_id = poll.newest_trade_id
            coverage.matched_purchase_count += sum(
                event_day == now.date() for _, event_day in inserted_events
            )
            if poll.gap:
                gap_start = prior_success.date() if prior_success is not None else now.date()
                for gap_day in _day_range(gap_start, now.date()):
                    _coverage(session, gap_day).gap_count += 1
            for _, event_day in inserted_events:
                if event_day != now.date():
                    _coverage(session, event_day).matched_purchase_count += 1

            cursor.last_seen_trade_id = poll.newest_trade_id
            cursor.last_seen_timestamp = poll.newest_timestamp
            cursor.last_success_at = now
            cursor.last_error = None
            cursor.market_id = poll.market_id
            cursor.fee_collector_account_index = Decimal(poll.account_index)
            cursor.config_hash = poll.config_hash
            return {
                "status": "PARTIAL" if poll.bootstrap or poll.gap else "COMPLETE",
                "bootstrap": poll.bootstrap,
                "gap": poll.gap,
                "source_count": poll.source_count,
                "new_count": poll.new_count,
                "matched_purchases": len(inserted_events),
                "cursor_trade_id": poll.newest_trade_id,
                "warnings": poll.warnings,
            }
    except Exception as error:
        try:
            with Session(engine) as session, session.begin():
                cursor = session.get(LighterBuybackCursor, CURSOR_ID)
                if cursor is not None:
                    cursor.last_failure_at = now
                    cursor.last_error = type(error).__name__
                coverage = _coverage(session, now.date())
                coverage.failed_polls += 1
                coverage.last_failure_at = now
        finally:
            pass
        raise
    finally:
        engine.dispose()


def finalize_lighter_day(
    settings: Settings,
    day: date,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    if not settings.buybacks_enabled or settings.data_mode != "live":
        raise ValueError("Lighter buyback finalization requires live mode and explicit enablement")
    now = (now or datetime.now(UTC)).astimezone(UTC)
    start = datetime.combine(day, datetime.min.time(), UTC)
    end = start + timedelta(days=1)
    if now < end + FINALIZE_GRACE:
        raise ValueError("closed UTC day required")
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True)
    try:
        with Session(engine) as session, session.begin():
            if engine.dialect.name == "postgresql" and not session.scalar(
                text(f"SELECT pg_try_advisory_xact_lock({LOCK_FINALIZE})")
            ):
                return {"status": "LOCKED", "day": day.isoformat()}
            coverage = session.get(LighterBuybackDailyCoverage, day.isoformat())
            executions = list(
                session.scalars(
                    select(BuybackExecution)
                    .where(
                        BuybackExecution.platform == "lighter",
                        BuybackExecution.occurred_at >= start,
                        BuybackExecution.occurred_at < end,
                    )
                    .order_by(BuybackExecution.occurred_at, BuybackExecution.execution_key)
                )
            )
            quantity = Decimal(0)
            payment = Decimal(0)
            with localcontext() as context:
                context.prec = 160
                for row in executions:
                    normalized = row.normalized
                    quantity += Decimal(str(normalized["quantity"]))
                    payment += Decimal(str(normalized["payment_quantity"]))
            first_success = _as_utc(coverage.first_success_at) if coverage else None
            last_success = _as_utc(coverage.last_success_at) if coverage else None
            complete = bool(
                coverage
                and not coverage.bootstrap
                and coverage.gap_count == 0
                and first_success is not None
                and last_success is not None
                and first_success <= start + EDGE_TOLERANCE
                and last_success >= end - EDGE_TOLERANCE
            )
            status: Literal["COMPLETE", "PARTIAL", "UNKNOWN"]
            if complete:
                status = "COMPLETE"
            elif coverage is not None:
                status = "PARTIAL"
            else:
                status = "UNKNOWN"
            cursor = session.get(LighterBuybackCursor, CURSOR_ID)
            summary = {
                "payment": str(payment),
                "quantity": str(quantity),
                "purchase_count": len(executions),
                "unit": "USDC",
                "coverage": status,
            }
            source_evidence = {
                "source": f"{settings.lighter_api_base.rstrip('/')}/recentTrades",
                "api_documentation": API_SOURCE,
                "attribution_source": UTILITY_SOURCE,
                "network": NETWORK,
                "market": PAIR,
                "market_id": cursor.market_id if cursor else None,
                "fee_collector_account_index": (
                    str(cursor.fee_collector_account_index) if cursor else None
                ),
                "fee_collector_l1_address": ZERO_ADDRESS,
                "confirmation_basis": (
                    "PUBLIC_L2_EXECUTED_TRADES_WITH_PROTOCOL_SYSTEM_ACCOUNT_AS_BIDDER"
                ),
                "not_ethereum_transaction_hash": True,
                "methodology_version": METHOD,
                "coverage": {
                    "first_success_at": (
                        first_success.isoformat()
                        if first_success
                        else None
                    ),
                    "last_success_at": (
                        last_success.isoformat()
                        if last_success
                        else None
                    ),
                    "successful_polls": coverage.successful_polls if coverage else 0,
                    "failed_polls": coverage.failed_polls if coverage else 0,
                    "gap_count": coverage.gap_count if coverage else None,
                    "bootstrap": coverage.bootstrap if coverage else None,
                },
                "storage_scope": "MATCHED_PROTOCOL_PURCHASES_AND_DAILY_COVERAGE_ONLY",
            }
            run = persist_capture_run(
                session,
                platform="lighter",
                day=day,
                status=status,
                summary=summary,
                source_evidence=source_evidence,
                event_ids=[row.id for row in executions],
                raw_evidence=None,
                retention_days=settings.buyback_raw_retention_days,
            )
            return {"status": run.status, "run_id": run.id, "summary": run.summary}
    except Exception as error:
        with Session(engine) as session, session.begin():
            session.add(
                BuybackCaptureRun(
                    id=uuid.uuid4().hex,
                    platform="lighter",
                    day_utc=day.isoformat(),
                    status="FAILED",
                    summary={},
                    source_evidence={
                        "source": settings.lighter_api_base,
                        "methodology_version": METHOD,
                    },
                    event_ids=[],
                    reason=type(error).__name__,
                )
            )
        raise
    finally:
        engine.dispose()


def watch_lighter(settings: Settings) -> None:
    """Run one low-write sampler process; systemd restarts it on fatal process failure."""
    interval = settings.lighter_buyback_poll_seconds
    while True:
        started = time.monotonic()
        try:
            result = poll_lighter_once(settings)
            if result.get("matched_purchases") or result.get("gap") or result.get("bootstrap"):
                print(json.dumps(result, sort_keys=True), flush=True)
        except Exception as error:  # the next interval is a bounded retry
            print(
                json.dumps({"status": "FAILED", "reason": type(error).__name__}),
                flush=True,
            )
        elapsed = time.monotonic() - started
        time.sleep(max(1.0, interval - elapsed))
