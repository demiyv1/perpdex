import hashlib
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from .trading_hours import SwapSchedule

SWAP_DOCUMENT_URL = "https://docs.variational.io/omni/trading/swaps.md"
SWAP_DOCUMENT_HOST = "docs.variational.io"
SWAP_DOCUMENT_PARSER_VERSION = "variational-swap-doc-v3"
SAFE_DOCUMENT_HEADERS = ("date", "last-modified", "etag", "cache-control", "content-type")

_HOURS_PATTERN = re.compile(
    r"^(?P<windows>.+?)\s+ET\s+M-F;\s*Closed\s+on\s+weekends\.?$",
    re.IGNORECASE,
)
_WINDOWS_ONLY_PATTERN = re.compile(
    r"^(?:[0-2]\d:[0-5]\d\s*[-–]\s*[0-2]\d:[0-5]\d)(?:\s*&\s*[0-2]\d:[0-5]\d\s*[-–]\s*[0-2]\d:[0-5]\d)*$"
)
_TIME_PATTERN = re.compile(r"^(?P<hour>[01]\d|2[0-3]):(?P<minute>[0-5]\d)$")
_MARKET_PATTERN = re.compile(r"^[A-Z0-9]+$")
_HOURS_HEADERS = {
    "Standard Open Hours": "INLINE_ET_MON_FRI",
    "Standard Open Hours (ET, Mon-Fri)": "HEADER_ET_MON_FRI",
}


class SwapDocumentError(RuntimeError):
    pass


class SwapDocumentSchemaError(SwapDocumentError):
    pass


@dataclass(frozen=True)
class SwapDocumentSnapshot:
    retrieved_at: datetime
    status_code: int
    markdown: str | None
    content_hash: str | None
    response_headers: dict[str, str]


@dataclass(frozen=True)
class ScheduleMatch:
    api_ticker: str
    document_market: str | None
    schedule: SwapSchedule | None
    match_basis: str | None
    validation_status: str
    failure_reason: str | None


def document_hash(markdown: str) -> str:
    return hashlib.sha256(markdown.encode()).hexdigest()


def schedule_fingerprint(schedules: dict[str, SwapSchedule]) -> str:
    canonical = "\n".join(
        f"{market}|{schedule.windows}|{schedule.label}"
        for market, schedule in sorted(schedules.items())
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _table_cells(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        raise SwapDocumentSchemaError("Closed Hours table row must use Markdown pipes")
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def _minute(value: str, *, is_end: bool) -> int:
    match = _TIME_PATTERN.fullmatch(value.strip())
    if match is None:
        raise SwapDocumentSchemaError(f"Invalid time: {value}")
    hour = int(match.group("hour"))
    minute = int(match.group("minute"))
    if is_end and hour == 23 and minute == 59:
        return 24 * 60
    return hour * 60 + minute


def _parse_hours(
    value: str, *, hours_format: str = "INLINE_ET_MON_FRI"
) -> tuple[tuple[tuple[int, int], ...], str]:
    normalized = " ".join(value.split())
    if hours_format == "INLINE_ET_MON_FRI":
        match = _HOURS_PATTERN.fullmatch(normalized)
        if match is None:
            raise SwapDocumentSchemaError(f"Unsupported Standard Open Hours: {value}")
        window_text = match.group("windows")
    elif hours_format == "HEADER_ET_MON_FRI":
        if _WINDOWS_ONLY_PATTERN.fullmatch(normalized) is None:
            raise SwapDocumentSchemaError(f"Unsupported Standard Open Hours: {value}")
        window_text = normalized
    else:
        raise SwapDocumentSchemaError(f"Unsupported hours format: {hours_format}")
    windows: list[tuple[int, int]] = []
    labels: list[str] = []
    for interval in re.split(r"\s*&\s*", window_text):
        parts = re.split(r"\s*[-–]\s*", interval)
        if len(parts) != 2:
            raise SwapDocumentSchemaError(f"Invalid interval: {interval}")
        start = _minute(parts[0], is_end=False)
        end = _minute(parts[1], is_end=True)
        if start >= end:
            raise SwapDocumentSchemaError(f"Invalid interval order: {interval}")
        if windows and start < windows[-1][1]:
            raise SwapDocumentSchemaError(f"Overlapping intervals: {value}")
        windows.append((start, end))
        labels.append(f"{parts[0].strip()}–{'24:00' if end == 24 * 60 else parts[1].strip()}")
    return tuple(windows), f"Mon–Fri {', '.join(labels)} ET"


def parse_swap_schedules(markdown: str) -> dict[str, SwapSchedule]:
    lines = markdown.splitlines()
    heading_indices = [
        index
        for index, line in enumerate(lines)
        if re.fullmatch(
            r"#{2,6}\s+(?:instrument reference|closed hours)",
            line.strip(),
            flags=re.IGNORECASE,
        )
    ]
    if not heading_indices:
        raise SwapDocumentSchemaError("Swap schedule heading not found")

    header_index = None
    headers: list[str] = []
    for heading_index in heading_indices:
        candidate_index = next(
            (
                index
                for index in range(heading_index + 1, len(lines))
                if lines[index].strip().startswith("|")
            ),
            None,
        )
        if candidate_index is None:
            continue
        candidate_headers = _table_cells(lines[candidate_index])
        if "Market" in candidate_headers and any(
            header in candidate_headers for header in _HOURS_HEADERS
        ):
            header_index = candidate_index
            headers = candidate_headers
            break
    if header_index is None or header_index + 2 >= len(lines):
        raise SwapDocumentSchemaError("Swap schedule table not found")
    hours_headers = [header for header in _HOURS_HEADERS if header in headers]
    if "Market" not in headers or len(hours_headers) != 1:
        raise SwapDocumentSchemaError("Required Swap schedule columns are missing or ambiguous")
    divider = _table_cells(lines[header_index + 1])
    if len(divider) != len(headers) or not all(
        re.fullmatch(r":?-{3,}:?", cell) for cell in divider
    ):
        raise SwapDocumentSchemaError("Swap schedule divider is invalid")

    market_column = headers.index("Market")
    hours_header = hours_headers[0]
    hours_column = headers.index(hours_header)
    hours_format = _HOURS_HEADERS[hours_header]
    schedules: dict[str, SwapSchedule] = {}
    for line in lines[header_index + 2 :]:
        if not line.strip().startswith("|"):
            break
        cells = _table_cells(line)
        if len(cells) != len(headers):
            raise SwapDocumentSchemaError("Swap schedule row width changed")
        market = cells[market_column].upper()
        if not _MARKET_PATTERN.fullmatch(market) or market in schedules:
            raise SwapDocumentSchemaError(f"Invalid or duplicate Market: {market}")
        windows, label = _parse_hours(cells[hours_column], hours_format=hours_format)
        schedules[market] = SwapSchedule(
            windows=windows,
            label=label,
            document_market=market,
            source_url=SWAP_DOCUMENT_URL,
            match_basis="AUTO_VERIFIED_DOCUMENT",
            status_basis="VARIATIONAL_OFFICIAL_DOCUMENT",
            version=SWAP_DOCUMENT_PARSER_VERSION,
        )
    if not schedules:
        raise SwapDocumentSchemaError("Swap schedule table is empty")
    return schedules


def match_swap_schedules(
    swaps: list[tuple[str, str]], document_schedules: dict[str, SwapSchedule]
) -> list[ScheduleMatch]:
    candidates: dict[str, tuple[str, str] | None] = {}
    by_market: dict[str, list[str]] = {}
    for ticker, instrument_type in swaps:
        ticker = ticker.upper()
        if instrument_type != "SWAP":
            candidates[ticker] = None
            continue
        if ticker in document_schedules:
            candidate = (ticker, "EXACT_TICKER")
        elif ticker[-1:] in {"S", "P"} and ticker[:-1] in document_schedules:
            candidate = (ticker[:-1], "TRAILING_SWAP_SUFFIX")
        else:
            candidate = None
        candidates[ticker] = candidate
        if candidate is not None:
            by_market.setdefault(candidate[0], []).append(ticker)

    results: list[ScheduleMatch] = []
    for ticker, instrument_type in swaps:
        ticker = ticker.upper()
        if instrument_type != "SWAP":
            continue
        candidate = candidates[ticker]
        if candidate is None:
            results.append(
                ScheduleMatch(ticker, None, None, None, "PARTIAL", "DOCUMENT_MARKET_NOT_FOUND")
            )
            continue
        market, basis = candidate
        if len(by_market[market]) != 1:
            results.append(
                ScheduleMatch(ticker, market, None, basis, "PARTIAL", "DOCUMENT_MATCH_AMBIGUOUS")
            )
            continue
        results.append(
            ScheduleMatch(
                ticker,
                market,
                document_schedules[market],
                basis,
                "PASS",
                None,
            )
        )
    return results


def swap_document_validation_report(
    swaps: list[tuple[str, str]], snapshot: SwapDocumentSnapshot
) -> dict[str, Any]:
    if snapshot.markdown is None or snapshot.content_hash is None:
        raise SwapDocumentError("Live validation requires a complete document response")
    schedules = parse_swap_schedules(snapshot.markdown)
    matches = match_swap_schedules(swaps, schedules)
    unresolved = [item.api_ticker for item in matches if item.validation_status != "PASS"]
    return {
        "source_url": SWAP_DOCUMENT_URL,
        "retrieved_at": snapshot.retrieved_at.isoformat().replace("+00:00", "Z"),
        "document_hash": snapshot.content_hash,
        "schedule_fingerprint": schedule_fingerprint(schedules),
        "parser_version": SWAP_DOCUMENT_PARSER_VERSION,
        "document_market_count": len(schedules),
        "swap_count": len(matches),
        "auto_verified_count": len(matches) - len(unresolved),
        "unresolved_tickers": unresolved,
        "validation_status": "PASS" if matches and not unresolved else "PARTIAL",
    }


class VariationalSwapDocumentProvider:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Any = None,
        connect_timeout: float = 5.0,
        read_timeout: float = 15.0,
        max_attempts: int = 2,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        parsed = urlparse(SWAP_DOCUMENT_URL)
        if parsed.scheme != "https" or parsed.hostname != SWAP_DOCUMENT_HOST:
            raise SwapDocumentError("Official Swap document URL is not allowlisted")
        self._transport = transport
        self._clock = clock or (lambda: datetime.now(UTC))
        self._timeout = httpx.Timeout(read_timeout, connect=connect_timeout)
        self._max_attempts = max(1, min(max_attempts, 2))
        self._sleeper = sleeper

    def fetch(
        self, *, etag: str | None = None, last_modified: str | None = None
    ) -> SwapDocumentSnapshot:
        headers = {"Accept": "text/markdown"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        response: httpx.Response | None = None
        last_error: httpx.HTTPError | None = None
        with httpx.Client(
            transport=self._transport,
            timeout=self._timeout,
            follow_redirects=False,
        ) as client:
            for attempt in range(self._max_attempts):
                try:
                    response = client.get(SWAP_DOCUMENT_URL, headers=headers)
                except httpx.HTTPError as error:
                    last_error = error
                    if attempt + 1 < self._max_attempts:
                        self._sleeper(1.0)
                        continue
                    break
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt + 1 < self._max_attempts:
                        try:
                            retry_after = float(response.headers.get("Retry-After", "1"))
                        except ValueError:
                            retry_after = 1.0
                        self._sleeper(max(1.0, min(retry_after, 30.0)))
                        continue
                break
        if response is None:
            raise SwapDocumentError("Official Swap document is unavailable") from last_error
        safe_headers = {
            name: response.headers[name]
            for name in SAFE_DOCUMENT_HEADERS
            if name in response.headers
        }
        if response.status_code == 304:
            return SwapDocumentSnapshot(self._clock(), 304, None, None, safe_headers)
        if 300 <= response.status_code < 400:
            raise SwapDocumentError("Official Swap document redirect was rejected")
        if response.status_code != 200:
            raise SwapDocumentError(f"Official Swap document returned HTTP {response.status_code}")
        content_type = response.headers.get("content-type", "")
        if "text/" not in content_type and "markdown" not in content_type:
            raise SwapDocumentError("Official Swap document content type is invalid")
        markdown = response.text
        return SwapDocumentSnapshot(
            self._clock(), 200, markdown, document_hash(markdown), safe_headers
        )
