import json
import re
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from sqlalchemy.orm import Session

from carryscope.config import Settings
from carryscope.models import ClearingEvent, OLPIndexerCheckpoint
from carryscope.olp_monitor import (
    BALANCE_OF_SELECTOR,
    OLP_TO_POOL_TOPIC,
    POOL_CREATED_TOPIC,
    TRANSFER_TOPIC,
    ArbitrumRPC,
    OLPIndexer,
    OLPProviderError,
    OLPReader,
    anomaly_dedupe_key,
    checkpoint_covers_block,
    decode_olp_to_pool,
    decode_pool_created,
    decode_transfer,
    decode_try_aggregate_result,
    encode_try_aggregate_balance_calls,
    is_expected_pool_creator,
    protocol_event_source_address,
    raw_usdc,
    reconcile_olp_transfers,
    risk_metrics,
    tvl_metrics,
    uint128_to_uuid,
    uuid_to_uint128,
)


def word(value: int) -> str:
    return f"{value:064x}"


def address_word(value: str) -> str:
    return "0" * 24 + value.removeprefix("0x").lower()


def topic_address(value: str) -> str:
    return "0x" + address_word(value)


def test_uuid_conversion_and_zero_semantics() -> None:
    value = int("1234567812344abc8def1234567890ab", 16)
    rendered = uint128_to_uuid(value)
    assert rendered == "12345678-1234-4abc-8def-1234567890ab"
    assert uuid_to_uint128(rendered) == value
    assert uint128_to_uuid(0) is None
    with pytest.raises(ValueError):
        uint128_to_uuid(2**128)


def test_raw_usdc_never_uses_binary_float() -> None:
    assert raw_usdc(1) == Decimal("0.000001")
    assert raw_usdc(123_456_789) == Decimal("123.456789")
    with pytest.raises(ValueError):
        raw_usdc(-1)


def test_protocol_events_use_oracle_address_filter_only_in_core_scope() -> None:
    oracle = "0x84BE56470d45b7f6629A66A219a38681F6BA6172"
    assert (
        protocol_event_source_address(
            Settings(olp_data_scope="core", variational_oracle_address=oracle)
        )
        == oracle.lower()
    )
    assert (
        protocol_event_source_address(
            Settings(olp_data_scope="full", variational_oracle_address=oracle)
        )
        is None
    )


def test_pool_creator_must_match_configured_core_olp() -> None:
    core = "0x74bBBb0E7F0bAd6938509Dd4B556a39A4Db1F2Cd"
    assert is_expected_pool_creator(core, core.lower())
    assert not is_expected_pool_creator(
        "0x1111111111111111111111111111111111111111",
        core,
    )


def test_pool_created_decoder_handles_dynamic_other_addresses() -> None:
    creator = "0x1111111111111111111111111111111111111111"
    pool = "0x2222222222222222222222222222222222222222"
    other = "0x3333333333333333333333333333333333333333"
    fee = "0x4444444444444444444444444444444444444444"
    pool_uuid, rfq_uuid, parent_uuid = 11, 22, 33
    data = "".join(
        [
            word(192),
            address_word(pool),
            word(rfq_uuid),
            word(parent_uuid),
            address_word(fee),
            word(7),
            word(1),
            address_word(other),
        ]
    )
    decoded = decode_pool_created(
        {
            "topics": [POOL_CREATED_TOPIC, topic_address(creator), hex(pool_uuid)],
            "data": "0x" + data,
        }
    )
    assert decoded["creator_address"] == creator
    assert decoded["pool_address"] == pool
    assert decoded["other_addresses"] == [other]
    assert decoded["pool_uuid"] == pool_uuid
    assert decoded["rfq_uuid"] == rfq_uuid
    assert decoded["parent_quote_uuid"] == parent_uuid


def test_olp_to_pool_decoder_keeps_actual_source_wallet() -> None:
    loss_refund = "0xc47756133753280c37b227c24782984e021c4544"
    pool = "0x2222222222222222222222222222222222222222"
    decoded = decode_olp_to_pool(
        {
            "topics": [OLP_TO_POOL_TOPIC, topic_address(loss_refund), topic_address(pool)],
            "data": "0x" + word(9) + word(1_000_001) + word(10) + word(11),
        }
    )
    assert decoded["olp_wallet"] == loss_refund
    assert decoded["pool_address"] == pool
    assert decoded["amount_usdc"] == Decimal("1.000001")


def test_olp_reconciliation_finishes_before_append_only_insert() -> None:
    class EmptyReceiptRPC:
        def receipt(self, tx_hash: str) -> dict[str, object]:
            assert tx_hash == "0x" + "ab" * 32
            return {
                "logs": [],
                "status": "0x1",
                "to": "0x1111111111111111111111111111111111111111",
            }

    indexer = object.__new__(OLPIndexer)
    indexer.rpc = EmptyReceiptRPC()
    indexer.settings = Settings()
    event = ClearingEvent(tx_hash="0x" + "ab" * 32, block_timestamp=datetime.now(UTC))

    with Session() as session:
        indexer._reconcile_olp_event(
            session,
            event,
            "0x1111111111111111111111111111111111111111",
            "0x2222222222222222222222222222222222222222",
            0,
        )
        assert event.reconciled is True
        assert event.reconciliation_difference_raw == Decimal(0)

        session.add(event)
        with pytest.raises(OLPProviderError, match="before the clearing event is inserted"):
            indexer._reconcile_olp_event(
                session,
                event,
                "0x1111111111111111111111111111111111111111",
                "0x2222222222222222222222222222222222222222",
                0,
            )


def test_olp_transfer_reconciliation_accepts_direct_path() -> None:
    source = "0x1111111111111111111111111111111111111111"
    pool = "0x2222222222222222222222222222222222222222"
    oracle = "0x3333333333333333333333333333333333333333"
    result = reconcile_olp_transfers(
        [{"from_address": source, "to_address": pool, "amount_raw": 1_000_000}],
        source=source,
        pool=pool,
        oracle=oracle,
        expected_amount_raw=1_000_000,
        receipt_status="0x1",
        receipt_to=oracle,
    )
    assert result["status"] == "PASS"
    assert result["reconciliation_path"] == "DIRECT"
    assert result["difference_raw"] == 0


def test_olp_transfer_reconciliation_accepts_strict_oracle_path() -> None:
    source = "0x1111111111111111111111111111111111111111"
    pool = "0x2222222222222222222222222222222222222222"
    oracle = "0x3333333333333333333333333333333333333333"
    result = reconcile_olp_transfers(
        [
            {"from_address": source, "to_address": oracle, "amount_raw": 2_074_703},
            {"from_address": oracle, "to_address": pool, "amount_raw": 2_074_703},
        ],
        source=source,
        pool=pool,
        oracle=oracle,
        expected_amount_raw=2_074_703,
        receipt_status="0x1",
        receipt_to=oracle,
    )
    assert result["status"] == "PASS"
    assert result["reconciliation_path"] == "VIA_VARIATIONAL_ORACLE"
    assert result["source_to_oracle_amount_raw"] == 2_074_703
    assert result["oracle_to_pool_amount_raw"] == 2_074_703
    assert result["difference_raw"] == 0


def test_olp_transfer_reconciliation_rejects_incomplete_or_failed_path() -> None:
    source = "0x1111111111111111111111111111111111111111"
    pool = "0x2222222222222222222222222222222222222222"
    oracle = "0x3333333333333333333333333333333333333333"
    missing_second_leg = reconcile_olp_transfers(
        [{"from_address": source, "to_address": oracle, "amount_raw": 10}],
        source=source,
        pool=pool,
        oracle=oracle,
        expected_amount_raw=10,
        receipt_status="0x1",
        receipt_to=oracle,
    )
    failed_receipt = reconcile_olp_transfers(
        [{"from_address": source, "to_address": pool, "amount_raw": 10}],
        source=source,
        pool=pool,
        oracle=oracle,
        expected_amount_raw=10,
        receipt_status="0x0",
        receipt_to=pool,
    )
    assert missing_second_leg["status"] == "FAIL"
    assert failed_receipt["status"] == "FAIL"


def test_transfer_decoder_has_raw_and_decimal_amounts() -> None:
    sender = "0x1111111111111111111111111111111111111111"
    receiver = "0x2222222222222222222222222222222222222222"
    decoded = decode_transfer(
        {
            "topics": [TRANSFER_TOPIC, topic_address(sender), topic_address(receiver)],
            "data": "0x" + word(42),
        }
    )
    assert decoded == {
        "from_address": sender,
        "to_address": receiver,
        "amount_raw": 42,
        "amount_usdc": Decimal("0.000042"),
    }


def test_multicall_encoding_and_result_decoding() -> None:
    token = "0xaf88d065e77c8cc2239327c5edb3a432268e5831"
    addresses = [
        "0x1111111111111111111111111111111111111111",
        "0x2222222222222222222222222222222222222222",
    ]
    calldata = encode_try_aggregate_balance_calls(token, addresses)
    assert calldata.startswith("0xbce38bd7")
    assert BALANCE_OF_SELECTOR in calldata

    tuple_one = word(1) + word(64) + word(32) + word(100)
    tuple_two = word(1) + word(64) + word(32) + word(200)
    encoded = "0x" + word(32) + word(2) + word(64) + word(192) + tuple_one + tuple_two
    result = decode_try_aggregate_result(encoded)
    assert [int.from_bytes(value, "big") for success, value in result if success] == [100, 200]


def test_rpc_batch_preserves_request_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        responses = [
            {"jsonrpc": "2.0", "id": item["id"], "result": item["params"][0]}
            for item in reversed(payload)
        ]
        return httpx.Response(200, json=responses)

    rpc = ArbitrumRPC(
        Settings(olp_rpc_batch_size=2),
        transport=httpx.MockTransport(handler),
    )
    try:
        assert rpc.rpc_batch([("echo", ["first"]), ("echo", ["second"]), ("echo", ["third"])]) == [
            "first",
            "second",
            "third",
        ]
    finally:
        rpc.close()


def test_multicall_failed_batch_is_split_without_changing_order() -> None:
    addresses = [f"0x{value:040x}" for value in range(100)]

    class SplittingRPC(ArbitrumRPC):
        def call(self, to: str, data: str, block: int) -> str:
            del to, block
            encoded_addresses = re.findall(BALANCE_OF_SELECTOR + r"0{24}([0-9a-f]{40})", data)
            call_count = len(encoded_addresses)
            if call_count > 50:
                raise OLPProviderError("simulated provider payload limit")
            tuples = []
            offsets = []
            head_size = 32 * call_count
            cursor = head_size
            for encoded_address in encoded_addresses:
                offsets.append(word(cursor))
                item = word(1) + word(64) + word(32) + word(int(encoded_address, 16))
                tuples.append(item)
                cursor += len(item) // 2
            return "0x" + word(32) + word(len(tuples)) + "".join(offsets) + "".join(tuples)

    rpc = SplittingRPC(Settings(), transport=httpx.MockTransport(lambda _: httpx.Response(500)))
    try:
        assert rpc.balances(addresses, 123) == list(range(100))
    finally:
        rpc.close()


def test_pool_balance_batch_retries_with_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    class FlakyRPC:
        calls = 0

        def balances(self, addresses: list[str], block: int) -> list[int]:
            del block
            self.calls += 1
            if self.calls < 3:
                raise OLPProviderError("temporary public RPC failure")
            return list(range(len(addresses)))

    rpc = FlakyRPC()
    indexer = object.__new__(OLPIndexer)
    indexer.settings = Settings(
        olp_multicall_batch_attempts=4,
        olp_multicall_retry_base_seconds=1,
    )
    indexer.rpc = rpc
    sleeps: list[float] = []
    monkeypatch.setattr("carryscope.olp_monitor.time.sleep", sleeps.append)

    addresses = [f"0x{value:040x}" for value in range(3)]
    assert indexer._read_pool_balance_batch(addresses, 123) == [0, 1, 2]
    assert rpc.calls == 3
    assert sleeps == [1, 2]


def test_log_block_timestamp_avoids_redundant_block_requests() -> None:
    class NoBlockFetchRPC:
        def blocks(self, numbers: object) -> object:
            raise AssertionError(f"unexpected block fetch: {numbers}")

    indexer = object.__new__(OLPIndexer)
    indexer.rpc = NoBlockFetchRPC()
    indexer._block_cache = {}
    indexer._prefetch_log_blocks(
        [
            {
                "blockNumber": "0x64",
                "blockHash": "0x" + "ab" * 32,
                "blockTimestamp": "0x65000000",
            }
        ]
    )

    assert indexer._block_cache[100]["timestamp"] == "0x65000000"
    assert indexer._block_cache[100]["hash"] == "0x" + "ab" * 32


def test_zero_log_block_timestamp_fetches_canonical_block() -> None:
    class CanonicalBlockRPC:
        requested: list[int] = []

        def blocks(self, numbers: list[int]) -> list[dict[str, str]]:
            self.requested = numbers
            return [{"number": "0x64", "hash": "0x" + "cd" * 32, "timestamp": "0x65000000"}]

    rpc = CanonicalBlockRPC()
    indexer = object.__new__(OLPIndexer)
    indexer.rpc = rpc
    indexer._block_cache = {}
    indexer._prefetch_log_blocks(
        [{"blockNumber": "0x64", "blockHash": "0x" + "ab" * 32, "blockTimestamp": "0x0"}]
    )

    assert rpc.requested == [100]
    assert indexer._block_cache[100]["timestamp"] == "0x65000000"


def test_tvl_and_oi_formulas() -> None:
    metrics = tvl_metrics(Decimal("150"), Decimal("201"))
    assert metrics["verified_tvl"] == Decimal("150")
    assert metrics["difference"] == Decimal("-51")
    assert metrics["verification_match"] == Decimal("1") - Decimal("51") / Decimal("201")

    exposure = risk_metrics(Decimal("120"), Decimal("80"))
    assert exposure["net_user_exposure"] == Decimal("40")
    assert exposure["implied_olp_exposure"] == Decimal("-40")
    assert exposure["imbalance_ratio"] == Decimal("0.2")
    assert exposure["user_direction"] == "LONG"


def test_zero_gross_oi_has_no_ratio() -> None:
    assert risk_metrics(Decimal(0), Decimal(0))["imbalance_ratio"] is None


def test_backfill_progress_uses_latest_caught_up_height_as_target() -> None:
    checkpoints = [
        OLPIndexerCheckpoint(
            stream="pool_created",
            next_block=201,
            last_confirmed_block=200,
            status="CAUGHT_UP",
        ),
        OLPIndexerCheckpoint(
            stream="protocol_events",
            next_block=151,
            last_confirmed_block=150,
            status="BACKFILLING",
        ),
        OLPIndexerCheckpoint(
            stream="receipt_flows",
            next_block=101,
            last_confirmed_block=100,
            status="DEFERRED_PROTOCOL_BACKFILL",
        ),
    ]
    progress = OLPReader(object(), backfill_start_block=1, data_scope="full")._backfill_progress(
        checkpoints,
        latest_snapshot_block=199,
    )

    assert progress is not None
    assert progress["target_block"] == 200
    assert progress["progress_percent"] == "75.00"
    assert [item["progress_percent"] for item in progress["streams"]] == [
        "100.00",
        "75.00",
        "50.00",
    ]


def test_core_ledger_progress_excludes_receipt_flow_stream() -> None:
    checkpoints = [
        OLPIndexerCheckpoint(
            stream="pool_created",
            next_block=201,
            last_confirmed_block=200,
            status="CAUGHT_UP",
        ),
        OLPIndexerCheckpoint(
            stream="protocol_events",
            next_block=151,
            last_confirmed_block=150,
            status="BACKFILLING",
        ),
        OLPIndexerCheckpoint(
            stream="pool_returns",
            next_block=151,
            last_confirmed_block=150,
            status="BACKFILLING",
        ),
        OLPIndexerCheckpoint(
            stream="receipt_flows",
            next_block=101,
            last_confirmed_block=100,
            status="DISABLED_CORE_SCOPE",
        ),
    ]
    progress = OLPReader(object(), backfill_start_block=1, data_scope="core")._backfill_progress(
        checkpoints, latest_snapshot_block=199
    )

    assert progress is not None
    assert progress["stream_count"] == 3
    assert [item["stream"] for item in progress["streams"]] == [
        "pool_created",
        "protocol_events",
        "pool_returns",
    ]
    assert progress["progress_percent"] == "83.33"


def test_history_metric_requires_caught_up_checkpoint_covering_snapshot() -> None:
    checkpoint = OLPIndexerCheckpoint(
        stream="protocol_events",
        next_block=201,
        last_confirmed_block=200,
        status="CAUGHT_UP",
    )
    assert checkpoint_covers_block(checkpoint, 200)
    assert not checkpoint_covers_block(checkpoint, 201)
    checkpoint.status = "BACKFILLING"
    assert not checkpoint_covers_block(checkpoint, 200)
    assert not checkpoint_covers_block(None, 200)


def test_entity_alert_can_dedupe_without_transaction_hash() -> None:
    address = "0x1111111111111111111111111111111111111111"
    first = "0x" + "ab" * 32
    second = "0x" + "cd" * 32
    assert anomaly_dedupe_key(
        "NEW_POOL_FUNDING_SOURCE", address, first, include_tx=False
    ) == anomaly_dedupe_key("NEW_POOL_FUNDING_SOURCE", address, second, include_tx=False)
    assert anomaly_dedupe_key("EVENT_TRANSFER_MISMATCH", address, first) != anomaly_dedupe_key(
        "EVENT_TRANSFER_MISMATCH", address, second
    )


def test_olp_indexer_exposes_independent_backfill_jobs() -> None:
    assert {
        "pool-created",
        "protocol-events",
        "pool-returns",
        "receipt-flows",
        "reconcile",
    }.issubset(OLPIndexer.JOBS)
