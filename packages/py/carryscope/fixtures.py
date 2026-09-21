from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

AS_OF = datetime(2026, 9, 12, 0, 15, tzinfo=UTC)


def meta(sample_size: int | None = None) -> dict[str, Any]:
    return {
        "as_of": AS_OF.isoformat().replace("+00:00", "Z"),
        "source_timestamp": "fixture://2026-09-12T00:15:00Z",
        "retrieved_at": AS_OF.isoformat().replace("+00:00", "Z"),
        "calculation_version": "fixture-v1",
        "data_confidence": "UNVERIFIED",
        "validation_status": "NOT_TESTED",
        "sample_size": sample_size,
        "na_reason": "FIXTURE_ONLY_NO_LIVE_VALIDATION",
        "data_mode": "fixture",
        "notice": "演示数据，非真实市场状态或研究结论",
    }


ASSETS: list[dict[str, Any]] = [
    {
        "id": "asset-brent",
        "name": "Brent Crude Oil",
        "symbol": "BRENTOIL",
        "asset_class": "Commodity",
        "mapping_status": "PROBABLE_MATCH",
        "confidence": "0.82",
    },
    {
        "id": "asset-gold",
        "name": "Gold",
        "symbol": "GOLD",
        "asset_class": "Commodity",
        "mapping_status": "NEEDS_REVIEW",
        "confidence": "0.64",
    },
    {
        "id": "asset-nvda",
        "name": "NVIDIA",
        "symbol": "NVDA",
        "asset_class": "Equity",
        "mapping_status": "AUTO_VERIFIED",
        "confidence": "0.97",
    },
]

MARKETS: list[dict[str, Any]] = [
    {
        "id": "var-brent",
        "asset_id": "asset-brent",
        "platform": "Variational",
        "source_market_id": "fixture-var-1",
        "name": "Swap on Brent Crude Oil",
        "symbol": "UKOILP",
        "mark": "100.1585",
        "long_oi": "2410000",
        "short_oi": "2290000",
        "gross_oi": "4700000",
        "natural_netting_ratio": "0.9745",
        "status": "FIXTURE",
        "freshness": "NOT_TESTED",
    },
    {
        "id": "xyz-brent",
        "asset_id": "asset-brent",
        "platform": "TradeXYZ",
        "source_market_id": "fixture-xyz-1",
        "name": "Brent fixture market",
        "symbol": "xyz:BRENTOIL",
        "mark": "100.1700",
        "open_interest": "3950000",
        "status": "FIXTURE",
        "freshness": "NOT_TESTED",
    },
    {
        "id": "var-gold",
        "asset_id": "asset-gold",
        "platform": "Variational",
        "source_market_id": "fixture-var-2",
        "name": "Swap on Gold",
        "symbol": "GOLDP",
        "mark": "2518.40",
        "long_oi": "1590000",
        "short_oi": "1720000",
        "gross_oi": "3310000",
        "natural_netting_ratio": "0.9607",
        "status": "FIXTURE",
        "freshness": "NOT_TESTED",
    },
    {
        "id": "xyz-gold",
        "asset_id": "asset-gold",
        "platform": "TradeXYZ",
        "source_market_id": "fixture-xyz-2",
        "name": "Gold fixture market",
        "symbol": "xyz:GOLD",
        "mark": "2519.10",
        "open_interest": "2710000",
        "status": "FIXTURE",
        "freshness": "NOT_TESTED",
    },
    {
        "id": "var-nvda",
        "asset_id": "asset-nvda",
        "platform": "Variational",
        "source_market_id": "fixture-var-3",
        "name": "Swap on NVIDIA",
        "symbol": "NVDAP",
        "mark": "178.60",
        "long_oi": "1870000",
        "short_oi": "1520000",
        "gross_oi": "3390000",
        "natural_netting_ratio": "0.8968",
        "status": "FIXTURE",
        "freshness": "NOT_TESTED",
    },
    {
        "id": "xyz-nvda",
        "asset_id": "asset-nvda",
        "platform": "TradeXYZ",
        "source_market_id": "fixture-xyz-3",
        "name": "NVIDIA fixture market",
        "symbol": "xyz:NVDA",
        "mark": "178.64",
        "open_interest": "3290000",
        "status": "FIXTURE",
        "freshness": "NOT_TESTED",
    },
]

OBSERVATIONS: list[dict[str, Any]] = [
    {
        "market_id": "var-brent",
        "timestamp": f"2026-09-{day:02d}T00:02:00Z",
        "metric": "natural_netting_ratio",
        "value": str(value),
        "confidence": "UNVERIFIED",
    }
    for day, value in enumerate([0.91, 0.925, 0.919, 0.944, 0.936, 0.962, 0.951], start=6)
]

LISTINGS: list[dict[str, Any]] = [
    {
        "id": "listing-1",
        "asset": "BRENTOIL",
        "event": "DISCOVERED",
        "detected_at": "2026-09-10T15:05:00Z",
        "tradable_at": "2026-09-10T15:12:00Z",
        "mapping_status": "PROBABLE_MATCH",
        "validation_status": "NOT_TESTED",
    },
    {
        "id": "listing-2",
        "asset": "NVDA",
        "event": "SCHEMA_CHANGE",
        "detected_at": "2026-09-11T08:05:00Z",
        "tradable_at": None,
        "mapping_status": "AUTO_VERIFIED",
        "validation_status": "PAUSED",
    },
    {
        "id": "listing-3",
        "asset": "GOLD",
        "event": "DELISTED",
        "detected_at": "2026-09-11T19:05:00Z",
        "tradable_at": None,
        "mapping_status": "NEEDS_REVIEW",
        "validation_status": "NOT_TESTED",
    },
]

COHORTS: list[dict[str, Any]] = [
    {
        "id": f"rolling-{index}",
        "asset": ["BRENTOIL", "GOLD", "NVDA"][index % 3],
        "cohort_type": "ROLLING_30D",
        "run_class": "TEST",
        "start": f"2026-09-{index + 1:02d}T00:05:00Z",
        "days_elapsed": index + 1,
        "status": "ACTIVE" if index < 5 else "INCOMPLETE",
        "eligibility": False,
        "ineligibility_reasons": ["FIXTURE_DATA", "FUNDING_SCHEMA_UNVERIFIED"],
        "confidence": "UNVERIFIED",
        "legs": {
            "VAR_LONG": "PAUSED",
            "VAR_SHORT": "PAUSED",
            "XYZ_LONG": "ACTIVE",
            "XYZ_SHORT": "ACTIVE",
        },
    }
    for index in range(8)
] + [
    {
        "id": "listing-brent",
        "asset": "BRENTOIL",
        "cohort_type": "LISTING_COHORT",
        "run_class": "TEST",
        "start": "2026-09-10T15:12:00Z",
        "days_elapsed": 2,
        "status": "PAUSED",
        "eligibility": False,
        "ineligibility_reasons": ["MAPPING_UNVERIFIED", "FUNDING_SCHEMA_UNVERIFIED"],
        "confidence": "UNVERIFIED",
        "legs": {
            "VAR_LONG": "PAUSED",
            "VAR_SHORT": "PAUSED",
            "XYZ_LONG": "ACTIVE",
            "XYZ_SHORT": "ACTIVE",
        },
    },
]

EVIDENCE: dict[str, list[dict[str, Any]]] = {
    "listing-brent": [
        {
            "kind": "ENTRY",
            "platform": "Variational",
            "source": "fixture://variational/metadata-stats",
            "payload_hash": "fixture:3b9f",
            "source_timestamp": "2026-09-10T15:12:00Z",
            "quantity": "998.417",
            "notional_usd": "100000",
            "validation_status": "NOT_TESTED",
        },
        {
            "kind": "ENTRY_L2",
            "platform": "TradeXYZ",
            "source": "fixture://hyperliquid/l2Book",
            "payload_hash": "fixture:8c21",
            "source_timestamp": "2026-09-10T15:12:05Z",
            "quantity": "998.201",
            "notional_usd": "100000",
            "validation_status": "NOT_TESTED",
        },
        {
            "kind": "FUNDING",
            "platform": "Variational",
            "source": "fixture://variational/funding",
            "payload_hash": "fixture:ambiguous",
            "direction_model": "SINGLE_RATE_AMBIGUOUS",
            "cash_cost_usd": None,
            "na_reason": "FUNDING_SCHEMA_UNVERIFIED",
            "validation_status": "PAUSED",
        },
    ]
}


def clone[T](value: T) -> T:
    return deepcopy(value)
