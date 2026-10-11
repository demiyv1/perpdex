import base64
import binascii
import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, cast

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.exc import SQLAlchemyError

from .buyback_store import BuybackReader
from .config import get_settings
from .fixtures import meta as fixture_meta
from .formulas import netting_metrics
from .long_hold import EXPERIMENT_VERSION, TRADE_XYZ_MAPPINGS, cost_events_csv
from .market_data import (
    INDICATIVE_EXECUTION_CALCULATION_VERSION,
    LONG_HOLD_ENTRY_COST_CALCULATION_VERSION,
    assets_from_snapshot,
    indicative_execution_metrics_100k,
    indicative_execution_na_reason_100k,
    markets_from_snapshot,
    snapshot_meta,
)
from .olp_monitor import CALCULATION_VERSION as OLP_CALCULATION_VERSION
from .olp_monitor import OLPReader
from .providers import ProviderSnapshot, ProviderUnavailable, VariationalPublicProvider
from .repository import DatabaseRepository, paginate, repository_for
from .security import redact
from .trading_hours import SWAP_SCHEDULES, swap_schedule_coverage
from .variational_snapshot import read_variational_market_snapshot

settings = get_settings()
repository = repository_for(settings)
# Test-only injection seam. Production API reads the canonical PostgreSQL snapshot and
# never contacts Variational directly.
live_market_provider: VariationalPublicProvider | None = None
app = FastAPI(
    title="perpdex.io Public Read-Only API",
    version="0.1.0",
    description=(
        "Public read-only API for perpetual DEX market data, research, value capture "
        "and independent on-chain verification."
    ),
)


def _olp_reader() -> OLPReader | None:
    return (
        OLPReader(
            repository.engine,
            settings.olp_backfill_start_block,
            settings.olp_data_scope,
            settings.olp_core_event_public_rows,
            settings.olp_external_flow_retention_rows,
        )
        if isinstance(repository, DatabaseRepository)
        else None
    )


def _persisted_olp_vault_snapshot() -> dict[str, Any] | None:
    reader = _olp_reader()
    if reader is None:
        return None
    snapshot = reader.latest_wallet_balance(settings.olp_vault_address)
    if snapshot is None:
        return None
    retrieved_at = snapshot["retrieved_at"]
    if retrieved_at.tzinfo is None:
        retrieved_at = retrieved_at.replace(tzinfo=UTC)
    age_seconds = max(0.0, (datetime.now(UTC) - retrieved_at).total_seconds())
    if age_seconds > settings.olp_vault_stale_max_seconds:
        return None
    snapshot["retrieved_at"] = retrieved_at
    snapshot["cache_status"] = (
        "FRESH" if age_seconds <= settings.olp_vault_cache_seconds else "STALE"
    )
    snapshot["stale_reason"] = (
        None if snapshot["cache_status"] == "FRESH" else "OLP_VAULT_SNAPSHOT_STALE"
    )
    return snapshot


def _olp_meta(data: Any, *, sample_size: int = 0) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    timestamp = data.get("timestamp") if isinstance(data, dict) else None
    status = data.get("publication_status") if isinstance(data, dict) else None
    return {
        "as_of": timestamp or now,
        "source_timestamp": timestamp,
        "retrieved_at": now,
        "calculation_version": OLP_CALCULATION_VERSION,
        "data_confidence": "VERIFIED" if status == "READY_FOR_TEST_PUBLICATION" else "INCOMPLETE",
        "validation_status": "PASS" if status == "READY_FOR_TEST_PUBLICATION" else "NOT_TESTED",
        "sample_size": sample_size,
        "na_reason": None
        if status == "READY_FOR_TEST_PUBLICATION"
        else "CHAIN_BACKFILL_OR_RECONCILIATION_INCOMPLETE",
        "data_mode": settings.data_mode,
        "notice": "OLP Monitor is an independent verification layer, not an official Variational product.",
    }


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "HEAD", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "If-None-Match", "X-Request-ID"],
)


def api_get(path: str, **kwargs: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def decorator(function: Callable[..., Any]) -> Callable[..., Any]:
        app.get(path, **kwargs)(function)
        app.head(path, include_in_schema=False)(function)
        return function

    return decorator


def _buyback_reader() -> BuybackReader:
    if not settings.buybacks_enabled or not isinstance(repository, DatabaseRepository):
        raise HTTPException(status_code=503, detail="BUYBACKS_NOT_ENABLED")
    return BuybackReader(repository.engine)


def _buyback_meta(
    *,
    source_timestamp: str | None,
    sample_size: int,
    methodology_version: str = "daily-buyback-evidence-v1",
    na_reason: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    return {
        "as_of": source_timestamp or now,
        "source_timestamp": source_timestamp,
        "retrieved_at": now,
        "calculation_version": methodology_version,
        "methodology_version": methodology_version,
        "data_confidence": "PROVIDER_REPORTED" if sample_size else "INCOMPLETE",
        "validation_status": "PARTIAL" if sample_size else "NOT_TESTED",
        "sample_size": sample_size,
        "na_reason": na_reason if sample_size == 0 else None,
        "data_mode": settings.data_mode,
        "notice": (
            "Mixed-source value-capture series. Each platform declares whether a point is "
            "a verified execution, a partially observed ledger subtotal, or an experimental "
            "treasury-balance reference. Coverage must be evaluated per point."
        ),
    }


@api_get("/api/v1/buybacks", tags=["buybacks"])
def buyback_overview(days: int = Query(7, ge=1, le=90)) -> JSONResponse:
    data = _buyback_reader().overview(days)
    captured = [row["captured_at"] for row in data["series"] if row["captured_at"]]
    sample_size = sum(row["run_id"] is not None for row in data["series"])
    return api_response(
        data,
        meta=_buyback_meta(
            source_timestamp=max(captured) if captured else None,
            sample_size=sample_size,
            na_reason="NO_CAPTURED_DAYS",
        ),
    )


@api_get("/api/v1/value-capture", tags=["buybacks"])
def value_capture_overview() -> JSONResponse:
    from .value_capture import overview

    if not isinstance(repository, DatabaseRepository):
        raise HTTPException(status_code=503, detail="VALUE_CAPTURE_DATABASE_UNAVAILABLE")
    data = overview(repository)
    points = [point for platform in data["platforms"] for point in platform["series"]]
    captured = [point["captured_at"] for point in points if point["captured_at"]]
    sample_size = sum(
        point["capture"] is not None or point["volume"] is not None for point in points
    )
    return api_response(
        data,
        meta=_buyback_meta(
            source_timestamp=max(captured) if captured else None,
            sample_size=sample_size,
            methodology_version=data["methodology_version"],
            na_reason="NO_VALUE_CAPTURE_OBSERVATIONS",
        ),
    )


@api_get("/api/v1/buybacks/runs/{run_id}", tags=["buybacks"])
def buyback_events(
    run_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
) -> JSONResponse:
    data = _buyback_reader().events(run_id, offset, limit)
    if data is None:
        raise HTTPException(status_code=404, detail="BUYBACK_RUN_NOT_FOUND")
    return api_response(
        data,
        meta=_buyback_meta(
            source_timestamp=data["captured_at"],
            sample_size=data["total"],
            na_reason="CAPTURE_HAS_NO_EXECUTIONS",
        ),
    )


@api_get("/api/v1/buybacks/evidence/{event_id}", tags=["buybacks"])
def buyback_evidence(event_id: str) -> JSONResponse:
    data = _buyback_reader().evidence(event_id)
    if data is None:
        raise HTTPException(status_code=404, detail="BUYBACK_EVIDENCE_NOT_FOUND")
    return api_response(
        data,
        meta=_buyback_meta(source_timestamp=data["recorded_at"], sample_size=1),
    )


def response_meta(sample_size: int | None = None) -> dict[str, Any]:
    if settings.data_mode == "fixture":
        return fixture_meta(sample_size)
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    return {
        "as_of": now,
        "source_timestamp": None,
        "retrieved_at": now,
        "calculation_version": None,
        "data_confidence": "UNVERIFIED",
        "validation_status": "NOT_TESTED",
        "sample_size": sample_size,
        "na_reason": "LIVE_VALIDATION_EVIDENCE_INCOMPLETE",
        "data_mode": "live",
        "notice": "实时数据链路尚未形成完整生产验证证据",
    }


def api_response(
    data: Any,
    sample_size: int | None = None,
    cache_seconds: int = 60,
    meta: dict[str, Any] | None = None,
) -> JSONResponse:
    payload = jsonable_encoder({"data": data, "meta": meta or response_meta(sample_size)})
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    etag = '"' + hashlib.sha256(canonical.encode()).hexdigest() + '"'
    return JSONResponse(
        payload,
        headers={
            "Cache-Control": f"public, max-age={cache_seconds}, stale-while-revalidate=30",
            "ETag": etag,
            "X-Data-Mode": settings.data_mode,
        },
    )


@app.middleware("http")
async def readonly_and_request_id(request: Request, call_next: Callable[..., Any]) -> Response:
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        return JSONResponse(
            status_code=405,
            content={
                "error": {
                    "code": "READ_ONLY_API",
                    "message": "公开 API 仅允许读取",
                    "reason": "METHOD_NOT_ALLOWED",
                    "retryable": False,
                    "request_id": request_id,
                }
            },
            headers={"Allow": "GET, HEAD, OPTIONS", "X-Request-ID": request_id},
        )
    response = cast(Response, await call_next(request))
    if_none_match = request.headers.get("If-None-Match")
    if if_none_match and if_none_match == response.headers.get("ETag"):
        response = Response(
            status_code=304,
            headers={
                "ETag": if_none_match,
                "Cache-Control": response.headers.get("Cache-Control", "public, max-age=60"),
            },
        )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.exception_handler(HTTPException)
async def structured_http_error(request: Request, exc: HTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict) and "error" in exc.detail:
        detail = cast(dict[str, Any], exc.detail)
        error = cast(dict[str, Any], detail["error"])
        error.setdefault("request_id", request.headers.get("X-Request-ID", "unavailable"))
        return JSONResponse(status_code=exc.status_code, content=detail)
    request_id = request.headers.get("X-Request-ID", "unavailable")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": "HTTP_ERROR",
                "message": str(exc.detail),
                "reason": "REQUEST_REJECTED",
                "retryable": False,
                "request_id": request_id,
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def structured_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    request_id = request.headers.get("X-Request-ID", "unavailable")
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "请求参数不符合公开 API 约束",
                "reason": "INVALID_PARAMETER",
                "retryable": False,
                "request_id": request_id,
                "details": jsonable_encoder(exc.errors()),
            }
        },
    )


@app.exception_handler(Exception)
async def structured_internal_error(request: Request, exc: Exception) -> JSONResponse:
    request_id = request.headers.get("X-Request-ID", "unavailable")
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "服务暂时不可用",
                "reason": "UNEXPECTED_FAILURE",
                "retryable": True,
                "request_id": request_id,
            }
        },
    )


@app.options("/{path:path}", include_in_schema=False)
def options(path: str) -> Response:
    return Response(status_code=204, headers={"Allow": "GET, HEAD, OPTIONS"})


@api_get("/health/live", tags=["health"])
def health_live() -> dict[str, str]:
    return {"status": "ok"}


@api_get("/health/ready", tags=["health"])
def health_ready() -> dict[str, Any]:
    if isinstance(repository, DatabaseRepository):
        try:
            repository.ping()
        except Exception as error:
            raise HTTPException(503, "database is not ready") from error
    return {
        "status": "ready",
        "data_mode": settings.data_mode,
        "production_launch": (
            "BLOCKED" if settings.data_mode == "fixture" else "PENDING_VALIDATION"
        ),
    }


@api_get("/api/v1/summary", tags=["research"])
def summary() -> JSONResponse:
    return api_response(repository.summary(), sample_size=0)


@api_get("/api/v1/platform-stats", tags=["markets"])
def platform_stats() -> JSONResponse:
    """Return platform-wide metrics without conflating user and OLP exposure."""
    if settings.data_mode != "live":
        return api_response(
            {
                "user_open_interest_usd": None,
                "user_open_interest_basis": "SUM_LISTING_LONG_PLUS_SHORT",
                "excludes_olp_counterparty": True,
                "reported_total_open_interest_usd": None,
                "olp_counterparty_open_interest_usd": None,
                "total_volume_24h_usd": None,
                "protocol_tvl_usd": None,
                "protocol_tvl_scope": "SETTLEMENT_POOLS_ONLY",
                "olp_capacity_usd": None,
                "olp_capacity_status": "NOT_AVAILABLE",
                "olp_capacity_na_reason": "OFFICIAL_PUBLIC_API_FIELD_UNAVAILABLE",
                "olp_vault_balance_usdc": None,
                "olp_vault_balance_label": "Arbitrum OLP金库余额（不包含正在对冲部分）",
                "olp_vault_balance_scope": "ONCHAIN_WALLET_USDC_ONLY",
                "olp_vault_chain": "arbitrum",
                "olp_vault_address": settings.olp_vault_address.lower(),
                "olp_usdc_contract": settings.olp_usdc_contract.lower(),
                "olp_vault_block_number": None,
                "olp_vault_retrieved_at": None,
                "olp_vault_source": "ARBITRUM_RPC_PERSISTED_SNAPSHOT",
                "olp_vault_data_status": "NOT_TESTED",
                "olp_vault_na_reason": "FIXTURE_MODE",
            },
            sample_size=0,
        )

    snapshot = _live_snapshot()
    user_open_interest = sum(
        (
            listing.open_interest.long_open_interest + listing.open_interest.short_open_interest
            for listing in snapshot.stats.listings
        ),
        Decimal("0"),
    )
    reported_total_open_interest = snapshot.stats.open_interest
    residual_counterparty_open_interest = reported_total_open_interest - user_open_interest
    vault_snapshot = _persisted_olp_vault_snapshot()
    vault_na_reason = None if vault_snapshot is not None else "OLP_VAULT_SNAPSHOT_UNAVAILABLE"
    meta = snapshot_meta(snapshot, len(snapshot.stats.listings))
    meta.update(
        {
            "calculation_version": "variational-platform-stats-v2",
            "olp_vault_validation_status": (
                "PASS"
                if vault_snapshot is not None and vault_snapshot["cache_status"] == "FRESH"
                else "PARTIAL"
                if vault_snapshot is not None
                else "NOT_TESTED"
            ),
            "notice": (
                "用户 OI 为逐市场 Long + Short 汇总，不含 OLP 对手方一侧；"
                "TVL 为官方 Settlement Pools 口径，不含 Core OLP Vault；"
                "OLP 金库余额为指定 Arbitrum 地址的链上 USDC，"
                "不包含正在对冲部分，且不等同于完整 OLP Capacity"
            ),
        }
    )
    return api_response(
        {
            "user_open_interest_usd": str(user_open_interest),
            "user_open_interest_basis": "SUM_LISTING_LONG_PLUS_SHORT",
            "excludes_olp_counterparty": True,
            "reported_total_open_interest_usd": str(reported_total_open_interest),
            "olp_counterparty_open_interest_usd": str(
                max(residual_counterparty_open_interest, Decimal("0"))
            ),
            "total_volume_24h_usd": str(snapshot.stats.total_volume_24h),
            "protocol_tvl_usd": str(snapshot.stats.tvl),
            "protocol_tvl_scope": "SETTLEMENT_POOLS_ONLY",
            "olp_capacity_usd": None,
            "olp_capacity_status": "NOT_AVAILABLE",
            "olp_capacity_na_reason": "OFFICIAL_PUBLIC_API_FIELD_UNAVAILABLE",
            "olp_vault_balance_usdc": (
                str(vault_snapshot["balance_usdc"]) if vault_snapshot is not None else None
            ),
            "olp_vault_balance_label": "Arbitrum OLP金库余额（不包含正在对冲部分）",
            "olp_vault_balance_scope": "ONCHAIN_WALLET_USDC_ONLY",
            "olp_vault_chain": "arbitrum",
            "olp_vault_address": settings.olp_vault_address.lower(),
            "olp_usdc_contract": settings.olp_usdc_contract.lower(),
            "olp_vault_block_number": (
                vault_snapshot["block_number"] if vault_snapshot is not None else None
            ),
            "olp_vault_retrieved_at": (
                vault_snapshot["retrieved_at"].isoformat().replace("+00:00", "Z")
                if vault_snapshot is not None
                else None
            ),
            "olp_vault_source": "ARBITRUM_RPC_PERSISTED_SNAPSHOT",
            "olp_vault_data_status": (
                vault_snapshot["cache_status"] if vault_snapshot is not None else "UNAVAILABLE"
            ),
            "olp_vault_na_reason": (
                vault_snapshot["stale_reason"] if vault_snapshot is not None else vault_na_reason
            ),
        },
        sample_size=len(snapshot.stats.listings),
        meta=meta,
    )


@api_get("/api/v1/protocol-vault", tags=["research"])
def protocol_vault(days: int = Query(30, ge=1, le=365)) -> JSONResponse:
    """Return immutable daily native-USDC wallet balances for the protocol vault."""
    series = repository.protocol_vault_history(days)
    latest = series[-1] if series else None
    meta = response_meta(len(series))
    meta.update(
        {
            "as_of": latest["retrieved_at"] if latest else None,
            "source_timestamp": latest["retrieved_at"] if latest else None,
            "retrieved_at": latest["retrieved_at"] if latest else None,
            "calculation_version": "protocol-vault-balance-and-positive-change-v2",
            "validation_status": latest["data_quality"] if latest else "NOT_TESTED",
            "na_reason": None if latest else "NO_DAILY_SNAPSHOT",
        }
    )
    if settings.data_mode == "live":
        meta["notice"] = "协议金库余额是指定地址的 Arbitrum 原生 USDC 日余额，不等同于会计净收入。"
    return api_response(
        {
            "label": "协议金库余额",
            "metric_definition": "ARBITRUM_NATIVE_USDC_WALLET_BALANCE",
            "positive_change_definition": "MAX(DAILY_BALANCE_CHANGE_USDC, 0)",
            "accounting_income": False,
            "scope_notice": (
                "钱包 USDC 余额存量，不等同于会计净收入；充值、转出及资金调拨均会影响余额"
            ),
            "wallet_address": settings.protocol_vault_address.lower(),
            "token_contract": settings.olp_usdc_contract.lower(),
            "chain": "arbitrum",
            "unit": "USDC",
            "update_schedule": "00:00 UTC DAILY",
            "latest": latest,
            "series": series,
        },
        sample_size=len(series),
        cache_seconds=60,
        meta=meta,
    )


@api_get("/api/v1/platform-stats/history", tags=["markets"])
def platform_stats_history(days: int = Query(30, ge=1, le=30)) -> JSONResponse:
    """Return at most 30 immutable UTC-day user-OI and trailing-volume points."""
    series = repository.platform_metric_history(days)
    latest = series[-1] if series else None
    meta = response_meta(len(series))
    meta.update(
        {
            "as_of": latest["retrieved_at"] if latest else None,
            "source_timestamp": latest["retrieved_at"] if latest else None,
            "retrieved_at": latest["retrieved_at"] if latest else None,
            "calculation_version": "platform-metrics-daily-v1",
            "validation_status": latest["data_quality"] if latest else "NOT_TESTED",
            "na_reason": None if latest else "NO_DAILY_PLATFORM_SNAPSHOT",
        }
    )
    if settings.data_mode == "live":
        meta["notice"] = (
            "每日 00:00 UTC 固化；用户 OI 为逐市场 Long + Short 且不含 OLP 对手方，"
            "成交额为抓取时官方 trailing 24H 值"
        )
    return api_response(
        {
            "window_days": 30,
            "update_schedule": "00:00 UTC DAILY",
            "user_open_interest_basis": "SUM_LISTING_LONG_PLUS_SHORT",
            "excludes_olp_counterparty": True,
            "volume_basis": "TRAILING_24H_AT_SNAPSHOT",
            "latest": latest,
            "series": series,
        },
        sample_size=len(series),
        cache_seconds=60,
        meta=meta,
    )


@api_get("/api/v1/assets", tags=["markets"])
def assets(
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    platform: str | None = None,
    search: str | None = Query(None, max_length=100),
    asset_class: str | None = None,
    mapping_status: str | None = None,
    sort: Literal[
        "symbol", "gross_oi", "long_oi", "short_oi", "net_oi", "volume_24h", "netting"
    ] = "gross_oi",
    order: Literal["asc", "desc"] = "desc",
) -> JSONResponse:
    records, source_meta = _market_source("assets")
    if platform:
        records = [item for item in records if item.get("platform") == platform]
    records = _search(records, search)
    if asset_class:
        records = [item for item in records if item["asset_class"] == asset_class]
    if mapping_status:
        records = [item for item in records if item["mapping_status"] == mapping_status]
    records = _sort_records(records, sort, order)
    if source_meta is not None:
        source_meta["sample_size"] = len(records)
    return paginated_response(records, cursor, limit, cache_seconds=60, meta=source_meta)


def paginated_response(
    records: list[dict[str, Any]],
    cursor: str | None,
    limit: int,
    cache_seconds: int = 60,
    meta: dict[str, Any] | None = None,
) -> JSONResponse:
    try:
        page = paginate(records, cursor, min(limit, settings.max_page_size))
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    return api_response(
        page,
        sample_size=len(records),
        cache_seconds=cache_seconds,
        meta=meta,
    )


def _live_snapshot() -> ProviderSnapshot:
    try:
        if live_market_provider is not None:
            return live_market_provider.snapshot()
        return read_variational_market_snapshot(settings)
    except ProviderUnavailable as error:
        raise HTTPException(
            503,
            {
                "error": {
                    "code": "UPSTREAM_UNAVAILABLE",
                    "message": "Variational 公开市场数据暂时不可用",
                    "reason": "NO_FRESH_OR_STALE_SNAPSHOT",
                    "retryable": True,
                }
            },
        ) from error


def _perp_holding_rate(item: dict[str, Any]) -> dict[str, Any]:
    raw_rate = item.get("raw_funding_rate")
    period_seconds = item.get("funding_interval_seconds")
    period_label = None
    if isinstance(period_seconds, int) and period_seconds > 0:
        period_label = (
            f"{period_seconds // 3600}h interval · NOT_ANNUALIZED"
            if period_seconds % 3600 == 0
            else f"{period_seconds}s interval · NOT_ANNUALIZED"
        )
    return {
        "rate_type": "PERP_FUNDING",
        "raw_rate": raw_rate,
        "long_rate": None,
        "short_rate": None,
        "long_rate_direction": "UNKNOWN",
        "short_rate_direction": "UNKNOWN",
        "rate_unit": "RAW_DECIMAL_PER_PERIOD",
        "rate_period_seconds": period_seconds,
        "rate_period_label": period_label,
        "rate_event_stage": "LIVE_RAW",
        "rate_source_timestamp": item.get("oi_updated_at") or item.get("updated_at"),
        "rate_retrieved_at": item.get("retrieved_at"),
        "rate_validation_status": "PARTIAL" if raw_rate is not None else "NOT_TESTED",
        "rate_na_reason": (
            "FUNDING_DIRECTION_UNVERIFIED" if raw_rate is not None else "RATE_UNAVAILABLE"
        ),
        "rate_source": "VARIATIONAL_METADATA_STATS",
        "rate_settlement_verified": False,
        "rate_sign_convention": "SOURCE_RAW_DIRECTION_UNVERIFIED",
    }


def _empty_swap_holding_rate(reason: str = "SWAP_FINANCING_CAPTURE_UNAVAILABLE") -> dict[str, Any]:
    return {
        "rate_type": "SWAP_FINANCING",
        "raw_rate": None,
        "long_rate": None,
        "short_rate": None,
        "long_rate_direction": "UNKNOWN",
        "short_rate_direction": "UNKNOWN",
        "rate_unit": None,
        "rate_period_seconds": None,
        "rate_period_label": None,
        "rate_event_stage": "NOT_TESTED",
        "rate_source_timestamp": None,
        "rate_retrieved_at": None,
        "rate_validation_status": "NOT_TESTED",
        "rate_na_reason": reason,
        "rate_source": "LONG_HOLD_EXPERIMENT_CAPTURE",
        "rate_settlement_verified": False,
        "rate_sign_convention": "POSITIVE_IS_COST_NEGATIVE_IS_INCOME",
    }


def _attach_holding_rates(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    swap_symbols = [
        str(item.get("symbol"))
        for item in records
        if item.get("instrument_type") == "SWAP" and item.get("symbol")
    ]
    swap_rates: dict[str, dict[str, Any]] = {}
    lookup_failed = False
    if isinstance(repository, DatabaseRepository) and swap_symbols:
        try:
            swap_rates = repository.latest_swap_holding_rates(swap_symbols)
        except SQLAlchemyError:
            lookup_failed = True
    for item in records:
        if item.get("instrument_type") == "SWAP":
            item.update(
                swap_rates.get(
                    str(item.get("symbol")),
                    _empty_swap_holding_rate(
                        "SWAP_FINANCING_LOOKUP_FAILED"
                        if lookup_failed
                        else "SWAP_FINANCING_CAPTURE_UNAVAILABLE"
                    ),
                )
            )
        else:
            item.update(_perp_holding_rate(item))
    return records


def _attach_indicative_execution_metrics(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    for item in records:
        quotes = item.get("quotes")
        quote_1k = quotes.get("size_1k") if isinstance(quotes, dict) else None
        quote_100k = quotes.get("size_100k") if isinstance(quotes, dict) else None
        quote_1k_bid = quote_1k.get("bid") if isinstance(quote_1k, dict) else None
        quote_1k_ask = quote_1k.get("ask") if isinstance(quote_1k, dict) else None
        quote_100k_bid = quote_100k.get("bid") if isinstance(quote_100k, dict) else None
        quote_100k_ask = quote_100k.get("ask") if isinstance(quote_100k, dict) else None
        quote_timestamp = item.get("quote_updated_at")
        reason = indicative_execution_na_reason_100k(
            quote_1k_bid,
            quote_1k_ask,
            quote_100k_bid,
            quote_100k_ask,
            quote_updated_at=quote_timestamp,
        )
        if item.get("instrument_type") == "SWAP" and item.get("trading_status") != "OPEN":
            reason = (
                "MARKET_CLOSED"
                if item.get("trading_status") == "CLOSED"
                else "MARKET_STATUS_UNKNOWN"
            )
        elif item.get("instrument_type") == "SWAP" and item.get("freshness") != "FRESH":
            reason = "QUOTE_STALE"
        item["indicative_execution_100k_na_reason"] = reason
        metrics = (
            indicative_execution_metrics_100k(
                quote_1k_bid,
                quote_1k_ask,
                quote_100k_bid,
                quote_100k_ask,
                quote_updated_at=quote_timestamp,
            )
            if reason is None
            else None
        )
        item["reference_price"] = metrics.get("quote_reference_mid") if metrics else None
        item["reference_price_source"] = metrics.get("reference_price_source") if metrics else None
        item["reference_timestamp"] = quote_timestamp if metrics else None
        item["indicative_execution_100k"] = metrics
    return records


def _finalize_market_records(
    records: list[dict[str, Any]], kind: Literal["assets", "markets"]
) -> list[dict[str, Any]]:
    enriched = _attach_holding_rates(records)
    return _attach_indicative_execution_metrics(enriched) if kind == "markets" else enriched


def _market_source(
    kind: Literal["assets", "markets"],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    if settings.data_mode != "live":
        records = repository.assets() if kind == "assets" else repository.markets()
        return _finalize_market_records(records, kind), None
    try:
        snapshot = _live_snapshot()
        try:
            schedules = repository.swap_schedules()
        except Exception:
            schedules = dict(SWAP_SCHEDULES)
        records = (
            assets_from_snapshot(snapshot, schedules=schedules)
            if kind == "assets"
            else markets_from_snapshot(snapshot, schedules=schedules)
        )
        return _finalize_market_records(records, kind), snapshot_meta(snapshot, len(records))
    except HTTPException as upstream_error:
        if not isinstance(repository, DatabaseRepository):
            raise
        try:
            records = repository.assets() if kind == "assets" else repository.markets()
        except Exception:
            raise upstream_error from None
        if not records:
            raise upstream_error
        retrieved_values = [
            str(item["retrieved_at"]) for item in records if item.get("retrieved_at") is not None
        ]
        fallback_meta = response_meta(len(records))
        fallback_meta.update(
            {
                "as_of": max(retrieved_values) if retrieved_values else None,
                "source_timestamp": None,
                "retrieved_at": max(retrieved_values) if retrieved_values else None,
                "calculation_version": "variational-market-v2",
                "data_confidence": "PARTIAL",
                "validation_status": "PARTIAL",
                "na_reason": "UPSTREAM_UNAVAILABLE_USING_PERSISTED_OBSERVATION",
                "cache_status": "STALE_PERSISTED",
                "notice": "Variational 上游不可用；当前展示最近一份持久化观察",
            }
        )
        return _finalize_market_records(records, kind), fallback_meta


def _search(records: list[dict[str, Any]], search: str | None) -> list[dict[str, Any]]:
    if not search:
        return records
    needle = search.casefold().strip()
    return [
        item
        for item in records
        if needle in str(item.get("symbol", "")).casefold()
        or needle in str(item.get("name", "")).casefold()
    ]


def _sort_records(
    records: list[dict[str, Any]],
    sort: str,
    order: Literal["asc", "desc"],
) -> list[dict[str, Any]]:
    key_by_sort = {
        "symbol": "symbol",
        "gross_oi": "gross_open_interest",
        "long_oi": "long_open_interest",
        "short_oi": "short_open_interest",
        "net_oi": "net_open_interest_abs",
        "volume_24h": "volume_24h",
        "netting": "natural_netting_ratio",
    }
    key = key_by_sort[sort]
    reverse = order == "desc"
    if sort == "symbol":
        return sorted(records, key=lambda item: str(item.get(key, "")).casefold(), reverse=reverse)

    def decimal_key(item: dict[str, Any]) -> Decimal:
        try:
            return Decimal(str(item.get(key) or "0"))
        except InvalidOperation:
            return Decimal("0")

    return sorted(records, key=decimal_key, reverse=reverse)


@api_get("/api/v1/assets/{asset_id}", tags=["markets"])
def asset_detail(asset_id: str) -> JSONResponse:
    records, source_meta = _market_source("assets")
    asset = next((item for item in records if item["id"] == asset_id), None)
    if asset is None:
        raise HTTPException(404, "asset not found")
    if source_meta is not None:
        source_meta["sample_size"] = 1
    return api_response(asset, sample_size=1, meta=source_meta)


@api_get("/api/v1/markets", tags=["markets"])
def markets(
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    platform: str | None = None,
    instrument_type: Literal["SWAP", "UNKNOWN"] | None = None,
    search: str | None = Query(None, max_length=100),
    status: str | None = None,
    trading_status: Literal["OPEN", "CLOSED", "UNKNOWN"] | None = None,
    sort: Literal[
        "symbol", "gross_oi", "long_oi", "short_oi", "net_oi", "volume_24h", "netting"
    ] = "gross_oi",
    order: Literal["asc", "desc"] = "desc",
) -> JSONResponse:
    records, source_meta = _market_source("markets")
    experiment_by_asset = {item["asset"]: item for item in repository.long_hold_experiments()}
    for item in records:
        if item.get("instrument_type") != "SWAP":
            item.update(
                {
                    "experiment_id": None,
                    "experiment_status": "NOT_APPLICABLE",
                    "experiment_opened_at": None,
                    "variational_leg_status": "NOT_APPLICABLE",
                    "tradexyz_leg_status": "NOT_APPLICABLE",
                    "experiment_na_reason": None,
                }
            )
            continue
        experiment = experiment_by_asset.get(str(item.get("symbol")))
        if experiment:
            item.update(
                {
                    "experiment_id": experiment["id"],
                    "experiment_status": experiment["status"],
                    "experiment_opened_at": experiment.get("opened_at"),
                    "variational_leg_status": "WAITING"
                    if not experiment.get("opened_at")
                    else "ACTIVE",
                    "tradexyz_leg_status": "WAITING"
                    if not experiment.get("opened_at")
                    else "ACTIVE",
                    "experiment_na_reason": experiment.get("experiment_na_reason"),
                }
            )
        else:
            reason = (
                "WAITING_TRADEXYZ_MAPPING"
                if str(item.get("symbol")) not in TRADE_XYZ_MAPPINGS
                else "WAITING_EXPERIMENT_DISCOVERY"
            )
            item.update(
                {
                    "experiment_id": None,
                    "experiment_status": reason,
                    "experiment_opened_at": None,
                    "variational_leg_status": "WAITING",
                    "tradexyz_leg_status": "WAITING",
                    "experiment_na_reason": reason,
                }
            )
    if platform:
        records = [item for item in records if item["platform"] == platform]
    if instrument_type:
        records = [item for item in records if item.get("instrument_type") == instrument_type]
    records = _search(records, search)
    if status:
        records = [
            item for item in records if item.get("market_status", item.get("status")) == status
        ]
    if trading_status:
        records = [item for item in records if item.get("trading_status") == trading_status]
    records = _sort_records(records, sort, order)
    if source_meta is not None:
        source_meta["sample_size"] = len(records)
    return paginated_response(records, cursor, limit, meta=source_meta)


@api_get("/api/v1/swap-costs", tags=["markets"])
def swap_costs() -> JSONResponse:
    """Return every Variational Swap needed by the 100K cost table.

    Directional execution metrics use the size_1k midpoint and size_100k bid/ask
    from one public Variational quote snapshot. The endpoint is intentionally
    unpaginated so one shared snapshot covers the full table without per-market requests.
    """

    records, source_meta = _market_source("markets")
    records = [
        item
        for item in records
        if item.get("platform") == "Variational" and item.get("instrument_type") == "SWAP"
    ]
    records = _sort_records(records, "symbol", "asc")
    if source_meta is not None:
        source_meta["sample_size"] = len(records)
        source_meta["calculation_version"] = INDICATIVE_EXECUTION_CALCULATION_VERSION
        source_meta["notice"] = (
            "Variational 全部 Swap 的 100K 多空方向预计执行成本：Long 使用 100K ASK、"
            "Short 使用 100K BID，并相对同一 quotes 快照中的 1K 双边报价中点计算；"
            "完整 100K BID/ASK 价差仅标记为往返成本；"
            "页面每 30 秒读取统一市场快照，不按资产请求上游；"
            "严格名称分类识别出的新 Swap 自动进入结果，未完成时段或报价核验时保留为 N/A"
        )
    return api_response(
        {"items": records}, sample_size=len(records), cache_seconds=30, meta=source_meta
    )


@api_get("/api/v1/experiments/long-hold", tags=["experiments"])
def long_hold_experiments(
    cursor: str | None = None, limit: int = Query(50, ge=1, le=100)
) -> JSONResponse:
    records = repository.long_hold_experiments()
    meta = response_meta(len(records))
    meta.update(
        {
            "calculation_version": EXPERIMENT_VERSION,
            "entry_cost_calculation_version": LONG_HOLD_ENTRY_COST_CALCULATION_VERSION,
            "validation": "PRESTART_CAPTURE_AND_VALIDATED_EXPERIMENT",
            "validation_status": (
                "NOT_TESTED"
                if settings.data_mode == "fixture"
                else "PARTIAL"
                if records
                else "NOT_TESTED"
            ),
            "na_reason": None if records else "NO_EXPERIMENT_CANDIDATES",
        }
    )
    return paginated_response(records, cursor, limit, cache_seconds=60, meta=meta)


@api_get("/api/v1/experiments/long-hold/health", tags=["experiments"])
def long_hold_health() -> JSONResponse:
    data = repository.long_hold_health()
    overall = data["overall"]
    meta = response_meta(data["candidate_count"])
    meta.update(
        {
            "calculation_version": EXPERIMENT_VERSION,
            "data_confidence": "PARTIAL" if overall == "PARTIAL" else overall,
            "validation_status": overall,
            "na_reason": (
                None
                if overall == "PASS"
                else ",".join(data["blocked_reasons"])
                if data["blocked_reasons"]
                else "EXPERIMENT_JOB_EVIDENCE_INCOMPLETE"
            ),
        }
    )
    return api_response(data, cache_seconds=30, meta=meta)


_VENUE_COST_FIELDS = (
    "cumulative_entry_slippage_usd",
    "cumulative_trading_fee_usd",
    "cumulative_funding_cost_usd",
    "cumulative_execution_cost_usd",
    "total_cost_usd",
)


def _venue_cost_totals(legs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for leg in legs:
        venue = str(leg.get("venue") or "").strip()
        if venue:
            grouped.setdefault(venue, []).append(leg)

    result: list[dict[str, Any]] = []
    for venue in sorted(grouped):
        venue_legs = grouped[venue]
        sides = sorted({str(leg.get("side") or "").upper() for leg in venue_legs})
        has_pair = {"LONG", "SHORT"}.issubset(sides)
        totals: dict[str, str | None] = {}
        for field in _VENUE_COST_FIELDS:
            values: list[Decimal] = []
            for leg in venue_legs:
                raw = leg.get(field)
                if raw is None:
                    values = []
                    break
                try:
                    value = Decimal(str(raw))
                except (InvalidOperation, ValueError):
                    values = []
                    break
                if not value.is_finite():
                    values = []
                    break
                values.append(value)
            totals[field] = str(sum(values, Decimal("0"))) if values and has_pair else None

        complete = has_pair and all(totals[field] is not None for field in _VENUE_COST_FIELDS)
        methodology_statuses = {
            str(leg.get("entry_data_status") or "NOT_TESTED") for leg in venue_legs
        }
        methodology_status = (
            "VALID"
            if methodology_statuses == {"VALID"}
            else "LEGACY_METHODOLOGY"
            if "LEGACY_METHODOLOGY" in methodology_statuses
            else "PARTIAL"
        )
        na_reason = (
            None
            if complete
            else "LEGACY_ENTRY_COST_NOT_COMPARABLE"
            if methodology_status == "LEGACY_METHODOLOGY"
            else "LONG_SHORT_PAIR_OR_COST_FIELD_INCOMPLETE"
        )
        result.append(
            {
                "venue": venue,
                "leg_count": len(venue_legs),
                "sides": sides,
                **totals,
                "completeness": "PASS" if complete else "PARTIAL",
                "na_reason": na_reason,
                "calculation_version": "long-hold-venue-cost-total-v1",
                "entry_methodology_status": methodology_status,
            }
        )
    return result


@api_get("/api/v1/experiments/long-hold/{experiment_id}", tags=["experiments"])
def long_hold_experiment(
    experiment_id: str, include_series: bool = Query(True)
) -> JSONResponse:
    record = repository.long_hold_experiment(experiment_id, include_series=include_series)
    if record is None:
        raise HTTPException(404, "long-hold experiment not found")
    record["venue_cost_totals"] = _venue_cost_totals(record.get("legs") or [])
    return api_response(record, sample_size=1)


@api_get("/api/v1/experiments/long-hold/{experiment_id}/positions", tags=["experiments"])
def long_hold_positions(experiment_id: str) -> JSONResponse:
    if repository.long_hold_experiment(experiment_id) is None:
        raise HTTPException(404, "long-hold experiment not found")
    records = repository.long_hold_positions(experiment_id)
    return api_response(records, sample_size=len(records))


@api_get("/api/v1/experiments/long-hold/{experiment_id}/series", tags=["experiments"])
def long_hold_series(
    experiment_id: str, compact: bool = Query(False)
) -> JSONResponse:
    if repository.long_hold_experiment(experiment_id, include_series=False) is None:
        raise HTTPException(404, "long-hold experiment not found")
    records = repository.long_hold_series(experiment_id, compact=compact)
    return api_response(records, sample_size=len(records), cache_seconds=60)


@api_get("/api/v1/experiments/long-hold/{experiment_id}/cost-events", tags=["experiments"])
def long_hold_cost_events(
    experiment_id: str, cursor: str | None = None, limit: int = Query(100, ge=1, le=100)
) -> JSONResponse:
    if repository.long_hold_experiment(experiment_id) is None:
        raise HTTPException(404, "long-hold experiment not found")
    return paginated_response(
        repository.long_hold_cost_events(experiment_id), cursor, limit, cache_seconds=60
    )


@api_get(
    "/api/v1/experiments/long-hold/{experiment_id}/cost-events.csv",
    tags=["experiments"],
    response_class=PlainTextResponse,
)
def long_hold_cost_events_download(experiment_id: str) -> PlainTextResponse:
    if repository.long_hold_experiment(experiment_id) is None:
        raise HTTPException(404, "long-hold experiment not found")
    content = cost_events_csv(repository.long_hold_cost_events(experiment_id))
    return PlainTextResponse(
        content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="perpdex-{experiment_id}-cost-events.csv"',
            "Cache-Control": "public, max-age=60",
        },
    )


@api_get("/api/v1/observations", tags=["research"])
def observations(
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    market_id: str | None = None,
    metric: str | None = None,
) -> JSONResponse:
    records = repository.observations()
    if market_id:
        records = [item for item in records if item["market_id"] == market_id]
    if metric:
        records = [item for item in records if item["metric"] == metric]
    return paginated_response(records, cursor, limit)


def _listing_market_scope(
    records: list[dict[str, Any]],
    *,
    current_market_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Separate the current market set from the append-only discovery ledger."""
    current_status_by_market: dict[str, str] = {}
    for item in records:
        market_id = item.get("market_id")
        if not market_id:
            continue
        current_status_by_market[str(market_id)] = str(item.get("market_status") or "UNKNOWN")

    status_counts: dict[str, int] = {}
    for status in current_status_by_market.values():
        status_counts[status] = status_counts.get(status, 0) + 1

    historical_market_ids = set(current_status_by_market)
    if current_market_ids is None:
        current_market_ids = {
            market_id
            for market_id, status in current_status_by_market.items()
            if status == "OBSERVED"
        }
    # A brand-new market can appear in the canonical minute snapshot just before
    # the five-minute discovery job writes its first event. It is already observed,
    # so include it in the historical universe without inventing a listing event.
    historical_market_ids.update(current_market_ids)
    historical_market_count = len(historical_market_ids)
    current_market_count = len(current_market_ids)
    return {
        "current_market_count": current_market_count,
        "historical_market_count": historical_market_count,
        "current_not_observed_market_count": len(historical_market_ids - current_market_ids),
        "market_status_counts": status_counts,
    }


def _listing_market_milestones(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse the append-only event ledger into one milestone row per market."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in records:
        market_id = str(item.get("market_id") or item.get("id") or "")
        if not market_id:
            continue
        grouped.setdefault(market_id, []).append(item)

    milestones: list[dict[str, Any]] = []
    for market_id, events in grouped.items():
        # Repository rows are newest first. Keep that order so the aggregated
        # market list is still driven by the latest verifiable milestone.
        latest = events[0]
        initial_events = [
            item
            for item in events
            if item.get("event") in {"BASELINE_OBSERVED", "FIRST_SEEN_BY_CARRYSCOPE"}
        ]
        initial = min(
            initial_events,
            key=lambda item: str(item.get("detected_at") or ""),
            default=None,
        )
        quote_events = [item for item in events if item.get("event") == "FIRST_VALID_TRADABLE"]
        first_quote = min(
            quote_events,
            key=lambda item: str(item.get("tradable_at") or item.get("detected_at") or ""),
            default=None,
        )

        row = dict(latest)
        row.update(
            {
                "id": f"market:{market_id}",
                "market_id": market_id,
                "event": latest.get("event", "UNKNOWN"),
                "first_observed_event": (
                    initial.get("event") if initial is not None else "UNKNOWN"
                ),
                "detected_at": (
                    initial.get("detected_at")
                    if initial is not None
                    else latest.get("first_seen_at") or latest.get("detected_at")
                ),
                "detected_at_semantics": (
                    "MONITORING_BASELINE_AT"
                    if initial is not None and initial.get("event") == "BASELINE_OBSERVED"
                    else "SYSTEM_FIRST_OBSERVED_AT"
                ),
                "tradable_at": (
                    first_quote.get("tradable_at") if first_quote is not None else None
                ),
                "tradable_at_semantics": "PROVIDER_QUOTE_SOURCE_AT",
                "tradable_confirmed_at": (
                    first_quote.get("detected_at") if first_quote is not None else None
                ),
                "tradable_confirmed_at_semantics": "CARRYSCOPE_CAPTURE_CONFIRMED_AT",
                "latest_event": latest.get("event", "UNKNOWN"),
                "latest_event_at": latest.get("detected_at"),
                "event_types": sorted({str(item.get("event", "UNKNOWN")) for item in events}),
                "event_count": len(events),
                "raw_response_id": (
                    initial.get("raw_response_id")
                    if initial is not None
                    else latest.get("raw_response_id")
                ),
                "quote_raw_response_id": (
                    first_quote.get("raw_response_id") if first_quote is not None else None
                ),
            }
        )
        milestones.append(row)
    return milestones


@api_get("/api/v1/listings", tags=["research"])
def listings(
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    event: str | None = None,
    platform: str | None = None,
    search: str | None = Query(None, max_length=100),
    view: Literal["events", "markets"] = "events",
) -> JSONResponse:
    all_records = repository.listings()
    current_market_ids: set[str] | None = None
    current_market_meta: dict[str, Any] | None = None
    if settings.data_mode == "live":
        try:
            current_snapshot = _live_snapshot()
            current_market_ids = {
                f"variational:{listing.ticker}" for listing in current_snapshot.stats.listings
            }
            current_market_meta = snapshot_meta(current_snapshot, len(current_market_ids))
        except HTTPException:
            # The event registry remains a safe, explicit fallback when the canonical
            # minute snapshot is unavailable or beyond its maximum stale window.
            current_market_ids = None
    market_scope = _listing_market_scope(
        all_records,
        current_market_ids=current_market_ids,
    )
    event_counts: dict[str, int] = {}
    for item in all_records:
        event_name = str(item.get("event", "UNKNOWN"))
        event_counts[event_name] = event_counts.get(event_name, 0) + 1
    records = all_records
    if view == "markets":
        matching_market_ids = (
            {
                str(item.get("market_id") or item.get("id") or "")
                for item in all_records
                if item.get("event") == event
            }
            if event
            else None
        )
        records = _listing_market_milestones(all_records)
        if matching_market_ids is not None:
            records = [
                item for item in records if str(item.get("market_id")) in matching_market_ids
            ]
    elif event:
        records = [item for item in records if item["event"] == event]
    if platform:
        records = [item for item in records if item.get("platform") == platform]
    if search:
        needle = search.strip().casefold()
        records = [
            item
            for item in records
            if needle in str(item.get("symbol", "")).casefold()
            or needle in str(item.get("name", "")).casefold()
        ]
    meta = response_meta(len(records))
    if settings.data_mode == "live":
        coverage_values = [
            str(item["first_seen_at"])
            for item in all_records
            if item.get("first_seen_at") is not None
        ]
        detected_values = [
            str(item["detected_at"]) for item in all_records if item.get("detected_at") is not None
        ]
        last_seen_values = [
            str(item["last_seen_at"])
            for item in all_records
            if item.get("last_seen_at") is not None
        ]
        meta.update(
            {
                "as_of": (
                    current_market_meta.get("as_of")
                    if current_market_meta
                    else max(last_seen_values)
                    if last_seen_values
                    else meta["as_of"]
                ),
                "source_timestamp": (
                    current_market_meta.get("source_timestamp")
                    if current_market_meta
                    else max(last_seen_values)
                    if last_seen_values
                    else None
                ),
                "retrieved_at": (
                    current_market_meta.get("retrieved_at")
                    if current_market_meta
                    else max(last_seen_values)
                    if last_seen_values
                    else meta["retrieved_at"]
                ),
                "latest_event_at": max(detected_values) if detected_values else None,
                "calculation_version": (
                    "listing-monitor-v3-market-milestones"
                    if view == "markets"
                    else "listing-monitor-v2"
                ),
                "data_confidence": "PARTIALLY_VERIFIED",
                "validation_status": "PARTIAL",
                "sample_size": len(records),
                "na_reason": "OFFICIAL_LISTING_TIME_UNAVAILABLE",
                "notice": ("perpdex.io 自监测起点记录的市场变化；首次发现时间不等同于官方上市时间"),
                "monitoring_started_at": min(coverage_values) if coverage_values else None,
                "event_counts": event_counts,
                **market_scope,
                "current_market_count_source": (
                    "VARIATIONAL_MINUTE_SNAPSHOT"
                    if current_market_meta
                    else "MARKET_REGISTRY_STATUS_FALLBACK"
                ),
                # Backward-compatible alias. This remains the append-only historical
                # universe; clients should use current_market_count for live totals.
                "tracked_market_count": market_scope["historical_market_count"],
            }
        )
    meta.update(
        {
            "response_view": view,
            "time_semantics": {
                "detected_at": (
                    "SYSTEM_FIRST_OBSERVED_AT" if view == "markets" else "EVENT_RECORDED_AT"
                ),
                "tradable_at": "PROVIDER_QUOTE_SOURCE_AT",
                "tradable_confirmed_at": (
                    "CARRYSCOPE_CAPTURE_CONFIRMED_AT" if view == "markets" else None
                ),
            },
        }
    )
    return paginated_response(records, cursor, limit, cache_seconds=60, meta=meta)


@api_get("/api/v1/netting", tags=["research"])
def netting() -> JSONResponse:
    rows = []
    for market in repository.markets():
        if (
            market["platform"] != "Variational"
            or market.get("long_oi") is None
            or market.get("short_oi") is None
        ):
            continue
        metrics = netting_metrics(market["long_oi"], market["short_oi"])
        rows.append(
            {
                "market_id": market["id"],
                "symbol": market["symbol"],
                "gross_oi": str(metrics.gross_oi),
                "user_net_oi": str(metrics.user_net_oi),
                "net_open_interest_signed": str(metrics.user_net_oi),
                "net_open_interest_abs": str(metrics.net_exposure_abs),
                "net_open_interest_direction": metrics.net_exposure_direction.value,
                "net_exposure_ratio": str(metrics.net_exposure_ratio)
                if metrics.net_exposure_ratio is not None
                else None,
                "natural_netting_ratio": str(metrics.natural_netting_ratio)
                if metrics.natural_netting_ratio is not None
                else None,
            }
        )
    return api_response(rows, sample_size=len(rows))


@api_get("/api/v1/funding/status", tags=["research"])
def funding_status() -> JSONResponse:
    rows = [
        {
            "platform": "Variational",
            "market": asset["symbol"],
            "direction_model": "SINGLE_RATE_AMBIGUOUS",
            "validation_status": "PAUSED",
            "raw_rate_available": settings.data_mode == "fixture",
            "directional_carry_available": False,
            "na_reason": "FUNDING_SCHEMA_UNVERIFIED",
        }
        for asset in repository.assets()
    ]
    rows.append(
        {
            "platform": "TradeXYZ",
            "market": "dynamic DEX",
            "direction_model": "SINGLE_RATE_AMBIGUOUS",
            "validation_status": "NOT_TESTED",
            "raw_rate_available": settings.data_mode == "fixture",
            "directional_carry_available": False,
            "na_reason": "LIVE_API_NOT_CONNECTED",
        }
    )
    return api_response(rows, sample_size=len(rows))


@api_get("/api/v1/cohorts", tags=["cohorts"])
def cohorts(
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    type: str | None = None,
    status: str | None = None,
    eligibility: bool | None = None,
    run_class: str | None = None,
) -> JSONResponse:
    records = repository.cohorts()
    filters = {
        "cohort_type": type,
        "status": status,
        "eligibility": eligibility,
        "run_class": run_class,
    }
    for key, expected in filters.items():
        if expected is not None:
            records = [item for item in records if item[key] == expected]
    return paginated_response(records, cursor, limit)


@api_get("/api/v1/cohorts/{cohort_id}", tags=["cohorts"])
def cohort_detail(cohort_id: str) -> JSONResponse:
    cohort = repository.cohort(cohort_id)
    if cohort is None:
        raise HTTPException(404, "cohort not found")
    return api_response(cohort, sample_size=1)


@api_get("/api/v1/cohorts/{cohort_id}/evidence", tags=["cohorts"])
def cohort_evidence(
    cohort_id: str, cursor: str | None = None, limit: int = Query(50, ge=1, le=100)
) -> JSONResponse:
    if repository.cohort(cohort_id) is None:
        raise HTTPException(404, "cohort not found")
    records = redact(repository.evidence(cohort_id))
    return paginated_response(records, cursor, limit, cache_seconds=30)


@api_get("/api/v1/rolling/stats", tags=["rolling"])
def rolling_stats() -> JSONResponse:
    data = repository.rolling_stats()
    return api_response(data, sample_size=data["sample_size"], cache_seconds=300)


@api_get("/api/v1/rolling/reliability", tags=["rolling"])
def rolling_reliability() -> JSONResponse:
    return api_response(repository.reliability(), sample_size=0, cache_seconds=300)


def _olp_backfilling() -> dict[str, Any]:
    return {
        "timestamp": None,
        "publication_status": "BACKFILLING",
        "na_reason": "CHAIN_BACKFILL_OR_RECONCILIATION_INCOMPLETE",
    }


def _olp_cursor_offset(cursor: str | None) -> int:
    if cursor is None:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        return max(0, int(base64.urlsafe_b64decode(padded).decode()))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise HTTPException(400, "invalid cursor") from None


def _olp_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


@api_get("/api/v1/olp/overview", tags=["olp"])
def olp_overview() -> JSONResponse:
    reader = _olp_reader()
    data = reader.overview() if reader else _olp_backfilling()
    data["expected_pool_creator_address"] = settings.olp_vault_address.lower()
    sample_size = int(data.get("total_pools", 0))
    return api_response(
        data, sample_size=sample_size, meta=_olp_meta(data, sample_size=sample_size)
    )


@api_get("/api/v1/olp/tvl/history", tags=["olp"])
def olp_tvl_history(days: int = Query(30, ge=1, le=365)) -> JSONResponse:
    reader = _olp_reader()
    data = (
        reader.metric_history(["onchain_verified_tvl", "official_tvl", "core_olp_vault"], days)
        if reader
        else []
    )
    return api_response(data, sample_size=len(data), cache_seconds=300)


@api_get("/api/v1/olp/vault/history", tags=["olp"])
def olp_vault_history(days: int = Query(30, ge=1, le=365)) -> JSONResponse:
    reader = _olp_reader()
    data = reader.metric_history(["core_olp_vault"], days) if reader else []
    return api_response(data, sample_size=len(data), cache_seconds=300)


@api_get("/api/v1/olp/flows", tags=["olp"])
def olp_flows(days: int = Query(30, ge=1, le=365)) -> JSONResponse:
    reader = _olp_reader()
    data = (
        reader.metric_history(
            [
                "core_olp_injection_24h",
                "unverified_source_injection_24h",
                "pool_to_core_olp_24h",
                "net_pool_deployment_24h",
                "external_capital_inflow_24h",
                "external_capital_outflow_24h",
                "external_net_contribution_24h",
                "core_olp_vault_change_24h",
            ],
            days,
        )
        if reader
        else []
    )
    return api_response(data, sample_size=len(data), cache_seconds=300)


@api_get("/api/v1/olp/pools", tags=["olp"])
def olp_pools(
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    search: str | None = Query(None, max_length=128),
    sort: Literal["balance", "created"] = "balance",
) -> JSONResponse:
    reader = _olp_reader()
    page_limit = min(limit, settings.max_page_size)
    offset = _olp_cursor_offset(cursor)
    rows, total = (
        reader.pool_page(
            search=search,
            sort=sort,
            offset=offset,
            limit=page_limit,
        )
        if reader
        else ([], 0)
    )
    next_offset = offset + len(rows)
    page = {
        "items": rows,
        "page": {
            "limit": page_limit,
            "next_cursor": _olp_cursor(next_offset) if next_offset < total else None,
            "has_more": next_offset < total,
        },
    }
    return api_response(page, sample_size=total, cache_seconds=60)


@api_get("/api/v1/olp/pools/{address}", tags=["olp"])
def olp_pool_detail(address: str) -> JSONResponse:
    normalized = address.lower()
    try:
        if len(normalized) != 42 or not normalized.startswith("0x"):
            raise ValueError
        int(normalized[2:], 16)
    except ValueError as error:
        raise HTTPException(422, "invalid pool address") from error
    reader = _olp_reader()
    row = reader.pool(normalized) if reader else None
    if row is None:
        raise HTTPException(404, "pool not found")
    return api_response(row, sample_size=1, cache_seconds=60)


@api_get("/api/v1/olp/settlements", tags=["olp"])
def olp_settlements(
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    event_type: Literal["pool_created", "olp_to_pool_transfer"] | None = None,
    search: str | None = Query(None, max_length=128),
) -> JSONResponse:
    reader = _olp_reader()
    page_limit = min(limit, settings.max_page_size)
    offset = _olp_cursor_offset(cursor)
    rows, total = (
        reader.settlement_page(
            event_type,
            search=search,
            offset=offset,
            limit=page_limit,
        )
        if reader
        else ([], 0)
    )
    next_offset = offset + len(rows)
    page = {
        "items": rows,
        "page": {
            "limit": page_limit,
            "total": total,
            "public_window_rows": settings.olp_core_event_public_rows,
            "retention_rows": settings.olp_core_event_retention_rows,
            "next_cursor": _olp_cursor(next_offset) if next_offset < total else None,
            "has_more": next_offset < total,
        },
    }
    return api_response(page, sample_size=total, cache_seconds=60)


@api_get("/api/v1/olp/user-deposits", tags=["olp"])
def olp_user_deposits(
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    search: str | None = Query(None, max_length=128),
) -> JSONResponse:
    reader = _olp_reader()
    page_limit = min(limit, settings.max_page_size)
    offset = _olp_cursor_offset(cursor)
    rows, total = (
        reader.user_deposit_page(
            search=search,
            offset=offset,
            limit=page_limit,
        )
        if reader
        else ([], 0)
    )
    next_offset = offset + len(rows)
    page = {
        "items": rows,
        "page": {
            "limit": page_limit,
            "total": total,
            "retention_days": settings.olp_user_deposit_retention_days,
            "next_cursor": _olp_cursor(next_offset) if next_offset < total else None,
            "has_more": next_offset < total,
        },
    }
    return api_response(page, sample_size=total, cache_seconds=300)


@api_get("/api/v1/olp/risk", tags=["olp"])
def olp_risk() -> JSONResponse:
    reader = _olp_reader()
    overview = reader.overview() if reader else _olp_backfilling()
    markets = reader.risk_markets() if reader else []
    core = Decimal(str(overview.get("core_olp_vault") or "0"))
    gross = Decimal(str(overview.get("gross_implied_olp_exposure") or "0"))
    largest_imbalance = max(
        markets,
        key=lambda item: Decimal(str(item.get("imbalance_ratio") or "-1")),
        default=None,
    )
    data = {
        "timestamp": overview.get("timestamp"),
        "publication_status": overview.get("publication_status", "BACKFILLING"),
        "total_oi": overview.get("total_oi"),
        "gross_implied_olp_exposure": overview.get("gross_implied_olp_exposure"),
        "core_olp_vault": overview.get("core_olp_vault"),
        "vault_to_gross_implied_exposure": str(core / gross) if gross else None,
        "vault_to_exposure_classification": "EXPERIMENTAL",
        "largest_market_imbalance": largest_imbalance,
    }
    return api_response(
        data, sample_size=len(markets), meta=_olp_meta(data, sample_size=len(markets))
    )


@api_get("/api/v1/olp/risk/history", tags=["olp"])
def olp_risk_history(days: int = Query(30, ge=1, le=365)) -> JSONResponse:
    reader = _olp_reader()
    data = reader.metric_history(["gross_implied_olp_exposure", "total_oi"], days) if reader else []
    return api_response(data, sample_size=len(data), cache_seconds=300)


@api_get("/api/v1/olp/risk/markets", tags=["olp"])
def olp_risk_markets(
    cursor: str | None = None, limit: int = Query(50, ge=1, le=100)
) -> JSONResponse:
    reader = _olp_reader()
    rows = reader.risk_markets() if reader else []
    return api_response(paginate(rows, cursor, limit), sample_size=len(rows), cache_seconds=60)


@api_get("/api/v1/olp/anomalies", tags=["olp"])
def olp_anomalies(cursor: str | None = None, limit: int = Query(50, ge=1, le=100)) -> JSONResponse:
    reader = _olp_reader()
    rows = reader.anomalies() if reader else []
    return api_response(paginate(rows, cursor, limit), sample_size=len(rows), cache_seconds=60)


@api_get("/api/v1/olp/methodology", tags=["olp"])
def olp_methodology() -> JSONResponse:
    data = {
        "version": OLP_CALCULATION_VERSION,
        "data_scope": "OLP_CORE_LEDGER" if settings.olp_data_scope == "core" else "FULL_SETTLEMENT",
        "event_retention": {
            "database_rows": settings.olp_core_event_retention_rows,
            "public_search_rows": settings.olp_core_event_public_rows,
            "scope": "LATEST_COMBINED_POOL_CREATED_AND_OLP_TRANSFER_EVENTS",
        },
        "external_flow_retention": {
            "database_rows": settings.olp_external_flow_retention_rows,
            "backfill_blocks": settings.olp_core_flow_backfill_blocks,
            "scope": "OFFICIAL_CORE_OLP_NATIVE_USDC_WITH_NON_POOL_COUNTERPARTIES",
            "evidence": "ADDRESS_AMOUNT_BLOCK_TX_HASH_WITHOUT_FULL_RECEIPT",
        },
        "user_deposit_retention": {
            "database_days": settings.olp_user_deposit_retention_days,
            "backfill_blocks": settings.olp_user_deposit_backfill_blocks,
            "scope": "ORDINARY_DEPOSIT_USDC_ONLY",
            "evidence": (
                "DEPOSIT_USDC_CALL_PLUS_POOL_PARTICIPANT_RELATION_PLUS_NATIVE_USDC_TRANSFER"
            ),
        },
        "retained_chain_data": [
            "PoolCreated registry",
            "latest bounded PoolCreated and OLPToPoolTransfer event ledger",
            "Pool to Core OLP USDC returns",
            "bounded compact non-Pool Core OLP USDC inflows and outflows",
            "bounded ordinary depositUSDC user-side evidence",
            "retained-event reconciliation evidence",
            "current wallet and pool balances",
            "aggregate metric history",
            "verified compressed cold archives",
        ],
        "excluded_chain_data": [
            "unrelated Arbitrum transfers",
            "full receipts for compact Core OLP external-flow rows",
            "core-ledger rows outside configured rolling windows",
            "DepositedAtomic",
            "BatchDepositedAtomic",
            "ordinary Withdrawn event history",
            "Deposited events not produced by the ordinary depositUSDC call path",
            "OtherPartyAdded event history",
            "counterparty receipt-flow history",
            "per-pool balance changes after aggregate-only retention activation",
        ],
        "source_classes": {
            "ONCHAIN_VERIFIED": (
                "Direct Arbitrum balances, confirmed OLP events and native USDC transfers."
            ),
            "OFFICIAL_API": "Variational public metadata statistics.",
            "DERIVED": (
                "Deterministic perpdex.io calculation from verified chain or official API inputs."
            ),
            "EXPERIMENTAL": (
                "Research context that cannot yet be independently and completely verified."
            ),
        },
        "formulas": {
            "verified_tvl": "settlement_pool_tvl",
            "core_olp_vault": "reported_separately_and_excluded_from_verified_tvl",
            "external_capital_inflow": (
                "sum(native USDC transfers from non-Pool addresses to configured Core OLP vault)"
            ),
            "external_capital_outflow": (
                "sum(native USDC transfers from configured Core OLP vault to non-Pool addresses)"
            ),
            "external_net_contribution": "external_capital_inflow - external_capital_outflow",
            "core_olp_direct_injection": (
                "sum(OLPToPoolTransfer.amount where olpWallet == configured Core OLP vault)"
            ),
            "unverified_source_injection": (
                "sum(OLPToPoolTransfer.amount where olpWallet has no verified funding-source "
                "classification)"
            ),
            "user_deposits_yesterday": (
                "sum(native USDC transfers into registered Settlement Pools during the previous "
                "complete UTC day where the successful Oracle depositUSDC call sender matches "
                "the Pool's registered user-side participant); ordinary depositUSDC only"
            ),
            "net_pool_deployment": (
                "core_olp_to_pools - pools_to_core_olp; N/A while any funding source is unverified"
            ),
            "net_user_exposure": "long_oi - short_oi",
            "implied_olp_exposure": "short_oi - long_oi",
            "gross_implied_olp_exposure": "sum(abs(long_oi - short_oi))",
        },
        "address_and_position_visibility": {
            "external_counterparty_identity_verified": False,
            "counterparty_address_basis": "PoolCreated.otherAddresses",
            "confirmed_user_eoa": False,
            "instrument_side_quantity_visible_onchain": False,
            "required_for_position_resolution": "authorized Quote/RFQ UUID-to-market data",
        },
        "prohibited_inferences": [
            "External Core OLP inflow is not confirmed user funding or team funding.",
            "An OLPToPoolTransfer event name does not prove its olpWallet is the configured Core "
            "OLP vault.",
            "A Deposited event is not treated as a user deposit unless the transaction is a "
            "successful Oracle depositUSDC call, the call sender matches a registered Pool "
            "participant, and one exact native-USDC transfer reaches that Pool.",
            "In Omni's User-to-OLP pool model, otherAddresses represent the user-side settlement party; the address may differ from the user's connected wallet EOA.",
            "Public chain events do not currently reveal a verifiable instrument, side, quantity "
            "or entry price for a user.",
            "Pool balance is not OLP equity.",
            "Implied OLP exposure is not an observed external hedge position.",
            "Hedging wallet balance is not hedge notional.",
            "Vault divided by exposure is not a solvency ratio.",
        ],
    }
    return api_response(data, sample_size=0, cache_seconds=3600)


@api_get("/api/v1/data-health", tags=["operations"])
def data_health() -> JSONResponse:
    try:
        health = repository.data_health()
    except Exception:
        health = {
            "overall": "PARTIAL",
            "sources": [],
            "open_alerts": ["DATABASE_HEALTH_UNAVAILABLE"],
            "na_reason": "DATABASE_HEALTH_UNAVAILABLE",
        }
    records, source_meta = _market_source("markets")
    schedule = swap_schedule_coverage(records)
    try:
        schedule.update(repository.swap_schedule_health())
    except Exception:
        schedule.update(
            {
                "last_document_sync": None,
                "document_freshness": "UNAVAILABLE",
                "parser_status": "NOT_TESTED",
                "auto_verified_count": 0,
                "unresolved_tickers": schedule["unmapped_tickers"],
                "active_version": "BUNDLED_VERIFIED_V1",
            }
        )
    health["swap_schedule"] = schedule
    try:
        reader = _olp_reader()
        health["olp_monitor"] = (
            reader.health()
            if reader
            else {
                "overall": "NOT_TESTED",
                "publication_gate": "BACKFILLING",
                "checkpoints": [],
            }
        )
    except Exception:
        health["olp_monitor"] = {
            "overall": "UNAVAILABLE",
            "publication_gate": "BACKFILLING",
            "checkpoints": [],
        }
    try:
        health["long_hold_experiment"] = repository.long_hold_health()
    except Exception:
        health["long_hold_experiment"] = {
            "overall": "UNAVAILABLE",
            "blocked_reasons": ["EXPERIMENT_HEALTH_UNAVAILABLE"],
        }
    if schedule["unmapped_swaps"]:
        alerts = list(health.get("open_alerts", []))
        if "UNMAPPED_SWAP_SCHEDULE" not in alerts:
            alerts.append("UNMAPPED_SWAP_SCHEDULE")
        health["open_alerts"] = alerts
    if source_meta is not None:
        source_meta["sample_size"] = schedule["classified_swaps"]
    return api_response(health, sample_size=0, cache_seconds=30, meta=source_meta)


@api_get("/api/v1/methodology", tags=["research"])
def methodology() -> JSONResponse:
    return api_response(
        {
            "title": "perpdex.io 数据方法论",
            "olp_vault_balance": {
                "chain": "arbitrum",
                "wallet_address": settings.olp_vault_address.lower(),
                "token_contract": settings.olp_usdc_contract.lower(),
                "method": "ERC20 balanceOf at a fixed block with verified decimals=6",
                "label": "Arbitrum OLP金库余额（不包含正在对冲部分）",
                "scope": "ONCHAIN_WALLET_USDC_ONLY_NOT_TOTAL_OLP_CAPACITY",
                "cache_seconds": settings.olp_vault_cache_seconds,
                "stale_max_seconds": settings.olp_vault_stale_max_seconds,
            },
            "sign_convention": "cost_usd > 0 表示用户支付；advantage = TradeXYZ cost - Variational cost",
            "notional_usd": "100000",
            "funding_gate": "单一费率默认 SINGLE_RATE_AMBIGUOUS；无证据不计算方向 carry",
            "execution": "TradeXYZ 逐层消费 L2；退出使用固定数量和新盘口",
            "sample_gate": "n < 10 不进入首页排名或胜率结论",
            "long_hold_experiment": {
                "version": EXPERIMENT_VERSION,
                "entry_quantity": "四腿按同一参考价格建立相同底层数量；各腿实际成交金额允许因盘口产生差异",
                "cashflow_sign": "cashflow_usd > 0 表示账户收到；cost_usd = -cashflow_usd",
                "pnl_basis": "PnL 使用 entry reference mark；entry spread/slippage 单独扣除一次",
                "preliminary_gate": "至少 30 个重叠完整日才显示初步统计",
                "comparison_gate": "至少 90 个重叠完整日且覆盖率不低于 95% 才比较稳定性",
                "liquidation_policy": "反事实永不清算；负权益不代表真实可执行仓位",
                "scope": "融资、执行、手续费及有机器可读证据的 cash adjustment",
            },
            "independence": "perpdex.io 是独立研究项目，与 Variational 或 Hyperliquid 无隶属关系",
            "limitations": [
                "fixture-only" if settings.data_mode == "fixture" else "live validation incomplete",
                "live provider NOT_TESTED",
                "production launch BLOCKED",
            ],
        },
        sample_size=0,
        cache_seconds=3600,
    )
