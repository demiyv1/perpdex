"""Fail-closed domain logic for the permanent four-leg Swap cost experiment."""

from __future__ import annotations

import csv
import io
import json
import math
import random
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPMessage
from typing import Any, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .config import Settings
from .providers import ProviderUnavailable, _retry_after_seconds

EXPERIMENT_VERSION = "long-hold-v4"
VARIATIONAL_POINTS_CALCULATION_VERSION = "variational-points-cashflow-v2"
INITIAL_CASH = Decimal("1000000")
INITIAL_MARGIN = Decimal("1000000")
TARGET_NOTIONAL = Decimal("1000000")
ACTUAL_LEVERAGE = Decimal("1")
CONFIGURED_LEVERAGE_LIMIT = Decimal("2")

TRADE_XYZ_MAPPINGS: dict[str, str] = {
    "US100S": "XYZ100",
    "US500S": "SP500",
    "XAUS": "GOLD",
    "XAGS": "SILVER",
    "USOILP": "CL",
    "UKOILP": "BRENTOIL",
}


class DirectionalRate(BaseModel):
    model_config = ConfigDict(extra="allow")
    long_rate: Decimal | None = None
    short_rate: Decimal | None = None
    long_points: Decimal | None = None
    short_points: Decimal | None = None
    basis: str = Field(min_length=1)
    trade_date: str = Field(min_length=1)
    apply_time: datetime
    close_price: Decimal | None = None

    @model_validator(mode="after")
    def validate_directional_amounts(self) -> DirectionalRate:
        basis = self.basis.casefold()
        if basis == "rates" and (self.long_rate is None or self.short_rate is None):
            raise ValueError("rates basis requires long_rate and short_rate")
        if basis == "points" and (self.long_points is None or self.short_points is None):
            raise ValueError("points basis requires long_points and short_points")
        if basis not in {"rates", "points"}:
            raise ValueError("unsupported Variational funding basis")
        return self


class VariationalFundingEnvelope(BaseModel):
    model_config = ConfigDict(extra="allow")
    upcoming: DirectionalRate | None = None
    latest_applied: DirectionalRate | None = None


class _RejectFundingRedirects(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> None:
        return None


class VariationalSwapFundingProvider:
    """Isolated ordinary-HTTP client; auth challenges and schema drift fail closed."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        randomizer: Callable[[], float] = random.random,
    ) -> None:
        self.settings = settings
        self.transport = transport
        self._sleeper = sleeper
        self._randomizer = randomizer
        self._cache: dict[str, tuple[float, VariationalFundingEnvelope]] = {}
        self._lock = threading.Lock()
        self._last_request = 0.0

    def _request(self, url: str, ticker: str) -> tuple[int, Mapping[str, str], bytes]:
        headers = {
            "Accept": "application/json",
            "User-Agent": self.settings.variational_funding_user_agent,
        }
        if self.transport is not None:
            with httpx.Client(
                transport=self.transport,
                follow_redirects=False,
                timeout=httpx.Timeout(
                    self.settings.variational_read_timeout_seconds,
                    connect=self.settings.variational_connect_timeout_seconds,
                ),
            ) as client:
                response = client.get(url, params={"underlying": ticker}, headers=headers)
            return response.status_code, response.headers, response.content
        request = Request(f"{url}?{urlencode({'underlying': ticker})}", headers=headers)
        opener = build_opener(_RejectFundingRedirects)
        try:
            with opener.open(
                request, timeout=self.settings.variational_read_timeout_seconds
            ) as response:
                body = response.read(1_048_577)
                return response.status, dict(response.headers.items()), body
        except HTTPError as error:
            return error.code, dict(error.headers.items()), error.read(1_048_577)

    def get(self, ticker: str) -> VariationalFundingEnvelope:
        safe_ticker = ticker.strip().upper()
        if not safe_ticker or not safe_ticker.replace("-", "").isalnum():
            raise ProviderUnavailable("INVALID_SWAP_TICKER")
        now = time.monotonic()
        cached = self._cache.get(safe_ticker)
        if cached and now - cached[0] < self.settings.variational_funding_cache_seconds:
            return cached[1]
        with self._lock:
            cached = self._cache.get(safe_ticker)
            now = time.monotonic()
            if cached and now - cached[0] < self.settings.variational_funding_cache_seconds:
                return cached[1]
            remaining = self.settings.variational_min_request_interval_seconds - (
                now - self._last_request
            )
            if remaining > 0:
                self._sleeper(remaining)
            base = self.settings.variational_funding_base_url.rstrip("/")
            if urlparse(base).hostname != "omni.variational.io":
                raise ProviderUnavailable("VARIATIONAL_FUNDING_HOST_NOT_ALLOWED")
            for attempt in range(self.settings.variational_funding_max_attempts):
                try:
                    status_code, response_headers, body = self._request(
                        f"{base}/api/funding/swap", safe_ticker
                    )
                except (httpx.TransportError, URLError, TimeoutError, OSError) as error:
                    self._last_request = time.monotonic()
                    if attempt + 1 >= self.settings.variational_funding_max_attempts:
                        raise ProviderUnavailable(
                            "VARIATIONAL_FUNDING_SOURCE_UNAVAILABLE"
                        ) from error
                    response_headers = {}
                    status_code = 503
                    body = b""
                self._last_request = time.monotonic()
                if len(body) > 1_048_576:
                    raise ProviderUnavailable("VARIATIONAL_FUNDING_RESPONSE_TOO_LARGE")
                if status_code in {301, 302, 303, 307, 308}:
                    raise ProviderUnavailable("VARIATIONAL_FUNDING_REDIRECT_REJECTED")
                retryable = status_code in {403, 429, 500, 502, 503, 504}
                if retryable and attempt + 1 < self.settings.variational_funding_max_attempts:
                    retry_after = _retry_after_seconds(
                        response_headers.get("Retry-After"), datetime.now(UTC)
                    )
                    delay = max(
                        self.settings.variational_min_request_interval_seconds,
                        retry_after or 0.0,
                        self.settings.variational_funding_retry_base_seconds * (2**attempt),
                    )
                    delay = min(delay, self.settings.variational_funding_retry_max_seconds)
                    delay += self._randomizer() * self.settings.variational_retry_jitter_seconds
                    self._sleeper(delay)
                    continue
                if status_code == 403:
                    raise ProviderUnavailable("WAITING_VARIATIONAL_RATE_SOURCE")
                if status_code < 200 or status_code >= 300:
                    raise ProviderUnavailable("VARIATIONAL_FUNDING_SOURCE_UNAVAILABLE")
                try:
                    parsed = VariationalFundingEnvelope.model_validate(json.loads(body))
                except (json.JSONDecodeError, ValidationError, ValueError) as error:
                    raise ProviderUnavailable("VARIATIONAL_FUNDING_SCHEMA_INVALID") from error
                if parsed.latest_applied is None and parsed.upcoming is None:
                    raise ProviderUnavailable("VARIATIONAL_FUNDING_EVENT_MISSING")
                self._cache[safe_ticker] = (time.monotonic(), parsed)
                return parsed
            raise ProviderUnavailable("VARIATIONAL_FUNDING_SOURCE_UNAVAILABLE")


class TradeXYZProvider:
    """Public Hyperliquid info client with dynamic HIP-3 DEX discovery."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport

    def _post(self, payload: dict[str, Any]) -> Any:
        if not self.settings.hyperliquid_info_url:
            raise ProviderUnavailable("TRADE_XYZ_INFO_URL_MISSING")
        with httpx.Client(transport=self.transport, follow_redirects=False, timeout=15.0) as client:
            response = client.post(self.settings.hyperliquid_info_url, json=payload)
        response.raise_for_status()
        return response.json()

    def discover_dex(self) -> str:
        payload = self._post({"type": "perpDexs"})
        candidates = [item.get("name") for item in payload if isinstance(item, dict)]
        matches = [
            name
            for name in candidates
            if isinstance(name, str)
            and name.casefold() == self.settings.tradexyz_expected_dex.casefold()
        ]
        if len(matches) != 1:
            raise ProviderUnavailable("WAITING_TRADEXYZ_DEX_DISCOVERY")
        return matches[0]

    def l2_book(self, coin: str) -> dict[str, Any]:
        dex = self.discover_dex()
        value = self._post({"type": "l2Book", "coin": f"{dex}:{coin}"})
        if not isinstance(value, dict) or not isinstance(value.get("levels"), list):
            raise ProviderUnavailable("TRADE_XYZ_L2_SCHEMA_INVALID")
        return value

    def funding_history(
        self, coin: str, start_time_ms: int, end_time_ms: int | None = None
    ) -> list[dict[str, Any]]:
        dex = self.discover_dex()
        request: dict[str, Any] = {
            "type": "fundingHistory",
            "coin": f"{dex}:{coin}",
            "startTime": start_time_ms,
        }
        if end_time_ms is not None:
            request["endTime"] = end_time_ms
        value = self._post(request)
        if not isinstance(value, list):
            raise ProviderUnavailable("TRADE_XYZ_FUNDING_SCHEMA_INVALID")
        return [item for item in value if isinstance(item, dict)]

    def meta_and_asset_contexts(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        dex = self.discover_dex()
        value = self._post({"type": "metaAndAssetCtxs", "dex": dex})
        if (
            not isinstance(value, list)
            or len(value) != 2
            or not isinstance(value[0], dict)
            or not isinstance(value[1], list)
        ):
            raise ProviderUnavailable("TRADE_XYZ_CONTEXT_SCHEMA_INVALID")
        contexts = [item for item in value[1] if isinstance(item, dict)]
        universe = value[0].get("universe")
        if not isinstance(universe, list) or len(universe) != len(contexts):
            raise ProviderUnavailable("TRADE_XYZ_CONTEXT_UNIVERSE_MISMATCH")
        return value[0], contexts

    def market_context(self, coin: str) -> dict[str, Any]:
        metadata, contexts = self.meta_and_asset_contexts()
        market_contexts = tradexyz_market_contexts(
            metadata, contexts, self.settings.tradexyz_expected_dex
        )
        if coin not in market_contexts:
            raise ProviderUnavailable("WAITING_TRADEXYZ_MAPPING")
        return market_contexts[coin]

    def market_contexts(self) -> dict[str, dict[str, Any]]:
        metadata, contexts = self.meta_and_asset_contexts()
        return tradexyz_market_contexts(metadata, contexts, self.settings.tradexyz_expected_dex)

    def perp_dex_status(self) -> dict[str, Any]:
        dex = self.discover_dex()
        value = self._post({"type": "perpDexStatus", "dex": dex})
        if not isinstance(value, dict):
            raise ProviderUnavailable("TRADE_XYZ_DEX_STATUS_SCHEMA_INVALID")
        return value


def tradexyz_market_contexts(
    metadata: dict[str, Any], contexts: list[dict[str, Any]], dex: str
) -> dict[str, dict[str, Any]]:
    """Normalize one metaAndAssetCtxs response without additional upstream calls."""
    universe = metadata["universe"]
    if not isinstance(universe, list) or len(universe) != len(contexts):
        raise ProviderUnavailable("TRADE_XYZ_CONTEXT_UNIVERSE_MISMATCH")
    result: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(universe):
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        raw_name = str(item["name"])
        coin = raw_name.removeprefix(f"{dex}:")
        context = contexts[index]
        try:
            result[coin] = {
                "coin": coin,
                "mark_price": Decimal(str(context["markPx"])),
                "oracle_price": Decimal(str(context["oraclePx"])),
                "funding_rate": Decimal(str(context["funding"])),
                "metadata": item,
                "context": context,
            }
        except (KeyError, ValueError) as error:
            raise ProviderUnavailable("TRADE_XYZ_CONTEXT_FIELDS_INVALID") from error
    return result


@dataclass(frozen=True)
class TradeXYZFeeConfig:
    deployer_fee_scale: Decimal
    growth_mode: bool
    base_taker_rate: Decimal
    effective_taker_rate: Decimal
    evidence: dict[str, Any]


def tradexyz_fee_config(status: dict[str, Any], base_taker_rate: Decimal) -> TradeXYZFeeConfig:
    """Derive the no-discount HIP-3 taker fee only from explicit status fields."""
    try:
        deployer_scale = Decimal(str(status["deployerFeeScale"]))
    except (ValueError, TypeError) as error:
        raise ProviderUnavailable("WAITING_FEE_CONFIG") from error
    except KeyError as error:
        raise ProviderUnavailable("WAITING_FEE_CONFIG") from error
    growth_raw = status.get("growthMode")
    if growth_raw in {None, False, "disabled"}:
        growth_mode = False
    elif growth_raw in {True, "enabled"}:
        growth_mode = True
    else:
        raise ProviderUnavailable("WAITING_FEE_CONFIG")
    if deployer_scale < 0:
        raise ProviderUnavailable("WAITING_FEE_CONFIG")
    hip3_scale = deployer_scale + 1 if deployer_scale < 1 else deployer_scale * 2
    growth_scale = Decimal("0.1") if growth_mode else Decimal("1")
    effective = base_taker_rate * hip3_scale * growth_scale
    return TradeXYZFeeConfig(
        deployer_fee_scale=deployer_scale,
        growth_mode=growth_mode,
        base_taker_rate=base_taker_rate,
        effective_taker_rate=effective,
        evidence={
            "deployerFeeScale": str(deployer_scale),
            "growthMode": growth_raw,
            "discount_policy": "ZERO_DISCOUNT_TIER",
        },
    )


def indicative_execution(
    mark: Decimal,
    price: Decimal,
    side: Literal["LONG", "SHORT"],
    notional: Decimal = TARGET_NOTIONAL,
) -> dict[str, Decimal]:
    if mark <= 0 or price <= 0 or notional <= 0:
        raise ValueError("prices and notional must be positive")
    quantity = notional / price
    cost = (price - mark) * quantity if side == "LONG" else (mark - price) * quantity
    return {"quantity": quantity, "execution_cost_usd": cost, "vwap": price}


def normalized_position_quantity(
    reference_price: Decimal,
    notional: Decimal = TARGET_NOTIONAL,
    contract_multiplier: Decimal = Decimal("1"),
) -> Decimal:
    if reference_price <= 0 or notional <= 0 or contract_multiplier <= 0:
        raise ValueError("reference price, notional and multiplier must be positive")
    return notional / (reference_price * contract_multiplier)


def l2_reference_midpoint(book: dict[str, Any]) -> dict[str, Decimal]:
    """Return the same-book best bid/ask midpoint used as the L2 cost reference."""
    levels = book.get("levels")
    if not isinstance(levels, list) or len(levels) != 2:
        raise ProviderUnavailable("TRADE_XYZ_L2_SCHEMA_INVALID")
    bids, asks = levels
    if not isinstance(bids, list) or not bids or not isinstance(asks, list) or not asks:
        raise ProviderUnavailable("ENTRY_LIQUIDITY_INSUFFICIENT")
    if not isinstance(bids[0], dict) or not isinstance(asks[0], dict):
        raise ProviderUnavailable("TRADE_XYZ_L2_LEVEL_INVALID")
    try:
        best_bid = Decimal(str(bids[0]["px"]))
        best_ask = Decimal(str(asks[0]["px"]))
    except (KeyError, ValueError) as error:
        raise ProviderUnavailable("TRADE_XYZ_L2_LEVEL_INVALID") from error
    if best_bid <= 0 or best_ask <= 0 or best_bid > best_ask:
        raise ProviderUnavailable("INVALID_QUOTE_GEOMETRY")
    return {
        "best_bid": best_bid,
        "best_ask": best_ask,
        "reference_price": (best_bid + best_ask) / Decimal("2"),
    }


def l2_execution(
    book: dict[str, Any],
    side: Literal["LONG", "SHORT"],
    quantity: Decimal,
    reference_price: Decimal,
) -> dict[str, Any]:
    """Consume asks for Long and bids for Short, including the final partial level."""
    if quantity <= 0 or reference_price <= 0:
        raise ValueError("quantity and reference price must be positive")
    levels = book.get("levels")
    if not isinstance(levels, list) or len(levels) != 2:
        raise ProviderUnavailable("TRADE_XYZ_L2_SCHEMA_INVALID")
    selected = levels[1] if side == "LONG" else levels[0]
    if not isinstance(selected, list):
        raise ProviderUnavailable("TRADE_XYZ_L2_SCHEMA_INVALID")
    remaining = quantity
    filled = Decimal("0")
    total = Decimal("0")
    consumed: list[dict[str, str]] = []
    for level in selected:
        if not isinstance(level, dict):
            raise ProviderUnavailable("TRADE_XYZ_L2_LEVEL_INVALID")
        try:
            price = Decimal(str(level["px"]))
            available = Decimal(str(level["sz"]))
        except (KeyError, ValueError) as error:
            raise ProviderUnavailable("TRADE_XYZ_L2_LEVEL_INVALID") from error
        if price <= 0 or available <= 0:
            raise ProviderUnavailable("TRADE_XYZ_L2_LEVEL_INVALID")
        take = min(remaining, available)
        total += take * price
        filled += take
        remaining -= take
        consumed.append({"price": str(price), "quantity": str(take)})
        if remaining == 0:
            break
    if remaining > 0:
        raise ProviderUnavailable("ENTRY_LIQUIDITY_INSUFFICIENT")
    vwap = total / filled
    execution_cost = (
        (vwap - reference_price) * quantity
        if side == "LONG"
        else (reference_price - vwap) * quantity
    )
    if execution_cost < 0:
        raise ProviderUnavailable("INVALID_QUOTE_GEOMETRY")
    return {
        "quantity": quantity,
        "filled_notional": total,
        "vwap": vwap,
        "execution_cost_usd": execution_cost,
        "consumed_levels": consumed,
    }


def funding_cost(
    side: Literal["LONG", "SHORT"], quantity: Decimal, price: Decimal, rate: Decimal
) -> Decimal:
    signed = quantity * price * rate
    return signed if side == "LONG" else -signed


def directional_funding_cashflow(
    quantity: Decimal,
    price: Decimal,
    directional_rate: Decimal,
    sign_convention: Literal["positive_is_cost", "positive_is_cashflow"],
) -> dict[str, Decimal]:
    """Normalize an already-directional rate without applying another side inversion."""
    amount = quantity * price * directional_rate
    cashflow = -amount if sign_convention == "positive_is_cost" else amount
    return {"cashflow_usd": cashflow, "cost_usd": -cashflow}


def variational_swap_funding_cashflow(
    notional_usd: Decimal, signed_annual_rate: Decimal
) -> dict[str, Decimal]:
    """ACT/360 Swap financing. API sign is the position holder's cashflow direction."""
    cashflow = notional_usd * signed_annual_rate / Decimal("360")
    return {"cashflow_usd": cashflow, "cost_usd": -cashflow}


def variational_swap_points_cashflow(
    position_quantity: Decimal, directional_points: Decimal
) -> dict[str, Decimal]:
    """Point settlement. The API sign is the position holder's cashflow direction."""
    cashflow = position_quantity * directional_points
    return {"cashflow_usd": cashflow, "cost_usd": -cashflow}


def variational_bilateral_quote_analysis(
    long_cashflow_value: Decimal,
    short_cashflow_value: Decimal,
    basis: str,
) -> dict[str, str]:
    """Decompose a two-sided Swap quote without treating the result as an official fee.

    Variational's directional source values use the position holder's cashflow sign.
    The decomposition rewrites them into a cost quote, then separates the observed
    two-sided midpoint carry from the half-spread. It is descriptive mathematics;
    it does not prove the official benchmark or LP fee component.
    """
    normalized_basis = basis.casefold()
    if normalized_basis not in {"rates", "points"}:
        raise ValueError("unsupported Variational funding basis")

    long_cost_quote = -long_cashflow_value
    short_cost_quote = -short_cashflow_value
    reference_carry = (long_cost_quote - short_cost_quote) / Decimal("2")
    half_spread = (long_cost_quote + short_cost_quote) / Decimal("2")

    def direction(value: Decimal) -> str:
        if value > 0:
            return "RECEIVE"
        if value < 0:
            return "PAY"
        return "BALANCED"

    return {
        "basis": normalized_basis.upper(),
        "unit": "SIGNED_ANNUAL_DECIMAL" if normalized_basis == "rates" else "PRICE_POINTS",
        "long_signed_cashflow_value": str(long_cashflow_value),
        "short_signed_cashflow_value": str(short_cashflow_value),
        "long_cashflow_direction": direction(long_cashflow_value),
        "short_cashflow_direction": direction(short_cashflow_value),
        "long_cost_quote_value": str(long_cost_quote),
        "short_cost_quote_value": str(short_cost_quote),
        "derived_reference_carry_value": str(reference_carry),
        "derived_half_spread_value": str(half_spread),
        "derived_round_trip_spread_value": str(half_spread * Decimal("2")),
        "derivation_status": "DERIVED_NOT_OFFICIAL_FEE",
        "calculation_version": "variational-bilateral-decomposition-v1",
    }


def unrealized_pnl_from_reference(
    side: Literal["LONG", "SHORT"],
    quantity: Decimal,
    entry_reference_price: Decimal,
    current_mark: Decimal,
) -> Decimal:
    direction = Decimal("1") if side == "LONG" else Decimal("-1")
    return direction * quantity * (current_mark - entry_reference_price)


def simulated_equity(
    initial_cash: Decimal,
    unrealized_pnl: Decimal,
    entry_slippage: Decimal,
    trading_fees: Decimal,
    signed_funding_cost: Decimal,
) -> Decimal:
    return initial_cash + unrealized_pnl - entry_slippage - trading_fees - signed_funding_cost


@dataclass(frozen=True)
class StabilityMetrics:
    sample_size: int
    slope_per_day: float | None
    r_squared: float | None
    normalized_rmse: float | None
    standard_deviation: float | None
    mad: float | None
    percentile_05: float | None
    percentile_95: float | None
    max_period_change: float | None
    conclusion_allowed: bool


def stability_metrics(values: list[Decimal]) -> StabilityMetrics:
    n = len(values)
    if n < 2:
        return StabilityMetrics(n, None, None, None, None, None, None, None, None, False)
    ys = [float(value) for value in values]
    xs = list(range(n))
    x_mean, y_mean = sum(xs) / n, sum(ys) / n
    denominator = sum((x - x_mean) ** 2 for x in xs)
    slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys, strict=True)) / denominator
    intercept = y_mean - slope * x_mean
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys, strict=True)]
    ss_res = sum(value * value for value in residuals)
    ss_tot = sum((y - y_mean) ** 2 for y in ys)
    std = math.sqrt(ss_tot / n)
    ordered = sorted(ys)
    median = ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2
    deviations = sorted(abs(y - median) for y in ys)
    mad = deviations[n // 2] if n % 2 else (deviations[n // 2 - 1] + deviations[n // 2]) / 2

    def percentile(p: float) -> float:
        return ordered[round((n - 1) * p)]

    scale = max(ordered) - min(ordered)
    return StabilityMetrics(
        n,
        slope,
        1 - ss_res / ss_tot if ss_tot else 1.0,
        math.sqrt(ss_res / n) / scale if scale else 0.0,
        std,
        mad,
        percentile(0.05),
        percentile(0.95),
        max(abs(ys[index] - ys[index - 1]) for index in range(1, n)),
        n >= 30,
    )


CSV_FIELDS = [
    "event_id",
    "experiment_id",
    "leg_id",
    "venue",
    "side",
    "event_type",
    "source_event_identity",
    "event_timestamp_utc",
    "period_start_utc",
    "period_end_utc",
    "raw_rate",
    "period_seconds",
    "position_quantity",
    "reference_price",
    "notional_usd",
    "signed_cashflow_usd",
    "cost_usd",
    "calculation_version",
    "raw_response_id",
    "supersedes_event_id",
    "superseded_by_event_id",
    "is_effective",
    "evidence_status",
    "execution_price",
    "cost_bp",
    "methodology_status",
    "metric_semantics",
]

CSV_TEXT_FIELDS = {
    "event_id",
    "experiment_id",
    "leg_id",
    "venue",
    "side",
    "event_type",
    "source_event_identity",
    "calculation_version",
    "raw_response_id",
    "supersedes_event_id",
    "superseded_by_event_id",
    "is_effective",
    "evidence_status",
    "methodology_status",
    "metric_semantics",
}


def cost_events_csv(events: list[dict[str, Any]]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer, fieldnames=CSV_FIELDS, extrasaction="ignore", lineterminator="\n"
    )
    writer.writeheader()
    for event in events:
        safe = {}
        for field in CSV_FIELDS:
            value = event.get(field, "")
            text = "" if value is None else str(value)
            safe[field] = (
                "'" + text
                if field in CSV_TEXT_FIELDS and text.startswith(("=", "+", "-", "@"))
                else text
            )
        writer.writerow(safe)
    return buffer.getvalue()


def waiting_experiments() -> list[dict[str, Any]]:
    result = []
    for ticker, xyz in TRADE_XYZ_MAPPINGS.items():
        experiment_id = f"long-hold-{ticker.lower()}"
        legs = []
        for venue in ("Variational", "TradeXYZ"):
            for side in ("LONG", "SHORT"):
                legs.append(
                    {
                        "id": f"{experiment_id}-{venue.lower()}-{side.lower()}",
                        "venue": venue,
                        "market": ticker if venue == "Variational" else f"xyz:{xyz}",
                        "side": side,
                        "status": "WAITING",
                        "opened_at": None,
                        "initial_cash_usd": str(INITIAL_CASH),
                        "initial_margin_usd": str(INITIAL_MARGIN),
                        "target_notional_usd": str(TARGET_NOTIONAL),
                        "actual_leverage": str(ACTUAL_LEVERAGE),
                        "configured_leverage_limit": str(CONFIGURED_LEVERAGE_LIMIT),
                        "position_quantity": None,
                        "entry_mark": None,
                        "entry_vwap": None,
                        "entry_slippage_usd": None,
                        "trading_fee_usd": None,
                        "funding_rate": None,
                        "funding_period": None,
                        "cumulative_funding_cost_usd": None,
                        "cumulative_entry_slippage_usd": None,
                        "cumulative_trading_fee_usd": None,
                        "cumulative_execution_cost_usd": None,
                        "total_cost_usd": None,
                        "simulated_equity_usd": None,
                        "evidence_status": "NOT_TESTED",
                    }
                )
        result.append(
            {
                "id": experiment_id,
                "asset": ticker,
                "tradexyz_market": f"xyz:{xyz}",
                "type": "LONG_HOLD_SWAP_EXPERIMENT",
                "status": "WAITING_VARIATIONAL_RATE_SOURCE",
                "opened_at": None,
                "experiment_na_reason": "VARIATIONAL_FUNDING_ENDPOINT_HTTP_403",
                "calculation_version": EXPERIMENT_VERSION,
                "data_confidence": "UNVERIFIED",
                "notice": "模拟实验、未发生真实交易",
                "legs": legs,
                "sample_size": 0,
                "conclusion_allowed": False,
            }
        )
    return result
