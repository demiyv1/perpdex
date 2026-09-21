import hashlib
import json
import logging
import random
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, cast

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .config import Settings
from .trading_hours import evaluate_trading_status, is_swap_schedule_mapped

FIXTURE_ROOT = Path(__file__).resolve().parents[3] / "tests" / "fixtures"
VARIATIONAL_STATS_PATH = "/metadata/stats"
SAFE_RESPONSE_HEADERS = ("date", "last-modified", "cache-control", "content-type")
LOGGER = logging.getLogger(__name__)


def _schema_shape(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _schema_shape(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        variants = {json.dumps(_schema_shape(item), sort_keys=True) for item in value}
        return [json.loads(item) for item in sorted(variants)]
    return type(value).__name__


def schema_fingerprint(payload: Any) -> str:
    canonical = json.dumps(_schema_shape(payload), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def content_hash(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def discover_tradexyz_dex(metadata: dict[str, Any], expected: str) -> tuple[str | None, str]:
    candidates = [str(item) for item in metadata.get("dex_candidates", [])]
    normalized_expected = expected.casefold()
    matches = [
        item
        for item in candidates
        if item.casefold() == normalized_expected
        or item.casefold().endswith(f":{normalized_expected}")
    ]
    if len(matches) == 1:
        return matches[0], "DISCOVERED_EXPECTED_MATCH"
    if not candidates:
        return None, "DEX_METADATA_MISSING"
    return None, "DEX_NEEDS_REVIEW"


class VariationalOpenInterest(BaseModel):
    model_config = ConfigDict(extra="allow")

    long_open_interest: Decimal
    short_open_interest: Decimal


class VariationalQuote(BaseModel):
    model_config = ConfigDict(extra="allow")

    bid: Decimal
    ask: Decimal


class VariationalQuotes(BaseModel):
    model_config = ConfigDict(extra="allow")

    updated_at: datetime
    base: VariationalQuote | None = None
    size_1k: VariationalQuote | None = None
    size_100k: VariationalQuote | None = None
    size_1m: VariationalQuote | None = None


class VariationalListing(BaseModel):
    model_config = ConfigDict(extra="allow")

    ticker: str = Field(min_length=1)
    name: str = Field(min_length=1)
    mark_price: Decimal
    volume_24h: Decimal
    open_interest: VariationalOpenInterest
    funding_rate: Decimal
    funding_interval_s: int = Field(ge=0)
    base_spread_bps: Decimal | None = None
    quotes: VariationalQuotes | None = None


class VariationalStats(BaseModel):
    model_config = ConfigDict(extra="allow")

    total_volume_24h: Decimal
    cumulative_volume: Decimal
    tvl: Decimal
    open_interest: Decimal
    num_markets: int = Field(gt=0)
    loss_refund: dict[str, Any]
    listings: list[VariationalListing] = Field(min_length=1)


def variational_schema_fingerprint(payload: dict[str, Any]) -> str:
    """Hash the validated contract plus unknown fields, not optional data presence."""
    VariationalStats.model_validate(payload)
    root_fields = set(VariationalStats.model_fields)
    listing_fields = set(VariationalListing.model_fields)
    oi_fields = set(VariationalOpenInterest.model_fields)
    quotes_fields = set(VariationalQuotes.model_fields)
    quote_fields = set(VariationalQuote.model_fields)
    unknown_variants: set[str] = set()

    for raw_listing in payload.get("listings", []):
        if not isinstance(raw_listing, dict):
            continue
        unknown: dict[str, Any] = {
            key: _schema_shape(value)
            for key, value in raw_listing.items()
            if key not in listing_fields
        }
        raw_oi = raw_listing.get("open_interest")
        if isinstance(raw_oi, dict):
            oi_unknown = {
                key: _schema_shape(value) for key, value in raw_oi.items() if key not in oi_fields
            }
            if oi_unknown:
                unknown["open_interest.__extra__"] = oi_unknown
        raw_quotes = raw_listing.get("quotes")
        if isinstance(raw_quotes, dict):
            quotes_unknown = {
                key: _schema_shape(value)
                for key, value in raw_quotes.items()
                if key not in quotes_fields
            }
            for level in ("base", "size_1k", "size_100k", "size_1m"):
                raw_quote = raw_quotes.get(level)
                if not isinstance(raw_quote, dict):
                    continue
                level_unknown = {
                    key: _schema_shape(value)
                    for key, value in raw_quote.items()
                    if key not in quote_fields
                }
                if level_unknown:
                    quotes_unknown[f"{level}.__extra__"] = level_unknown
            if quotes_unknown:
                unknown["quotes.__extra__"] = quotes_unknown
        if unknown:
            unknown_variants.add(json.dumps(unknown, sort_keys=True, separators=(",", ":")))

    descriptor = {
        "contract": "variational-stats-v1",
        "model_schema": VariationalStats.model_json_schema(),
        "top_level_extras": {
            key: _schema_shape(value) for key, value in payload.items() if key not in root_fields
        },
        "listing_extra_variants": [json.loads(value) for value in sorted(unknown_variants)],
    }
    canonical = json.dumps(descriptor, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class ProviderSnapshot:
    payload: dict[str, Any]
    stats: VariationalStats
    retrieved_at: datetime
    source_response_at: datetime | None
    response_headers: dict[str, str]
    content_hash: str
    schema_fingerprint: str
    cache_status: str = "FRESH"
    stale_reason: str | None = None
    upstream_rate_limit_count: int = 0
    upstream_request_count: int = 0


class ProviderUnavailable(RuntimeError):
    pass


def classify_variational_instrument(name: str) -> tuple[str, str, str]:
    if name.startswith("Swap on "):
        return "SWAP", "NAME_PREFIX", "PARTIAL"
    return "UNKNOWN", "NOT_CLASSIFIED", "NOT_TESTED"


def variational_validation_report(snapshot: ProviderSnapshot, base_url: str) -> dict[str, Any]:
    swaps = [
        item
        for item in snapshot.stats.listings
        if classify_variational_instrument(item.name)[0] == "SWAP"
    ]
    swaps_with_executable_quote = [
        item for item in swaps if item.quotes is not None and item.quotes.size_100k is not None
    ]
    mapped_swaps = [item for item in swaps if is_swap_schedule_mapped(item.ticker)]
    unmapped_swaps = [item for item in swaps if not is_swap_schedule_mapped(item.ticker)]
    swap_trading_statuses = [
        evaluate_trading_status(
            ticker=item.ticker,
            instrument_type="SWAP",
            now=snapshot.retrieved_at,
            quote_updated_at=item.quotes.updated_at if item.quotes else None,
        )
        for item in swaps
    ]
    oi_direction_counts = {"LONG": 0, "SHORT": 0, "BALANCED": 0}
    for item in snapshot.stats.listings:
        difference = item.open_interest.long_open_interest - item.open_interest.short_open_interest
        direction = "LONG" if difference > 0 else "SHORT" if difference < 0 else "BALANCED"
        oi_direction_counts[direction] += 1
    return {
        "provider": "Variational",
        "endpoint": base_url.rstrip("/") + VARIATIONAL_STATS_PATH,
        "observed_at": snapshot.retrieved_at.isoformat().replace("+00:00", "Z"),
        "content_hash": snapshot.content_hash,
        "schema_fingerprint": snapshot.schema_fingerprint,
        "safe_response_headers": snapshot.response_headers,
        "top_level_fields": sorted(snapshot.payload),
        "listing_count": len(snapshot.stats.listings),
        "declared_market_count": snapshot.stats.num_markets,
        "detailed_oi_listing_count": len(snapshot.stats.listings),
        "oi_direction_counts": oi_direction_counts,
        "upstream_request_count": snapshot.upstream_request_count,
        "upstream_rate_limit_count": snapshot.upstream_rate_limit_count,
        "swap_name_prefix_count": len(swaps),
        "swap_tickers_observed": [item.ticker for item in swaps],
        "swap_schedule_mapping": {
            "mapped_count": len(mapped_swaps),
            "unmapped_count": len(unmapped_swaps),
            "unmapped_tickers": [item.ticker for item in unmapped_swaps],
            "validation_status": "PASS" if swaps and not unmapped_swaps else "PARTIAL",
        },
        "swap_trading_status_counts": {
            status: sum(item.trading_status == status for item in swap_trading_statuses)
            for status in ("OPEN", "CLOSED", "UNKNOWN")
        },
        "swap_trading_reason_counts": {
            reason: sum(item.trading_status_reason == reason for item in swap_trading_statuses)
            for reason in sorted({item.trading_status_reason for item in swap_trading_statuses})
        },
        "validation": {
            "public_api_reachability": "PASS",
            "metadata_schema": "PASS",
            "detailed_oi_schema": "PASS",
            "swap_classification": "PARTIAL",
            "swap_funding_direction": "PARTIAL",
            "swap_executable_quotes": ("PASS" if swaps_with_executable_quote else "NOT_TESTED"),
            "swap_schedule_mapping": "PASS" if swaps and not unmapped_swaps else "PARTIAL",
        },
        "notes": [
            "Swap classification is limited to names beginning with 'Swap on '.",
            "funding_interval_s=0 and ticker suffixes are not classification evidence.",
            "A single funding_rate is never converted into directional carry.",
            "Missing quotes alone never mean CLOSED; a verified closed schedule window takes precedence.",
        ],
    }


def _header_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return parsed.astimezone(UTC)


def _retry_after_seconds(value: str | None, now: datetime) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        retry_at = _header_datetime(value)
        if retry_at is None:
            return None
        return max(0.0, (retry_at - now.astimezone(UTC)).total_seconds())


class ProviderAdapter(ABC):
    @abstractmethod
    def discover(self) -> dict[str, Any]: ...

    @abstractmethod
    def observations(self) -> dict[str, Any]: ...

    @abstractmethod
    def funding_history(self) -> dict[str, Any]: ...


class FixtureProvider(ProviderAdapter):
    def _read(self, name: str) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            json.loads((FIXTURE_ROOT / name).read_text(encoding="utf-8")),
        )

    def discover(self) -> dict[str, Any]:
        return self._read("variational_metadata.json")

    def observations(self) -> dict[str, Any]:
        return self._read("hyperliquid_contexts.json")

    def funding_history(self) -> dict[str, Any]:
        return self._read("funding_history.json")


class VariationalPublicProvider(ProviderAdapter):
    """Validated client for Variational's public, read-only metadata endpoint."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Any = None,
        monotonic: Any = None,
        sleeper: Any = None,
        random_source: Any = None,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._clock = clock or (lambda: datetime.now(UTC))
        self._monotonic = monotonic or time.monotonic
        self._sleep = sleeper or time.sleep
        self._random = random_source or random.random
        self._cache: ProviderSnapshot | None = None
        self._lock = threading.Lock()
        self._last_request_monotonic: float | None = None
        self._rate_limit_events = 0
        self._request_count = 0

    def _wait_for_rate_slot(self) -> None:
        current = self._monotonic()
        if self._last_request_monotonic is not None:
            elapsed = current - self._last_request_monotonic
            remaining = self.settings.variational_min_request_interval_seconds - elapsed
            if remaining > 0:
                self._sleep(remaining)
        self._last_request_monotonic = self._monotonic()

    def _request(self) -> ProviderSnapshot:
        timeout = httpx.Timeout(
            self.settings.variational_read_timeout_seconds,
            connect=self.settings.variational_connect_timeout_seconds,
        )
        last_error: Exception | None = None
        for attempt in range(self.settings.variational_max_attempts):
            try:
                self._wait_for_rate_slot()
                with httpx.Client(
                    base_url=self.settings.effective_variational_stats_api_base,
                    timeout=timeout,
                    transport=self._transport,
                    follow_redirects=False,
                    headers={"Accept": "application/json", "User-Agent": "CarryScope/0.1"},
                ) as client:
                    self._request_count += 1
                    response = client.get(VARIATIONAL_STATS_PATH)
                    if response.status_code == 429:
                        self._rate_limit_events += 1
                        if attempt + 1 < self.settings.variational_max_attempts:
                            retry_after = _retry_after_seconds(
                                response.headers.get("Retry-After"), self._clock()
                            )
                            delay = max(
                                retry_after or 0.0,
                                self.settings.variational_min_request_interval_seconds,
                            )
                            delay += self._random() * self.settings.variational_retry_jitter_seconds
                            LOGGER.warning(
                                "variational_upstream_rate_limited",
                                extra={
                                    "attempt": attempt + 1,
                                    "retry_delay_seconds": delay,
                                    "rate_limit_event_count": self._rate_limit_events,
                                },
                            )
                            self._sleep(delay)
                            continue
                    response.raise_for_status()
                    payload = cast(dict[str, Any], response.json())
                    stats = VariationalStats.model_validate(payload)
                    if len({item.ticker for item in stats.listings}) != len(stats.listings):
                        raise ValueError("Variational response contains duplicate tickers")
                    headers = {
                        key: response.headers[key]
                        for key in SAFE_RESPONSE_HEADERS
                        if key in response.headers
                    }
                    retrieved_at = self._clock()
                    return ProviderSnapshot(
                        payload=payload,
                        stats=stats,
                        retrieved_at=retrieved_at,
                        source_response_at=_header_datetime(headers.get("last-modified")),
                        response_headers=headers,
                        content_hash=content_hash(payload),
                        schema_fingerprint=variational_schema_fingerprint(payload),
                        upstream_rate_limit_count=self._rate_limit_events,
                        upstream_request_count=self._request_count,
                    )
            except (httpx.HTTPError, ValueError, json.JSONDecodeError) as error:
                last_error = error
                if attempt + 1 < self.settings.variational_max_attempts:
                    self._sleep(0.2 * (attempt + 1))
        raise ProviderUnavailable("Variational public market data is unavailable") from last_error

    def snapshot(self, *, force: bool = False) -> ProviderSnapshot:
        now = self._clock()
        cached = self._cache
        if (
            not force
            and cached is not None
            and (now - cached.retrieved_at).total_seconds()
            < self.settings.variational_cache_seconds
        ):
            return cached
        with self._lock:
            now = self._clock()
            cached = self._cache
            if (
                not force
                and cached is not None
                and (now - cached.retrieved_at).total_seconds()
                < self.settings.variational_cache_seconds
            ):
                return cached
            try:
                snapshot = self._request()
                self._cache = snapshot
                return snapshot
            except ProviderUnavailable as error:
                if (
                    cached is not None
                    and (now - cached.retrieved_at).total_seconds()
                    <= self.settings.variational_stale_max_seconds
                ):
                    LOGGER.warning(
                        "variational_upstream_stale_fallback",
                        extra={
                            "cache_age_seconds": (now - cached.retrieved_at).total_seconds(),
                            "rate_limit_event_count": self._rate_limit_events,
                        },
                    )
                    return replace(
                        cached,
                        cache_status="STALE",
                        stale_reason=str(error),
                        upstream_rate_limit_count=self._rate_limit_events,
                        upstream_request_count=self._request_count,
                    )
                raise

    def discover(self) -> dict[str, Any]:
        return self.snapshot(force=True).payload

    def observations(self) -> dict[str, Any]:
        return self.snapshot(force=True).payload

    def funding_history(self) -> dict[str, Any]:
        raise ProviderUnavailable(
            "Variational public API does not expose verified historical directional funding"
        )


class LiveProviderBlocked(ProviderAdapter):
    """Fail-closed placeholder for live sources that are not publicly verified."""

    def _blocked(self) -> dict[str, Any]:
        raise ProviderUnavailable(
            "Live provider is blocked until endpoint, authentication, field semantics "
            "and funding direction evidence are recorded"
        )

    def discover(self) -> dict[str, Any]:
        return self._blocked()

    def observations(self) -> dict[str, Any]:
        return self._blocked()

    def funding_history(self) -> dict[str, Any]:
        return self._blocked()


def provider_for(settings: Settings, job: str | None = None) -> ProviderAdapter:
    if settings.data_mode == "fixture":
        return FixtureProvider()
    if job in {None, "discovery", "observation", "daily-snapshot"}:
        return VariationalPublicProvider(settings)
    return LiveProviderBlocked()
