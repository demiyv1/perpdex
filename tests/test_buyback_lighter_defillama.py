from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from carryscope.buyback_lighter_defillama import (
    ENDPOINT,
    METHOD,
    collect_lighter_defillama,
    normalize_payload,
)
from carryscope.config import Settings
from carryscope.models import Base, BuybackCaptureRun
from carryscope.repository import DatabaseRepository
from carryscope.value_capture import overview

NOW = datetime(2026, 10, 11, 9, tzinfo=UTC)
DAY = date(2026, 10, 10)


def payload(*, last_timestamp: int = 1_791_590_400) -> dict[str, object]:
    return {
        "name": "Lighter Perps",
        "slug": "lighter-perps",
        "latestFetchIsOk": None,
        "total24h": 53_495,
        "total7d": 614_844,
        "total30d": 2_646_732,
        "totalAllTime": 29_913_731,
        "totalDataChart": [
            [last_timestamp - 86_400, 102_146],
            [last_timestamp, 53_495],
        ],
    }


def settings(tmp_path) -> Settings:
    url = f"sqlite+pysqlite:///{tmp_path / 'lighter-defillama.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()
    return Settings(
        data_mode="live",
        buybacks_enabled=True,
        database_url=url,
        database_ingest_url=url,
    )


def test_normalization_preserves_decimal_fields_and_utc_days() -> None:
    normalized = normalize_payload(payload(), now=NOW)
    assert normalized["source"] == "DEFILLAMA_DAILY_HOLDERS_REVENUE"
    assert normalized["source_timestamp_unit"] == "UNIX_SECONDS_UTC"
    assert normalized["source_latest_day"] == "2026-10-10"
    assert normalized["total_24h_usd"] == "53495"
    assert normalized["total_all_time_usd"] == "29913731"
    assert normalized["daily_chart"][-1] == {
        "day": "2026-10-10",
        "amount_usd": "53495",
    }


@pytest.mark.parametrize(
    "change,match",
    [
        ({"latestFetchIsOk": False}, "latest fetch"),
        ({"total24h": -1}, "total24h"),
        ({"totalDataChart": []}, "totalDataChart"),
        ({"slug": "another-protocol"}, "protocol identity"),
    ],
)
def test_normalization_rejects_unhealthy_or_invalid_payloads(change, match) -> None:
    document = payload()
    document.update(change)
    with pytest.raises(ValueError, match=match):
        normalize_payload(document, now=NOW)


def test_normalization_rejects_missing_chart_amount_instead_of_writing_zero() -> None:
    document = payload()
    document["totalDataChart"] = [[1_791_590_400, None]]
    with pytest.raises(ValueError, match="missing totalDataChart amount"):
        normalize_payload(document, now=NOW)


def test_daily_collection_retries_once_and_persists_compact_snapshot(tmp_path) -> None:
    config = settings(tmp_path)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert str(request.url) == ENDPOINT
        if calls == 1:
            return httpx.Response(429, json={"error": "limited"})
        return httpx.Response(
            200,
            json=payload(),
            headers={"date": "Sun, 11 Oct 2026 09:00:00 GMT"},
        )

    result = collect_lighter_defillama(
        config,
        DAY,
        now=NOW,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    assert result["status"] == "COMPLETE"
    assert result["requests"] == 2
    assert calls == 2
    engine = create_engine(config.database_url)
    with Session(engine) as session:
        row = session.scalar(
            select(BuybackCaptureRun).where(BuybackCaptureRun.status == "COMPLETE")
        )
        assert row is not None
        assert row.day_utc == "2026-10-10"
        assert row.summary["history_points_retained"] == 2
        assert row.summary["total_30d_usd"] == "2646732"
        assert row.source_evidence["methodology_version"] == METHOD
        assert row.source_evidence["burn_status"] == "NOT_MEASURED"
        assert "totalDataChart" not in row.source_evidence
    engine.dispose()

    duplicate = collect_lighter_defillama(
        config,
        DAY,
        now=NOW,
        transport=httpx.MockTransport(
            lambda _: pytest.fail("duplicate daily run must not contact upstream")
        ),
        sleep=lambda _: None,
    )
    assert duplicate["status"] == "ALREADY_ATTEMPTED"
    assert duplicate["requests"] == 0


def test_failure_keeps_last_good_and_public_reads_never_hit_upstream(tmp_path) -> None:
    config = settings(tmp_path)
    successful_calls = 0

    def success(_: httpx.Request) -> httpx.Response:
        nonlocal successful_calls
        successful_calls += 1
        return httpx.Response(200, json=payload())

    collect_lighter_defillama(
        config,
        DAY,
        now=datetime(2026, 10, 12, tzinfo=UTC),
        transport=httpx.MockTransport(success),
        sleep=lambda _: None,
    )
    failed_calls = 0

    def failure(_: httpx.Request) -> httpx.Response:
        nonlocal failed_calls
        failed_calls += 1
        return httpx.Response(500, json={"error": "upstream"})

    with pytest.raises(httpx.HTTPStatusError):
        collect_lighter_defillama(
            config,
            date(2026, 10, 11),
            now=datetime(2026, 10, 12, tzinfo=UTC),
            transport=httpx.MockTransport(failure),
            sleep=lambda _: None,
        )
    assert failed_calls == 2

    repository = DatabaseRepository(config)
    for _ in range(10):
        lighter = next(
            row
            for row in overview(repository, today=date(2026, 10, 11))["platforms"]
            if row["id"] == "lighter"
        )
        assert Decimal(lighter["cumulative_buyback"]) == Decimal("29913731")
        assert lighter["buyback_24h"] == "53495"
        assert lighter["data_status"] == "OBSERVED"
    assert successful_calls == 1

    engine = create_engine(config.database_url)
    with Session(engine) as session:
        rows = list(
            session.scalars(
                select(BuybackCaptureRun).where(BuybackCaptureRun.platform == "lighter")
            )
        )
        assert sorted(row.status for row in rows) == ["COMPLETE", "FAILED"]
    engine.dispose()


def test_initial_failure_is_na_not_zero_and_stale_snapshot_is_retained(tmp_path) -> None:
    config = settings(tmp_path)
    with pytest.raises(ValueError, match="invalid DefiLlama JSON"):
        collect_lighter_defillama(
            config,
            DAY,
            now=NOW,
            transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"not-json")),
            sleep=lambda _: None,
        )
    repository = DatabaseRepository(config)
    empty = next(
        row
        for row in overview(repository, today=date(2026, 10, 11))["platforms"]
        if row["id"] == "lighter"
    )
    assert empty["cumulative_buyback"] is None
    assert empty["buyback_24h"] is None
    assert empty["data_status"] == "AWAITING_FIRST_COMPLETE_DAY"

    collect_lighter_defillama(
        config,
        DAY,
        now=datetime(2026, 10, 12, tzinfo=UTC),
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload())),
        sleep=lambda _: None,
    )
    stale = next(
        row
        for row in overview(repository, today=date(2026, 10, 14))["platforms"]
        if row["id"] == "lighter"
    )
    assert stale["data_status"] == "STALE"
    assert stale["cumulative_buyback"] == "29913731"


def test_source_date_rollback_is_rejected_without_replacing_last_good(tmp_path) -> None:
    config = settings(tmp_path)
    collect_lighter_defillama(
        config,
        DAY,
        now=NOW,
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload())),
        sleep=lambda _: None,
    )
    regressed = payload(last_timestamp=1_791_504_000)
    with pytest.raises(ValueError, match="source date regressed"):
        collect_lighter_defillama(
            config,
            date(2026, 10, 11),
            now=datetime(2026, 10, 12, tzinfo=UTC),
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=regressed)),
            sleep=lambda _: None,
        )
    repository = DatabaseRepository(config)
    lighter = next(
        row
        for row in overview(repository, today=date(2026, 10, 11))["platforms"]
        if row["id"] == "lighter"
    )
    assert lighter["source_latest_day"] == "2026-10-10"
