from __future__ import annotations

import ipaddress
import json
import time
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, cast
from urllib.parse import urlparse

import httpx
from sqlalchemy import create_engine, delete, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, object_session
from sqlalchemy.pool import NullPool

from .config import Settings
from .models import (
    ClearingEvent,
    CoreOLPExternalFlow,
    ERC20Flow,
    OLPAnomaly,
    OLPIndexerCheckpoint,
    OLPMetricSnapshot,
    OLPReconciliationResult,
    OLPSettlementDailySnapshot,
    OLPSnapshotRun,
    OLPUserDepositEvent,
    PoolBalanceSnapshot,
    PoolCurrentBalance,
    SettlementPool,
    SettlementPoolParty,
    VariationalListingCurrent,
    VariationalListingSnapshot,
    VariationalStatsSnapshot,
    WalletBalanceSnapshot,
    WalletRegistry,
)
from .variational_snapshot import (
    capture_variational_market_snapshot,
    read_variational_market_snapshot,
)

USDC_DECIMALS = 6
USDC_SCALE = Decimal(10) ** USDC_DECIMALS
PARSER_VERSION = "olp-chain-v1"
CORE_LEDGER_PARSER_VERSION = "olp-core-ledger-v1"
USER_DEPOSIT_PARSER_VERSION = "variational-user-deposits-v1"
CALCULATION_VERSION = "olp-monitor-p0-v6"
SETTLEMENT_DAILY_CALCULATION_VERSION = "variational-user-deposits-v1"
RECONCILIATION_VERSION = "olp-transfer-reconciliation-v2"
MIN_VALID_BLOCK_TIME = datetime(2020, 1, 1, tzinfo=UTC)

POOL_CREATED_TOPIC = "0x0b33722ea9d97f05fb7128e0987e4060c182350308a3d0a19f8ec53512fe1493"
OLP_TO_POOL_TOPIC = "0xaee17f268cfda6c6787f3e0e75b314686950a24b91678e628274c9f73cdccb3c"
DEPOSITED_ATOMIC_TOPIC = "0x8ce2f45dc19f8ac1e52e3ef7c23c279a26f1571a7999600919409765a05f1889"
BATCH_DEPOSITED_ATOMIC_TOPIC = "0xccce971588c1d13807a67e1b97a6f127422e602b2364a400cacbf052649252a5"
DEPOSITED_TOPIC = "0x6f7c6475a03ea665d7b001b4a434f753ce3aeb4927db94002435b25d7a1f65d0"
WITHDRAWN_TOPIC = "0x8bb469d5860a7e137df4a637fa11c38b03b3931d2802c0aeecc1542921239dbb"
OTHER_PARTY_ADDED_TOPIC = "0x4e29be303ee87985fe51fe881807224f36af654c51b531b1ca15661249c632c0"
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
BALANCE_OF_SELECTOR = "70a08231"
DECIMALS_SELECTOR = "313ce567"
TRY_AGGREGATE_SELECTOR = "bce38bd7"
DEPOSIT_USDC_SELECTOR = "0x9180f580"


class OLPProviderError(RuntimeError):
    pass


def normalize_address(value: str) -> str:
    normalized = value.strip().lower()
    if not normalized.startswith("0x") or len(normalized) != 42:
        raise ValueError(f"invalid EVM address: {value}")
    int(normalized[2:], 16)
    return normalized


def is_expected_pool_creator(creator_address: str, expected_creator_address: str) -> bool:
    return normalize_address(creator_address) == normalize_address(expected_creator_address)


def protocol_event_source_address(settings: Settings) -> str | None:
    """Return the safe RPC address filter for the configured ledger scope."""
    if settings.olp_data_scope != "core":
        return None
    return normalize_address(settings.variational_oracle_address)


def uint128_to_uuid(value: int) -> str | None:
    if value == 0:
        return None
    if value < 0 or value >= 2**128:
        raise ValueError("UUID value must fit uint128")
    raw = f"{value:032x}"
    return "-".join((raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:]))


def uuid_to_uint128(value: str) -> int:
    compact = value.replace("-", "")
    if len(compact) != 32:
        raise ValueError("invalid UUID")
    parsed = int(compact, 16)
    if uint128_to_uuid(parsed) != value.lower():
        raise ValueError("UUID is not canonical")
    return parsed


def raw_usdc(value: int) -> Decimal:
    if value < 0:
        raise ValueError("USDC amount cannot be negative")
    return Decimal(value) / USDC_SCALE


def decode_deposit_usdc_input(value: str) -> dict[str, int | str]:
    """Decode depositUSDC(address,uint256,uint128,uint128) without trusting tx.from."""

    normalized = value.lower()
    expected_length = 2 + 8 + (64 * 4)
    if not normalized.startswith(DEPOSIT_USDC_SELECTOR) or len(normalized) != expected_length:
        raise ValueError("not a canonical depositUSDC call")
    payload = bytes.fromhex(normalized[10:])
    words = [int.from_bytes(payload[offset : offset + 32], "big") for offset in range(0, 128, 32)]
    if words[0] >= 2**160 or words[2] >= 2**128 or words[3] >= 2**128:
        raise ValueError("depositUSDC argument width changed")
    return {
        "sender": "0x" + words[0].to_bytes(20, "big").hex(),
        "amount_raw": words[1],
        "pool_uuid": words[2],
        "transfer_uuid": words[3],
    }


def reconcile_user_deposit_transfer(
    receipt: Mapping[str, Any],
    *,
    token_address: str,
    depositor_address: str,
    pool_address: str,
    expected_amount_raw: int,
) -> dict[str, int | str | None]:
    """Find one exact native-USDC depositor-to-Pool transfer in a successful receipt."""

    status = receipt.get("status")
    status_value = int(status, 16) if isinstance(status, str) else int(status or 0)
    if status_value != 1:
        return {"status": "FAIL", "reason": "RECEIPT_FAILED", "transfer_log_index": None}
    token = normalize_address(token_address)
    depositor = normalize_address(depositor_address)
    pool = normalize_address(pool_address)
    matches: list[int] = []
    for raw in cast(Sequence[dict[str, Any]], receipt.get("logs", [])):
        if str(raw.get("address", "")).lower() != token:
            continue
        try:
            transfer = decode_transfer(raw)
        except (KeyError, TypeError, ValueError):
            continue
        if (
            transfer["from_address"] == depositor
            and transfer["to_address"] == pool
            and int(transfer["amount_raw"]) == expected_amount_raw
        ):
            matches.append(int(str(raw["logIndex"]), 16))
    if len(matches) != 1:
        return {
            "status": "FAIL",
            "reason": "TRANSFER_NOT_UNIQUE" if matches else "TRANSFER_NOT_FOUND",
            "transfer_log_index": None,
        }
    return {"status": "PASS", "reason": None, "transfer_log_index": matches[0]}


def reconcile_olp_transfers(
    transfers: Sequence[dict[str, Any]],
    *,
    source: str,
    pool: str,
    oracle: str,
    expected_amount_raw: int,
    receipt_status: str | int | None,
    receipt_to: str | None,
) -> dict[str, Any]:
    """Reconcile one OLPToPoolTransfer against strict USDC receipt paths."""
    source_address = normalize_address(source)
    pool_address = normalize_address(pool)
    oracle_address = normalize_address(oracle)
    normalized_receipt_to = normalize_address(receipt_to) if receipt_to else None
    direct = sum(
        int(item["amount_raw"])
        for item in transfers
        if item["from_address"] == source_address and item["to_address"] == pool_address
    )
    source_to_oracle = sum(
        int(item["amount_raw"])
        for item in transfers
        if item["from_address"] == source_address and item["to_address"] == oracle_address
    )
    oracle_to_pool = sum(
        int(item["amount_raw"])
        for item in transfers
        if item["from_address"] == oracle_address and item["to_address"] == pool_address
    )
    receipt_ok = receipt_status in {"0x1", "1", 1}
    direct_ok = receipt_ok and abs(direct - expected_amount_raw) <= 1
    oracle_ok = (
        receipt_ok
        and normalized_receipt_to == oracle_address
        and abs(source_to_oracle - expected_amount_raw) <= 1
        and abs(oracle_to_pool - expected_amount_raw) <= 1
    )
    if direct_ok:
        path = "DIRECT"
        matched = direct
    elif oracle_ok:
        path = "VIA_VARIATIONAL_ORACLE"
        matched = oracle_to_pool
    else:
        path = "UNMATCHED"
        matched = direct if direct else oracle_to_pool
    return {
        "status": "PASS" if path != "UNMATCHED" else "FAIL",
        "reconciliation_path": path,
        "expected_amount_raw": expected_amount_raw,
        "matched_amount_raw": matched,
        "direct_amount_raw": direct,
        "source_to_oracle_amount_raw": source_to_oracle,
        "oracle_to_pool_amount_raw": oracle_to_pool,
        "difference_raw": matched - expected_amount_raw,
        "receipt_status": str(receipt_status) if receipt_status is not None else None,
        "receipt_to": normalized_receipt_to,
        "transfer_count": len(transfers),
    }


def tvl_metrics(
    settlement_pool_tvl: Decimal, official_tvl: Decimal | None
) -> dict[str, Decimal | None]:
    # Variational's public TVL is compared directly with capital held in
    # Settlement Pools. The Core OLP Vault is reported separately and must not
    # be added to either side of this verification.
    verified = settlement_pool_tvl
    if official_tvl is None or official_tvl == 0:
        return {
            "verified_tvl": verified,
            "difference": None,
            "difference_pct": None,
            "verification_match": None,
        }
    difference = verified - official_tvl
    return {
        "verified_tvl": verified,
        "difference": difference,
        "difference_pct": difference / official_tvl * Decimal(100),
        "verification_match": Decimal(1) - abs(difference) / official_tvl,
    }


def risk_metrics(long_oi: Decimal, short_oi: Decimal) -> dict[str, Decimal | str | None]:
    net_users = long_oi - short_oi
    gross = long_oi + short_oi
    return {
        "net_user_exposure": net_users,
        "implied_olp_exposure": -net_users,
        "imbalance_ratio": abs(net_users) / gross if gross else None,
        "user_direction": "LONG" if net_users > 0 else "SHORT" if net_users < 0 else "BALANCED",
    }


def _word(value: int) -> bytes:
    return value.to_bytes(32, "big")


def _address_word(address: str) -> bytes:
    return bytes.fromhex("00" * 12 + normalize_address(address)[2:])


def _topic_address(topic: str) -> str:
    return normalize_address("0x" + topic.removeprefix("0x")[-40:])


def _topic_int(topic: str) -> int:
    return int(topic, 16)


def _data_bytes(log: dict[str, Any]) -> bytes:
    return bytes.fromhex(str(log.get("data", "0x")).removeprefix("0x"))


def _read_word(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 32 > len(data):
        raise ValueError("ABI word outside event data")
    return int.from_bytes(data[offset : offset + 32], "big")


def _read_address(data: bytes, offset: int) -> str:
    if offset < 0 or offset + 32 > len(data):
        raise ValueError("ABI address outside event data")
    return normalize_address("0x" + data[offset + 12 : offset + 32].hex())


def decode_pool_created(log: dict[str, Any]) -> dict[str, Any]:
    topics = cast(list[str], log["topics"])
    if not topics or topics[0].lower() != POOL_CREATED_TOPIC:
        raise ValueError("not PoolCreated")
    if len(topics) != 3:
        raise ValueError("PoolCreated indexed field count changed")
    data = _data_bytes(log)
    if len(data) < 32 * 6:
        raise ValueError("PoolCreated data truncated")
    array_offset = _read_word(data, 0)
    count = _read_word(data, array_offset)
    addresses = [_read_address(data, array_offset + 32 + index * 32) for index in range(count)]
    pool_uuid = _topic_int(topics[2])
    rfq = _read_word(data, 64)
    parent = _read_word(data, 96)
    return {
        "creator_address": _topic_address(topics[1]),
        "other_addresses": addresses,
        "pool_uuid": pool_uuid,
        "pool_uuid_string": uint128_to_uuid(pool_uuid),
        "pool_address": _read_address(data, 32),
        "rfq_uuid": rfq,
        "rfq_uuid_string": uint128_to_uuid(rfq),
        "parent_quote_uuid": parent,
        "parent_quote_uuid_string": uint128_to_uuid(parent),
        "fee_paid_by": _read_address(data, 128),
        "fee_amount": _read_word(data, 160),
    }


def decode_olp_to_pool(log: dict[str, Any]) -> dict[str, Any]:
    topics = cast(list[str], log["topics"])
    if not topics or topics[0].lower() != OLP_TO_POOL_TOPIC or len(topics) != 3:
        raise ValueError("not OLPToPoolTransfer")
    data = _data_bytes(log)
    if len(data) != 128:
        raise ValueError("OLPToPoolTransfer schema changed")
    pool_uuid, amount, rfq, parent = (_read_word(data, index * 32) for index in range(4))
    return {
        "olp_wallet": _topic_address(topics[1]),
        "pool_address": _topic_address(topics[2]),
        "pool_uuid": pool_uuid,
        "pool_uuid_string": uint128_to_uuid(pool_uuid),
        "amount_raw": amount,
        "amount_usdc": raw_usdc(amount),
        "rfq_uuid": rfq,
        "rfq_uuid_string": uint128_to_uuid(rfq),
        "parent_quote_uuid": parent,
        "parent_quote_uuid_string": uint128_to_uuid(parent),
    }


def decode_settlement_event(log: dict[str, Any]) -> dict[str, Any]:
    topics = cast(list[str], log["topics"])
    topic = topics[0].lower()
    data = _data_bytes(log)
    if topic == DEPOSITED_ATOMIC_TOPIC:
        if len(topics) != 4 or len(data) != 128:
            raise ValueError("DepositedAtomic schema changed")
        amount_one, amount_two, rfq, parent = (_read_word(data, i * 32) for i in range(4))
        return {
            "event_type": "deposited_atomic",
            "pool_address": _topic_address(topics[1]),
            "party_one": _topic_address(topics[2]),
            "party_two": _topic_address(topics[3]),
            "party_one_amount_raw": amount_one,
            "party_two_amount_raw": amount_two,
            "rfq_uuid": rfq,
            "parent_quote_uuid": parent,
            "atomic_quote_count": 1,
        }
    if topic == BATCH_DEPOSITED_ATOMIC_TOPIC:
        if len(topics) != 3 or len(data) < 96:
            raise ValueError("BatchDepositedAtomic schema changed")
        creator_amount = _read_word(data, 0)
        array_offset = _read_word(data, 32)
        count = _read_word(data, array_offset)
        if array_offset + 32 + count * 128 > len(data):
            raise ValueError("BatchDepositedAtomic items truncated")
        return {
            "event_type": "batch_deposited_atomic",
            "pool_address": _topic_address(topics[1]),
            "party_one": _topic_address(topics[2]),
            "party_one_amount_raw": creator_amount,
            "atomic_quote_count": count,
        }
    if topic in {DEPOSITED_TOPIC, WITHDRAWN_TOPIC}:
        if len(topics) != 3 or len(data) != 64:
            raise ValueError("Deposit/Withdraw schema changed")
        return {
            "event_type": "deposit" if topic == DEPOSITED_TOPIC else "withdrawal",
            "pool_address": _topic_address(topics[1]),
            "party_one": _topic_address(topics[2]),
            "party_one_amount_raw": _read_word(data, 0),
            "rfq_uuid": _read_word(data, 32),
            "atomic_quote_count": 0,
        }
    if topic == OTHER_PARTY_ADDED_TOPIC:
        if len(topics) != 3 or data:
            raise ValueError("OtherPartyAdded schema changed")
        return {
            "event_type": "other_party_added",
            "pool_address": _topic_address(topics[1]),
            "party_one": _topic_address(topics[2]),
            "atomic_quote_count": 0,
        }
    raise ValueError("unknown settlement event")


def decode_transfer(log: dict[str, Any]) -> dict[str, Any]:
    topics = cast(list[str], log["topics"])
    data = _data_bytes(log)
    if len(topics) != 3 or topics[0].lower() != TRANSFER_TOPIC or len(data) != 32:
        raise ValueError("not ERC20 Transfer")
    amount = _read_word(data, 0)
    return {
        "from_address": _topic_address(topics[1]),
        "to_address": _topic_address(topics[2]),
        "amount_raw": amount,
        "amount_usdc": raw_usdc(amount),
    }


def encode_try_aggregate_balance_calls(token: str, addresses: Sequence[str]) -> str:
    calls: list[bytes] = []
    for address in addresses:
        call_data = bytes.fromhex(BALANCE_OF_SELECTOR) + _address_word(address)
        padded = call_data + b"\x00" * ((32 - len(call_data) % 32) % 32)
        calls.append(_address_word(token) + _word(64) + _word(len(call_data)) + padded)
    offsets: list[bytes] = []
    cursor = 32 * len(calls)
    for encoded in calls:
        offsets.append(_word(cursor))
        cursor += len(encoded)
    array = _word(len(calls)) + b"".join(offsets) + b"".join(calls)
    return "0x" + (bytes.fromhex(TRY_AGGREGATE_SELECTOR) + _word(0) + _word(64) + array).hex()


def decode_try_aggregate_result(value: str) -> list[tuple[bool, bytes]]:
    data = bytes.fromhex(value.removeprefix("0x"))
    array_start = _read_word(data, 0)
    count = _read_word(data, array_start)
    head_start = array_start + 32
    results: list[tuple[bool, bytes]] = []
    for index in range(count):
        tuple_start = head_start + _read_word(data, head_start + index * 32)
        success = bool(_read_word(data, tuple_start))
        bytes_start = tuple_start + _read_word(data, tuple_start + 32)
        length = _read_word(data, bytes_start)
        results.append((success, data[bytes_start + 32 : bytes_start + 32 + length]))
    return results


class ArbitrumRPC:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        parsed = urlparse(settings.arbitrum_rpc_url)
        if parsed.scheme not in (
            {"https"} if settings.app_env == "production" else {"http", "https"}
        ):
            raise ValueError("ARBITRUM_RPC_URL must use an allowed scheme")
        if not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("ARBITRUM_RPC_URL must be a credential-free absolute URL")
        try:
            ip = ipaddress.ip_address(parsed.hostname)
        except ValueError:
            ip = None
        if (
            settings.app_env == "production"
            and ip is not None
            and (ip.is_private or ip.is_loopback)
        ):
            raise ValueError("production RPC cannot target a private address")
        self.settings = settings
        self.client = httpx.Client(
            timeout=httpx.Timeout(30, connect=8),
            transport=transport,
            follow_redirects=False,
            trust_env=False,
        )
        self._request_id = 0

    def close(self) -> None:
        self.client.close()

    def rpc(self, method: str, params: list[Any]) -> Any:
        self._request_id += 1
        payload = {"jsonrpc": "2.0", "id": self._request_id, "method": method, "params": params}
        last: Exception | None = None
        for attempt in range(3):
            try:
                response = self.client.post(self.settings.arbitrum_rpc_url, json=payload)
                if response.status_code == 429 or response.status_code >= 500:
                    raise OLPProviderError(f"RPC HTTP {response.status_code}")
                response.raise_for_status()
                body = response.json()
                if body.get("error"):
                    raise OLPProviderError(str(body["error"]))
                return body["result"]
            except (httpx.HTTPError, ValueError, KeyError, OLPProviderError) as error:
                last = error
                if attempt < 2:
                    time.sleep(0.4 * (2**attempt))
        raise OLPProviderError("RPC request failed") from last

    def _rpc_batch_chunk(self, calls: Sequence[tuple[str, list[Any]]]) -> list[Any]:
        payload: list[dict[str, Any]] = []
        request_ids: list[int] = []
        for method, params in calls:
            self._request_id += 1
            request_ids.append(self._request_id)
            payload.append(
                {
                    "jsonrpc": "2.0",
                    "id": self._request_id,
                    "method": method,
                    "params": params,
                }
            )
        last: Exception | None = None
        for attempt in range(3):
            try:
                response = self.client.post(self.settings.arbitrum_rpc_url, json=payload)
                if response.status_code == 429 or response.status_code >= 500:
                    raise OLPProviderError(f"RPC HTTP {response.status_code}")
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, list):
                    raise OLPProviderError("RPC batch response is not a list")
                by_id = {item.get("id"): item for item in body if isinstance(item, dict)}
                results: list[Any] = []
                for request_id in request_ids:
                    item = by_id.get(request_id)
                    if item is None or item.get("error") or "result" not in item:
                        raise OLPProviderError("RPC batch response is incomplete")
                    results.append(item["result"])
                return results
            except (httpx.HTTPError, ValueError, KeyError, OLPProviderError) as error:
                last = error
                if attempt < 2:
                    time.sleep(0.4 * (2**attempt))
        if len(calls) > 1:
            midpoint = len(calls) // 2
            return self._rpc_batch_chunk(calls[:midpoint]) + self._rpc_batch_chunk(calls[midpoint:])
        method, params = calls[0]
        try:
            return [self.rpc(method, params)]
        except OLPProviderError as error:
            raise OLPProviderError("RPC batch and single-request fallback failed") from (
                last or error
            )

    def rpc_batch(self, calls: Sequence[tuple[str, list[Any]]]) -> list[Any]:
        results: list[Any] = []
        for offset in range(0, len(calls), self.settings.olp_rpc_batch_size):
            results.extend(
                self._rpc_batch_chunk(calls[offset : offset + self.settings.olp_rpc_batch_size])
            )
        return results

    def chain_id(self) -> int:
        return int(self.rpc("eth_chainId", []), 16)

    def latest_block(self) -> int:
        return int(self.rpc("eth_blockNumber", []), 16)

    def block(self, number: int) -> dict[str, Any]:
        result = self.rpc("eth_getBlockByNumber", [hex(number), False])
        if not result:
            raise OLPProviderError(f"missing block {number}")
        return cast(dict[str, Any], result)

    def blocks(self, numbers: Sequence[int]) -> list[dict[str, Any]]:
        results = self.rpc_batch(
            [("eth_getBlockByNumber", [hex(number), False]) for number in numbers]
        )
        if any(not item for item in results):
            raise OLPProviderError("RPC batch returned a missing block")
        return [cast(dict[str, Any], item) for item in results]

    def logs(
        self, address: str | None, topics: list[Any], start: int, end: int
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"fromBlock": hex(start), "toBlock": hex(end), "topics": topics}
        if address:
            params["address"] = normalize_address(address)
        return cast(list[dict[str, Any]], self.rpc("eth_getLogs", [params]))

    def receipt(self, tx_hash: str) -> dict[str, Any]:
        result = self.rpc("eth_getTransactionReceipt", [tx_hash])
        if not result:
            raise OLPProviderError(f"missing receipt {tx_hash}")
        return cast(dict[str, Any], result)

    def receipts(self, tx_hashes: Sequence[str]) -> list[dict[str, Any]]:
        results = self.rpc_batch(
            [("eth_getTransactionReceipt", [tx_hash]) for tx_hash in tx_hashes]
        )
        if any(not item for item in results):
            raise OLPProviderError("RPC batch returned a missing receipt")
        return [cast(dict[str, Any], item) for item in results]

    def transactions(self, tx_hashes: Sequence[str]) -> list[dict[str, Any]]:
        results = self.rpc_batch([("eth_getTransactionByHash", [tx_hash]) for tx_hash in tx_hashes])
        if any(not item for item in results):
            raise OLPProviderError("RPC batch returned a missing transaction")
        return [cast(dict[str, Any], item) for item in results]

    def call(self, to: str, data: str, block: int) -> str:
        return cast(
            str, self.rpc("eth_call", [{"to": normalize_address(to), "data": data}, hex(block)])
        )

    def validate(self) -> None:
        if self.chain_id() != self.settings.arbitrum_chain_id:
            raise OLPProviderError("RPC chainId is not Arbitrum One")
        decimals = int(
            self.call(
                self.settings.olp_usdc_contract, "0x" + DECIMALS_SELECTOR, self.latest_block()
            ),
            16,
        )
        if decimals != USDC_DECIMALS:
            raise OLPProviderError("configured token is not native 6-decimal USDC")
        code = self.rpc(
            "eth_getCode", [normalize_address(self.settings.arbitrum_multicall3_address), "latest"]
        )
        if code in {None, "0x", "0x0"}:
            raise OLPProviderError("Multicall3 contract code missing")

    def balances(self, addresses: Sequence[str], block: int) -> list[int]:
        if not addresses:
            return []
        try:
            calldata = encode_try_aggregate_balance_calls(
                self.settings.olp_usdc_contract, addresses
            )
            raw = self.call(self.settings.arbitrum_multicall3_address, calldata, block)
            decoded = decode_try_aggregate_result(raw)
            if len(decoded) != len(addresses) or any(
                not ok or len(value) != 32 for ok, value in decoded
            ):
                raise OLPProviderError("Multicall returned incomplete balance results")
            return [int.from_bytes(value, "big") for _, value in decoded]
        except OLPProviderError:
            # Public RPCs intermittently reject a large eth_call even after HTTP
            # retries.  Split only the failed batch and preserve address order;
            # the snapshot remains all-or-nothing if a 50-address batch fails.
            if len(addresses) <= 50:
                raise
            midpoint = len(addresses) // 2
            return self.balances(addresses[:midpoint], block) + self.balances(
                addresses[midpoint:], block
            )


def _id(*parts: object) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "carryscope:olp:" + ":".join(map(str, parts))))


def _block_time(block: dict[str, Any]) -> datetime:
    timestamp = datetime.fromtimestamp(int(str(block["timestamp"]), 16), UTC)
    if timestamp < MIN_VALID_BLOCK_TIME or timestamp > datetime.now(UTC) + timedelta(days=1):
        raise OLPProviderError("RPC returned an invalid block timestamp")
    return timestamp


def _usable_log_timestamp(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        timestamp = datetime.fromtimestamp(int(value, 16), UTC)
    except (ValueError, OverflowError, OSError):
        return False
    return MIN_VALID_BLOCK_TIME <= timestamp <= datetime.now(UTC) + timedelta(days=1)


def _serializable_log(log: dict[str, Any]) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(json.dumps(log)))


def _metric_value(session: Session, key: str) -> OLPMetricSnapshot | None:
    return session.scalar(
        select(OLPMetricSnapshot)
        .where(
            OLPMetricSnapshot.metric_key == key,
            OLPMetricSnapshot.calculation_version == CALCULATION_VERSION,
        )
        .order_by(
            OLPMetricSnapshot.timestamp.desc(),
            OLPMetricSnapshot.calculation_version.desc(),
        )
        .limit(1)
    )


def anomaly_dedupe_key(
    kind: str, entity: str, tx_hash: str | None, *, include_tx: bool = True
) -> str:
    """Return a stable alert identity without confusing events with entities."""
    return f"{kind}:{entity}:{tx_hash if include_tx and tx_hash else ''}"


def checkpoint_covers_block(checkpoint: OLPIndexerCheckpoint | None, block_number: int) -> bool:
    """True only when a history stream can support a metric at this block."""
    return bool(
        checkpoint is not None
        and checkpoint.status == "CAUGHT_UP"
        and checkpoint.last_confirmed_block is not None
        and checkpoint.last_confirmed_block >= block_number
    )


def olp_injection_source_summary(
    events: Sequence[ClearingEvent],
    *,
    core_address: str,
    wallet_roles: Mapping[str, str],
) -> dict[str, Any]:
    """Separate direct Core OLP injections from events with unresolved sources.

    The ``OLPToPoolTransfer`` event name does not prove that its ``olpWallet``
    argument is the configured Core OLP vault.  Amounts remain chain-verified,
    while the source relationship must be represented independently.
    """
    normalized_core = normalize_address(core_address)
    direct_core = Decimal(0)
    unverified = Decimal(0)
    unverified_addresses: set[str] = set()
    known_non_core = Decimal(0)
    for event in events:
        amount = event.party_one_amount or Decimal(0)
        source = normalize_address(event.party_one) if event.party_one else None
        if source == normalized_core:
            direct_core += amount
            continue
        role = wallet_roles.get(source, "unknown") if source else "unknown"
        if role == "loss_refund":
            known_non_core += amount
            continue
        unverified += amount
        if source:
            unverified_addresses.add(source)
    return {
        "direct_core": direct_core,
        "unverified": unverified,
        "known_non_core": known_non_core,
        "unverified_addresses": sorted(unverified_addresses),
    }


def previous_utc_day_window(as_of: datetime) -> tuple[datetime, datetime]:
    """Return the previous complete UTC day as a left-closed, right-open interval."""

    utc_as_of = as_of.astimezone(UTC)
    current_day_start = datetime(
        utc_as_of.year,
        utc_as_of.month,
        utc_as_of.day,
        tzinfo=UTC,
    )
    return current_day_start - timedelta(days=1), current_day_start


def settlement_daily_activity_counts(
    session: Session,
    window_start: datetime,
    window_end: datetime,
) -> tuple[int, int]:
    """Count unique new and active Settlement Pool addresses in a UTC day."""

    new_pools = int(
        session.scalar(
            select(func.count(func.distinct(SettlementPool.pool_address))).where(
                SettlementPool.chain_created_at >= window_start,
                SettlementPool.chain_created_at < window_end,
            )
        )
        or 0
    )
    injection_pools = set(
        session.scalars(
            select(ClearingEvent.pool_address).where(
                ClearingEvent.event_type == "olp_to_pool_transfer",
                ClearingEvent.block_timestamp >= window_start,
                ClearingEvent.block_timestamp < window_end,
                ClearingEvent.pool_address.is_not(None),
            )
        )
    )
    return_pools = set(
        session.scalars(
            select(ERC20Flow.from_address).where(
                ERC20Flow.block_timestamp >= window_start,
                ERC20Flow.block_timestamp < window_end,
                ERC20Flow.from_role == "settlement_pool",
                ERC20Flow.to_role == "core_olp",
            )
        )
    )
    return new_pools, len(injection_pools | return_pools)


def settlement_daily_user_deposits(
    session: Session,
    window_start: datetime,
    window_end: datetime,
) -> dict[str, Any]:
    """Summarize ordinary depositUSDC evidence for one complete UTC day."""

    usdc_quantum = Decimal("0.000001")

    events = list(
        session.scalars(
            select(OLPUserDepositEvent).where(
                OLPUserDepositEvent.block_timestamp >= window_start,
                OLPUserDepositEvent.block_timestamp < window_end,
            )
        )
    )
    verified = [
        event
        for event in events
        if event.quality_status == "PASS" and event.classification == "VERIFIED_USER_SIDE"
    ]
    unclassified = [
        event
        for event in events
        if event.quality_status == "PASS" and event.classification == "UNCLASSIFIED"
    ]
    failed = [event for event in events if event.quality_status != "PASS"]
    return {
        "verified_usdc": sum(
            (event.amount_usdc or Decimal(0) for event in verified),
            start=Decimal(0),
        ).quantize(usdc_quantum),
        "verified_event_count": len(verified),
        "verified_source_addresses": len({event.depositor_address for event in verified}),
        "unclassified_usdc": sum(
            (event.amount_usdc or Decimal(0) for event in unclassified),
            start=Decimal(0),
        ).quantize(usdc_quantum),
        "unclassified_event_count": len(unclassified),
        "unclassified_source_addresses": len({event.depositor_address for event in unclassified}),
        "failed_event_count": len(failed),
        "coverage": "ORDINARY_DEPOSIT_USDC_ONLY",
    }


class OLPIndexer:
    JOBS = {
        "logs",
        "pool-created",
        "protocol-events",
        "pool-returns",
        "core-flows",
        "receipt-flows",
        "user-deposits",
        "wallet-balances",
        "balances",
        "stats",
        "listings",
        "aggregate",
        "reconcile",
        "repair-timestamps",
    }

    def __init__(
        self, settings: Settings, rpc: ArbitrumRPC | None = None, database_url: str | None = None
    ) -> None:
        self.settings = settings
        self.engine = create_engine(
            database_url or settings.database_ingest_url, pool_pre_ping=True, poolclass=NullPool
        )
        self.rpc = rpc or ArbitrumRPC(settings)
        self._block_cache: dict[int, dict[str, Any]] = {}

    def close(self) -> None:
        self.rpc.close()
        self.engine.dispose()

    def run(self, job: str) -> dict[str, Any]:
        if job not in self.JOBS:
            raise ValueError(f"unknown OLP job: {job}")
        if job in {
            "logs",
            "pool-created",
            "protocol-events",
            "pool-returns",
            "core-flows",
            "user-deposits",
            "wallet-balances",
            "balances",
            "reconcile",
            "repair-timestamps",
        }:
            self.rpc.validate()
        if job == "logs":
            pools = self._index_pool_created()
            protocol = self._index_protocol_events()
            returns = self._index_pool_returns()
            return {"job": job, "pools": pools, "protocol": protocol, "pool_returns": returns}
        if job == "pool-created":
            return self._index_pool_created()
        if job == "protocol-events":
            return self._index_protocol_events()
        if job == "pool-returns":
            return self._index_pool_returns()
        if job == "core-flows":
            return self._index_core_external_flows()
        if job == "receipt-flows":
            return self._index_receipt_flows()
        if job == "user-deposits":
            return self._index_user_deposits()
        if job == "wallet-balances":
            return self._snapshot_monitored_wallets()
        if job == "balances":
            return self._snapshot_balances()
        if job == "stats":
            return self._capture_stats(listing_history=False)
        if job == "listings":
            return self._capture_stats(listing_history=True)
        if job == "reconcile":
            return self._reconcile_historical_events()
        if job == "repair-timestamps":
            return self._repair_invalid_timestamps()
        return self._aggregate()

    def _block(self, number: int) -> dict[str, Any]:
        if number not in self._block_cache:
            self._block_cache[number] = self.rpc.block(number)
        return self._block_cache[number]

    def _prefetch_log_blocks(self, logs: Sequence[dict[str, Any]]) -> None:
        numbers: set[int] = set()
        for log in logs:
            number = int(str(log["blockNumber"]), 16)
            if number in self._block_cache:
                continue
            timestamp = log.get("blockTimestamp")
            block_hash = log.get("blockHash")
            if _usable_log_timestamp(timestamp) and isinstance(block_hash, str):
                self._block_cache[number] = {
                    "number": log["blockNumber"],
                    "hash": block_hash,
                    "timestamp": timestamp,
                }
                continue
            numbers.add(number)
        if not numbers:
            return
        ordered_numbers = sorted(numbers)
        for number, block in zip(
            ordered_numbers,
            self.rpc.blocks(ordered_numbers),
            strict=True,
        ):
            self._block_cache[number] = block

    def _repair_invalid_timestamps(self) -> dict[str, Any]:
        """Repair derived timestamps polluted by RPC log blockTimestamp=0x0.

        Raw JSON stays unchanged as source evidence. The job is bounded and
        re-entrant so it can safely run against a public RPC until no invalid
        derived timestamps remain.
        """
        cutoff = MIN_VALID_BLOCK_TIME
        total_blocks = 0
        total_rows = 0
        remaining = 0
        with Session(self.engine) as session:
            if not self._try_job_lock(session, "repair-timestamps"):
                return {"job": "repair-timestamps", "status": "LOCKED"}
            for _ in range(self.settings.olp_timestamp_repair_max_batches):
                block_numbers = list(
                    session.scalars(
                        text(
                            """
                            SELECT block_number FROM (
                                SELECT block_number FROM clearing_events WHERE block_timestamp < :cutoff
                                UNION
                                SELECT block_number FROM erc20_flows WHERE block_timestamp < :cutoff
                                UNION
                                SELECT created_block AS block_number FROM settlement_pools WHERE chain_created_at < :cutoff
                                UNION
                                SELECT first_seen_block AS block_number FROM settlement_pool_parties WHERE first_seen_at < :cutoff
                            ) invalid_blocks
                            ORDER BY block_number
                            LIMIT :batch_size
                            """
                        ).bindparams(
                            cutoff=cutoff,
                            batch_size=self.settings.olp_timestamp_repair_batch_size,
                        )
                    )
                )
                if not block_numbers:
                    break
                blocks = self.rpc.blocks(block_numbers)
                fixes = [
                    {
                        "block_number": number,
                        "block_timestamp": _block_time(block).isoformat(),
                    }
                    for number, block in zip(block_numbers, blocks, strict=True)
                ]
                payload = json.dumps(fixes, separators=(",", ":"))
                statements = (
                    "UPDATE clearing_events target SET block_timestamp = fixes.block_timestamp FROM fixes WHERE target.block_number = fixes.block_number AND target.block_timestamp < :cutoff",
                    "UPDATE erc20_flows target SET block_timestamp = fixes.block_timestamp FROM fixes WHERE target.block_number = fixes.block_number AND target.block_timestamp < :cutoff",
                    "UPDATE settlement_pools target SET chain_created_at = fixes.block_timestamp FROM fixes WHERE target.created_block = fixes.block_number AND target.chain_created_at < :cutoff",
                    "UPDATE settlement_pool_parties target SET first_seen_at = fixes.block_timestamp FROM fixes WHERE target.first_seen_block = fixes.block_number AND target.first_seen_at < :cutoff",
                    "UPDATE wallet_registry target SET created_at = fixes.block_timestamp, updated_at = fixes.block_timestamp FROM settlement_pools pool JOIN fixes ON pool.created_block = fixes.block_number WHERE target.chain = 'arbitrum' AND target.role = 'settlement_pool' AND target.address = pool.pool_address AND target.created_at < :cutoff",
                )
                # These two history tables are normally append-only. Disable
                # only their mutation guards inside this correction
                # transaction; PostgreSQL rolls the ALTER statements back if
                # any update fails, and raw_json remains untouched.
                session.execute(
                    text("ALTER TABLE clearing_events DISABLE TRIGGER clearing_events_immutable")
                )
                session.execute(
                    text("ALTER TABLE erc20_flows DISABLE TRIGGER erc20_flows_immutable")
                )
                for statement in statements:
                    result = session.execute(
                        text(
                            "WITH fixes AS ("
                            "SELECT block_number, block_timestamp "
                            "FROM jsonb_to_recordset(CAST(:payload AS jsonb)) "
                            "AS item(block_number bigint, block_timestamp timestamptz)"
                            ") " + statement
                        ),
                        {"payload": payload, "cutoff": cutoff},
                    )
                    total_rows += int(cast(Any, result).rowcount or 0)
                session.execute(
                    text("ALTER TABLE clearing_events ENABLE TRIGGER clearing_events_immutable")
                )
                session.execute(
                    text("ALTER TABLE erc20_flows ENABLE TRIGGER erc20_flows_immutable")
                )
                session.commit()
                total_blocks += len(block_numbers)

            remaining = int(
                session.scalar(
                    text(
                        """
                        SELECT count(*) FROM (
                            SELECT block_number FROM clearing_events WHERE block_timestamp < :cutoff
                            UNION
                            SELECT block_number FROM erc20_flows WHERE block_timestamp < :cutoff
                            UNION
                            SELECT created_block AS block_number FROM settlement_pools WHERE chain_created_at < :cutoff
                            UNION
                            SELECT first_seen_block AS block_number FROM settlement_pool_parties WHERE first_seen_at < :cutoff
                        ) invalid_blocks
                        """
                    ).bindparams(cutoff=cutoff)
                )
                or 0
            )
            key = anomaly_dedupe_key("INVALID_BLOCK_TIMESTAMP", "olp-ledger", None)
            anomaly = session.scalar(select(OLPAnomaly).where(OLPAnomaly.dedupe_key == key))
            now = datetime.now(UTC)
            if anomaly is None:
                anomaly = OLPAnomaly(
                    id=_id("anomaly", key),
                    dedupe_key=key,
                    timestamp=now,
                    severity="WARNING",
                    type="INVALID_BLOCK_TIMESTAMP",
                    entity="olp-ledger",
                    expected="0",
                    actual=str(remaining),
                    details={},
                    resolved=remaining == 0,
                    resolved_at=now if remaining == 0 else None,
                )
                session.add(anomaly)
            else:
                anomaly.timestamp = now
                anomaly.actual = str(remaining)
                anomaly.details = {
                    "repaired_blocks_this_run": total_blocks,
                    "repaired_rows_this_run": total_rows,
                }
                anomaly.resolved = remaining == 0
                anomaly.resolved_at = now if remaining == 0 else None
            session.commit()
        return {
            "job": "repair-timestamps",
            "status": "COMPLETE" if remaining == 0 else "PARTIAL",
            "repaired_blocks": total_blocks,
            "repaired_rows": total_rows,
            "remaining_invalid_blocks": remaining,
        }

    def _anomaly(
        self,
        session: Session,
        kind: str,
        entity: str,
        *,
        expected: str | None = None,
        actual: str | None = None,
        tx_hash: str | None = None,
        severity: str = "INFO",
        details: dict[str, Any] | None = None,
        dedupe_by_tx: bool = True,
    ) -> None:
        key = anomaly_dedupe_key(kind, entity, tx_hash, include_tx=dedupe_by_tx)
        row = session.scalar(select(OLPAnomaly).where(OLPAnomaly.dedupe_key == key))
        now = datetime.now(UTC)
        if row is None:
            session.add(
                OLPAnomaly(
                    id=_id("anomaly", key),
                    dedupe_key=key,
                    timestamp=now,
                    severity=severity,
                    type=kind,
                    entity=entity,
                    expected=expected,
                    actual=actual,
                    tx_hash=tx_hash,
                    details=details or {},
                    resolved=False,
                    resolved_at=None,
                )
            )
        else:
            row.timestamp = now
            row.severity = severity
            row.expected = expected
            row.actual = actual
            row.tx_hash = tx_hash
            row.details = details or {}
            row.resolved = False
            row.resolved_at = None

    def _try_job_lock(self, session: Session, key: str) -> bool:
        """Prevent orphaned or overlapping containers from processing one stream twice."""
        if self.engine.dialect.name != "postgresql":
            return True
        acquired = session.scalar(
            text("SELECT pg_try_advisory_lock(hashtext(:key))"),
            {"key": f"carryscope:olp:{key}"},
        )
        return bool(acquired)

    @staticmethod
    def _insert_values(row: Any) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for column in row.__table__.columns:
            value = getattr(row, column.name)
            if value is None and column.default is not None:
                continue
            values[column.name] = value
        return values

    def _insert_clearing_event(self, session: Session, event: ClearingEvent) -> bool:
        if self.engine.dialect.name == "postgresql":
            statement = (
                pg_insert(ClearingEvent)
                .values(**self._insert_values(event))
                .on_conflict_do_nothing(constraint="uq_clearing_event_log")
                .returning(ClearingEvent.id)
            )
            return session.scalar(statement) is not None
        if session.get(ClearingEvent, event.id) is not None:
            return False
        session.add(event)
        session.flush()
        return True

    def _insert_erc20_flow(self, session: Session, flow: ERC20Flow) -> bool:
        if self.engine.dialect.name == "postgresql":
            statement = (
                pg_insert(ERC20Flow)
                .values(**self._insert_values(flow))
                .on_conflict_do_nothing(constraint="uq_erc20_flow_log")
                .returning(ERC20Flow.id)
            )
            return session.scalar(statement) is not None
        if session.get(ERC20Flow, flow.id) is not None:
            return False
        session.add(flow)
        session.flush()
        return True

    def _insert_core_external_flow(self, session: Session, flow: CoreOLPExternalFlow) -> bool:
        if self.engine.dialect.name == "postgresql":
            statement = (
                pg_insert(CoreOLPExternalFlow)
                .values(**self._insert_values(flow))
                .on_conflict_do_nothing(constraint="uq_core_olp_external_flow")
                .returning(CoreOLPExternalFlow.id)
            )
            return session.scalar(statement) is not None
        if session.get(CoreOLPExternalFlow, flow.id) is not None:
            return False
        session.add(flow)
        session.flush()
        return True

    def _insert_user_deposit_event(self, session: Session, event: OLPUserDepositEvent) -> bool:
        if self.engine.dialect.name == "postgresql":
            statement = (
                pg_insert(OLPUserDepositEvent)
                .values(**self._insert_values(event))
                .on_conflict_do_nothing(constraint="uq_olp_user_deposit_event")
                .returning(OLPUserDepositEvent.id)
            )
            return session.scalar(statement) is not None
        if session.get(OLPUserDepositEvent, event.id) is not None:
            return False
        session.add(event)
        session.flush()
        return True

    def _checkpoint(
        self,
        session: Session,
        stream: str,
        *,
        start_block: int | None = None,
        coverage_start_at: datetime | None = None,
    ) -> OLPIndexerCheckpoint:
        row = session.scalar(
            select(OLPIndexerCheckpoint).where(OLPIndexerCheckpoint.stream == stream)
        )
        if row is None:
            row = OLPIndexerCheckpoint(
                id=_id("checkpoint", stream),
                stream=stream,
                next_block=start_block or self.settings.olp_backfill_start_block,
                last_confirmed_block=None,
                last_confirmed_block_hash=None,
                chunk_size=self.settings.olp_log_chunk_initial,
                status="BACKFILLING",
                parser_version=PARSER_VERSION,
                coverage_start_block=start_block or self.settings.olp_backfill_start_block,
                coverage_start_at=coverage_start_at,
                updated_at=datetime.now(UTC),
                error=None,
            )
            session.add(row)
            session.flush()
        if row.last_confirmed_block is not None and row.last_confirmed_block_hash:
            current_hash = str(self._block(row.last_confirmed_block)["hash"]).lower()
            if current_hash != row.last_confirmed_block_hash.lower():
                row.status = "PAUSED_REORG"
                self._anomaly(
                    session,
                    "INDEXER_GAP",
                    stream,
                    expected=row.last_confirmed_block_hash,
                    actual=current_hash,
                    severity="ERROR",
                )
                session.commit()
                raise OLPProviderError(f"deep reorg detected for {stream}")
        return row

    def _scan(
        self,
        stream: str,
        address: str | None,
        topics: list[Any],
        process: Any,
        *,
        start_block: int | None = None,
        coverage_start_at: datetime | None = None,
    ) -> dict[str, Any]:
        rows = 0
        with self.engine.connect() as connection, Session(bind=connection) as session:
            if not self._try_job_lock(session, stream):
                return {
                    "rows_written": 0,
                    "next_block": None,
                    "safe_head": None,
                    "status": "LOCKED",
                    "chunks": 0,
                }
            checkpoint = self._checkpoint(
                session,
                stream,
                start_block=start_block,
                coverage_start_at=coverage_start_at,
            )
            safe_head = self.rpc.latest_block() - self.settings.arbitrum_safe_block_lag
            stream_chunk_max = (
                self.settings.olp_protocol_log_chunk_max
                if stream == "protocol_events"
                else self.settings.olp_log_chunk_max
            )
            checkpoint.chunk_size = min(checkpoint.chunk_size, stream_chunk_max)
            chunks = 0
            while (
                checkpoint.next_block <= safe_head
                and chunks < self.settings.olp_log_max_chunks_per_stream
            ):
                start = checkpoint.next_block
                end = min(safe_head, start + checkpoint.chunk_size - 1)
                try:
                    logs = self.rpc.logs(address, topics, start, end)
                    self._prefetch_log_blocks(logs)
                except OLPProviderError as error:
                    if checkpoint.chunk_size > 100:
                        checkpoint.chunk_size = max(100, checkpoint.chunk_size // 2)
                        checkpoint.error = {"reason": "RPC_RANGE_REDUCED"}
                        session.commit()
                        continue
                    checkpoint.status = "FAILED"
                    checkpoint.error = {"reason": type(error).__name__}
                    session.commit()
                    raise
                for log in logs:
                    rows += int(bool(process(session, log)))
                confirmed = self._block(end)
                checkpoint.last_confirmed_block = end
                checkpoint.last_confirmed_block_hash = str(confirmed["hash"]).lower()
                checkpoint.next_block = end + 1
                checkpoint.chunk_size = min(
                    stream_chunk_max,
                    max(100, int(checkpoint.chunk_size * 1.2)),
                )
                checkpoint.status = (
                    "CAUGHT_UP" if checkpoint.next_block > safe_head else "BACKFILLING"
                )
                checkpoint.updated_at = datetime.now(UTC)
                checkpoint.error = None
                session.commit()
                chunks += 1
            return {
                "rows_written": rows,
                "next_block": checkpoint.next_block,
                "safe_head": safe_head,
                "status": checkpoint.status,
                "chunks": chunks,
            }

    def _index_pool_created(self) -> dict[str, Any]:
        def process(session: Session, log: dict[str, Any]) -> bool:
            decoded = decode_pool_created(log)
            address = decoded["pool_address"]
            if (
                session.scalar(
                    select(SettlementPool.id).where(SettlementPool.pool_address == address)
                )
                is not None
            ):
                return False
            block_number = int(str(log["blockNumber"]), 16)
            block = self._block(block_number)
            timestamp = _block_time(block)
            tx_hash = str(log["transactionHash"]).lower()
            block_hash = str(log["blockHash"]).lower()
            expected_creator = normalize_address(self.settings.olp_vault_address)
            if not is_expected_pool_creator(decoded["creator_address"], expected_creator):
                self._anomaly(
                    session,
                    "UNEXPECTED_POOL_CREATOR",
                    address,
                    expected=expected_creator,
                    actual=decoded["creator_address"],
                    tx_hash=tx_hash,
                    severity="WARNING",
                    details={
                        "pool_address": address,
                        "creator_address": decoded["creator_address"],
                        "classification": "NON_CORE_OLP_POOL_CREATOR",
                    },
                    dedupe_by_tx=False,
                )
            session.add(
                SettlementPool(
                    id=_id("pool", address),
                    pool_address=address,
                    pool_uuid_decimal=Decimal(decoded["pool_uuid"]),
                    pool_uuid_string=decoded["pool_uuid_string"],
                    creator_address=decoded["creator_address"],
                    created_block=block_number,
                    created_tx=tx_hash,
                    block_hash=block_hash,
                    chain_created_at=timestamp,
                    initial_other_addresses=decoded["other_addresses"],
                    creation_rfq_uuid_decimal=Decimal(decoded["rfq_uuid"])
                    if decoded["rfq_uuid"]
                    else None,
                    creation_rfq_uuid_string=decoded["rfq_uuid_string"],
                    creation_parent_quote_uuid_decimal=Decimal(decoded["parent_quote_uuid"])
                    if decoded["parent_quote_uuid"]
                    else None,
                    creation_parent_quote_uuid_string=decoded["parent_quote_uuid_string"],
                    active=True,
                )
            )
            session.add(
                WalletRegistry(
                    id=_id("wallet", "arbitrum", address),
                    address=address,
                    chain="arbitrum",
                    role="settlement_pool",
                    label="Settlement Pool",
                    source="factory_event",
                    confidence="official",
                    created_at=timestamp,
                    updated_at=timestamp,
                )
            )
            for party in decoded["other_addresses"]:
                session.add(
                    SettlementPoolParty(
                        id=_id("party", address, party),
                        pool_address=address,
                        party_address=party,
                        source="pool_created",
                        first_seen_block=block_number,
                        first_seen_tx=tx_hash,
                        first_seen_at=timestamp,
                    )
                )
            event = ClearingEvent(
                id=_id("event", tx_hash, int(str(log["logIndex"]), 16)),
                chain_id=self.settings.arbitrum_chain_id,
                block_number=block_number,
                block_hash=block_hash,
                block_timestamp=timestamp,
                tx_hash=tx_hash,
                log_index=int(str(log["logIndex"]), 16),
                event_type="pool_created",
                pool_address=address,
                party_one=decoded["creator_address"],
                party_two=None,
                party_one_amount_raw=None,
                party_two_amount_raw=None,
                party_one_amount=None,
                party_two_amount=None,
                pool_uuid_decimal=Decimal(decoded["pool_uuid"]),
                pool_uuid_string=decoded["pool_uuid_string"],
                rfq_uuid_decimal=Decimal(decoded["rfq_uuid"]) if decoded["rfq_uuid"] else None,
                rfq_uuid_string=decoded["rfq_uuid_string"],
                parent_quote_uuid_decimal=Decimal(decoded["parent_quote_uuid"])
                if decoded["parent_quote_uuid"]
                else None,
                parent_quote_uuid_string=decoded["parent_quote_uuid_string"],
                source_address=normalize_address(self.settings.settlement_pool_factory_address),
                reconciled=None,
                reconciliation_difference_raw=None,
                parser_version=PARSER_VERSION,
                raw_json=_serializable_log(log),
            )
            self._insert_clearing_event(session, event)
            return True

        return self._scan(
            "pool_created",
            self.settings.settlement_pool_factory_address,
            [POOL_CREATED_TOPIC],
            process,
        )

    def _wallet_role(self, session: Session, address: str) -> str:
        row = session.scalar(
            select(WalletRegistry).where(
                WalletRegistry.chain == "arbitrum",
                WalletRegistry.address == normalize_address(address),
            )
        )
        return row.role if row else "unknown"

    def _record_transfer(self, session: Session, log: dict[str, Any], timestamp: datetime) -> bool:
        tx_hash = str(log["transactionHash"]).lower()
        log_index = int(str(log["logIndex"]), 16)
        block_number = int(str(log["blockNumber"]), 16)
        if timestamp < MIN_VALID_BLOCK_TIME or timestamp > datetime.now(UTC) + timedelta(days=1):
            timestamp = _block_time(self._block(block_number))
        existing = session.scalar(
            select(ERC20Flow).where(
                ERC20Flow.chain_id == self.settings.arbitrum_chain_id,
                ERC20Flow.tx_hash == tx_hash,
                ERC20Flow.log_index == log_index,
            )
        )
        if existing:
            return False
        decoded = decode_transfer(log)
        row = ERC20Flow(
            id=_id("flow", tx_hash, log_index),
            chain_id=self.settings.arbitrum_chain_id,
            block_number=block_number,
            block_hash=str(log["blockHash"]).lower(),
            block_timestamp=timestamp,
            tx_hash=tx_hash,
            log_index=log_index,
            from_address=decoded["from_address"],
            to_address=decoded["to_address"],
            amount_raw=Decimal(decoded["amount_raw"]),
            amount_usdc=decoded["amount_usdc"],
            from_role=self._wallet_role(session, decoded["from_address"]),
            to_role=self._wallet_role(session, decoded["to_address"]),
        )
        return self._insert_erc20_flow(session, row)

    def _evaluate_olp_event(
        self,
        session: Session,
        event: ClearingEvent,
        source: str,
        pool: str,
        amount: int,
    ) -> dict[str, Any]:
        receipt = self.rpc.receipt(event.tx_hash)
        decoded_transfers: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for raw in cast(list[dict[str, Any]], receipt.get("logs", [])):
            if str(raw.get("address", "")).lower() != normalize_address(
                self.settings.olp_usdc_contract
            ):
                continue
            try:
                transfer = decode_transfer(raw)
            except ValueError:
                continue
            decoded_transfers.append((raw, transfer))
        result = reconcile_olp_transfers(
            [item for _, item in decoded_transfers],
            source=source,
            pool=pool,
            oracle=self.settings.variational_oracle_address,
            expected_amount_raw=amount,
            receipt_status=cast(str | int | None, receipt.get("status")),
            receipt_to=cast(str | None, receipt.get("to")),
        )
        involved = {
            normalize_address(source),
            normalize_address(pool),
            normalize_address(self.settings.variational_oracle_address),
        }
        for raw, transfer in decoded_transfers:
            if transfer["from_address"] in involved or transfer["to_address"] in involved:
                self._record_transfer(session, raw, event.block_timestamp)
        return result

    def _reconcile_olp_event(
        self,
        session: Session,
        event: ClearingEvent,
        source: str,
        pool: str,
        amount: int,
    ) -> dict[str, Any]:
        if object_session(event) is not None:
            raise OLPProviderError(
                "OLP transfer reconciliation must finish before the clearing event is inserted"
            )
        result = self._evaluate_olp_event(session, event, source, pool, amount)
        event.reconciled = result["status"] == "PASS"
        event.reconciliation_difference_raw = Decimal(result["difference_raw"])
        if not event.reconciled:
            self._anomaly(
                session,
                "EVENT_TRANSFER_MISMATCH",
                pool,
                expected=str(amount),
                actual=str(result["matched_amount_raw"]),
                tx_hash=event.tx_hash,
                severity="WARNING",
                details={
                    "reconciliation_path": result["reconciliation_path"],
                    "direct_amount_raw": str(result["direct_amount_raw"]),
                    "source_to_oracle_amount_raw": str(result["source_to_oracle_amount_raw"]),
                    "oracle_to_pool_amount_raw": str(result["oracle_to_pool_amount_raw"]),
                    "calculation_version": RECONCILIATION_VERSION,
                },
            )
        return result

    def _append_reconciliation_result(
        self,
        session: Session,
        event: ClearingEvent,
        result: dict[str, Any],
    ) -> OLPReconciliationResult:
        row = OLPReconciliationResult(
            id=_id("reconciliation", event.id, RECONCILIATION_VERSION),
            clearing_event_id=event.id,
            chain_id=event.chain_id,
            tx_hash=event.tx_hash,
            log_index=event.log_index,
            status=str(result["status"]),
            reconciliation_path=str(result["reconciliation_path"]),
            expected_amount_raw=Decimal(result["expected_amount_raw"]),
            matched_amount_raw=Decimal(result["matched_amount_raw"]),
            direct_amount_raw=Decimal(result["direct_amount_raw"]),
            source_to_oracle_amount_raw=Decimal(result["source_to_oracle_amount_raw"]),
            oracle_to_pool_amount_raw=Decimal(result["oracle_to_pool_amount_raw"]),
            difference_raw=Decimal(result["difference_raw"]),
            receipt_status=cast(str | None, result["receipt_status"]),
            receipt_to=cast(str | None, result["receipt_to"]),
            calculation_version=RECONCILIATION_VERSION,
            evidence={"transfer_count": int(result["transfer_count"])},
        )
        session.add(row)
        return row

    def _record_receipt_flows(
        self,
        session: Session,
        tx_hash: str,
        timestamp: datetime,
        pools: set[str],
        receipt: dict[str, Any] | None = None,
    ) -> int:
        receipt = receipt or self.rpc.receipt(tx_hash)
        written = 0
        for raw in cast(list[dict[str, Any]], receipt.get("logs", [])):
            if str(raw.get("address", "")).lower() != normalize_address(
                self.settings.olp_usdc_contract
            ):
                continue
            try:
                transfer = decode_transfer(raw)
            except ValueError:
                continue
            if pools.intersection({transfer["from_address"], transfer["to_address"]}):
                written += int(self._record_transfer(session, raw, timestamp))
        return written

    def _index_protocol_events(self) -> dict[str, Any]:
        # In the compact/core ledger, OLPToPoolTransfer is emitted by the
        # configured Variational Oracle. Supplying the address alongside the
        # event topic lets archive RPCs use both indexes instead of searching
        # every contract for the same signature. Full mode also reads events
        # emitted by Settlement Pools, so it must remain topic-only.
        source_address = protocol_event_source_address(self.settings)
        topics = (
            [OLP_TO_POOL_TOPIC]
            if self.settings.olp_data_scope == "core"
            else [
                OLP_TO_POOL_TOPIC,
                DEPOSITED_ATOMIC_TOPIC,
                BATCH_DEPOSITED_ATOMIC_TOPIC,
                DEPOSITED_TOPIC,
                WITHDRAWN_TOPIC,
                OTHER_PARTY_ADDED_TOPIC,
            ]
        )

        def process(session: Session, log: dict[str, Any]) -> bool:
            tx_hash = str(log["transactionHash"]).lower()
            log_index = int(str(log["logIndex"]), 16)
            if (
                session.scalar(
                    select(ClearingEvent.id).where(
                        ClearingEvent.chain_id == self.settings.arbitrum_chain_id,
                        ClearingEvent.tx_hash == tx_hash,
                        ClearingEvent.log_index == log_index,
                    )
                )
                is not None
            ):
                return False
            block_number = int(str(log["blockNumber"]), 16)
            timestamp = _block_time(self._block(block_number))
            topic = str(log["topics"][0]).lower()
            if topic == OLP_TO_POOL_TOPIC:
                item = decode_olp_to_pool(log)
                event = ClearingEvent(
                    id=_id("event", tx_hash, log_index),
                    chain_id=self.settings.arbitrum_chain_id,
                    block_number=block_number,
                    block_hash=str(log["blockHash"]).lower(),
                    block_timestamp=timestamp,
                    tx_hash=tx_hash,
                    log_index=log_index,
                    event_type="olp_to_pool_transfer",
                    pool_address=item["pool_address"],
                    party_one=item["olp_wallet"],
                    party_two=item["pool_address"],
                    party_one_amount_raw=Decimal(item["amount_raw"]),
                    party_two_amount_raw=None,
                    party_one_amount=item["amount_usdc"],
                    party_two_amount=None,
                    pool_uuid_decimal=Decimal(item["pool_uuid"]) if item["pool_uuid"] else None,
                    pool_uuid_string=item["pool_uuid_string"],
                    rfq_uuid_decimal=Decimal(item["rfq_uuid"]) if item["rfq_uuid"] else None,
                    rfq_uuid_string=item["rfq_uuid_string"],
                    parent_quote_uuid_decimal=Decimal(item["parent_quote_uuid"])
                    if item["parent_quote_uuid"]
                    else None,
                    parent_quote_uuid_string=item["parent_quote_uuid_string"],
                    source_address=normalize_address(str(log["address"])),
                    reconciled=None,
                    reconciliation_difference_raw=None,
                    parser_version=PARSER_VERSION,
                    raw_json=_serializable_log(log),
                )
                if (
                    session.scalar(
                        select(SettlementPool.id).where(
                            SettlementPool.pool_address == item["pool_address"]
                        )
                    )
                    is None
                ):
                    self._anomaly(
                        session,
                        "UNKNOWN_POOL",
                        item["pool_address"],
                        tx_hash=tx_hash,
                        severity="WARNING",
                        details={
                            "latest_tx_hash": tx_hash,
                            "classification": "POOL_LIKE_CONTRACT_WITHOUT_FACTORY_PROVENANCE",
                        },
                        dedupe_by_tx=False,
                    )
                if self._wallet_role(session, item["olp_wallet"]) == "unknown":
                    self._anomaly(
                        session,
                        "NEW_POOL_FUNDING_SOURCE",
                        item["olp_wallet"],
                        tx_hash=tx_hash,
                        severity="WARNING",
                        details={
                            "latest_tx_hash": tx_hash,
                            "classification": "UNVERIFIED_SOURCE_ADDRESS",
                        },
                        dedupe_by_tx=False,
                    )
                return self._insert_clearing_event(session, event)
            item = decode_settlement_event(log)
            pool = item["pool_address"]
            if (
                session.scalar(select(SettlementPool.id).where(SettlementPool.pool_address == pool))
                is None
            ):
                self._anomaly(
                    session,
                    "UNKNOWN_POOL",
                    pool,
                    tx_hash=tx_hash,
                    severity="WARNING",
                    details={
                        "latest_tx_hash": tx_hash,
                        "classification": "POOL_LIKE_CONTRACT_WITHOUT_FACTORY_PROVENANCE",
                    },
                    dedupe_by_tx=False,
                )
                return False
            rfq = int(item.get("rfq_uuid", 0))
            parent = int(item.get("parent_quote_uuid", 0))
            amount_one = item.get("party_one_amount_raw")
            amount_two = item.get("party_two_amount_raw")
            event = ClearingEvent(
                id=_id("event", tx_hash, log_index),
                chain_id=self.settings.arbitrum_chain_id,
                block_number=block_number,
                block_hash=str(log["blockHash"]).lower(),
                block_timestamp=timestamp,
                tx_hash=tx_hash,
                log_index=log_index,
                event_type=item["event_type"],
                pool_address=pool,
                party_one=item.get("party_one"),
                party_two=item.get("party_two"),
                party_one_amount_raw=Decimal(amount_one) if amount_one is not None else None,
                party_two_amount_raw=Decimal(amount_two) if amount_two is not None else None,
                party_one_amount=raw_usdc(int(amount_one)) if amount_one is not None else None,
                party_two_amount=raw_usdc(int(amount_two)) if amount_two is not None else None,
                pool_uuid_decimal=None,
                pool_uuid_string=None,
                rfq_uuid_decimal=Decimal(rfq) if rfq else None,
                rfq_uuid_string=uint128_to_uuid(rfq),
                parent_quote_uuid_decimal=Decimal(parent) if parent else None,
                parent_quote_uuid_string=uint128_to_uuid(parent),
                source_address=normalize_address(str(log["address"])),
                reconciled=None,
                reconciliation_difference_raw=None,
                parser_version=PARSER_VERSION,
                raw_json={
                    **_serializable_log(log),
                    "atomic_quote_count": int(item.get("atomic_quote_count", 0)),
                },
            )
            if not self._insert_clearing_event(session, event):
                return False
            if item["event_type"] == "other_party_added" and item.get("party_one"):
                party = str(item["party_one"])
                if (
                    session.scalar(
                        select(SettlementPoolParty.id).where(
                            SettlementPoolParty.pool_address == pool,
                            SettlementPoolParty.party_address == party,
                        )
                    )
                    is None
                ):
                    session.add(
                        SettlementPoolParty(
                            id=_id("party", pool, party),
                            pool_address=pool,
                            party_address=party,
                            source="other_party_added",
                            first_seen_block=block_number,
                            first_seen_tx=tx_hash,
                            first_seen_at=timestamp,
                        )
                    )
            return True

        result = self._scan("protocol_events", source_address, [[*topics]], process)
        if self.settings.olp_data_scope == "core":
            with Session(self.engine) as session:
                checkpoint = session.scalar(
                    select(OLPIndexerCheckpoint).where(
                        OLPIndexerCheckpoint.stream == "protocol_events"
                    )
                )
                if checkpoint is not None:
                    checkpoint.parser_version = CORE_LEDGER_PARSER_VERSION
                    session.commit()
        result["data_scope"] = self.settings.olp_data_scope
        return result

    def _index_pool_returns(self) -> dict[str, Any]:
        core_topic = "0x" + "0" * 24 + normalize_address(self.settings.olp_vault_address)[2:]

        def process(session: Session, log: dict[str, Any]) -> bool:
            decoded = decode_transfer(log)
            if decoded["to_address"] != normalize_address(self.settings.olp_vault_address):
                return False
            if (
                session.scalar(
                    select(SettlementPool.id).where(
                        SettlementPool.pool_address == decoded["from_address"]
                    )
                )
                is None
            ):
                return False
            timestamp = _block_time(self._block(int(str(log["blockNumber"]), 16)))
            return self._record_transfer(session, log, timestamp)

        return self._scan(
            "pool_returns",
            self.settings.olp_usdc_contract,
            [TRANSFER_TOPIC, None, core_topic],
            process,
        )

    def _index_core_external_flows(self) -> dict[str, Any]:
        """Index only non-Pool USDC flows touching the official Core OLP Vault."""

        core_address = normalize_address(self.settings.olp_vault_address)
        core_topic = "0x" + "0" * 24 + core_address[2:]
        safe_head = self.rpc.latest_block() - self.settings.arbitrum_safe_block_lag
        start_block = max(
            self.settings.olp_backfill_start_block,
            safe_head - self.settings.olp_core_flow_backfill_blocks,
        )
        coverage_start_at = _block_time(self._block(start_block))

        def process(direction: str, session: Session, log: dict[str, Any]) -> bool:
            decoded = decode_transfer(log)
            if decoded["from_address"] == decoded["to_address"]:
                return False
            counterparty = (
                decoded["from_address"] if direction == "INFLOW" else decoded["to_address"]
            )
            if (
                session.scalar(
                    select(SettlementPool.id).where(SettlementPool.pool_address == counterparty)
                )
                is not None
            ):
                return False
            block_number = int(str(log["blockNumber"]), 16)
            timestamp = _block_time(self._block(block_number))
            tx_hash = str(log["transactionHash"]).lower()
            log_index = int(str(log["logIndex"]), 16)
            flow = CoreOLPExternalFlow(
                id=_id("core-external-flow", tx_hash, log_index),
                chain_id=self.settings.arbitrum_chain_id,
                block_number=block_number,
                block_hash=str(log["blockHash"]).lower(),
                block_timestamp=timestamp,
                tx_hash=tx_hash,
                log_index=log_index,
                direction=direction,
                counterparty_address=counterparty,
                counterparty_role=self._wallet_role(session, counterparty),
                amount_raw=Decimal(decoded["amount_raw"]),
                amount_usdc=decoded["amount_usdc"],
            )
            return self._insert_core_external_flow(session, flow)

        inbound = self._scan(
            "core_external_in",
            self.settings.olp_usdc_contract,
            [TRANSFER_TOPIC, None, core_topic],
            lambda session, log: process("INFLOW", session, log),
            start_block=start_block,
            coverage_start_at=coverage_start_at,
        )
        outbound = self._scan(
            "core_external_out",
            self.settings.olp_usdc_contract,
            [TRANSFER_TOPIC, core_topic, None],
            lambda session, log: process("OUTFLOW", session, log),
            start_block=start_block,
            coverage_start_at=coverage_start_at,
        )
        status = (
            "CAUGHT_UP"
            if inbound.get("status") == "CAUGHT_UP" and outbound.get("status") == "CAUGHT_UP"
            else "BACKFILLING"
        )
        return {
            "job": "core-flows",
            "status": status,
            "coverage_start_at": coverage_start_at.isoformat(),
            "inbound": inbound,
            "outbound": outbound,
        }

    def _index_user_deposits(self) -> dict[str, Any]:
        """Index only ordinary depositUSDC evidence, not every Pool settlement event."""

        rows = candidate_transactions = deposited_logs = chunks = 0
        oracle = normalize_address(self.settings.variational_oracle_address)
        excluded_roles = {
            "core_olp",
            "loss_refund",
            "treasury",
            "hedging_wallet",
            "oracle",
            "factory",
            "settlement_pool",
        }

        def paced_transactions(tx_hashes: Sequence[str]) -> list[dict[str, Any]]:
            result: list[dict[str, Any]] = []
            batch_size = self.settings.olp_user_deposit_rpc_batch_size
            for offset in range(0, len(tx_hashes), batch_size):
                result.extend(self.rpc.transactions(tx_hashes[offset : offset + batch_size]))
                if offset + batch_size < len(tx_hashes):
                    time.sleep(self.settings.olp_user_deposit_rpc_pause_seconds)
            return result

        def paced_receipts(tx_hashes: Sequence[str]) -> list[dict[str, Any]]:
            result: list[dict[str, Any]] = []
            batch_size = self.settings.olp_user_deposit_rpc_batch_size
            for offset in range(0, len(tx_hashes), batch_size):
                result.extend(self.rpc.receipts(tx_hashes[offset : offset + batch_size]))
                if offset + batch_size < len(tx_hashes):
                    time.sleep(self.settings.olp_user_deposit_rpc_pause_seconds)
            return result

        with self.engine.connect() as connection, Session(bind=connection) as session:
            if not self._try_job_lock(session, "user_deposits"):
                return {
                    "job": "user-deposits",
                    "status": "LOCKED",
                    "rows_written": 0,
                    "candidate_transactions": 0,
                    "deposited_logs": 0,
                    "chunks": 0,
                }
            safe_head = self.rpc.latest_block() - self.settings.arbitrum_safe_block_lag
            initial_start = max(
                self.settings.olp_backfill_start_block,
                safe_head - self.settings.olp_user_deposit_backfill_blocks + 1,
            )
            checkpoint = self._checkpoint(
                session,
                "user_deposits",
                start_block=initial_start,
                coverage_start_at=_block_time(self._block(initial_start)),
            )
            checkpoint.parser_version = USER_DEPOSIT_PARSER_VERSION
            checkpoint.chunk_size = min(
                checkpoint.chunk_size,
                self.settings.olp_user_deposit_log_chunk_max,
            )
            pool_rows = list(
                session.execute(
                    select(SettlementPool.pool_address, SettlementPool.pool_uuid_decimal)
                )
            )
            pool_uuids = {
                normalize_address(str(address)): int(uuid_decimal)
                for address, uuid_decimal in pool_rows
            }
            parties: dict[str, set[str]] = {}
            for pool, party in session.execute(
                select(SettlementPoolParty.pool_address, SettlementPoolParty.party_address)
            ):
                parties.setdefault(normalize_address(str(pool)), set()).add(
                    normalize_address(str(party))
                )
            wallet_roles = {
                normalize_address(row.address): row.role
                for row in session.scalars(
                    select(WalletRegistry).where(WalletRegistry.chain == "arbitrum")
                )
            }

            while (
                checkpoint.next_block <= safe_head
                and chunks < self.settings.olp_user_deposit_max_chunks_per_run
            ):
                start = checkpoint.next_block
                end = min(safe_head, start + checkpoint.chunk_size - 1)
                try:
                    logs = self.rpc.logs(None, [DEPOSITED_TOPIC], start, end)
                except OLPProviderError:
                    if checkpoint.chunk_size > 100:
                        checkpoint.chunk_size = max(100, checkpoint.chunk_size // 2)
                        checkpoint.error = {"reason": "RPC_RANGE_REDUCED"}
                        session.commit()
                        continue
                    checkpoint.status = "FAILED"
                    checkpoint.error = {"reason": "RPC_DEPOSITED_LOG_SCAN_FAILED"}
                    session.commit()
                    raise
                deposited_logs += len(logs)
                grouped: dict[str, list[dict[str, Any]]] = {}
                for log in logs:
                    grouped.setdefault(str(log["transactionHash"]).lower(), []).append(log)
                tx_hashes = sorted(grouped)
                transactions = paced_transactions(tx_hashes)
                by_hash = {
                    str(transaction["hash"]).lower(): transaction for transaction in transactions
                }
                candidate_hashes = [
                    tx_hash
                    for tx_hash in tx_hashes
                    if str(by_hash[tx_hash].get("to") or "").lower() == oracle
                    and str(by_hash[tx_hash].get("input", ""))[:10].lower() == DEPOSIT_USDC_SELECTOR
                ]
                candidate_transactions += len(candidate_hashes)
                receipts = paced_receipts(candidate_hashes)
                receipts_by_hash = {
                    str(receipt["transactionHash"]).lower(): receipt for receipt in receipts
                }

                for tx_hash in candidate_hashes:
                    transaction = by_hash[tx_hash]
                    call = decode_deposit_usdc_input(str(transaction["input"]))
                    depositor = normalize_address(str(call["sender"]))
                    matching: list[tuple[dict[str, Any], dict[str, Any]]] = []
                    for log in grouped[tx_hash]:
                        decoded = decode_settlement_event(log)
                        pool = normalize_address(str(decoded["pool_address"]))
                        if (
                            pool_uuids.get(pool) == int(call["pool_uuid"])
                            and normalize_address(str(decoded["party_one"])) == depositor
                        ):
                            matching.append((log, decoded))
                    if len(matching) != 1:
                        checkpoint.status = "FAILED"
                        checkpoint.error = {
                            "reason": "DEPOSIT_USDC_EVENT_MAPPING_NOT_UNIQUE",
                            "tx_hash": tx_hash,
                            "matching_events": len(matching),
                        }
                        checkpoint.updated_at = datetime.now(UTC)
                        session.commit()
                        raise OLPProviderError(
                            f"depositUSDC event mapping is not unique for {tx_hash}"
                        )
                    log, decoded = matching[0]
                    pool = normalize_address(str(decoded["pool_address"]))
                    amount_raw = int(decoded["party_one_amount_raw"])
                    reconciliation = reconcile_user_deposit_transfer(
                        receipts_by_hash[tx_hash],
                        token_address=self.settings.olp_usdc_contract,
                        depositor_address=depositor,
                        pool_address=pool,
                        expected_amount_raw=amount_raw,
                    )
                    if reconciliation["status"] != "PASS":
                        checkpoint.status = "FAILED"
                        checkpoint.error = {
                            "reason": "DEPOSIT_USDC_TRANSFER_RECONCILIATION_FAILED",
                            "tx_hash": tx_hash,
                            "detail": reconciliation["reason"],
                        }
                        checkpoint.updated_at = datetime.now(UTC)
                        session.commit()
                        raise OLPProviderError(
                            f"depositUSDC transfer reconciliation failed for {tx_hash}: "
                            f"{reconciliation['reason']}"
                        )
                    transfer_log_index = reconciliation["transfer_log_index"]
                    if not isinstance(transfer_log_index, int):
                        checkpoint.status = "FAILED"
                        checkpoint.error = {
                            "reason": "DEPOSIT_USDC_TRANSFER_LOG_INDEX_MISSING",
                            "tx_hash": tx_hash,
                        }
                        checkpoint.updated_at = datetime.now(UTC)
                        session.commit()
                        raise OLPProviderError(
                            f"depositUSDC transfer log index missing for {tx_hash}"
                        )
                    role = wallet_roles.get(depositor)
                    verified_user = (
                        depositor in parties.get(pool, set()) and role not in excluded_roles
                    )
                    classification = "VERIFIED_USER_SIDE" if verified_user else "UNCLASSIFIED"
                    reason = None
                    if not verified_user:
                        reason = (
                            f"REGISTERED_{role.upper()}"
                            if role in excluded_roles
                            else "PARTY_NOT_REGISTERED_FOR_POOL"
                        )
                    block_number = int(str(log["blockNumber"]), 16)
                    self._prefetch_log_blocks([log])
                    block = self._block(block_number)
                    event_log_index = int(str(log["logIndex"]), 16)
                    event = OLPUserDepositEvent(
                        id=_id("user-deposit", tx_hash, event_log_index),
                        chain_id=self.settings.arbitrum_chain_id,
                        block_number=block_number,
                        block_hash=str(log["blockHash"]).lower(),
                        block_timestamp=_block_time(block),
                        tx_hash=tx_hash,
                        event_log_index=event_log_index,
                        transfer_log_index=transfer_log_index,
                        pool_address=pool,
                        pool_uuid_decimal=Decimal(int(call["pool_uuid"])),
                        depositor_address=depositor,
                        transaction_sender=normalize_address(str(transaction["from"])),
                        call_selector=DEPOSIT_USDC_SELECTOR,
                        call_amount_raw=Decimal(int(call["amount_raw"])),
                        transfer_amount_raw=Decimal(amount_raw),
                        amount_usdc=raw_usdc(amount_raw),
                        classification=classification,
                        quality_status="PASS",
                        na_reason=reason,
                        parser_version=USER_DEPOSIT_PARSER_VERSION,
                        evidence={
                            "transaction_to": oracle,
                            "input_sender_matches_event_party": True,
                            "input_pool_uuid_matches_registry": True,
                            "native_usdc_transfer_matches_event": True,
                            "participant_relation_verified": verified_user,
                            "coverage": "ORDINARY_DEPOSIT_USDC_ONLY",
                        },
                    )
                    rows += int(self._insert_user_deposit_event(session, event))

                confirmed = self._block(end)
                checkpoint.last_confirmed_block = end
                checkpoint.last_confirmed_block_hash = str(confirmed["hash"]).lower()
                checkpoint.next_block = end + 1
                checkpoint.chunk_size = min(
                    self.settings.olp_user_deposit_log_chunk_max,
                    max(100, int(checkpoint.chunk_size * 1.2)),
                )
                checkpoint.status = (
                    "CAUGHT_UP" if checkpoint.next_block > safe_head else "BACKFILLING"
                )
                checkpoint.updated_at = datetime.now(UTC)
                checkpoint.error = None
                session.commit()
                chunks += 1

            return {
                "job": "user-deposits",
                "status": checkpoint.status,
                "rows_written": rows,
                "candidate_transactions": candidate_transactions,
                "deposited_logs": deposited_logs,
                "next_block": checkpoint.next_block,
                "safe_head": safe_head,
                "coverage_start_block": checkpoint.coverage_start_block,
                "coverage_start_at": checkpoint.coverage_start_at.isoformat()
                if checkpoint.coverage_start_at
                else None,
                "chunks": chunks,
                "calculation_version": USER_DEPOSIT_PARSER_VERSION,
            }

    def _receipt_checkpoint(self, session: Session) -> OLPIndexerCheckpoint:
        checkpoint = session.scalar(
            select(OLPIndexerCheckpoint).where(OLPIndexerCheckpoint.stream == "receipt_flows")
        )
        if checkpoint is not None:
            return self._checkpoint(session, "receipt_flows")
        protocol = session.scalar(
            select(OLPIndexerCheckpoint).where(OLPIndexerCheckpoint.stream == "protocol_events")
        )
        if protocol is None or protocol.last_confirmed_block is None:
            return self._checkpoint(session, "receipt_flows")
        checkpoint = OLPIndexerCheckpoint(
            id=_id("checkpoint", "receipt_flows"),
            stream="receipt_flows",
            next_block=protocol.next_block,
            last_confirmed_block=protocol.last_confirmed_block,
            last_confirmed_block_hash=protocol.last_confirmed_block_hash,
            chunk_size=self.settings.olp_log_chunk_initial,
            status="CAUGHT_UP",
            parser_version=PARSER_VERSION,
            updated_at=datetime.now(UTC),
            error={"bootstrap": "LEGACY_SYNCHRONOUS_RECEIPTS"},
        )
        session.add(checkpoint)
        session.flush()
        session.commit()
        return checkpoint

    def _index_receipt_flows(self) -> dict[str, Any]:
        if self.settings.olp_data_scope == "core":
            with Session(self.engine) as session:
                checkpoint = self._receipt_checkpoint(session)
                checkpoint.status = "DISABLED_CORE_SCOPE"
                checkpoint.parser_version = CORE_LEDGER_PARSER_VERSION
                checkpoint.updated_at = datetime.now(UTC)
                checkpoint.error = {
                    "reason": "NOT_COLLECTED_IN_CORE_LEDGER",
                    "excluded": [
                        "counterparty_receipt_flows",
                        "deposited_atomic",
                        "batch_deposited_atomic",
                        "deposit",
                        "withdrawal",
                        "other_party_added",
                    ],
                }
                session.commit()
            return {
                "job": "receipt-flows",
                "status": "DISABLED_CORE_SCOPE",
                "rows_written": 0,
                "transactions": 0,
                "chunks": 0,
            }
        rows = transactions = chunks = 0
        with self.engine.connect() as connection, Session(bind=connection) as session:
            if not self._try_job_lock(session, "receipt_flows"):
                return {
                    "job": "receipt-flows",
                    "status": "LOCKED",
                    "rows_written": 0,
                    "transactions": 0,
                    "chunks": 0,
                }
            checkpoint = self._receipt_checkpoint(session)
            protocol = session.scalar(
                select(OLPIndexerCheckpoint).where(OLPIndexerCheckpoint.stream == "protocol_events")
            )
            target = protocol.last_confirmed_block if protocol is not None else None
            if target is None:
                return {
                    "job": "receipt-flows",
                    "status": "WAITING_PROTOCOL_EVENTS",
                    "rows_written": 0,
                    "transactions": 0,
                    "chunks": 0,
                }
            if protocol is not None and protocol.status != "CAUGHT_UP":
                checkpoint.status = "DEFERRED_PROTOCOL_BACKFILL"
                checkpoint.updated_at = datetime.now(UTC)
                checkpoint.error = {
                    "reason": "PROTOCOL_BACKFILL_IN_PROGRESS",
                    "protocol_next_block": protocol.next_block,
                }
                session.commit()
                return {
                    "job": "receipt-flows",
                    "status": checkpoint.status,
                    "rows_written": 0,
                    "transactions": 0,
                    "next_block": checkpoint.next_block,
                    "target_block": target,
                    "chunks": 0,
                }
            self.rpc.validate()
            while (
                checkpoint.next_block <= target
                and chunks < self.settings.olp_log_max_chunks_per_stream
            ):
                start = checkpoint.next_block
                end = min(target, start + checkpoint.chunk_size - 1)
                events = list(
                    session.scalars(
                        select(ClearingEvent)
                        .where(
                            ClearingEvent.block_number >= start,
                            ClearingEvent.block_number <= end,
                            ClearingEvent.event_type != "pool_created",
                            ClearingEvent.pool_address.is_not(None),
                        )
                        .order_by(ClearingEvent.block_number, ClearingEvent.log_index)
                    )
                )
                grouped: dict[str, tuple[datetime, set[str]]] = {}
                for event in events:
                    if event.pool_address is None:
                        continue
                    timestamp, pools = grouped.setdefault(
                        event.tx_hash,
                        (event.block_timestamp, set()),
                    )
                    pools.add(event.pool_address)
                    grouped[event.tx_hash] = (timestamp, pools)
                tx_hashes = list(grouped)
                receipts = self.rpc.receipts(tx_hashes)
                for tx_hash, receipt in zip(tx_hashes, receipts, strict=True):
                    timestamp, pools = grouped[tx_hash]
                    rows += self._record_receipt_flows(
                        session,
                        tx_hash,
                        timestamp,
                        pools,
                        receipt,
                    )
                    transactions += 1
                confirmed = self._block(end)
                checkpoint.last_confirmed_block = end
                checkpoint.last_confirmed_block_hash = str(confirmed["hash"]).lower()
                checkpoint.next_block = end + 1
                checkpoint.chunk_size = min(
                    self.settings.olp_log_chunk_max,
                    max(100, int(checkpoint.chunk_size * 1.2)),
                )
                checkpoint.status = "CAUGHT_UP" if checkpoint.next_block > target else "BACKFILLING"
                checkpoint.updated_at = datetime.now(UTC)
                checkpoint.error = None
                session.commit()
                chunks += 1
            return {
                "job": "receipt-flows",
                "status": checkpoint.status,
                "rows_written": rows,
                "transactions": transactions,
                "next_block": checkpoint.next_block,
                "target_block": target,
                "chunks": chunks,
            }

    def _reconcile_historical_events(self) -> dict[str, Any]:
        checked = passed = failed = resolved_anomalies = 0
        with self.engine.connect() as connection, Session(bind=connection) as session:
            if not self._try_job_lock(session, "reconcile"):
                return {
                    "job": "reconcile",
                    "status": "LOCKED",
                    "checked": 0,
                    "passed": 0,
                    "failed": 0,
                    "resolved_anomalies": 0,
                    "calculation_version": RECONCILIATION_VERSION,
                }
            already_reconciled = (
                select(OLPReconciliationResult.id)
                .where(
                    OLPReconciliationResult.clearing_event_id == ClearingEvent.id,
                    OLPReconciliationResult.calculation_version == RECONCILIATION_VERSION,
                )
                .exists()
            )
            events = list(
                session.scalars(
                    select(ClearingEvent)
                    .where(
                        ClearingEvent.event_type == "olp_to_pool_transfer",
                        ~already_reconciled,
                    )
                    .order_by(ClearingEvent.block_number, ClearingEvent.log_index)
                    .limit(self.settings.olp_reconcile_max_events_per_run)
                )
            )
            for event in events:
                if (
                    event.party_one is None
                    or event.pool_address is None
                    or event.party_one_amount_raw is None
                ):
                    failed += 1
                    continue
                result = self._evaluate_olp_event(
                    session,
                    event,
                    event.party_one,
                    event.pool_address,
                    int(event.party_one_amount_raw),
                )
                self._append_reconciliation_result(session, event, result)
                checked += 1
                if result["status"] == "PASS":
                    passed += 1
                    key = f"EVENT_TRANSFER_MISMATCH:{event.pool_address}:{event.tx_hash}"
                    anomaly = session.scalar(select(OLPAnomaly).where(OLPAnomaly.dedupe_key == key))
                    if anomaly is not None and not anomaly.resolved:
                        anomaly.resolved = True
                        anomaly.resolved_at = datetime.now(UTC)
                        anomaly.details = {
                            **anomaly.details,
                            "resolution": "FALSE_POSITIVE_VALID_ORACLE_PATH",
                            "reconciliation_path": result["reconciliation_path"],
                            "calculation_version": RECONCILIATION_VERSION,
                        }
                        resolved_anomalies += 1
                else:
                    failed += 1
                    self._anomaly(
                        session,
                        "EVENT_TRANSFER_MISMATCH",
                        event.pool_address,
                        expected=str(result["expected_amount_raw"]),
                        actual=str(result["matched_amount_raw"]),
                        tx_hash=event.tx_hash,
                        severity="WARNING",
                        details={
                            "reconciliation_path": result["reconciliation_path"],
                            "calculation_version": RECONCILIATION_VERSION,
                        },
                    )
                session.commit()
        return {
            "job": "reconcile",
            "status": "COMPLETE" if failed == 0 else "PARTIAL",
            "checked": checked,
            "passed": passed,
            "failed": failed,
            "resolved_anomalies": resolved_anomalies,
            "calculation_version": RECONCILIATION_VERSION,
        }

    def _snapshot_wallet_balances(
        self,
        session: Session,
        safe_block: int,
        block_hash: str,
        captured: datetime,
    ) -> int:
        wallet_rows = list(
            session.scalars(
                select(WalletRegistry).where(
                    WalletRegistry.chain == "arbitrum",
                    WalletRegistry.role.in_(
                        ["core_olp", "loss_refund", "treasury", "hedging_wallet"]
                    ),
                )
            )
        )
        wallet_amounts = self.rpc.balances([row.address for row in wallet_rows], safe_block)
        written = 0
        for wallet, amount in zip(wallet_rows, wallet_amounts, strict=True):
            exists = session.scalar(
                select(WalletBalanceSnapshot.id).where(
                    WalletBalanceSnapshot.wallet_address == wallet.address,
                    WalletBalanceSnapshot.block_number == safe_block,
                )
            )
            if exists is None:
                session.add(
                    WalletBalanceSnapshot(
                        id=_id("wallet-balance", wallet.address, safe_block),
                        timestamp=captured,
                        block_number=safe_block,
                        block_hash=block_hash,
                        wallet_address=wallet.address,
                        role=wallet.role,
                        amount_raw=Decimal(amount),
                        usdc_balance=raw_usdc(amount),
                    )
                )
                written += 1
        return written

    def _snapshot_monitored_wallets(self) -> dict[str, Any]:
        """Snapshot the small monitored-wallet set independently of Pool Multicall.

        A complete Settlement Pool scan currently covers roughly two hundred
        thousand addresses and may be incomplete when a public RPC throttles a
        later batch.  Core OLP and treasury balances must not become stale just
        because that unrelated bulk scan failed.
        """
        safe_block = self.rpc.latest_block() - self.settings.arbitrum_safe_block_lag
        block = self._block(safe_block)
        captured = _block_time(block)
        with Session(self.engine) as session:
            if not self._try_job_lock(session, "wallet-balances"):
                return {
                    "job": "wallet-balances",
                    "status": "LOCKED",
                    "block_number": safe_block,
                }
            written = self._snapshot_wallet_balances(
                session,
                safe_block,
                str(block["hash"]).lower(),
                captured,
            )
            session.commit()
        return {
            "job": "wallet-balances",
            "status": "COMPLETE",
            "block_number": safe_block,
            "wallets_written": written,
        }

    def _read_pool_balance_batch(self, addresses: Sequence[str], safe_block: int) -> list[int]:
        """Read one pool batch with a cooldown after transient public-RPC failures."""
        last_error: OLPProviderError | None = None
        for attempt in range(self.settings.olp_multicall_batch_attempts):
            try:
                return self.rpc.balances(addresses, safe_block)
            except OLPProviderError as error:
                last_error = error
                if attempt + 1 >= self.settings.olp_multicall_batch_attempts:
                    break
                time.sleep(self.settings.olp_multicall_retry_base_seconds * (2**attempt))
        raise OLPProviderError("Multicall batch retry budget exhausted") from last_error

    def _snapshot_balances(self) -> dict[str, Any]:
        safe_block = self.rpc.latest_block() - self.settings.arbitrum_safe_block_lag
        block = self._block(safe_block)
        captured = _block_time(block)
        with self.engine.connect() as connection, Session(bind=connection) as session:
            if not self._try_job_lock(session, "balances"):
                return {"job": "balances", "status": "LOCKED", "block_number": safe_block}
            pools = list(
                session.scalars(
                    select(SettlementPool)
                    .where(SettlementPool.active.is_(True))
                    .order_by(SettlementPool.pool_address)
                )
            )
            checkpoint = session.scalar(
                select(OLPIndexerCheckpoint).where(OLPIndexerCheckpoint.stream == "pool_created")
            )
            caught_up = checkpoint is not None and checkpoint.status == "CAUGHT_UP"
            latest_run = session.scalar(
                select(OLPSnapshotRun)
                .where(OLPSnapshotRun.snapshot_type == "POOL_BALANCES")
                .order_by(OLPSnapshotRun.captured_at.desc())
                .limit(1)
            )
            if (
                not caught_up
                and latest_run is not None
                and (captured - latest_run.captured_at).total_seconds()
                < self.settings.olp_backfill_balance_interval_seconds
            ):
                wallets_written = self._snapshot_wallet_balances(
                    session,
                    safe_block,
                    str(block["hash"]).lower(),
                    captured,
                )
                session.commit()
                return {
                    "job": "balances",
                    "status": "DEFERRED_BACKFILL",
                    "block_number": safe_block,
                    "wallets_written": wallets_written,
                    "next_full_snapshot_after_seconds": self.settings.olp_backfill_balance_interval_seconds,
                }
            run = session.scalar(
                select(OLPSnapshotRun).where(
                    OLPSnapshotRun.snapshot_type == "POOL_BALANCES",
                    OLPSnapshotRun.block_number == safe_block,
                )
            )
            if run is not None:
                return {
                    "job": "balances",
                    "status": run.status,
                    "block_number": safe_block,
                    "observed_count": run.observed_count,
                }
            run = OLPSnapshotRun(
                id=_id("snapshot", "pools", safe_block),
                snapshot_type="POOL_BALANCES",
                captured_at=captured,
                block_number=safe_block,
                block_hash=str(block["hash"]).lower(),
                expected_count=len(pools),
                observed_count=0,
                changed_count=0,
                status="RUNNING",
                total_usdc=None,
                failure_reason=None,
            )
            session.add(run)
            session.flush()
            balances: list[int] = []
            try:
                for offset in range(0, len(pools), self.settings.olp_multicall_batch_size):
                    addresses = [
                        pool.pool_address
                        for pool in pools[offset : offset + self.settings.olp_multicall_batch_size]
                    ]
                    balances.extend(self._read_pool_balance_batch(addresses, safe_block))
                    if self.settings.olp_multicall_batch_pause_seconds:
                        time.sleep(self.settings.olp_multicall_batch_pause_seconds)
            except Exception as error:
                run.status = "INCOMPLETE"
                run.failure_reason = (
                    f"MULTICALL_BATCH_FAILED_AT_{len(balances)}:{type(error).__name__}"
                )
                run.observed_count = len(balances)
                session.commit()
                return {
                    "job": "balances",
                    "status": "INCOMPLETE",
                    "block_number": safe_block,
                    "observed_count": len(balances),
                    "expected_count": len(pools),
                }
            current_by_pool = {
                row.pool_address: row for row in session.scalars(select(PoolCurrentBalance))
            }
            changed = 0
            for pool, amount in zip(pools, balances, strict=True):
                current = current_by_pool.get(pool.pool_address)
                if current is None or int(current.amount_raw) != amount:
                    changed += 1
                    if self.settings.olp_pool_balance_history_enabled:
                        session.add(
                            PoolBalanceSnapshot(
                                id=_id("pool-balance", pool.pool_address, safe_block),
                                snapshot_run_id=run.id,
                                timestamp=captured,
                                block_number=safe_block,
                                block_hash=run.block_hash,
                                pool_address=pool.pool_address,
                                amount_raw=Decimal(amount),
                                usdc_balance=raw_usdc(amount),
                            )
                        )
                    if current is None:
                        session.add(
                            PoolCurrentBalance(
                                id=_id("pool-current", pool.pool_address),
                                pool_address=pool.pool_address,
                                snapshot_run_id=run.id,
                                timestamp=captured,
                                block_number=safe_block,
                                amount_raw=Decimal(amount),
                                usdc_balance=raw_usdc(amount),
                                updated_at=datetime.now(UTC),
                            )
                        )
                    else:
                        (
                            current.snapshot_run_id,
                            current.timestamp,
                            current.block_number,
                            current.amount_raw,
                            current.usdc_balance,
                            current.updated_at,
                        ) = (
                            run.id,
                            captured,
                            safe_block,
                            Decimal(amount),
                            raw_usdc(amount),
                            datetime.now(UTC),
                        )
            self._snapshot_wallet_balances(
                session,
                safe_block,
                run.block_hash,
                captured,
            )
            run.observed_count = len(balances)
            run.changed_count = changed
            run.total_usdc = sum((raw_usdc(value) for value in balances), Decimal(0))
            run.status = "COMPLETE" if caught_up else "BACKFILLING"
            run.failure_reason = None if caught_up else "POOL_REGISTRY_BACKFILL_INCOMPLETE"
            session.commit()
            return {
                "job": "balances",
                "status": run.status,
                "block_number": safe_block,
                "observed_count": len(balances),
                "changed_count": changed,
                "settlement_pool_tvl": str(run.total_usdc),
                "history_mode": "PER_POOL_CHANGES"
                if self.settings.olp_pool_balance_history_enabled
                else "AGGREGATE_ONLY",
            }

    def _capture_stats(self, *, listing_history: bool) -> dict[str, Any]:
        if not listing_history:
            snapshot, refreshed = capture_variational_market_snapshot(self.settings)
            return {
                "job": "stats",
                "status": "COMPLETE",
                "timestamp": snapshot.retrieved_at.isoformat(),
                "market_count": len(snapshot.stats.listings),
                "content_hash": snapshot.content_hash,
                "upstream_refreshed": refreshed,
                "source": "VARIATIONAL_CANONICAL_MINUTE_SNAPSHOT",
            }

        snapshot = read_variational_market_snapshot(
            self.settings,
            database_url=self.settings.database_ingest_url,
        )
        snapshot_minute = snapshot.retrieved_at.replace(second=0, microsecond=0)
        written = 0
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(VariationalListingCurrent).where(
                        VariationalListingCurrent.updated_at == snapshot.retrieved_at
                    )
                )
            )
            for row in rows:
                exists = session.scalar(
                    select(VariationalListingSnapshot.id).where(
                        VariationalListingSnapshot.ticker == row.ticker,
                        VariationalListingSnapshot.timestamp == snapshot_minute,
                    )
                )
                if exists is not None:
                    continue
                session.add(
                    VariationalListingSnapshot(
                        id=_id("listing", row.ticker, snapshot_minute),
                        timestamp=snapshot_minute,
                        ticker=row.ticker,
                        name=row.name,
                        mark_price=row.mark_price,
                        volume_24h=row.volume_24h,
                        long_oi=row.long_oi,
                        short_oi=row.short_oi,
                        funding_rate=row.funding_rate,
                        funding_interval_s=row.funding_interval_s,
                        base_spread_bps=row.base_spread_bps,
                        quote_updated_at=row.quote_updated_at,
                        quotes=row.quotes,
                    )
                )
                written += 1
            session.commit()
        return {
            "job": "listings",
            "status": "COMPLETE",
            "timestamp": snapshot_minute.isoformat(),
            "market_count": len(rows),
            "rows_written": written,
            "content_hash": snapshot.content_hash,
            "upstream_refreshed": False,
            "source": "POSTGRES_CANONICAL_SNAPSHOT",
        }

    def _finalize_settlement_daily_snapshot(
        self,
        session: Session,
        *,
        run: OLPSnapshotRun,
        checkpoints: dict[str, OLPIndexerCheckpoint],
        as_of: datetime,
    ) -> dict[str, Any]:
        window_start, window_end = previous_utc_day_window(as_of)
        day_utc = window_start.date().isoformat()
        required_streams = ("pool_created", "protocol_events", "pool_returns")
        existing = session.scalar(
            select(OLPSettlementDailySnapshot).where(
                OLPSettlementDailySnapshot.day_utc == day_utc,
                OLPSettlementDailySnapshot.calculation_version
                == SETTLEMENT_DAILY_CALCULATION_VERSION,
            )
        )
        if existing is not None:
            return {"status": "EXISTS", "day_utc": day_utc}
        streams_ready = run.captured_at >= window_end and all(
            checkpoint_covers_block(checkpoints.get(stream), run.block_number)
            for stream in required_streams
        )
        deposit_checkpoint = checkpoints.get("user_deposits")
        deposit_stream_ready = bool(
            deposit_checkpoint is not None
            and deposit_checkpoint.status == "CAUGHT_UP"
            and deposit_checkpoint.coverage_start_at is not None
            and deposit_checkpoint.coverage_start_at <= window_start
            and deposit_checkpoint.updated_at >= window_end
        )
        if not streams_ready or not deposit_stream_ready:
            return {
                "status": "BLOCKED",
                "day_utc": day_utc,
                "reason": (
                    "USER_DEPOSIT_BACKFILL_INCOMPLETE"
                    if streams_ready
                    else "DAILY_SNAPSHOT_INCOMPLETE"
                ),
            }
        assert deposit_checkpoint is not None
        new_pool_addresses, active_pool_addresses = settlement_daily_activity_counts(
            session,
            window_start,
            window_end,
        )
        user_deposits = settlement_daily_user_deposits(
            session,
            window_start,
            window_end,
        )
        if int(user_deposits["failed_event_count"]) > 0:
            return {
                "status": "BLOCKED",
                "day_utc": day_utc,
                "reason": "USER_DEPOSIT_RECONCILIATION_FAILED",
            }
        calculated_at = datetime.now(UTC)
        session.add(
            OLPSettlementDailySnapshot(
                id=_id("settlement-daily", day_utc, SETTLEMENT_DAILY_CALCULATION_VERSION),
                day_utc=day_utc,
                window_start_utc=window_start,
                window_end_utc=window_end,
                new_pool_addresses=new_pool_addresses,
                active_pool_addresses=active_pool_addresses,
                user_deposit_usdc=cast(Decimal, user_deposits["verified_usdc"]),
                user_deposit_source_addresses=int(user_deposits["verified_source_addresses"]),
                user_deposit_event_count=int(user_deposits["verified_event_count"]),
                user_deposit_unclassified_usdc=cast(Decimal, user_deposits["unclassified_usdc"]),
                user_deposit_unclassified_source_addresses=int(
                    user_deposits["unclassified_source_addresses"]
                ),
                user_deposit_coverage=str(user_deposits["coverage"]),
                completeness="PASS",
                calculation_version=SETTLEMENT_DAILY_CALCULATION_VERSION,
                source_checkpoint_evidence={
                    "snapshot_block_number": run.block_number,
                    "snapshot_captured_at": run.captured_at.isoformat(),
                    "streams": {
                        stream: {
                            "status": checkpoints[stream].status,
                            "last_confirmed_block": checkpoints[stream].last_confirmed_block,
                        }
                        for stream in required_streams
                    },
                    "user_deposit_stream": {
                        "status": deposit_checkpoint.status,
                        "last_confirmed_block": deposit_checkpoint.last_confirmed_block,
                        "coverage_start_block": deposit_checkpoint.coverage_start_block,
                        "coverage_start_at": deposit_checkpoint.coverage_start_at.isoformat()
                        if deposit_checkpoint.coverage_start_at
                        else None,
                        "parser_version": deposit_checkpoint.parser_version,
                    },
                    "user_deposit_basis": (
                        "RECONCILED_DEPOSIT_USDC_CALL_TO_REGISTERED_SETTLEMENT_POOL"
                    ),
                    "user_deposit_identity": (
                        "CALL_SENDER_MATCHES_POOL_CREATED_OR_OTHER_PARTY_PARTICIPANT"
                    ),
                    "user_deposit_coverage": user_deposits["coverage"],
                    "unclassified_event_count": user_deposits["unclassified_event_count"],
                },
                calculated_at=calculated_at,
            )
        )
        first_retained_day = window_start.date() - timedelta(
            days=self.settings.olp_settlement_daily_retention_days - 1
        )
        session.execute(
            delete(OLPSettlementDailySnapshot).where(
                OLPSettlementDailySnapshot.day_utc < first_retained_day.isoformat()
            )
        )
        return {
            "status": "WRITTEN",
            "day_utc": day_utc,
            "new_pool_addresses": new_pool_addresses,
            "active_pool_addresses": active_pool_addresses,
            "user_deposit_usdc": str(user_deposits["verified_usdc"]),
            "user_deposit_source_addresses": user_deposits["verified_source_addresses"],
            "user_deposit_event_count": user_deposits["verified_event_count"],
            "user_deposit_unclassified_usdc": str(user_deposits["unclassified_usdc"]),
            "user_deposit_unclassified_source_addresses": user_deposits[
                "unclassified_source_addresses"
            ],
            "user_deposit_coverage": user_deposits["coverage"],
            "retention_days": self.settings.olp_settlement_daily_retention_days,
        }

    def _aggregate(self) -> dict[str, Any]:
        with Session(self.engine) as session:
            run = session.scalar(
                select(OLPSnapshotRun)
                .where(
                    OLPSnapshotRun.snapshot_type == "POOL_BALANCES",
                    OLPSnapshotRun.status == "COMPLETE",
                )
                .order_by(OLPSnapshotRun.captured_at.desc())
                .limit(1)
            )
            if run is None or run.total_usdc is None:
                return {
                    "job": "aggregate",
                    "status": "BLOCKED",
                    "reason": "NO_COMPLETE_POOL_SNAPSHOT",
                }
            wallet_rows = list(
                session.scalars(
                    select(WalletBalanceSnapshot).where(
                        WalletBalanceSnapshot.block_number == run.block_number
                    )
                )
            )
            wallets = {row.role: row.usdc_balance for row in wallet_rows}
            core = wallets.get("core_olp")
            if core is None:
                return {
                    "job": "aggregate",
                    "status": "BLOCKED",
                    "reason": "WALLET_SNAPSHOT_INCOMPLETE",
                }
            official_rows = list(
                session.scalars(
                    select(VariationalStatsSnapshot)
                    .where(
                        VariationalStatsSnapshot.timestamp
                        >= run.captured_at - timedelta(seconds=120),
                        VariationalStatsSnapshot.timestamp
                        <= run.captured_at + timedelta(seconds=120),
                    )
                    .order_by(VariationalStatsSnapshot.timestamp.desc())
                )
            )
            official = (
                min(
                    official_rows,
                    key=lambda item: abs((item.timestamp - run.captured_at).total_seconds()),
                )
                if official_rows
                else None
            )
            tvl = tvl_metrics(run.total_usdc, official.official_tvl if official else None)
            now = run.captured_at
            cutoff = now - timedelta(hours=24)
            checkpoints = {row.stream: row for row in session.scalars(select(OLPIndexerCheckpoint))}
            external_checkpoints = [
                checkpoints.get("core_external_in"),
                checkpoints.get("core_external_out"),
            ]
            external_flows_ready = all(
                checkpoint_covers_block(checkpoint, run.block_number)
                and checkpoint is not None
                and checkpoint.coverage_start_at is not None
                and checkpoint.coverage_start_at <= cutoff
                for checkpoint in external_checkpoints
            )
            external_rows = (
                list(
                    session.scalars(
                        select(CoreOLPExternalFlow).where(
                            CoreOLPExternalFlow.block_timestamp >= cutoff,
                            CoreOLPExternalFlow.block_timestamp <= now,
                            ~CoreOLPExternalFlow.counterparty_address.in_(
                                select(SettlementPool.pool_address)
                            ),
                        )
                    )
                )
                if external_flows_ready
                else []
            )
            external_inflow = (
                sum(
                    (row.amount_usdc for row in external_rows if row.direction == "INFLOW"),
                    Decimal(0),
                )
                if external_flows_ready
                else None
            )
            external_outflow = (
                sum(
                    (row.amount_usdc for row in external_rows if row.direction == "OUTFLOW"),
                    Decimal(0),
                )
                if external_flows_ready
                else None
            )
            settlement_daily = self._finalize_settlement_daily_snapshot(
                session,
                run=run,
                checkpoints=checkpoints,
                as_of=datetime.now(UTC),
            )
            protocol_ready = checkpoint_covers_block(
                checkpoints.get("protocol_events"), run.block_number
            )
            returns_ready = checkpoint_covers_block(
                checkpoints.get("pool_returns"), run.block_number
            )
            flows = (
                list(
                    session.scalars(
                        select(ERC20Flow).where(
                            ERC20Flow.block_timestamp >= cutoff,
                            ERC20Flow.block_timestamp <= now,
                        )
                    )
                )
                if returns_ready
                else []
            )
            core_address = normalize_address(self.settings.olp_vault_address)
            returns = (
                sum(
                    (
                        row.amount_usdc
                        for row in flows
                        if row.to_address == core_address and row.from_role == "settlement_pool"
                    ),
                    Decimal(0),
                )
                if returns_ready
                else None
            )
            olp_events = (
                list(
                    session.scalars(
                        select(ClearingEvent).where(
                            ClearingEvent.event_type == "olp_to_pool_transfer",
                            ClearingEvent.block_timestamp >= cutoff,
                            ClearingEvent.block_timestamp <= now,
                        )
                    )
                )
                if protocol_ready
                else []
            )
            reconciliation_rows = (
                list(
                    session.scalars(
                        select(OLPReconciliationResult).where(
                            OLPReconciliationResult.clearing_event_id.in_(
                                [event.id for event in olp_events]
                            ),
                            OLPReconciliationResult.calculation_version == RECONCILIATION_VERSION,
                        )
                    )
                )
                if olp_events
                else []
            )
            effective_reconciliation = {
                row.clearing_event_id: row.status for row in reconciliation_rows
            }
            olp_events = [
                event
                for event in olp_events
                if effective_reconciliation.get(
                    event.id, "PASS" if event.reconciled is True else "FAIL"
                )
                == "PASS"
            ]
            source_addresses = {
                normalize_address(event.party_one)
                for event in olp_events
                if event.party_one is not None
            }
            registered_sources = (
                list(
                    session.scalars(
                        select(WalletRegistry).where(
                            WalletRegistry.chain == "arbitrum",
                            WalletRegistry.address.in_(source_addresses),
                        )
                    )
                )
                if source_addresses
                else []
            )
            wallet_roles = {normalize_address(row.address): row.role for row in registered_sources}
            injection_summary = olp_injection_source_summary(
                olp_events,
                core_address=core_address,
                wallet_roles=wallet_roles,
            )
            unverified_addresses = cast(list[str], injection_summary["unverified_addresses"])
            injections = cast(Decimal, injection_summary["direct_core"]) if protocol_ready else None
            unverified_injections = (
                cast(Decimal, injection_summary["unverified"]) if protocol_ready else None
            )
            injection_sources_verified = protocol_ready and not unverified_addresses
            wallet_history = list(
                session.scalars(
                    select(WalletBalanceSnapshot)
                    .where(
                        WalletBalanceSnapshot.wallet_address == core_address,
                        WalletBalanceSnapshot.timestamp <= now,
                    )
                    .order_by(WalletBalanceSnapshot.timestamp.desc())
                )
            )

            def prior_balance(hours: int) -> Decimal | None:
                target = now - timedelta(hours=hours)
                row = next((item for item in wallet_history if item.timestamp <= target), None)
                return row.usdc_balance if row else None

            core_24h = prior_balance(24)
            core_7d = prior_balance(24 * 7)
            metric_values: dict[str, tuple[Decimal | None, str, dict[str, Any]]] = {
                "settlement_pool_tvl": (
                    run.total_usdc,
                    "ONCHAIN_VERIFIED",
                    {"snapshot_run_id": run.id},
                ),
                "core_olp_vault": (core, "ONCHAIN_VERIFIED", {"block_number": run.block_number}),
                "onchain_verified_tvl": (
                    cast(Decimal, tvl["verified_tvl"]),
                    "ONCHAIN_VERIFIED",
                    {"formula": "settlement_pool_tvl", "excludes": ["core_olp_vault"]},
                ),
                "official_tvl": (
                    official.official_tvl if official else None,
                    "OFFICIAL_API",
                    {"na_reason": None if official else "TIME_SKEW"},
                ),
                "tvl_difference": (
                    tvl["difference"],
                    "DERIVED",
                    {"na_reason": None if official else "TIME_SKEW"},
                ),
                "tvl_difference_pct": (
                    tvl["difference_pct"],
                    "DERIVED",
                    {"na_reason": None if official else "TIME_SKEW"},
                ),
                "verification_match": (
                    tvl["verification_match"],
                    "DERIVED",
                    {"na_reason": None if official else "TIME_SKEW"},
                ),
                "core_olp_injection_24h": (
                    injections,
                    "ONCHAIN_VERIFIED",
                    {
                        "na_reason": None if protocol_ready else "HISTORICAL_BACKFILL_INCOMPLETE",
                        "scope": "DIRECT_FROM_CONFIGURED_CORE_OLP_VAULT",
                        "required_stream": "protocol_events",
                    },
                ),
                "unverified_source_injection_24h": (
                    unverified_injections,
                    "ONCHAIN_VERIFIED",
                    {
                        "na_reason": None
                        if protocol_ready and not unverified_addresses
                        else "FUNDING_SOURCE_UNVERIFIED"
                        if protocol_ready
                        else "HISTORICAL_BACKFILL_INCOMPLETE",
                        "source_identity_status": "PARTIAL" if unverified_addresses else "PASS",
                        "unverified_source_count": len(unverified_addresses),
                        "unverified_sources": unverified_addresses[:20],
                        "required_stream": "protocol_events",
                    },
                ),
                "pool_to_core_olp_24h": (
                    returns,
                    "ONCHAIN_VERIFIED",
                    {
                        "na_reason": None if returns_ready else "HISTORICAL_BACKFILL_INCOMPLETE",
                        "required_stream": "pool_returns",
                    },
                ),
                "net_pool_deployment_24h": (
                    injections - returns
                    if (
                        injections is not None
                        and returns is not None
                        and injection_sources_verified
                    )
                    else None,
                    "DERIVED",
                    {
                        "formula": "core_to_pools - pools_to_core",
                        "na_reason": (
                            None
                            if protocol_ready and returns_ready and injection_sources_verified
                            else "FUNDING_SOURCE_UNVERIFIED"
                            if protocol_ready and returns_ready
                            else "HISTORICAL_BACKFILL_INCOMPLETE"
                        ),
                        "unverified_source_count": len(unverified_addresses),
                        "required_streams": ["protocol_events", "pool_returns"],
                    },
                ),
                "external_capital_inflow_24h": (
                    external_inflow,
                    "ONCHAIN_VERIFIED",
                    {
                        "na_reason": None
                        if external_flows_ready
                        else "CORE_EXTERNAL_FLOW_BACKFILL_INCOMPLETE",
                        "scope": "NON_POOL_ADDRESS_TO_CONFIGURED_CORE_OLP_VAULT",
                        "required_streams": ["core_external_in", "core_external_out"],
                    },
                ),
                "external_capital_outflow_24h": (
                    external_outflow,
                    "ONCHAIN_VERIFIED",
                    {
                        "na_reason": None
                        if external_flows_ready
                        else "CORE_EXTERNAL_FLOW_BACKFILL_INCOMPLETE",
                        "scope": "CONFIGURED_CORE_OLP_VAULT_TO_NON_POOL_ADDRESS",
                        "required_streams": ["core_external_in", "core_external_out"],
                    },
                ),
                "external_net_contribution_24h": (
                    external_inflow - external_outflow
                    if external_inflow is not None and external_outflow is not None
                    else None,
                    "DERIVED",
                    {
                        "formula": "external_inflow - external_outflow",
                        "na_reason": None
                        if external_flows_ready
                        else "CORE_EXTERNAL_FLOW_BACKFILL_INCOMPLETE",
                        "excludes": ["settlement_pool_counterparties"],
                    },
                ),
                "core_olp_vault_change_24h": (
                    core - core_24h if core_24h is not None else None,
                    "DERIVED",
                    {"na_reason": None if core_24h is not None else "INSUFFICIENT_HISTORY"},
                ),
                "core_olp_vault_change_7d": (
                    core - core_7d if core_7d is not None else None,
                    "DERIVED",
                    {"na_reason": None if core_7d is not None else "INSUFFICIENT_HISTORY"},
                ),
            }
            listing_rows = list(session.scalars(select(VariationalListingCurrent)))
            gross_implied = sum(
                (abs(row.long_oi - row.short_oi) for row in listing_rows), Decimal(0)
            )
            total_oi = (
                official.official_total_oi
                if official
                else sum((row.long_oi + row.short_oi for row in listing_rows), Decimal(0))
            )
            metric_values["total_oi"] = (total_oi, "OFFICIAL_API", {})
            metric_values["gross_implied_olp_exposure"] = (
                gross_implied,
                "DERIVED",
                {"formula": "sum(abs(long_oi-short_oi))"},
            )
            metric_completeness = {
                "unverified_source_injection_24h": "PARTIAL" if unverified_addresses else "PASS",
                "net_pool_deployment_24h": "PASS"
                if protocol_ready and returns_ready and injection_sources_verified
                else "PARTIAL",
            }
            for key, (value, source, evidence) in metric_values.items():
                if (
                    session.scalar(
                        select(OLPMetricSnapshot.id).where(
                            OLPMetricSnapshot.metric_key == key,
                            OLPMetricSnapshot.timestamp == now,
                            OLPMetricSnapshot.calculation_version == CALCULATION_VERSION,
                        )
                    )
                    is None
                ):
                    session.add(
                        OLPMetricSnapshot(
                            id=_id("metric", key, now, CALCULATION_VERSION),
                            metric_key=key,
                            timestamp=now,
                            value=value,
                            block_number=run.block_number,
                            source_classification=source,
                            completeness=metric_completeness.get(
                                key, "PASS" if value is not None else "PARTIAL"
                            ),
                            calculation_version=CALCULATION_VERSION,
                            evidence=evidence,
                        )
                    )
            if official and tvl["difference"] != 0:
                self._anomaly(
                    session,
                    "TVL_MISMATCH",
                    "platform",
                    expected=str(official.official_tvl),
                    actual=str(tvl["verified_tvl"]),
                    details={
                        "difference": str(tvl["difference"]),
                        "severity_policy": "INFORMATIONAL_BASELINE",
                    },
                )
            session.commit()
            history_ready = protocol_ready and returns_ready
            aggregate_ready = history_ready and injection_sources_verified
            return {
                "job": "aggregate",
                "status": "COMPLETE" if aggregate_ready else "PARTIAL",
                "timestamp": now.isoformat(),
                "metrics_written": len(metric_values),
                "history_streams_ready": history_ready,
                "injection_sources_verified": injection_sources_verified,
                "unverified_source_count": len(unverified_addresses),
                "settlement_daily": settlement_daily,
            }


def run_olp_job(settings: Settings, job: str) -> dict[str, Any]:
    indexer = OLPIndexer(
        settings,
        database_url=(
            settings.database_compute_url
            if job == "aggregate"
            else settings.database_migrator_url
            if job == "repair-timestamps"
            else settings.database_ingest_url
        ),
    )
    try:
        return indexer.run(job)
    finally:
        indexer.close()


def decimal_string(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


class OLPReader:
    CORE_REQUIRED_STREAMS = {
        "pool_created",
        "protocol_events",
        "pool_returns",
        "user_deposits",
    }

    def __init__(
        self,
        engine: Any,
        backfill_start_block: int = 300_692_000,
        data_scope: str = "core",
        public_event_limit: int = 10_000,
        external_flow_retention_rows: int = 100_000,
    ) -> None:
        self.engine = engine
        self.backfill_start_block = backfill_start_block
        self.data_scope = data_scope
        self.public_event_limit = public_event_limit
        self.external_flow_retention_rows = external_flow_retention_rows

    def _required_checkpoints(
        self, checkpoints: Sequence[OLPIndexerCheckpoint]
    ) -> list[OLPIndexerCheckpoint]:
        if self.data_scope == "core":
            return [row for row in checkpoints if row.stream in self.CORE_REQUIRED_STREAMS]
        return list(checkpoints)

    def _backfill_progress(
        self,
        checkpoints: Sequence[OLPIndexerCheckpoint],
        latest_snapshot_block: int | None,
    ) -> dict[str, Any] | None:
        required = self._required_checkpoints(checkpoints)
        target_candidates = [
            row.last_confirmed_block for row in required if row.last_confirmed_block is not None
        ]
        if latest_snapshot_block is not None:
            target_candidates.append(latest_snapshot_block)
        if not required or not target_candidates:
            return None

        target_block = max(target_candidates)
        total_blocks = max(target_block - self.backfill_start_block + 1, 1)
        streams: list[dict[str, Any]] = []
        completed_sum = 0
        for row in required:
            if row.status == "CAUGHT_UP":
                completed_blocks = total_blocks
            elif row.last_confirmed_block is None:
                completed_blocks = 0
            else:
                completed_blocks = max(
                    0,
                    min(row.last_confirmed_block, target_block) - self.backfill_start_block + 1,
                )
            completed_sum += completed_blocks
            percent = (Decimal(completed_blocks) * Decimal(100) / Decimal(total_blocks)).quantize(
                Decimal("0.01")
            )
            streams.append(
                {
                    "stream": row.stream,
                    "status": row.status,
                    "progress_percent": decimal_string(percent),
                    "completed_blocks": completed_blocks,
                    "total_blocks": total_blocks,
                    "last_confirmed_block": row.last_confirmed_block,
                }
            )

        overall = (
            Decimal(completed_sum) * Decimal(100) / Decimal(total_blocks * len(required))
        ).quantize(Decimal("0.01"))
        return {
            "start_block": self.backfill_start_block,
            "target_block": target_block,
            "progress_percent": decimal_string(overall),
            "stream_count": len(streams),
            "streams": streams,
        }

    def overview(self) -> dict[str, Any]:
        keys = [
            "onchain_verified_tvl",
            "official_tvl",
            "tvl_difference",
            "tvl_difference_pct",
            "verification_match",
            "settlement_pool_tvl",
            "core_olp_vault",
            "core_olp_injection_24h",
            "unverified_source_injection_24h",
            "pool_to_core_olp_24h",
            "net_pool_deployment_24h",
            "external_capital_inflow_24h",
            "external_capital_outflow_24h",
            "external_net_contribution_24h",
            "core_olp_vault_change_24h",
            "core_olp_vault_change_7d",
            "total_oi",
            "gross_implied_olp_exposure",
        ]
        with Session(self.engine) as session:
            metrics = {key: _metric_value(session, key) for key in keys}
            checkpoints = list(session.scalars(select(OLPIndexerCheckpoint)))
            latest_run = session.scalar(
                select(OLPSnapshotRun)
                .where(OLPSnapshotRun.snapshot_type == "POOL_BALANCES")
                .order_by(OLPSnapshotRun.captured_at.desc())
                .limit(1)
            )
            warning_groups = list(
                session.execute(
                    select(OLPAnomaly.type, OLPAnomaly.entity)
                    .where(
                        OLPAnomaly.resolved.is_(False),
                        OLPAnomaly.severity != "INFO",
                    )
                    .distinct()
                )
            )
            pool_count = session.scalar(select(func.count(SettlementPool.id))) or 0
            yesterday_start, _ = previous_utc_day_window(datetime.now(UTC))
            settlement_daily = session.scalar(
                select(OLPSettlementDailySnapshot)
                .where(
                    OLPSettlementDailySnapshot.day_utc == yesterday_start.date().isoformat(),
                    OLPSettlementDailySnapshot.calculation_version
                    == SETTLEMENT_DAILY_CALCULATION_VERSION,
                    OLPSettlementDailySnapshot.completeness == "PASS",
                )
                .limit(1)
            )
        latest = max((row.timestamp for row in metrics.values() if row), default=None)
        user_deposit_checkpoint = next(
            (row for row in checkpoints if row.stream == "user_deposits"),
            None,
        )
        if settlement_daily is not None:
            settlement_completeness = settlement_daily.completeness
            settlement_na_reason = None
        elif user_deposit_checkpoint is None:
            settlement_completeness = "NOT_TESTED"
            settlement_na_reason = "USER_DEPOSIT_NOT_COLLECTED"
        elif user_deposit_checkpoint.status == "FAILED":
            settlement_completeness = "FAILED"
            settlement_na_reason = "USER_DEPOSIT_TASK_FAILED"
        else:
            settlement_completeness = "PARTIAL"
            settlement_na_reason = "USER_DEPOSIT_BACKFILL_INCOMPLETE"
        data: dict[str, Any] = {
            key: decimal_string(row.value) if row else None for key, row in metrics.items()
        }
        data["metric_status"] = {
            key: {
                "completeness": row.completeness if row else "NOT_TESTED",
                "na_reason": row.evidence.get("na_reason") if row else "NO_SNAPSHOT",
            }
            for key, row in metrics.items()
        }
        required_checkpoints = self._required_checkpoints(checkpoints)
        publication_ready = (
            bool(required_checkpoints)
            and all(row.status == "CAUGHT_UP" for row in required_checkpoints)
            and latest_run is not None
            and latest_run.status == "COMPLETE"
            and not warning_groups
        )
        snapshot_pool_count = (
            latest_run.expected_count
            if latest_run is not None and latest_run.status == "COMPLETE"
            else None
        )
        data.update(
            {
                "timestamp": latest,
                "data_scope": "OLP_CORE_LEDGER" if self.data_scope == "core" else "FULL_SETTLEMENT",
                "total_pools": int(
                    snapshot_pool_count if snapshot_pool_count is not None else pool_count
                ),
                "discovered_pool_count": int(pool_count),
                "pending_pool_balance_count": max(
                    0, int(pool_count) - int(snapshot_pool_count or 0)
                ),
                "snapshot_block_number": latest_run.block_number
                if latest_run is not None
                else None,
                "settlement_activity_day_utc": settlement_daily.day_utc
                if settlement_daily
                else yesterday_start.date().isoformat(),
                "settlement_activity_basis": "PREVIOUS_COMPLETE_UTC_DAY",
                "settlement_activity_completeness": settlement_completeness,
                "settlement_activity_na_reason": settlement_na_reason,
                "new_pool_addresses_yesterday": settlement_daily.new_pool_addresses
                if settlement_daily
                else None,
                "active_pool_addresses_yesterday": settlement_daily.active_pool_addresses
                if settlement_daily
                else None,
                "user_deposit_usdc_yesterday": decimal_string(settlement_daily.user_deposit_usdc)
                if settlement_daily
                else None,
                "user_deposit_source_addresses_yesterday": (
                    settlement_daily.user_deposit_source_addresses if settlement_daily else None
                ),
                "user_deposit_event_count_yesterday": (
                    settlement_daily.user_deposit_event_count if settlement_daily else None
                ),
                "user_deposit_unclassified_usdc_yesterday": decimal_string(
                    settlement_daily.user_deposit_unclassified_usdc
                )
                if settlement_daily
                else None,
                "user_deposit_unclassified_source_addresses_yesterday": (
                    settlement_daily.user_deposit_unclassified_source_addresses
                    if settlement_daily
                    else None
                ),
                "user_deposit_coverage": settlement_daily.user_deposit_coverage
                if settlement_daily
                else "ORDINARY_DEPOSIT_USDC_ONLY",
                "user_deposit_calculation_version": settlement_daily.calculation_version
                if settlement_daily
                else SETTLEMENT_DAILY_CALCULATION_VERSION,
                "user_deposit_completeness": settlement_daily.completeness
                if settlement_daily
                else settlement_completeness,
                "user_deposit_na_reason": settlement_na_reason,
                "user_deposit_last_updated_at": settlement_daily.calculated_at
                if settlement_daily
                else user_deposit_checkpoint.updated_at
                if user_deposit_checkpoint
                else None,
                "user_deposit_freshness": (
                    "FRESH"
                    if settlement_daily
                    and settlement_daily.calculated_at >= datetime.now(UTC) - timedelta(hours=30)
                    else "STALE"
                    if settlement_daily or user_deposit_checkpoint
                    else "UNAVAILABLE"
                ),
                # One-release compatibility aliases. Their basis is disclosed above.
                "active_pools_24h": settlement_daily.active_pool_addresses
                if settlement_daily
                else None,
                "new_pools_24h": settlement_daily.new_pool_addresses if settlement_daily else None,
                "publication_status": "READY_FOR_TEST_PUBLICATION"
                if publication_ready
                else "BACKFILLING",
            }
        )
        return data

    def latest_wallet_balance(self, address: str) -> dict[str, Any] | None:
        """Return the newest persisted chain snapshot for one monitored wallet."""
        normalized = address.casefold().strip()
        with Session(self.engine) as session:
            row = session.scalar(
                select(WalletBalanceSnapshot)
                .where(WalletBalanceSnapshot.wallet_address == normalized)
                .order_by(
                    WalletBalanceSnapshot.timestamp.desc(),
                    WalletBalanceSnapshot.block_number.desc(),
                )
                .limit(1)
            )
        if row is None:
            return None
        return {
            "balance_usdc": row.usdc_balance,
            "block_number": row.block_number,
            "retrieved_at": row.timestamp,
            "wallet_address": row.wallet_address,
            "source": "ARBITRUM_RPC_PERSISTED_SNAPSHOT",
        }

    def metric_history(self, keys: Sequence[str], days: int) -> list[dict[str, Any]]:
        cutoff = datetime.now(UTC) - timedelta(days=days)
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(OLPMetricSnapshot)
                    .where(
                        OLPMetricSnapshot.metric_key.in_(keys),
                        OLPMetricSnapshot.calculation_version == CALCULATION_VERSION,
                        OLPMetricSnapshot.timestamp >= cutoff,
                    )
                    .order_by(OLPMetricSnapshot.timestamp)
                )
            )
        return [
            {
                "timestamp": row.timestamp,
                "metric_key": row.metric_key,
                "value": decimal_string(row.value),
                "block_number": row.block_number,
                "source_classification": row.source_classification,
                "completeness": row.completeness,
                "na_reason": row.evidence.get("na_reason"),
            }
            for row in rows
        ]

    def pool_page(
        self,
        *,
        search: str | None,
        sort: str,
        offset: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], int]:
        cutoff = datetime.now(UTC) - timedelta(hours=24)
        with Session(self.engine) as session:
            filters = []
            if search:
                normalized_search = search.casefold().strip()
                if len(normalized_search) == 42:
                    party_pools = select(SettlementPoolParty.pool_address).where(
                        SettlementPoolParty.party_address == normalized_search
                    )
                    filters.append(
                        or_(
                            SettlementPool.pool_address == normalized_search,
                            SettlementPool.pool_address.in_(party_pools),
                        )
                    )
                elif len(normalized_search) == 66:
                    transaction_pools = select(SettlementPoolParty.pool_address).where(
                        SettlementPoolParty.first_seen_tx == normalized_search
                    )
                    filters.append(
                        or_(
                            SettlementPool.created_tx == normalized_search,
                            SettlementPool.pool_address.in_(transaction_pools),
                        )
                    )
                else:
                    filters.append(
                        or_(
                            SettlementPool.pool_uuid_string == normalized_search,
                            SettlementPool.creation_rfq_uuid_string == normalized_search,
                            SettlementPool.creation_parent_quote_uuid_string == normalized_search,
                        )
                    )
            total = session.scalar(select(func.count(SettlementPool.id)).where(*filters)) or 0
            statement = (
                select(SettlementPool)
                .outerjoin(
                    PoolCurrentBalance,
                    PoolCurrentBalance.pool_address == SettlementPool.pool_address,
                )
                .where(*filters)
            )
            if sort == "created":
                statement = statement.order_by(
                    SettlementPool.chain_created_at.desc(),
                    SettlementPool.pool_address,
                )
            else:
                statement = statement.order_by(
                    PoolCurrentBalance.usdc_balance.desc().nullslast(),
                    SettlementPool.pool_address,
                )
            pools = list(session.scalars(statement.offset(offset).limit(limit)))
            addresses = [row.pool_address for row in pools]
            balances = (
                {
                    row.pool_address: row
                    for row in session.scalars(
                        select(PoolCurrentBalance).where(
                            PoolCurrentBalance.pool_address.in_(addresses)
                        )
                    )
                }
                if addresses
                else {}
            )
            parties = (
                list(
                    session.scalars(
                        select(SettlementPoolParty).where(
                            SettlementPoolParty.pool_address.in_(addresses)
                        )
                    )
                )
                if addresses
                else []
            )
            flows = (
                list(
                    session.scalars(
                        select(ERC20Flow).where(
                            ERC20Flow.block_timestamp >= cutoff,
                            ERC20Flow.from_address.in_(addresses),
                            ERC20Flow.from_role == "settlement_pool",
                            ERC20Flow.to_role == "core_olp",
                        )
                    )
                )
                if addresses
                else []
            )
            events = (
                list(
                    session.scalars(
                        select(ClearingEvent).where(
                            ClearingEvent.block_timestamp >= cutoff,
                            ClearingEvent.pool_address.in_(addresses),
                            ClearingEvent.event_type == "olp_to_pool_transfer",
                        )
                    )
                )
                if addresses
                else []
            )
        counterparties: dict[str, list[str]] = {}
        for party in parties:
            counterparties.setdefault(party.pool_address, []).append(party.party_address)
        inflow: dict[str, Decimal] = {}
        outflow: dict[str, Decimal] = {}
        last_activity: dict[str, datetime] = {}
        for flow in flows:
            if flow.from_role == "settlement_pool" and flow.to_role == "core_olp":
                outflow[flow.from_address] = (
                    outflow.get(flow.from_address, Decimal(0)) + flow.amount_usdc
                )
                last_activity[flow.from_address] = max(
                    last_activity.get(flow.from_address, flow.block_timestamp),
                    flow.block_timestamp,
                )
        for event in events:
            if not event.pool_address:
                continue
            inflow[event.pool_address] = inflow.get(event.pool_address, Decimal(0)) + (
                event.party_one_amount or Decimal(0)
            )
            last_activity[event.pool_address] = max(
                last_activity.get(event.pool_address, event.block_timestamp), event.block_timestamp
            )
        rows = [
            {
                "pool_address": row.pool_address,
                "pool_uuid_decimal": decimal_string(row.pool_uuid_decimal),
                "pool_uuid_string": row.pool_uuid_string,
                "creator_address": row.creator_address,
                "created_tx": row.created_tx,
                "counterparties": sorted(set(counterparties.get(row.pool_address, []))),
                "created_at": row.chain_created_at,
                "created_block": row.created_block,
                "current_usdc": decimal_string(balances[row.pool_address].usdc_balance)
                if row.pool_address in balances
                else None,
                "inflow_24h": decimal_string(inflow.get(row.pool_address, Decimal(0))),
                "outflow_24h": decimal_string(outflow.get(row.pool_address, Decimal(0))),
                "net_flow_24h": decimal_string(
                    inflow.get(row.pool_address, Decimal(0))
                    - outflow.get(row.pool_address, Decimal(0))
                ),
                "last_activity": last_activity.get(row.pool_address),
                "active": row.active,
                "creation_rfq_uuid_string": row.creation_rfq_uuid_string,
                "creation_parent_quote_uuid_string": row.creation_parent_quote_uuid_string,
            }
            for row in pools
        ]
        if sort == "activity":
            rows.sort(key=lambda row: str(row.get("last_activity") or ""), reverse=True)
        return rows, int(total)

    def pool(self, address: str) -> dict[str, Any] | None:
        rows, _ = self.pool_page(
            search=address,
            sort="created",
            offset=0,
            limit=10,
        )
        return next((row for row in rows if row["pool_address"] == address), None)

    def settlement_page(
        self,
        event_type: str | None = None,
        *,
        search: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        allowed_event_types = {"pool_created", "olp_to_pool_transfer"}
        if event_type is not None and event_type not in allowed_event_types:
            raise ValueError("unsupported core-ledger event type")
        normalized_search = (search or "").strip().lower()
        with Session(self.engine) as session:
            public_window = (
                select(ClearingEvent.id)
                .where(ClearingEvent.event_type.in_(allowed_event_types))
                .order_by(
                    ClearingEvent.block_number.desc(),
                    ClearingEvent.log_index.desc(),
                    ClearingEvent.id.desc(),
                )
                .limit(self.public_event_limit)
                .subquery()
            )
            conditions: list[Any] = []
            if event_type is not None:
                conditions.append(ClearingEvent.event_type == event_type)
            if normalized_search:
                if len(normalized_search) == 42:
                    party_pools = select(SettlementPoolParty.pool_address).where(
                        SettlementPoolParty.party_address == normalized_search
                    )
                    conditions.append(
                        or_(
                            ClearingEvent.pool_address == normalized_search,
                            ClearingEvent.party_one == normalized_search,
                            ClearingEvent.party_two == normalized_search,
                            ClearingEvent.pool_address.in_(party_pools),
                        )
                    )
                elif len(normalized_search) == 66:
                    conditions.append(ClearingEvent.tx_hash == normalized_search)
                else:
                    conditions.append(
                        or_(
                            ClearingEvent.pool_uuid_string == normalized_search,
                            ClearingEvent.rfq_uuid_string == normalized_search,
                            ClearingEvent.parent_quote_uuid_string == normalized_search,
                        )
                    )
            statement = select(ClearingEvent).join(
                public_window, public_window.c.id == ClearingEvent.id
            )
            count_statement = (
                select(func.count())
                .select_from(ClearingEvent)
                .join(public_window, public_window.c.id == ClearingEvent.id)
            )
            if conditions:
                statement = statement.where(*conditions)
                count_statement = count_statement.where(*conditions)
            total = int(session.scalar(count_statement) or 0)
            rows = list(
                session.scalars(
                    statement.order_by(
                        ClearingEvent.block_number.desc(),
                        ClearingEvent.log_index.desc(),
                        ClearingEvent.id.desc(),
                    )
                    .offset(offset)
                    .limit(limit)
                )
            )
            reconciliation_rows = (
                list(
                    session.scalars(
                        select(OLPReconciliationResult).where(
                            OLPReconciliationResult.clearing_event_id.in_([row.id for row in rows]),
                            OLPReconciliationResult.calculation_version == RECONCILIATION_VERSION,
                        )
                    )
                )
                if rows
                else []
            )
            pool_addresses = sorted(
                {row.pool_address for row in rows if row.pool_address is not None}
            )
            party_rows = (
                list(
                    session.scalars(
                        select(SettlementPoolParty).where(
                            SettlementPoolParty.pool_address.in_(pool_addresses)
                        )
                    )
                )
                if pool_addresses
                else []
            )
        reconciliations = {row.clearing_event_id: row for row in reconciliation_rows}
        counterparties: dict[str, list[str]] = {}
        for party in party_rows:
            counterparties.setdefault(party.pool_address, []).append(party.party_address)
        return [
            {
                "timestamp": row.block_timestamp,
                "block_number": row.block_number,
                "event_type": row.event_type,
                "pool_address": row.pool_address,
                "tx_hash": row.tx_hash,
                "party_one": row.party_one,
                "party_two": row.party_two,
                "counterparty_addresses": sorted(
                    set(counterparties.get(row.pool_address or "", []))
                ),
                "party_one_amount": decimal_string(row.party_one_amount),
                "party_two_amount": decimal_string(row.party_two_amount),
                "reconciled": reconciliations[row.id].status == "PASS"
                if row.id in reconciliations
                else row.reconciled,
                "reconciliation_path": reconciliations[row.id].reconciliation_path
                if row.id in reconciliations
                else None,
                "reconciliation_version": reconciliations[row.id].calculation_version
                if row.id in reconciliations
                else None,
                "pool_uuid_string": row.pool_uuid_string,
                "rfq_uuid_string": row.rfq_uuid_string,
                "parent_quote_uuid_string": row.parent_quote_uuid_string,
            }
            for row in rows
        ], total

    def settlements(self, event_type: str | None = None) -> list[dict[str, Any]]:
        rows, _ = self.settlement_page(event_type, offset=0, limit=500)
        return rows

    def user_deposit_page(
        self,
        *,
        search: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return bounded, reproducible ordinary depositUSDC evidence."""

        normalized_search = (search or "").strip().lower()
        conditions: list[Any] = [OLPUserDepositEvent.quality_status == "PASS"]
        if normalized_search:
            if len(normalized_search) == 42:
                conditions.append(
                    or_(
                        OLPUserDepositEvent.pool_address == normalized_search,
                        OLPUserDepositEvent.depositor_address == normalized_search,
                        OLPUserDepositEvent.transaction_sender == normalized_search,
                    )
                )
            elif len(normalized_search) == 66:
                conditions.append(OLPUserDepositEvent.tx_hash == normalized_search)
            else:
                return [], 0
        with Session(self.engine) as session:
            total = int(
                session.scalar(
                    select(func.count()).select_from(OLPUserDepositEvent).where(*conditions)
                )
                or 0
            )
            rows = list(
                session.scalars(
                    select(OLPUserDepositEvent)
                    .where(*conditions)
                    .order_by(
                        OLPUserDepositEvent.block_timestamp.desc(),
                        OLPUserDepositEvent.event_log_index.desc(),
                    )
                    .offset(offset)
                    .limit(limit)
                )
            )
        return [
            {
                "timestamp": row.block_timestamp,
                "block_number": row.block_number,
                "tx_hash": row.tx_hash,
                "event_log_index": row.event_log_index,
                "transfer_log_index": row.transfer_log_index,
                "pool_address": row.pool_address,
                "pool_uuid_decimal": decimal_string(row.pool_uuid_decimal),
                "depositor_address": row.depositor_address,
                "transaction_sender": row.transaction_sender,
                "amount_usdc": decimal_string(row.amount_usdc),
                "classification": row.classification,
                "quality_status": row.quality_status,
                "na_reason": row.na_reason,
                "parser_version": row.parser_version,
                "source_classification": "ONCHAIN_VERIFIED",
            }
            for row in rows
        ], total

    def risk_markets(self) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = list(session.scalars(select(VariationalListingCurrent)))
        items = []
        for row in rows:
            risk = risk_metrics(row.long_oi, row.short_oi)
            annualized: Decimal | None = None
            if (
                row.funding_rate is not None
                and row.funding_interval_s
                and row.funding_interval_s > 0
            ):
                annualized = (
                    row.funding_rate * Decimal(31_536_000) / Decimal(row.funding_interval_s)
                )
            items.append(
                {
                    "ticker": row.ticker,
                    "name": row.name,
                    "long_oi": decimal_string(row.long_oi),
                    "short_oi": decimal_string(row.short_oi),
                    "net_user_exposure": decimal_string(cast(Decimal, risk["net_user_exposure"])),
                    "implied_olp_exposure": decimal_string(
                        cast(Decimal, risk["implied_olp_exposure"])
                    ),
                    "imbalance_ratio": decimal_string(
                        cast(Decimal | None, risk["imbalance_ratio"])
                    ),
                    "funding_rate_raw": decimal_string(row.funding_rate),
                    "funding_interval_s": row.funding_interval_s,
                    "funding_rate_annualized": decimal_string(annualized),
                    "funding_annualized_label": "p.a." if annualized is not None else None,
                    "source_classification": "DERIVED",
                }
            )
        items.sort(
            key=lambda item: abs(Decimal(cast(str, item["implied_olp_exposure"]))), reverse=True
        )
        return items

    def anomalies(self) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = list(
                session.scalars(
                    select(OLPAnomaly)
                    .where(OLPAnomaly.type != "LOSS_REFUND_MISMATCH")
                    .order_by(OLPAnomaly.resolved, OLPAnomaly.timestamp.desc())
                    .limit(500)
                )
            )
        return [
            {
                "timestamp": row.timestamp,
                "severity": row.severity,
                "type": row.type,
                "entity": row.entity,
                "expected": row.expected,
                "actual": row.actual,
                "tx_hash": row.tx_hash,
                "details": row.details,
                "resolved": row.resolved,
            }
            for row in rows
        ]

    def health(self) -> dict[str, Any]:
        with Session(self.engine) as session:
            checkpoints = list(
                session.scalars(select(OLPIndexerCheckpoint).order_by(OLPIndexerCheckpoint.stream))
            )
            latest_run = session.scalar(
                select(OLPSnapshotRun)
                .where(OLPSnapshotRun.snapshot_type == "POOL_BALANCES")
                .order_by(OLPSnapshotRun.captured_at.desc())
                .limit(1)
            )
            unresolved_rows = (
                session.scalar(
                    select(func.count(OLPAnomaly.id)).where(OLPAnomaly.resolved.is_(False))
                )
                or 0
            )
            anomaly_groups = list(
                session.execute(
                    select(OLPAnomaly.type, OLPAnomaly.entity, OLPAnomaly.severity)
                    .where(OLPAnomaly.resolved.is_(False))
                    .distinct()
                )
            )
            unresolved = sum(1 for _, _, severity in anomaly_groups if severity != "INFO")
            informational = sum(1 for _, _, severity in anomaly_groups if severity == "INFO")
            pool_count = session.scalar(select(func.count(SettlementPool.id))) or 0
        required_checkpoints = self._required_checkpoints(checkpoints)
        external_flow_checkpoints = [
            row for row in checkpoints if row.stream in {"core_external_in", "core_external_out"}
        ]
        external_flows_ready = len(external_flow_checkpoints) == 2 and all(
            row.status == "CAUGHT_UP" for row in external_flow_checkpoints
        )
        caught_up = bool(required_checkpoints) and all(
            row.status == "CAUGHT_UP" for row in required_checkpoints
        )
        complete = latest_run is not None and latest_run.status == "COMPLETE"
        publication_ready = caught_up and complete and unresolved == 0
        backfill_progress = self._backfill_progress(
            checkpoints,
            latest_run.block_number if latest_run is not None else None,
        )
        return {
            "overall": "PASS" if caught_up and complete else "PARTIAL",
            "publication_gate": "READY_FOR_TEST_PUBLICATION"
            if publication_ready
            else "BACKFILLING",
            "data_scope": "OLP_CORE_LEDGER" if self.data_scope == "core" else "FULL_SETTLEMENT",
            "pool_count": int(pool_count),
            "unresolved_anomalies": int(unresolved),
            "unresolved_anomaly_rows": int(unresolved_rows),
            "informational_findings": int(informational),
            "latest_snapshot": None
            if latest_run is None
            else {
                "captured_at": latest_run.captured_at,
                "block_number": latest_run.block_number,
                "expected_count": latest_run.expected_count,
                "observed_count": latest_run.observed_count,
                "status": latest_run.status,
                "failure_reason": latest_run.failure_reason,
            },
            "backfill_progress": backfill_progress,
            "external_flow_index": {
                "status": "PASS" if external_flows_ready else "BACKFILLING",
                "retention_rows": self.external_flow_retention_rows,
                "scope": "OFFICIAL_CORE_OLP_NATIVE_USDC_NON_POOL_COUNTERPARTIES",
                "checkpoints": [
                    {
                        "stream": row.stream,
                        "next_block": row.next_block,
                        "last_confirmed_block": row.last_confirmed_block,
                        "coverage_start_block": row.coverage_start_block,
                        "coverage_start_at": row.coverage_start_at,
                        "status": row.status,
                        "updated_at": row.updated_at,
                        "error": row.error,
                    }
                    for row in external_flow_checkpoints
                ],
            },
            "checkpoints": [
                {
                    "stream": row.stream,
                    "next_block": row.next_block,
                    "last_confirmed_block": row.last_confirmed_block,
                    "status": row.status,
                    "updated_at": row.updated_at,
                    "error": row.error,
                }
                for row in required_checkpoints
            ],
        }
