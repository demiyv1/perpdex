"""Read-only Assistance Fund adapter. Coverage is API coverage, not a chain audit."""

import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from typing import Any, Literal

import httpx

from .buybacks import BuybackEvent

ASSISTANCE_FUND = "0xfefefefefefefefefefefefefefefefefefefefe"
FEES_SOURCE = "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees"
API_SOURCE = "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint"
INFO_URL = "https://api.hyperliquid.xyz/info"
HYPE_ID = "0x0d01dc56dcaaca66ad901c959b4011ec"
USDC_ID = "0x6d1e7cde53ba9467b783cb7c530ce054"
METHOD = "hyperliquid-af-fills-v1"


@dataclass
class BuybackCapture:
    day: date
    events: list[BuybackEvent]
    raw_fills: list[dict[str, Any]]
    coverage: Literal["COMPLETE", "PARTIAL", "UNKNOWN"]
    source_evidence: dict[str, Any]
    warnings: list[str]


class HyperliquidBuybackProvider:
    def __init__(
        self,
        client: httpx.Client,
        *,
        info_url: str = INFO_URL,
        max_requests: int = 40,
        page_limit: int = 2000,
    ):
        self.client = client
        self.info_url = info_url.rstrip("/")
        if not self.info_url.startswith("https://"):
            raise ValueError("Hyperliquid info URL must use HTTPS")
        self.max_requests = max_requests
        self.page_limit = page_limit
        self.requests = 0

    def _post(self, payload: dict[str, Any]) -> Any:
        for attempt in range(3):
            if self.requests >= self.max_requests:
                raise ValueError("buyback request budget exhausted")
            self.requests += 1
            response = self.client.post(self.info_url, json=payload)
            if response.status_code in (429, 502, 503, 504) and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            response.raise_for_status()
            return response.json()
        raise RuntimeError("unreachable retry state")

    def _fills(self, start: int, end: int) -> list[dict[str, Any]]:
        data = self._post({
            "type": "userFillsByTime", "user": ASSISTANCE_FUND,
            "startTime": start, "endTime": end, "aggregateByTime": False,
        })
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            raise ValueError("unexpected fills response")
        for row in data:
            if type(row.get("time")) is not int or not start <= row["time"] <= end:
                raise ValueError("fill outside requested interval")
        return data

    def _window(self, start: int, end: int) -> list[dict[str, Any]]:
        rows = self._fills(start, end)
        if len(rows) < self.page_limit:
            return rows
        if start == end:
            raise ValueError("saturated millisecond: completeness cannot be established")
        # Bisect inclusive intervals instead of skipping fills sharing the last timestamp.
        middle = (start + end) // 2
        return self._window(start, middle) + self._window(middle + 1, end)

    def capture(self, day: date, *, now: datetime | None = None) -> BuybackCapture:
        now = now or datetime.now(UTC)
        if now.tzinfo is None:
            raise ValueError("now must include a timezone")
        start_at = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
        end_at = start_at + timedelta(days=1)
        if end_at + timedelta(minutes=5) > now:
            raise ValueError("only closed UTC days after a five-minute settlement grace are accepted")
        self.requests = 0
        metadata = self._post({"type": "spotMeta"})
        tokens = {row["index"]: row for row in metadata["tokens"]}
        pairs = [
            pair for pair in metadata["universe"]
            if len(pair["tokens"]) == 2
            and tokens[pair["tokens"][0]]["tokenId"] == HYPE_ID
            and tokens[pair["tokens"][1]]["tokenId"] == USDC_ID
        ]
        if len(pairs) != 1:
            raise ValueError("HYPE/USDC token identity mapping is ambiguous or missing")
        pair = pairs[0]
        start, end = int(start_at.timestamp() * 1000), int(end_at.timestamp() * 1000) - 1
        rows = self._window(start, end)
        # Check after pagination: the retained history must still extend before the day.
        # No preceding fill means even an empty result cannot establish a zero day.
        anchor = self._fills(0, start - 1)
        warnings = [] if anchor else ["RECENT_10000_FILL_WINDOW_NOT_PROVEN"]
        unique: dict[str, dict[str, Any]] = {}
        for row in rows:
            if type(row.get("tid")) is not int or row["tid"] < 0:
                raise ValueError("missing stable trade ID")
            identity = str(row["tid"])
            if identity in unique and unique[identity] != row:
                raise ValueError("conflicting fill versions in one response window")
            unique[identity] = row
        accepted_raw: list[dict[str, Any]] = []
        events: list[BuybackEvent] = []
        for row in sorted(unique.values(), key=lambda item: (item["time"], item["tid"])):
            if row.get("coin") != pair["name"]:
                warnings.append("UNSUPPORTED_ASSISTANCE_FUND_MARKET")
                continue
            if row.get("side") == "A":
                warnings.append("ASSISTANCE_FUND_SELL_OBSERVED")
                continue
            if row.get("side") != "B" or row.get("dir") != "Buy":
                raise ValueError("unexpected purchase direction")
            quantity, price, fee = (Decimal(str(row[field])) for field in ("sz", "px", "fee"))
            if not all(value.is_finite() for value in (quantity, price, fee)) or price <= 0:
                raise ValueError("invalid fill amount")
            if row.get("feeToken") not in ("HYPE", "USDC"):
                raise ValueError("unmapped fee asset")
            with localcontext() as context:
                context.prec = 160
                payment = quantity * price
            events.append(BuybackEvent(
                platform="hyperliquid", network="hypercore",
                # tid remains stable even when the provider reports an all-zero hash.
                transaction_id=f"{ASSISTANCE_FUND}:{row['tid']}", execution_index=str(row["tid"]),
                event_type="PURCHASE", occurred_at=datetime.fromtimestamp(row["time"] / 1000, UTC),
                token_id=f"hypercore:{HYPE_ID}", quantity=quantity,
                payment_asset_id=f"hypercore:{USDC_ID}", payment_quantity=payment,
                evidence_uri=self.info_url, attribution_evidence=FEES_SOURCE,
                methodology_version=METHOD, finalized=True,
            ))
            accepted_raw.append(row)
        return BuybackCapture(
            day=day, events=events, raw_fills=accepted_raw,
            coverage="COMPLETE" if not warnings else "PARTIAL" if rows else "UNKNOWN",
            warnings=sorted(set(warnings)),
            source_evidence={
                "endpoint": self.info_url, "account": ASSISTANCE_FUND,
                "request": {"type": "userFillsByTime", "user": ASSISTANCE_FUND,
                            "startTime": start, "endTime": end, "aggregateByTime": False},
                "pair": pair, "tokens": [tokens[index] for index in pair["tokens"]],
                "preceding_fill": max(anchor, key=lambda row: row["time"]) if anchor else None,
                "source_row_count": len(unique), "requests": self.requests,
                "attribution_source": FEES_SOURCE, "api_documentation": API_SOURCE,
                "confirmation_basis": "OFFICIAL_API_CLOSED_DAY_NOT_INDEPENDENT_BLOCK_VERIFICATION",
                "payment_basis": "GROSS_PRICE_TIMES_SIZE_EXCLUDES_FEES",
                "usd_valuation": "UNAVAILABLE_NO_ASSUMED_USDC_PARITY",
                "methodology_version": METHOD,
            },
        )
