import ipaddress
import threading
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from urllib.parse import urlparse

import httpx

from .config import Settings
from .providers import ProviderUnavailable

BALANCE_OF_SELECTOR = "70a08231"
DECIMALS_SELECTOR = "313ce567"


@dataclass(frozen=True)
class OLPVaultSnapshot:
    balance_usdc: Decimal
    block_number: int
    retrieved_at: datetime
    wallet_address: str
    token_address: str
    token_decimals: int
    chain: str = "arbitrum"
    source: str = "ARBITRUM_RPC_ETH_CALL"
    cache_status: str = "FRESH"
    stale_reason: str | None = None


class ArbitrumOLPVaultProvider:
    """Read the configured OLP wallet's native USDC balance from Arbitrum RPC."""

    def __init__(
        self,
        settings: Settings,
        *,
        wallet_address: str | None = None,
        address_error: str = "OLP_VAULT_ADDRESS_INVALID",
        transport: httpx.BaseTransport | None = None,
        clock: Any = None,
        monotonic: Any = None,
        sleeper: Any = None,
    ) -> None:
        self.settings = settings
        self.wallet_address = wallet_address or settings.olp_vault_address
        self.address_error = address_error
        self.transport = transport
        self.clock = clock or (lambda: datetime.now(UTC))
        self.monotonic = monotonic or time.monotonic
        self.sleeper = sleeper or time.sleep
        self._lock = threading.Lock()
        self._snapshot: OLPVaultSnapshot | None = None
        self._snapshot_monotonic: float | None = None

    @staticmethod
    def _normalize_address(value: str, reason: str) -> str:
        normalized = value.strip().lower()
        if not normalized.startswith("0x") or len(normalized) != 42:
            raise ProviderUnavailable(reason)
        try:
            int(normalized[2:], 16)
        except ValueError as error:
            raise ProviderUnavailable(reason) from error
        return normalized

    def _rpc(self, client: httpx.Client, method: str, params: list[Any], request_id: int) -> str:
        response = client.post(
            self.settings.arbitrum_rpc_url,
            json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params},
        )
        if response.is_redirect:
            raise ProviderUnavailable("ARBITRUM_RPC_REDIRECT_REJECTED")
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("id") != request_id:
            raise ProviderUnavailable("ARBITRUM_RPC_SCHEMA_INVALID")
        if payload.get("error") is not None:
            raise ProviderUnavailable("ARBITRUM_RPC_CALL_FAILED")
        result = payload.get("result")
        if not isinstance(result, str) or not result.startswith("0x"):
            raise ProviderUnavailable("ARBITRUM_RPC_RESULT_INVALID")
        return result

    def _fetch(self) -> OLPVaultSnapshot:
        parsed = urlparse(self.settings.arbitrum_rpc_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ProviderUnavailable("ARBITRUM_RPC_HOST_NOT_ALLOWED")
        try:
            rpc_ip = ipaddress.ip_address(parsed.hostname)
        except ValueError:
            rpc_ip = None
        if rpc_ip is not None and (rpc_ip.is_private or rpc_ip.is_loopback or rpc_ip.is_link_local):
            raise ProviderUnavailable("ARBITRUM_RPC_HOST_NOT_ALLOWED")

        wallet = self._normalize_address(self.wallet_address, self.address_error)
        token = self._normalize_address(
            self.settings.olp_usdc_contract, "OLP_USDC_CONTRACT_INVALID"
        )
        balance_data = "0x" + BALANCE_OF_SELECTOR + wallet[2:].rjust(64, "0")
        last_error: Exception | None = None

        for attempt in range(self.settings.olp_vault_max_attempts):
            try:
                with httpx.Client(
                    transport=self.transport,
                    follow_redirects=False,
                    timeout=httpx.Timeout(
                        self.settings.olp_vault_read_timeout_seconds,
                        connect=self.settings.olp_vault_connect_timeout_seconds,
                    ),
                    headers={"User-Agent": "CarryScope/0.1 (+https://varscope.xyz/methodology)"},
                ) as client:
                    block_hex = self._rpc(client, "eth_blockNumber", [], 1)
                    decimals_hex = self._rpc(
                        client,
                        "eth_call",
                        [{"to": token, "data": "0x" + DECIMALS_SELECTOR}, block_hex],
                        2,
                    )
                    balance_hex = self._rpc(
                        client,
                        "eth_call",
                        [{"to": token, "data": balance_data}, block_hex],
                        3,
                    )
                block_number = int(block_hex, 16)
                decimals = int(decimals_hex, 16)
                raw_balance = int(balance_hex, 16)
                if decimals != 6:
                    raise ProviderUnavailable("OLP_USDC_DECIMALS_UNEXPECTED")
                return OLPVaultSnapshot(
                    balance_usdc=Decimal(raw_balance).scaleb(-decimals),
                    block_number=block_number,
                    retrieved_at=cast(datetime, self.clock()).astimezone(UTC),
                    wallet_address=wallet,
                    token_address=token,
                    token_decimals=decimals,
                )
            except (httpx.HTTPError, ValueError, TypeError, ProviderUnavailable) as error:
                last_error = error
                if attempt + 1 < self.settings.olp_vault_max_attempts:
                    self.sleeper(float(2**attempt))

        if isinstance(last_error, ProviderUnavailable):
            raise last_error
        raise ProviderUnavailable("ARBITRUM_RPC_UNAVAILABLE") from last_error

    def snapshot(self, *, force: bool = False) -> OLPVaultSnapshot:
        now = float(self.monotonic())
        if (
            not force
            and self._snapshot is not None
            and self._snapshot_monotonic is not None
            and now - self._snapshot_monotonic < self.settings.olp_vault_cache_seconds
        ):
            return self._snapshot

        with self._lock:
            now = float(self.monotonic())
            if (
                not force
                and self._snapshot is not None
                and self._snapshot_monotonic is not None
                and now - self._snapshot_monotonic < self.settings.olp_vault_cache_seconds
            ):
                return self._snapshot
            try:
                fresh = self._fetch()
            except ProviderUnavailable as error:
                if (
                    self._snapshot is not None
                    and self._snapshot_monotonic is not None
                    and now - self._snapshot_monotonic
                    <= self.settings.olp_vault_stale_max_seconds
                ):
                    return replace(
                        self._snapshot,
                        cache_status="STALE",
                        stale_reason=str(error),
                    )
                raise
            self._snapshot = fresh
            self._snapshot_monotonic = now
            return fresh


class ArbitrumProtocolVaultProvider(ArbitrumOLPVaultProvider):
    """Read the configured protocol treasury wallet's native USDC balance."""

    def __init__(self, settings: Settings, **kwargs: Any) -> None:
        super().__init__(
            settings,
            wallet_address=settings.protocol_vault_address,
            address_error="PROTOCOL_VAULT_ADDRESS_INVALID",
            **kwargs,
        )
