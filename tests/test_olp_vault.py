import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest

from carryscope.config import Settings
from carryscope.olp_vault import ArbitrumOLPVaultProvider, ArbitrumProtocolVaultProvider
from carryscope.providers import ProviderUnavailable


def _rpc_handler(*, balance: int = 12_223_955_135_637, decimals: int = 6):
    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        calls.append(payload)
        request_id = payload["id"]
        if payload["method"] == "eth_blockNumber":
            result = "0x1e2a7495"
        elif request_id == 2:
            result = hex(decimals)
        else:
            result = hex(balance)
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": request_id, "result": result},
            request=request,
        )

    return handler, calls


def test_arbitrum_olp_provider_reads_exact_usdc_balance_at_one_block() -> None:
    handler, calls = _rpc_handler()
    provider = ArbitrumOLPVaultProvider(
        Settings(data_mode="live"),
        transport=httpx.MockTransport(handler),
        clock=lambda: datetime(2026, 9, 17, 12, 30, tzinfo=UTC),
    )

    first = provider.snapshot()
    second = provider.snapshot()

    assert first is second
    assert first.balance_usdc == Decimal("12223955.135637")
    assert first.block_number == 506_098_837
    assert first.token_decimals == 6
    assert first.wallet_address == "0x74bbbb0e7f0bad6938509dd4b556a39a4db1f2cd"
    assert first.token_address == "0xaf88d065e77c8cc2239327c5edb3a432268e5831"
    assert len(calls) == 3
    assert calls[1]["params"][1] == "0x1e2a7495"  # type: ignore[index]
    assert calls[2]["params"][1] == "0x1e2a7495"  # type: ignore[index]


def test_arbitrum_olp_provider_returns_stale_last_success() -> None:
    handler, _ = _rpc_handler(balance=1_000_000)
    current = [0.0]
    failing = [False]

    def flaky(request: httpx.Request) -> httpx.Response:
        if failing[0]:
            return httpx.Response(503, request=request)
        return handler(request)

    provider = ArbitrumOLPVaultProvider(
        Settings(
            data_mode="live",
            olp_vault_cache_seconds=60,
            olp_vault_stale_max_seconds=900,
            olp_vault_max_attempts=1,
        ),
        transport=httpx.MockTransport(flaky),
        monotonic=lambda: current[0],
    )
    assert provider.snapshot().balance_usdc == Decimal("1.000000")
    current[0] = 61
    failing[0] = True
    stale = provider.snapshot()
    assert stale.cache_status == "STALE"
    assert stale.stale_reason == "ARBITRUM_RPC_UNAVAILABLE"


def test_arbitrum_olp_provider_rejects_unexpected_token_decimals() -> None:
    handler, _ = _rpc_handler(decimals=18)
    provider = ArbitrumOLPVaultProvider(
        Settings(data_mode="live", olp_vault_max_attempts=1),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderUnavailable, match="OLP_USDC_DECIMALS_UNEXPECTED"):
        provider.snapshot()


def test_protocol_vault_provider_uses_independent_configured_wallet() -> None:
    handler, calls = _rpc_handler(balance=42_500_000)
    provider = ArbitrumProtocolVaultProvider(
        Settings(data_mode="live"),
        transport=httpx.MockTransport(handler),
    )

    snapshot = provider.snapshot()

    assert snapshot.balance_usdc == Decimal("42.500000")
    assert snapshot.wallet_address == "0x5e91b40467fb8902c46a7b6cb90482363188d645"
    balance_call = calls[2]["params"]  # type: ignore[index]
    assert isinstance(balance_call, list)
    assert "5e91b40467fb8902c46a7b6cb90482363188d645" in str(balance_call[0])
