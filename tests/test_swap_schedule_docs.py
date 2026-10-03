from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from carryscope.config import Settings
from carryscope.models import (
    Alert,
    Base,
    IngestRun,
    RawApiResponse,
    SwapScheduleDocumentCheck,
    SwapScheduleVersion,
)
from carryscope.repository import DatabaseRepository
from carryscope.swap_schedule_docs import (
    SwapDocumentError,
    SwapDocumentSchemaError,
    VariationalSwapDocumentProvider,
    match_swap_schedules,
    parse_swap_schedules,
)
from carryscope.swap_schedule_sync import _should_sync, maybe_sync_swap_schedules

DOCUMENT = """# Swaps

### Closed Hours

The standard open hours are listed below.

| Market | Standard Open Hours | Future Column |
| --- | --- | --- |
| XAU | 00:00-17:00 & 18:00-23:59 ET M-F; Closed on weekends. | accepted |
| UKOIL | 00:00-17:00 & 20:00-23:59 ET M-F; Closed on weekends. | accepted |
| TWI | 00:00-01:45 & 02:00-17:00 & 20:45-23:59 ET M-F; Closed on weekends. | accepted |
| COPP | 00:00-17:00 & 18:00-23:59 ET M-F; Closed on weekends. | accepted |
"""

CURRENT_DOCUMENT = """# Swaps

### Closed Hours

Standard market closure guidance.

### Instrument Reference

| Market | Underlying Reference | Roll Schedule | Financing Benchmark | Standard Open Hours (ET, Mon-Fri) |
| --- | --- | --- | --- | --- |
| XAU | Spot gold | — | Metal rate | 00:00-17:00 & 18:00-23:59 |
| UKOIL | ICE Brent | Daily blend | Curve carry | 00:00-17:00 & 20:00-23:59 |
| TWI | Taiwan futures | Switch | SOFR | 00:00-01:45 & 02:00-17:00 & 20:45-23:59 |
| COPP | Copper futures | Daily blend | Curve carry | 00:00-17:00 & 18:00-23:59 |
"""


def payload(*tickers: str) -> dict[str, object]:
    return {"listings": [{"ticker": ticker, "name": f"Swap on {ticker}"} for ticker in tickers]}


def test_parser_accepts_current_shape_multiple_windows_and_unknown_columns() -> None:
    schedules = parse_swap_schedules(DOCUMENT)
    assert schedules["XAU"].windows == ((0, 1020), (1080, 1440))
    assert schedules["TWI"].windows == ((0, 105), (120, 1020), (1245, 1440))
    assert schedules["UKOIL"].label == "Mon–Fri 00:00–17:00, 20:00–24:00 ET"


def test_parser_accepts_instrument_reference_shape_with_context_in_header() -> None:
    schedules = parse_swap_schedules(CURRENT_DOCUMENT)
    assert schedules["XAU"].windows == ((0, 1020), (1080, 1440))
    assert schedules["TWI"].windows == ((0, 105), (120, 1020), (1245, 1440))
    assert schedules["UKOIL"].label == "Mon–Fri 00:00–17:00, 20:00–24:00 ET"


def test_parser_accepts_official_h2_instrument_reference_and_new_swap() -> None:
    current_h2 = CURRENT_DOCUMENT.replace("### Instrument Reference", "## Instrument Reference")
    current_h2 = current_h2.replace(
        "| COPP | Copper futures | Daily blend | Curve carry | 00:00-17:00 & 18:00-23:59 |",
        "| COPP | Copper futures | Daily blend | Curve carry | 00:00-17:00 & 18:00-23:59 |\n"
        "| VXI | VIX futures | Daily blend | Curve carry | 00:00-17:00 & 18:00-23:59 |",
    )
    schedules = parse_swap_schedules(current_h2)
    matches = match_swap_schedules([("VXIP", "SWAP")], schedules)

    assert schedules["VXI"].windows == ((0, 1020), (1080, 1440))
    assert matches[0].validation_status == "PASS"
    assert matches[0].document_market == "VXI"
    assert matches[0].match_basis == "TRAILING_SWAP_SUFFIX"


@pytest.mark.parametrize(
    "document",
    [
        DOCUMENT.replace("Standard Open Hours", "Hours"),
        DOCUMENT.replace("18:00-23:59", "18:00-16:00", 1),
        DOCUMENT.replace("18:00-23:59", "16:00-23:59", 1),
        DOCUMENT.replace("### Closed Hours", "### Other"),
    ],
)
def test_parser_rejects_schema_changes_and_invalid_intervals(document: str) -> None:
    with pytest.raises(SwapDocumentSchemaError):
        parse_swap_schedules(document)


def test_matching_uses_exact_before_one_suffix_and_rejects_collisions() -> None:
    schedules = parse_swap_schedules(DOCUMENT)
    matches = match_swap_schedules(
        [("XAUS", "SWAP"), ("UKOILP", "SWAP"), ("COPP", "SWAP")], schedules
    )
    assert [(item.api_ticker, item.document_market, item.match_basis) for item in matches] == [
        ("XAUS", "XAU", "TRAILING_SWAP_SUFFIX"),
        ("UKOILP", "UKOIL", "TRAILING_SWAP_SUFFIX"),
        ("COPP", "COPP", "EXACT_TICKER"),
    ]
    collision = match_swap_schedules([("XAU", "SWAP"), ("XAUS", "SWAP")], schedules)
    assert {item.failure_reason for item in collision} == {"DOCUMENT_MATCH_AMBIGUOUS"}
    missing = match_swap_schedules([("NEWSP", "SWAP"), ("BTC", "UNKNOWN")], schedules)
    assert len(missing) == 1
    assert missing[0].failure_reason == "DOCUMENT_MARKET_NOT_FOUND"


def test_document_provider_uses_validators_and_rejects_redirects() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(304, request=request, headers={"ETag": "v2"})

    provider = VariationalSwapDocumentProvider(transport=httpx.MockTransport(handler))
    snapshot = provider.fetch(etag="v1", last_modified="yesterday")
    assert snapshot.status_code == 304
    assert requests[0].headers["if-none-match"] == "v1"
    assert requests[0].headers["if-modified-since"] == "yesterday"

    redirecting = VariationalSwapDocumentProvider(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                302, request=request, headers={"Location": "https://example.com/unsafe"}
            )
        )
    )
    with pytest.raises(SwapDocumentError):
        redirecting.fetch()


def test_document_provider_retries_one_transient_failure() -> None:
    calls = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, request=request, headers={"Retry-After": "2"})
        return httpx.Response(
            200,
            text=DOCUMENT,
            request=request,
            headers={"Content-Type": "text/markdown"},
        )

    provider = VariationalSwapDocumentProvider(
        transport=httpx.MockTransport(handler), sleeper=sleeps.append
    )
    assert provider.fetch().status_code == 200
    assert calls == 2
    assert sleeps == [2.0]


def test_parser_version_upgrade_bypasses_recent_failed_check() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    checked_at = datetime(2026, 9, 17, 17, 0, tzinfo=UTC)
    with Session(engine) as session:
        session.add(
            SwapScheduleDocumentCheck(
                id="old-parser-check",
                scheduled_at=checked_at,
                retrieved_at=checked_at,
                source_url="https://docs.variational.io/omni/trading/swaps.md",
                http_status=200,
                content_hash="old-hash",
                schedule_fingerprint=None,
                parser_version="variational-swap-doc-v1",
                result="FAIL",
                response_headers={},
                error_reason="DOCUMENT_SCHEMA_CHANGED",
            )
        )
        session.commit()
        assert _should_sync(
            session,
            [("XAUS", "SWAP")],
            checked_at + timedelta(minutes=5),
        ) == (True, "PARSER_VERSION_CHANGED")
    engine.dispose()


def test_sync_persists_evidence_versions_and_skips_recent_recheck(tmp_path: object) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path}/schedule.sqlite"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    scheduled = datetime(2026, 9, 13, 0, 0, tzinfo=UTC)
    with Session(engine) as session:
        session.add(
            IngestRun(
                id="discovery-run",
                job_type="discovery",
                scheduled_at=scheduled,
                started_at=scheduled,
                finished_at=scheduled,
                status="COMPLETE",
                attempt=1,
                rows_written=2,
            )
        )
        session.commit()
    requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if request.headers.get("if-none-match") == "v1":
            return httpx.Response(
                304, request=request, headers={"Content-Type": "text/markdown", "ETag": "v1"}
            )
        return httpx.Response(
            200,
            text=DOCUMENT,
            request=request,
            headers={"Content-Type": "text/markdown", "ETag": "v1"},
        )

    settings = Settings(data_mode="live", database_ingest_url=database_url)
    current = [scheduled]
    provider = VariationalSwapDocumentProvider(
        transport=httpx.MockTransport(handler), clock=lambda: current[0]
    )
    first = maybe_sync_swap_schedules(
        settings,
        payload("XAUS", "UKOILP"),
        scheduled,
        provider=provider,
        clock=lambda: scheduled,
    )
    second = maybe_sync_swap_schedules(
        settings,
        payload("XAUS", "UKOILP"),
        scheduled + timedelta(minutes=5),
        provider=provider,
        clock=lambda: scheduled + timedelta(minutes=5),
    )
    assert first["status"] == "PASS"
    assert first["trigger"] == "NEW_SWAP"
    assert second == {"status": "SKIPPED", "reason": "RECENT_DOCUMENT_CHECK"}
    assert requests == 1
    current[0] = scheduled + timedelta(hours=25)
    daily = maybe_sync_swap_schedules(
        settings,
        payload("XAUS", "UKOILP"),
        scheduled + timedelta(hours=25),
        provider=provider,
        clock=lambda: scheduled + timedelta(hours=25),
    )
    assert daily["status"] == "PASS"
    assert daily["trigger"] == "DAILY_RECHECK"
    assert daily["http_status"] == 304
    assert requests == 2
    with Session(engine) as session:
        assert len(list(session.scalars(select(SwapScheduleVersion)))) == 2
        assert len(list(session.scalars(select(SwapScheduleDocumentCheck)))) == 2
        raw = session.scalar(select(RawApiResponse))
        assert raw is not None
        assert raw.payload["markdown"] == DOCUMENT
    engine.dispose()


def test_new_swap_bypasses_fresh_daily_check_and_failure_keeps_last_version(
    tmp_path: object,
) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path}/new-swap.sqlite"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    initial = datetime(2026, 9, 13, 0, 0, tzinfo=UTC)
    with Session(engine) as session:
        for index, scheduled in enumerate((initial, initial + timedelta(minutes=5))):
            session.add(
                IngestRun(
                    id=f"run-{index}",
                    job_type="discovery",
                    scheduled_at=scheduled,
                    started_at=scheduled,
                    finished_at=scheduled,
                    status="COMPLETE",
                    attempt=1,
                    rows_written=1,
                )
            )
        session.commit()
    settings = Settings(
        data_mode="live", database_url=database_url, database_ingest_url=database_url
    )
    current = [initial]
    good_provider = VariationalSwapDocumentProvider(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                text=DOCUMENT,
                request=request,
                headers={"Content-Type": "text/markdown"},
            )
        ),
        clock=lambda: current[0],
    )
    first = maybe_sync_swap_schedules(
        settings,
        payload("XAUS"),
        initial,
        provider=good_provider,
        clock=lambda: initial,
    )
    current[0] = initial + timedelta(minutes=5)
    added = maybe_sync_swap_schedules(
        settings,
        payload("XAUS", "TWI"),
        initial + timedelta(minutes=5),
        provider=good_provider,
        clock=lambda: initial + timedelta(minutes=5),
    )
    assert first["status"] == "PASS"
    assert added["trigger"] == "NEW_SWAP"
    assert added["verified"] == 2

    failing_provider = VariationalSwapDocumentProvider(
        transport=httpx.MockTransport(lambda request: httpx.Response(503, request=request)),
        sleeper=lambda _: None,
    )
    failed = maybe_sync_swap_schedules(
        settings,
        payload("XAUS", "TWI"),
        initial + timedelta(hours=26),
        provider=failing_provider,
        clock=lambda: initial + timedelta(hours=26),
    )
    assert failed == {"status": "PARTIAL", "reason": "DOCUMENT_UNAVAILABLE"}
    registry = DatabaseRepository(settings).swap_schedules()
    assert registry["XAUS"].document_market == "XAU"
    assert registry["TWI"].document_market == "TWI"
    with Session(engine) as session:
        alert = session.scalar(
            select(Alert).where(Alert.dedupe_key == "SWAP_SCHEDULE_DOCUMENT_UNAVAILABLE")
        )
        assert alert is not None and alert.status == "OPEN"
    engine.dispose()


def test_successful_document_removal_deactivates_previous_schedule(tmp_path: object) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path}/removed.sqlite"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    initial = datetime(2026, 9, 13, 0, 0, tzinfo=UTC)
    changed = initial + timedelta(hours=25)
    with Session(engine) as session:
        for index, scheduled in enumerate((initial, changed)):
            session.add(
                IngestRun(
                    id=f"removal-run-{index}",
                    job_type="discovery",
                    scheduled_at=scheduled,
                    started_at=scheduled,
                    finished_at=scheduled,
                    status="COMPLETE",
                    attempt=1,
                    rows_written=1,
                )
            )
        session.commit()
    current_document = [DOCUMENT]
    current_time = [initial]
    provider = VariationalSwapDocumentProvider(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                text=current_document[0],
                request=request,
                headers={"Content-Type": "text/markdown"},
            )
        ),
        clock=lambda: current_time[0],
    )
    settings = Settings(
        data_mode="live", database_url=database_url, database_ingest_url=database_url
    )
    assert (
        maybe_sync_swap_schedules(
            settings, payload("XAUS"), initial, provider=provider, clock=lambda: initial
        )["status"]
        == "PASS"
    )
    current_document[0] = DOCUMENT.replace(
        "| XAU | 00:00-17:00 & 18:00-23:59 ET M-F; Closed on weekends. | accepted |\n",
        "",
    )
    current_time[0] = changed
    result = maybe_sync_swap_schedules(
        settings, payload("XAUS"), changed, provider=provider, clock=lambda: changed
    )
    assert result["status"] == "PARTIAL"
    assert "XAUS" not in DatabaseRepository(settings).swap_schedules()
    with Session(engine) as session:
        latest = session.scalar(
            select(SwapScheduleVersion)
            .where(SwapScheduleVersion.api_ticker == "XAUS")
            .order_by(SwapScheduleVersion.document_retrieved_at.desc())
        )
        assert latest is not None
        assert latest.failure_reason == "DOCUMENT_MARKET_NOT_FOUND"
    engine.dispose()
