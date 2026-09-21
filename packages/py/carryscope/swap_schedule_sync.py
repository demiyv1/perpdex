import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from .config import Settings
from .models import (
    Alert,
    IngestRun,
    RawApiResponse,
    SwapScheduleDocumentCheck,
    SwapScheduleVersion,
)
from .providers import classify_variational_instrument, content_hash
from .swap_schedule_docs import (
    SWAP_DOCUMENT_PARSER_VERSION,
    SWAP_DOCUMENT_URL,
    SwapDocumentError,
    SwapDocumentSchemaError,
    VariationalSwapDocumentProvider,
    match_swap_schedules,
    parse_swap_schedules,
    schedule_fingerprint,
)
from .trading_hours import TRADING_TIMEZONE

SUCCESS_RECHECK_INTERVAL = timedelta(hours=24)
FAILURE_RETRY_INTERVAL = timedelta(hours=1)
DOCUMENT_ENDPOINT_LABEL = "swap-trading-hours-document"


def _check_id(scheduled_at: datetime) -> str:
    return str(
        uuid.uuid5(uuid.NAMESPACE_URL, f"carryscope:swap-doc-check:{scheduled_at.isoformat()}")
    )


def _alert(
    session: Session,
    *,
    key: str,
    reason: str,
    now: datetime,
    details: dict[str, Any],
) -> None:
    alert = session.scalar(select(Alert).where(Alert.dedupe_key == key))
    if alert is None:
        session.add(
            Alert(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"carryscope:alert:{key}")),
                dedupe_key=key,
                component="swap-schedule-document",
                severity="WARNING",
                status="OPEN",
                first_seen_at=now,
                last_seen_at=now,
                count=1,
                details={"reason": reason, **details},
            )
        )
        return
    alert.status = "OPEN"
    alert.last_seen_at = now
    alert.count += 1
    alert.details = {"reason": reason, **details}


def _resolve_alert(session: Session, key: str, now: datetime) -> None:
    alert = session.scalar(select(Alert).where(Alert.dedupe_key == key))
    if alert is not None and alert.status == "OPEN":
        alert.status = "RESOLVED"
        alert.last_seen_at = now


def _record_failed_check(
    session: Session,
    *,
    scheduled_at: datetime,
    retrieved_at: datetime,
    reason: str,
) -> None:
    if session.get(SwapScheduleDocumentCheck, _check_id(scheduled_at)) is not None:
        return
    session.add(
        SwapScheduleDocumentCheck(
            id=_check_id(scheduled_at),
            scheduled_at=scheduled_at,
            retrieved_at=retrieved_at,
            source_url=SWAP_DOCUMENT_URL,
            http_status=None,
            content_hash=None,
            schedule_fingerprint=None,
            parser_version=SWAP_DOCUMENT_PARSER_VERSION,
            result="FAIL",
            response_headers={},
            error_reason=reason,
        )
    )


def _strict_swaps(payload: dict[str, Any]) -> list[tuple[str, str]]:
    swaps: list[tuple[str, str]] = []
    for item in payload.get("listings", []):
        instrument_type, _, _ = classify_variational_instrument(str(item.get("name", "")))
        if instrument_type == "SWAP":
            swaps.append((str(item["ticker"]).upper(), instrument_type))
    return sorted(set(swaps))


def _should_sync(session: Session, swaps: list[tuple[str, str]], now: datetime) -> tuple[bool, str]:
    latest_check = session.scalar(
        select(SwapScheduleDocumentCheck).order_by(SwapScheduleDocumentCheck.retrieved_at.desc())
    )
    if latest_check is not None:
        if latest_check.parser_version != SWAP_DOCUMENT_PARSER_VERSION:
            return True, "PARSER_VERSION_CHANGED"
        retrieved_at = latest_check.retrieved_at
        if retrieved_at.tzinfo is None:
            retrieved_at = retrieved_at.replace(tzinfo=UTC)
        interval = (
            SUCCESS_RECHECK_INTERVAL if latest_check.result == "PASS" else FAILURE_RETRY_INTERVAL
        )
        if now - retrieved_at.astimezone(UTC) < interval:
            if latest_check.result != "PASS":
                return False, "RECENT_FAILED_DOCUMENT_CHECK"
            known = set(session.scalars(select(SwapScheduleVersion.api_ticker)))
            if all(ticker in known for ticker, _ in swaps):
                return False, "RECENT_DOCUMENT_CHECK"
    known = set(session.scalars(select(SwapScheduleVersion.api_ticker)))
    if any(ticker not in known for ticker, _ in swaps):
        return True, "NEW_SWAP"
    return True, "DAILY_RECHECK"


def _latest_document(session: Session) -> tuple[str | None, str | None, str | None]:
    raw = session.scalar(
        select(RawApiResponse)
        .where(RawApiResponse.endpoint_label == DOCUMENT_ENDPOINT_LABEL)
        .order_by(RawApiResponse.retrieved_at.desc())
    )
    if raw is None:
        return None, None, None
    headers = raw.payload.get("response_headers", {})
    return (
        str(raw.payload.get("markdown")) if raw.payload.get("markdown") is not None else None,
        str(headers.get("etag")) if headers.get("etag") else None,
        str(headers.get("last-modified")) if headers.get("last-modified") else None,
    )


def _store_raw_document(
    session: Session,
    *,
    scheduled_at: datetime,
    retrieved_at: datetime,
    markdown: str,
    active_hash: str,
    response_headers: dict[str, str],
) -> None:
    ingest_run = session.scalar(select(IngestRun).where(IngestRun.scheduled_at == scheduled_at))
    if ingest_run is None:
        return
    raw_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"carryscope:swap-doc:{active_hash}"))
    if session.get(RawApiResponse, raw_id) is not None:
        return
    session.add(
        RawApiResponse(
            id=raw_id,
            ingest_run_id=ingest_run.id,
            platform="Variational",
            endpoint_label=DOCUMENT_ENDPOINT_LABEL,
            request_identity=f"swap-document:{active_hash}",
            content_hash=active_hash,
            source_timestamp=None,
            retrieved_at=retrieved_at,
            payload={
                "source_url": SWAP_DOCUMENT_URL,
                "markdown": markdown,
                "response_headers": response_headers,
            },
            data_quality="UNVERIFIED",
        )
    )


def maybe_sync_swap_schedules(
    settings: Settings,
    payload: dict[str, Any],
    scheduled_at: datetime,
    *,
    provider: VariationalSwapDocumentProvider | None = None,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    swaps = _strict_swaps(payload)
    if not swaps:
        return {"status": "SKIPPED", "reason": "NO_STRICT_SWAPS"}
    engine = create_engine(settings.database_ingest_url, pool_pre_ping=True, poolclass=NullPool)
    now = (clock or (lambda: datetime.now(UTC)))()
    try:
        with Session(engine) as session:
            if engine.dialect.name == "postgresql":
                acquired = session.execute(
                    text("SELECT pg_try_advisory_xact_lock(hashtext(:lock_name))"),
                    {"lock_name": "carryscope:swap-schedule-sync"},
                ).scalar_one()
                if not acquired:
                    return {"status": "SKIPPED", "reason": "LOCKED_BY_ANOTHER_RUN"}
            should_sync, trigger = _should_sync(session, swaps, now)
            if not should_sync:
                return {"status": "SKIPPED", "reason": trigger}
            markdown, etag, last_modified = _latest_document(session)
            document_provider = provider or VariationalSwapDocumentProvider(
                connect_timeout=settings.variational_doc_connect_timeout_seconds,
                read_timeout=settings.variational_doc_read_timeout_seconds,
            )
            try:
                snapshot = document_provider.fetch(etag=etag, last_modified=last_modified)
            except SwapDocumentError:
                _record_failed_check(
                    session,
                    scheduled_at=scheduled_at,
                    retrieved_at=now,
                    reason="DOCUMENT_UNAVAILABLE",
                )
                _alert(
                    session,
                    key="SWAP_SCHEDULE_DOCUMENT_UNAVAILABLE",
                    reason="DOCUMENT_UNAVAILABLE",
                    now=now,
                    details={"trigger": trigger},
                )
                session.commit()
                return {"status": "PARTIAL", "reason": "DOCUMENT_UNAVAILABLE"}

            active_markdown = snapshot.markdown if snapshot.status_code == 200 else markdown
            active_hash = snapshot.content_hash
            if snapshot.status_code == 304:
                latest_pass = session.scalar(
                    select(SwapScheduleDocumentCheck)
                    .where(SwapScheduleDocumentCheck.result == "PASS")
                    .order_by(SwapScheduleDocumentCheck.retrieved_at.desc())
                )
                active_hash = latest_pass.content_hash if latest_pass else None
            if active_markdown is None or active_hash is None:
                _record_failed_check(
                    session,
                    scheduled_at=scheduled_at,
                    retrieved_at=snapshot.retrieved_at,
                    reason="DOCUMENT_UNAVAILABLE",
                )
                _alert(
                    session,
                    key="SWAP_SCHEDULE_DOCUMENT_UNAVAILABLE",
                    reason="DOCUMENT_UNAVAILABLE",
                    now=now,
                    details={"trigger": trigger, "http_status": snapshot.status_code},
                )
                session.commit()
                return {"status": "PARTIAL", "reason": "DOCUMENT_UNAVAILABLE"}
            if snapshot.status_code == 200:
                _store_raw_document(
                    session,
                    scheduled_at=scheduled_at,
                    retrieved_at=snapshot.retrieved_at,
                    markdown=active_markdown,
                    active_hash=active_hash,
                    response_headers=snapshot.response_headers,
                )
            try:
                document_schedules = parse_swap_schedules(active_markdown)
            except SwapDocumentSchemaError:
                if session.get(SwapScheduleDocumentCheck, _check_id(scheduled_at)) is None:
                    session.add(
                        SwapScheduleDocumentCheck(
                            id=_check_id(scheduled_at),
                            scheduled_at=scheduled_at,
                            retrieved_at=snapshot.retrieved_at,
                            source_url=SWAP_DOCUMENT_URL,
                            http_status=snapshot.status_code,
                            content_hash=active_hash,
                            schedule_fingerprint=None,
                            parser_version=SWAP_DOCUMENT_PARSER_VERSION,
                            result="FAIL",
                            response_headers=snapshot.response_headers,
                            error_reason="DOCUMENT_SCHEMA_CHANGED",
                        )
                    )
                _alert(
                    session,
                    key="SWAP_SCHEDULE_SCHEMA_CHANGED",
                    reason="DOCUMENT_SCHEMA_CHANGED",
                    now=now,
                    details={"trigger": trigger, "document_hash": active_hash},
                )
                session.commit()
                return {"status": "PARTIAL", "reason": "DOCUMENT_SCHEMA_CHANGED"}

            fingerprint = schedule_fingerprint(document_schedules)
            if session.get(SwapScheduleDocumentCheck, _check_id(scheduled_at)) is None:
                session.add(
                    SwapScheduleDocumentCheck(
                        id=_check_id(scheduled_at),
                        scheduled_at=scheduled_at,
                        retrieved_at=snapshot.retrieved_at,
                        source_url=SWAP_DOCUMENT_URL,
                        http_status=snapshot.status_code,
                        content_hash=active_hash,
                        schedule_fingerprint=fingerprint,
                        parser_version=SWAP_DOCUMENT_PARSER_VERSION,
                        result="PASS",
                        response_headers=snapshot.response_headers,
                        error_reason=None,
                    )
                )
            market_set_hash = content_hash([ticker for ticker, _ in swaps])
            matches = match_swap_schedules(swaps, document_schedules)
            for match in matches:
                version_id = str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        ":".join(
                            [
                                "carryscope-swap-schedule",
                                match.api_ticker,
                                active_hash,
                                SWAP_DOCUMENT_PARSER_VERSION,
                                market_set_hash,
                            ]
                        ),
                    )
                )
                if session.get(SwapScheduleVersion, version_id) is None:
                    schedule = match.schedule
                    session.add(
                        SwapScheduleVersion(
                            id=version_id,
                            api_ticker=match.api_ticker,
                            document_market=match.document_market,
                            timezone=TRADING_TIMEZONE,
                            windows=[list(window) for window in schedule.windows]
                            if schedule
                            else None,
                            display_schedule=schedule.label if schedule else None,
                            source_url=SWAP_DOCUMENT_URL,
                            document_hash=active_hash,
                            document_retrieved_at=snapshot.retrieved_at,
                            parser_version=SWAP_DOCUMENT_PARSER_VERSION,
                            market_set_hash=market_set_hash,
                            match_basis=match.match_basis,
                            validation_status=match.validation_status,
                            failure_reason=match.failure_reason,
                        )
                    )
                alert_key = f"UNMAPPED_SWAP_SCHEDULE:{match.api_ticker}"
                if match.validation_status == "PASS":
                    _resolve_alert(session, alert_key, now)
                else:
                    _alert(
                        session,
                        key=alert_key,
                        reason=match.failure_reason or "DOCUMENT_MATCH_UNRESOLVED",
                        now=now,
                        details={"ticker": match.api_ticker, "document_hash": active_hash},
                    )
            _resolve_alert(session, "SWAP_SCHEDULE_DOCUMENT_UNAVAILABLE", now)
            _resolve_alert(session, "SWAP_SCHEDULE_SCHEMA_CHANGED", now)
            session.commit()
            verified = sum(match.validation_status == "PASS" for match in matches)
            return {
                "status": "PASS" if verified == len(matches) else "PARTIAL",
                "trigger": trigger,
                "http_status": snapshot.status_code,
                "document_hash": active_hash,
                "verified": verified,
                "unresolved": len(matches) - verified,
            }
    finally:
        engine.dispose()
