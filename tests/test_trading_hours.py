from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from carryscope.trading_hours import SwapSchedule, evaluate_trading_status, swap_schedule_coverage


def et_utc(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=ZoneInfo("America/New_York")).astimezone(
        UTC
    )


@pytest.mark.parametrize(
    ("ticker", "now", "expected", "reason"),
    [
        ("US100S", et_utc(2026, 7, 6, 16, 59), "OPEN", "STANDARD_HOURS_WITH_FRESH_QUOTE"),
        ("US100S", et_utc(2026, 7, 6, 17), "CLOSED", "DAILY_BREAK"),
        ("US100S", et_utc(2026, 7, 6, 18), "OPEN", "STANDARD_HOURS_WITH_FRESH_QUOTE"),
        ("UKOILP", et_utc(2026, 7, 6, 19), "CLOSED", "DAILY_BREAK"),
        ("UKOILP", et_utc(2026, 7, 6, 20), "OPEN", "STANDARD_HOURS_WITH_FRESH_QUOTE"),
        ("XAUS", et_utc(2026, 7, 11, 12), "CLOSED", "WEEKEND"),
        ("XAUS", et_utc(2026, 7, 12, 12), "CLOSED", "WEEKEND"),
    ],
)
def test_schedule_boundaries(ticker: str, now: datetime, expected: str, reason: str) -> None:
    result = evaluate_trading_status(
        ticker=ticker,
        instrument_type="SWAP",
        now=now,
        quote_updated_at=now,
    )
    assert result.trading_status == expected
    assert result.trading_status_reason == reason


def test_closed_window_wins_over_a_fresh_cached_quote() -> None:
    now = et_utc(2026, 7, 6, 17)
    result = evaluate_trading_status(
        ticker="XAUS", instrument_type="SWAP", now=now, quote_updated_at=now
    )
    assert result.trading_status == "CLOSED"


@pytest.mark.parametrize(
    ("quote_offset", "reason"),
    [
        (None, "QUOTE_UNAVAILABLE_DURING_OPEN_WINDOW"),
        (-601, "STALE_QUOTE_DURING_OPEN_WINDOW"),
        (61, "QUOTE_TIMESTAMP_IN_FUTURE"),
    ],
)
def test_open_window_requires_a_fresh_quote(quote_offset: int | None, reason: str) -> None:
    now = et_utc(2026, 7, 6, 12)
    quote = (
        None
        if quote_offset is None
        else datetime.fromtimestamp(now.timestamp() + quote_offset, UTC)
    )
    result = evaluate_trading_status(
        ticker="US500S", instrument_type="SWAP", now=now, quote_updated_at=quote
    )
    assert result.trading_status == "UNKNOWN"
    assert result.trading_status_reason == reason


def test_unmapped_swap_and_non_swap_are_not_guessed() -> None:
    now = et_utc(2026, 7, 6, 12)
    unknown = evaluate_trading_status(
        ticker="NEWSP", instrument_type="SWAP", now=now, quote_updated_at=now
    )
    perp = evaluate_trading_status(
        ticker="BTC", instrument_type="UNKNOWN", now=now, quote_updated_at=now
    )
    assert unknown.trading_status == "UNKNOWN"
    assert unknown.trading_status_reason == "UNMAPPED_SWAP_SCHEDULE"
    assert perp.trading_status == "NOT_APPLICABLE"


@pytest.mark.parametrize(
    "now",
    [datetime(2026, 1, 5, 5, 0, tzinfo=UTC), datetime(2026, 7, 6, 4, 0, tzinfo=UTC)],
)
def test_zoneinfo_handles_est_and_edt_midnight(now: datetime) -> None:
    result = evaluate_trading_status(
        ticker="XAUS", instrument_type="SWAP", now=now, quote_updated_at=now
    )
    assert result.trading_status == "OPEN"


def test_schedule_coverage_surfaces_unknown_swaps() -> None:
    health = swap_schedule_coverage(
        [
            {"instrument_type": "SWAP", "symbol": "XAUS"},
            {"instrument_type": "SWAP", "symbol": "NEWSP"},
            {"instrument_type": "UNKNOWN", "symbol": "BTC"},
        ]
    )
    assert health["mapped_swaps"] == 1
    assert health["unmapped_tickers"] == ["NEWSP"]
    assert health["status"] == "PARTIAL"


def test_document_verified_schedule_exposes_public_lineage() -> None:
    now = et_utc(2026, 7, 6, 12)
    schedule = SwapSchedule(
        windows=((0, 1020), (1080, 1440)),
        label="Mon–Fri 00:00–17:00, 18:00–24:00 ET",
        document_market="NEW",
        source_url="https://docs.variational.io/omni/trading/swaps.md",
        verified_at="2026-07-06T00:00:00Z",
        match_basis="AUTO_VERIFIED_DOCUMENT",
        document_hash="abc123",
        status_basis="VARIATIONAL_OFFICIAL_DOCUMENT",
        version="variational-swap-doc-v1:abc123",
    )
    result = evaluate_trading_status(
        ticker="NEWS",
        instrument_type="SWAP",
        now=now,
        quote_updated_at=now,
        schedules={"NEWS": schedule},
    )
    fields = result.as_public_fields()
    assert result.trading_status == "OPEN"
    assert fields["trading_schedule_match_basis"] == "AUTO_VERIFIED_DOCUMENT"
    assert fields["trading_schedule_document_hash"] == "abc123"
    assert fields["trading_schedule_version"] == "variational-swap-doc-v1:abc123"
