from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

TRADING_TIMEZONE = "America/New_York"
TRADING_STATUS_BASIS = "VARIATIONAL_STANDARD_HOURS_V1"
SWAP_SCHEDULE_VERSION = "variational-swap-hours-v1"
QUOTE_FRESHNESS_SECONDS = 600

TradingStatus = Literal["OPEN", "CLOSED", "UNKNOWN", "NOT_APPLICABLE"]


@dataclass(frozen=True)
class SwapSchedule:
    windows: tuple[tuple[int, int], ...]
    label: str
    document_market: str | None = None
    source_url: str | None = None
    verified_at: str | None = None
    match_basis: str | None = None
    document_hash: str | None = None
    status_basis: str = TRADING_STATUS_BASIS
    version: str = SWAP_SCHEDULE_VERSION


@dataclass(frozen=True)
class TradingStatusResult:
    trading_status: TradingStatus
    trading_status_reason: str
    trading_status_basis: str
    trading_status_as_of: str
    trading_schedule: str | None
    trading_timezone: str | None
    trading_schedule_version: str | None
    trading_schedule_source_url: str | None
    trading_schedule_verified_at: str | None
    trading_schedule_match_basis: str | None
    trading_schedule_document_hash: str | None

    def as_public_fields(self) -> dict[str, Any]:
        return asdict(self)


_STANDARD = SwapSchedule(
    windows=((0, 17 * 60), (18 * 60, 24 * 60)),
    label="Mon–Fri 00:00–17:00, 18:00–24:00 ET",
    match_basis="BUNDLED_VERIFIED_V1",
)
_UK_OIL = SwapSchedule(
    windows=((0, 17 * 60), (20 * 60, 24 * 60)),
    label="Mon–Fri 00:00–17:00, 20:00–24:00 ET",
    match_basis="BUNDLED_VERIFIED_V1",
)

SWAP_SCHEDULES: dict[str, SwapSchedule] = {
    "XAUS": _STANDARD,
    "XAGS": _STANDARD,
    "USOILP": _STANDARD,
    "US100S": _STANDARD,
    "US500S": _STANDARD,
    "UKOILP": _UK_OIL,
}


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("trading status timestamps must be timezone-aware")
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return _utc(value).isoformat().replace("+00:00", "Z")


def parse_timestamp(value: datetime | str | None) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def is_swap_schedule_mapped(ticker: str) -> bool:
    return ticker.upper() in SWAP_SCHEDULES


def evaluate_trading_status(
    *,
    ticker: str,
    instrument_type: str,
    now: datetime,
    quote_updated_at: datetime | str | None,
    schedules: Mapping[str, SwapSchedule] | None = None,
) -> TradingStatusResult:
    now_utc = _utc(now)
    common = {"trading_status_as_of": _iso(now_utc)}
    if instrument_type != "SWAP":
        return TradingStatusResult(
            trading_status="NOT_APPLICABLE",
            trading_status_reason="NOT_A_SWAP",
            trading_status_basis="INSTRUMENT_CLASSIFICATION",
            trading_schedule=None,
            trading_timezone=None,
            trading_schedule_version=None,
            trading_schedule_source_url=None,
            trading_schedule_verified_at=None,
            trading_schedule_match_basis=None,
            trading_schedule_document_hash=None,
            **common,
        )

    registry = SWAP_SCHEDULES if schedules is None else schedules
    schedule = registry.get(ticker.upper())
    if schedule is None:
        return TradingStatusResult(
            trading_status="UNKNOWN",
            trading_status_reason="UNMAPPED_SWAP_SCHEDULE",
            trading_status_basis="UNMAPPED",
            trading_schedule=None,
            trading_timezone=TRADING_TIMEZONE,
            trading_schedule_version=SWAP_SCHEDULE_VERSION,
            trading_schedule_source_url=None,
            trading_schedule_verified_at=None,
            trading_schedule_match_basis=None,
            trading_schedule_document_hash=None,
            **common,
        )

    local = now_utc.astimezone(ZoneInfo(TRADING_TIMEZONE))
    status_fields: dict[str, Any] = {
        "trading_status_basis": schedule.status_basis,
        "trading_schedule": schedule.label,
        "trading_timezone": TRADING_TIMEZONE,
        "trading_schedule_version": schedule.version,
        "trading_schedule_source_url": schedule.source_url,
        "trading_schedule_verified_at": schedule.verified_at,
        "trading_schedule_match_basis": schedule.match_basis,
        "trading_schedule_document_hash": schedule.document_hash,
        **common,
    }
    if local.weekday() >= 5:
        return TradingStatusResult(
            trading_status="CLOSED", trading_status_reason="WEEKEND", **status_fields
        )

    minute = local.hour * 60 + local.minute
    if not any(start <= minute < end for start, end in schedule.windows):
        return TradingStatusResult(
            trading_status="CLOSED", trading_status_reason="DAILY_BREAK", **status_fields
        )

    quote_time = parse_timestamp(quote_updated_at)
    if quote_time is None:
        return TradingStatusResult(
            trading_status="UNKNOWN",
            trading_status_reason="QUOTE_UNAVAILABLE_DURING_OPEN_WINDOW",
            **status_fields,
        )
    try:
        age = (now_utc - _utc(quote_time)).total_seconds()
    except ValueError:
        return TradingStatusResult(
            trading_status="UNKNOWN",
            trading_status_reason="INVALID_QUOTE_TIMESTAMP",
            **status_fields,
        )
    if age < -60:
        return TradingStatusResult(
            trading_status="UNKNOWN",
            trading_status_reason="QUOTE_TIMESTAMP_IN_FUTURE",
            **status_fields,
        )
    if age > QUOTE_FRESHNESS_SECONDS:
        return TradingStatusResult(
            trading_status="UNKNOWN",
            trading_status_reason="STALE_QUOTE_DURING_OPEN_WINDOW",
            **status_fields,
        )
    return TradingStatusResult(
        trading_status="OPEN",
        trading_status_reason="STANDARD_HOURS_WITH_FRESH_QUOTE",
        **status_fields,
    )


def swap_schedule_coverage(records: list[dict[str, Any]]) -> dict[str, Any]:
    swaps = [item for item in records if item.get("instrument_type") == "SWAP"]
    unmapped = sorted(
        str(item.get("symbol") or item.get("source_market_id"))
        for item in swaps
        if (
            item.get("trading_schedule") is None
            if "trading_schedule" in item
            else not is_swap_schedule_mapped(
                str(item.get("symbol") or item.get("source_market_id"))
            )
        )
    )
    mapped = len(swaps) - len(unmapped)
    return {
        "classified_swaps": len(swaps),
        "mapped_swaps": mapped,
        "unmapped_swaps": len(unmapped),
        "coverage_ratio": str(mapped / len(swaps)) if swaps else None,
        "mapping_version": SWAP_SCHEDULE_VERSION,
        "status": "PASS" if swaps and not unmapped else "PARTIAL" if swaps else "NOT_TESTED",
        "unmapped_tickers": unmapped,
    }
