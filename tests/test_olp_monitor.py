import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from carryscope.config import Settings
from carryscope.models import (
    Base,
    ClearingEvent,
    CoreOLPExternalFlow,
    ERC20Flow,
    OLPIndexerCheckpoint,
    OLPSettlementDailySnapshot,
    OLPSnapshotRun,
    OLPUserDepositEvent,
    SettlementPool,
    SettlementPoolParty,
    WalletBalanceSnapshot,
    WalletRegistry,
)
from carryscope.olp_monitor import (
    BALANCE_OF_SELECTOR,
    DEPOSIT_USDC_SELECTOR,
    OLP_TO_POOL_TOPIC,
    POOL_CREATED_TOPIC,
    TRANSFER_TOPIC,
    ArbitrumRPC,
    OLPIndexer,
    OLPProviderError,
    OLPReader,
    anomaly_dedupe_key,
    checkpoint_covers_block,
    decode_deposit_usdc_input,
    decode_olp_to_pool,
    decode_pool_created,
    decode_transfer,
    decode_try_aggregate_result,
    encode_try_aggregate_balance_calls,
    is_expected_pool_creator,
    olp_injection_source_summary,
    previous_utc_day_window,
    protocol_event_source_address,
    raw_usdc,
    reconcile_olp_transfers,
    reconcile_user_deposit_transfer,
    risk_metrics,
    settlement_daily_activity_counts,
    settlement_daily_user_deposits,
    tvl_metrics,
    uint128_to_uuid,
    uuid_to_uint128,
)


def _hash(byte: str) -> str:
    return "0x" + byte * 64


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


def test_deposit_usdc_decoder_and_exact_transfer_reconciliation() -> None:
    depositor = "0x" + "11" * 20
    pool = "0x" + "22" * 20
    token = "0x" + "33" * 20
    call = decode_deposit_usdc_input(
        DEPOSIT_USDC_SELECTOR + address_word(depositor) + word(1_000_000) + word(77) + word(88)
    )
    assert call == {
        "sender": depositor,
        "amount_raw": 1_000_000,
        "pool_uuid": 77,
        "transfer_uuid": 88,
    }
    result = reconcile_user_deposit_transfer(
        {
            "status": "0x1",
            "logs": [
                {
                    "address": token,
                    "topics": [
                        TRANSFER_TOPIC,
                        topic_address(depositor),
                        topic_address(pool),
                    ],
                    "data": "0x" + word(900_000),
                    "logIndex": "0x7",
                }
            ],
        },
        token_address=token,
        depositor_address=depositor,
        pool_address=pool,
        expected_amount_raw=900_000,
    )
    assert result == {"status": "PASS", "reason": None, "transfer_log_index": 7}
    with pytest.raises(ValueError):
        decode_deposit_usdc_input("0xdeadbeef")


def test_olp_injection_sources_are_not_inferred_from_event_name() -> None:
    core = "0x" + "11" * 20
    loss_refund = "0x" + "22" * 20
    unresolved = "0x" + "33" * 20
    summary = olp_injection_source_summary(
        [
            SimpleNamespace(party_one=core, party_one_amount=Decimal("10")),
            SimpleNamespace(party_one=loss_refund, party_one_amount=Decimal("3")),
            SimpleNamespace(party_one=unresolved, party_one_amount=Decimal("2.5")),
        ],
        core_address=core,
        wallet_roles={loss_refund: "loss_refund"},
    )
    assert summary["direct_core"] == Decimal("10")
    assert summary["known_non_core"] == Decimal("3")
    assert summary["unverified"] == Decimal("2.5")
    assert summary["unverified_addresses"] == [unresolved]


def test_previous_utc_day_and_activity_counts_use_closed_calendar_day(tmp_path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'olp-daily.db'}")
    Base.metadata.create_all(engine)
    window_start, window_end = previous_utc_day_window(datetime(2026, 9, 29, 12, 30, tzinfo=UTC))
    assert window_start == datetime(2026, 9, 28, tzinfo=UTC)
    assert window_end == datetime(2026, 9, 29, tzinfo=UTC)
    pool_one = "0x" + "11" * 20
    pool_two = "0x" + "22" * 20
    creator = "0x" + "33" * 20
    with Session(engine) as session:
        for index, (address, created_at) in enumerate(
            ((pool_one, window_start), (pool_two, window_end)), start=1
        ):
            session.add(
                SettlementPool(
                    id=f"pool-{index}",
                    pool_address=address,
                    pool_uuid_decimal=Decimal(index),
                    pool_uuid_string=f"00000000-0000-0000-0000-{index:012d}",
                    creator_address=creator,
                    created_block=index,
                    created_tx=_hash(str(index)),
                    block_hash=_hash("a"),
                    chain_created_at=created_at,
                    initial_other_addresses=[],
                    creation_rfq_uuid_decimal=None,
                    creation_rfq_uuid_string=None,
                    creation_parent_quote_uuid_decimal=None,
                    creation_parent_quote_uuid_string=None,
                    active=True,
                )
            )
        for index in (1, 2):
            session.add(
                OLPUserDepositEvent(
                    id=f"deposit-{index}",
                    chain_id=42161,
                    block_number=index,
                    block_hash=_hash("b"),
                    block_timestamp=window_start + timedelta(hours=index),
                    tx_hash=_hash(str(index + 2)),
                    event_log_index=index,
                    transfer_log_index=index + 10,
                    pool_address=pool_one,
                    pool_uuid_decimal=Decimal(1),
                    depositor_address=creator,
                    transaction_sender="0x" + "55" * 20,
                    call_selector=DEPOSIT_USDC_SELECTOR,
                    call_amount_raw=Decimal(100_001),
                    transfer_amount_raw=Decimal(1),
                    amount_usdc=Decimal("0.000001"),
                    classification="VERIFIED_USER_SIDE",
                    quality_status="PASS",
                    na_reason=None,
                    parser_version="test",
                    evidence={},
                )
            )
            session.add(
                ClearingEvent(
                    id=f"event-{index}",
                    chain_id=42161,
                    block_number=index,
                    block_hash=_hash("b"),
                    block_timestamp=window_start + timedelta(hours=index),
                    tx_hash=_hash(str(index + 2)),
                    log_index=index,
                    event_type="olp_to_pool_transfer",
                    pool_address=pool_one,
                    party_one=creator,
                    party_two=None,
                    party_one_amount_raw=Decimal(1),
                    party_two_amount_raw=None,
                    party_one_amount=Decimal("0.000001"),
                    party_two_amount=None,
                    pool_uuid_decimal=None,
                    pool_uuid_string=None,
                    rfq_uuid_decimal=None,
                    rfq_uuid_string=None,
                    parent_quote_uuid_decimal=None,
                    parent_quote_uuid_string=None,
                    source_address=creator,
                    reconciled=True,
                    reconciliation_difference_raw=Decimal(0),
                    parser_version="test",
                    raw_json={},
                )
            )
        session.add(
            ERC20Flow(
                id="flow-1",
                chain_id=42161,
                block_number=3,
                block_hash=_hash("c"),
                block_timestamp=window_start + timedelta(hours=3),
                tx_hash=_hash("6"),
                log_index=3,
                from_address=pool_two,
                to_address=creator,
                amount_raw=Decimal(1),
                amount_usdc=Decimal("0.000001"),
                from_role="settlement_pool",
                to_role="core_olp",
            )
        )
        session.commit()
        assert settlement_daily_activity_counts(session, window_start, window_end) == (1, 2)
        deposit_summary = settlement_daily_user_deposits(session, window_start, window_end)
        assert deposit_summary["verified_usdc"] == Decimal("0.000002")
        assert deposit_summary["verified_event_count"] == 2
        assert deposit_summary["verified_source_addresses"] == 1
        assert deposit_summary["unclassified_usdc"] == 0
        assert deposit_summary["coverage"] == "ORDINARY_DEPOSIT_USDC_ONLY"
    engine.dispose()


def test_daily_snapshot_is_idempotent_and_keeps_one_hundred_days(tmp_path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'olp-retention.db'}")
    Base.metadata.create_all(engine)
    indexer = object.__new__(OLPIndexer)
    indexer.settings = Settings(olp_settlement_daily_retention_days=100)
    as_of = datetime(2026, 9, 29, 0, 30, tzinfo=UTC)
    run = OLPSnapshotRun(
        id="run",
        snapshot_type="POOL_BALANCES",
        captured_at=as_of,
        block_number=100,
        block_hash=_hash("d"),
        expected_count=0,
        observed_count=0,
        changed_count=0,
        status="COMPLETE",
        total_usdc=Decimal(0),
        failure_reason=None,
    )
    checkpoints = {
        stream: OLPIndexerCheckpoint(
            id=f"checkpoint-{stream}",
            stream=stream,
            next_block=101,
            last_confirmed_block=100,
            last_confirmed_block_hash=_hash("e"),
            chunk_size=100,
            status="CAUGHT_UP",
            parser_version="test",
            updated_at=as_of,
            error=None,
        )
        for stream in ("pool_created", "protocol_events", "pool_returns", "user_deposits")
    }
    checkpoints["user_deposits"].coverage_start_at = as_of - timedelta(days=2)
    with Session(engine) as session:
        for offset in range(1, 102):
            day = (as_of.date() - timedelta(days=offset)).isoformat()
            session.add(
                OLPSettlementDailySnapshot(
                    id=f"old-{offset}",
                    day_utc=day,
                    window_start_utc=as_of - timedelta(days=offset),
                    window_end_utc=as_of - timedelta(days=offset - 1),
                    new_pool_addresses=0,
                    active_pool_addresses=0,
                    completeness="PASS",
                    calculation_version="old-version",
                    source_checkpoint_evidence={},
                    calculated_at=as_of,
                )
            )
        session.commit()
        blocked = indexer._finalize_settlement_daily_snapshot(
            session,
            run=run,
            checkpoints={key: value for key, value in checkpoints.items() if key != "pool_returns"},
            as_of=as_of,
        )
        assert blocked == {
            "status": "BLOCKED",
            "day_utc": "2026-09-28",
            "reason": "DAILY_SNAPSHOT_INCOMPLETE",
        }
        first = indexer._finalize_settlement_daily_snapshot(
            session, run=run, checkpoints=checkpoints, as_of=as_of
        )
        second = indexer._finalize_settlement_daily_snapshot(
            session, run=run, checkpoints=checkpoints, as_of=as_of
        )
        session.commit()
        assert first["status"] == "WRITTEN"
        assert second["status"] == "EXISTS"
        assert (
            session.scalar(select(func.count(func.distinct(OLPSettlementDailySnapshot.day_utc))))
            == 100
        )
    engine.dispose()


def test_historical_pool_sample_keeps_verified_and_unclassified_deposits_separate(
    tmp_path,
) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'olp-deposit-regression.db'}")
    Base.metadata.create_all(engine)
    start = datetime(2026, 9, 24, tzinfo=UTC)
    end = datetime(2026, 10, 9, tzinfo=UTC)
    pool = "0x8e288315046efde2d6eb472bf762891d90270bbb"
    depositor = "0xc228de31cbe08ddb1204b6372d7afc6c9ab2413e"
    unclassified = "0x6df2af891379af92bfdc0a97e9feb12e53a047ba"
    amounts = (
        29_056_892_564,
        3_162_937_436,
        2_000_000_000,
        48_751_101_785,
        42_324_671_120,
        28_100_180_776,
        9_978_089_471,
    )
    with Session(engine) as session:
        for index, amount_raw in enumerate(amounts, start=1):
            session.add(
                OLPUserDepositEvent(
                    id=f"verified-{index}",
                    chain_id=42161,
                    block_number=index,
                    block_hash="0x" + f"{index:064x}",
                    block_timestamp=start + timedelta(hours=index),
                    tx_hash="0x" + f"{index + 100:064x}",
                    event_log_index=index,
                    transfer_log_index=index + 10,
                    pool_address=pool,
                    pool_uuid_decimal=Decimal(1),
                    depositor_address=depositor,
                    transaction_sender="0x" + "55" * 20,
                    call_selector=DEPOSIT_USDC_SELECTOR,
                    call_amount_raw=Decimal(amount_raw + 100_000),
                    transfer_amount_raw=Decimal(amount_raw),
                    amount_usdc=raw_usdc(amount_raw),
                    classification="VERIFIED_USER_SIDE",
                    quality_status="PASS",
                    na_reason=None,
                    parser_version="test",
                    evidence={},
                )
            )
        session.add(
            OLPUserDepositEvent(
                id="unclassified",
                chain_id=42161,
                block_number=99,
                block_hash="0x" + f"{99:064x}",
                block_timestamp=start + timedelta(days=1),
                tx_hash="0x" + f"{999:064x}",
                event_log_index=99,
                transfer_log_index=100,
                pool_address=pool,
                pool_uuid_decimal=Decimal(1),
                depositor_address=unclassified,
                transaction_sender="0x" + "66" * 20,
                call_selector=DEPOSIT_USDC_SELECTOR,
                call_amount_raw=Decimal(726_725_352_768),
                transfer_amount_raw=Decimal(726_725_252_768),
                amount_usdc=Decimal("726725.252768"),
                classification="UNCLASSIFIED",
                quality_status="PASS",
                na_reason="PARTY_NOT_REGISTERED_FOR_POOL",
                parser_version="test",
                evidence={},
            )
        )
        session.commit()
        summary = settlement_daily_user_deposits(session, start, end)

    assert summary["verified_usdc"] == Decimal("163373.873152")
    assert summary["verified_event_count"] == 7
    assert summary["verified_source_addresses"] == 1
    assert summary["unclassified_usdc"] == Decimal("726725.252768")
    assert summary["unclassified_source_addresses"] == 1
    evidence_rows, evidence_total = OLPReader(engine).user_deposit_page(
        search=depositor,
        limit=10,
    )
    assert evidence_total == 7
    assert len(evidence_rows) == 7
    assert {row["depositor_address"] for row in evidence_rows} == {depositor}
    assert {row["source_classification"] for row in evidence_rows} == {"ONCHAIN_VERIFIED"}
    engine.dispose()


def test_pool_created_page_returns_registered_counterparties(tmp_path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'olp-parties.db'}")
    Base.metadata.create_all(engine)
    pool = "0x" + "11" * 20
    creator = "0x" + "22" * 20
    counterparty = "0x" + "33" * 20
    timestamp = datetime(2026, 9, 28, 12, tzinfo=UTC)
    with Session(engine) as session:
        session.add(
            SettlementPoolParty(
                id="party",
                pool_address=pool,
                party_address=counterparty,
                source="pool_created",
                first_seen_block=1,
                first_seen_tx=_hash("1"),
                first_seen_at=timestamp,
            )
        )
        session.add(
            ClearingEvent(
                id="created-event",
                chain_id=42161,
                block_number=1,
                block_hash=_hash("2"),
                block_timestamp=timestamp,
                tx_hash=_hash("3"),
                log_index=0,
                event_type="pool_created",
                pool_address=pool,
                party_one=creator,
                party_two=None,
                party_one_amount_raw=None,
                party_two_amount_raw=None,
                party_one_amount=None,
                party_two_amount=None,
                pool_uuid_decimal=Decimal(1),
                pool_uuid_string="00000000-0000-0000-0000-000000000001",
                rfq_uuid_decimal=None,
                rfq_uuid_string=None,
                parent_quote_uuid_decimal=None,
                parent_quote_uuid_string=None,
                source_address=creator,
                reconciled=None,
                reconciliation_difference_raw=None,
                parser_version="test",
                raw_json={},
            )
        )
        session.commit()
    rows, total = OLPReader(engine).settlement_page("pool_created")
    assert total == 1
    assert rows[0]["party_one"] == creator
    assert rows[0]["counterparty_addresses"] == [counterparty]
    engine.dispose()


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


def test_core_external_flow_indexer_keeps_only_non_pool_counterparties(tmp_path) -> None:
    core = "0x74bbbb0e7f0bad6938509dd4b556a39a4db1f2cd"
    external = "0x1111111111111111111111111111111111111111"
    pool = "0x2222222222222222222222222222222222222222"
    block_time = datetime(2026, 9, 30, tzinfo=UTC)

    def transfer_log(
        sender: str,
        receiver: str,
        amount_raw: int,
        log_index: int,
    ) -> dict[str, object]:
        return {
            "address": "0xaf88d065e77c8cc2239327c5edb3a432268e5831",
            "topics": [TRANSFER_TOPIC, topic_address(sender), topic_address(receiver)],
            "data": "0x" + word(amount_raw),
            "blockNumber": hex(100),
            "blockHash": _hash("a"),
            "blockTimestamp": hex(int(block_time.timestamp())),
            "transactionHash": "0x" + f"{log_index + 1:064x}",
            "logIndex": hex(log_index),
        }

    class FlowRPC:
        def latest_block(self) -> int:
            return 100_012

        def block(self, number: int) -> dict[str, str]:
            return {
                "number": hex(number),
                "hash": _hash("a"),
                "timestamp": hex(int(block_time.timestamp())),
            }

        def blocks(self, numbers: list[int]) -> list[dict[str, str]]:
            return [self.block(number) for number in numbers]

        def logs(
            self,
            address: str | None,
            topics: list[object],
            start: int,
            end: int,
        ) -> list[dict[str, object]]:
            del address
            if not start <= 100 <= end:
                return []
            if topics[1] is None:
                return [
                    transfer_log(external, core, 2_000_000, 0),
                    transfer_log(pool, core, 9_000_000, 1),
                ]
            return [transfer_log(core, external, 500_000, 2)]

    url = f"sqlite+pysqlite:///{tmp_path / 'core-flows.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            SettlementPool(
                id="pool",
                pool_address=pool,
                pool_uuid_decimal=Decimal(1),
                pool_uuid_string="00000000-0000-0000-0000-000000000001",
                creator_address=core,
                created_block=1,
                created_tx=_hash("b"),
                block_hash=_hash("b"),
                chain_created_at=block_time,
                initial_other_addresses=[],
                creation_rfq_uuid_decimal=None,
                creation_rfq_uuid_string=None,
                creation_parent_quote_uuid_decimal=None,
                creation_parent_quote_uuid_string=None,
                active=True,
            )
        )
        session.commit()

    indexer = object.__new__(OLPIndexer)
    indexer.engine = engine
    indexer.settings = Settings(
        database_ingest_url=url,
        arbitrum_safe_block_lag=12,
        olp_backfill_start_block=1,
        olp_core_flow_backfill_blocks=100_000,
        olp_log_chunk_initial=20_000,
        olp_log_chunk_max=100_000,
        olp_log_max_chunks_per_stream=5,
    )
    indexer.rpc = FlowRPC()
    indexer._block_cache = {}

    result = indexer._index_core_external_flows()
    assert result["status"] == "CAUGHT_UP"
    with Session(engine) as session:
        rows = list(
            session.scalars(select(CoreOLPExternalFlow).order_by(CoreOLPExternalFlow.log_index))
        )
        assert [(row.direction, row.amount_usdc) for row in rows] == [
            ("INFLOW", Decimal("2")),
            ("OUTFLOW", Decimal("0.5")),
        ]
        checkpoints = list(
            session.scalars(
                select(OLPIndexerCheckpoint).where(
                    OLPIndexerCheckpoint.stream.in_(["core_external_in", "core_external_out"])
                )
            )
        )
        assert all(row.coverage_start_block == 1 for row in checkpoints)
    engine.dispose()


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


def test_monitored_wallet_snapshot_is_independent_of_pool_multicall(tmp_path) -> None:
    core_olp = "0x74bbbb0e7f0bad6938509dd4b556a39a4db1f2cd"

    class WalletOnlyRPC:
        def latest_block(self) -> int:
            return 120

        def block(self, number: int) -> dict[str, str]:
            assert number == 100
            return {
                "number": hex(number),
                "hash": _hash("a"),
                "timestamp": hex(int(datetime(2026, 9, 30, tzinfo=UTC).timestamp())),
            }

        def balances(self, addresses: list[str], block: int) -> list[int]:
            assert addresses == [core_olp]
            assert block == 100
            return [1_234_567]

    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'wallet-only.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            WalletRegistry(
                id="wallet-core",
                address=core_olp,
                chain="arbitrum",
                role="core_olp",
                label="Core OLP",
                source="test",
                confidence="official",
                updated_at=datetime(2026, 9, 30, tzinfo=UTC),
            )
        )
        session.commit()

    indexer = object.__new__(OLPIndexer)
    indexer.engine = engine
    indexer.settings = Settings(arbitrum_safe_block_lag=20)
    indexer.rpc = WalletOnlyRPC()
    indexer._block_cache = {}

    result = indexer._snapshot_monitored_wallets()
    assert result == {
        "job": "wallet-balances",
        "status": "COMPLETE",
        "block_number": 100,
        "wallets_written": 1,
    }
    with Session(engine) as session:
        row = session.scalar(select(WalletBalanceSnapshot))
        assert row is not None
        assert row.wallet_address == core_olp
        assert row.amount_raw == Decimal("1234567")
        assert row.usdc_balance.quantize(Decimal("0.000001")) == Decimal("1.234567")
    engine.dispose()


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
        OLPIndexerCheckpoint(
            stream="user_deposits",
            next_block=201,
            last_confirmed_block=200,
            status="CAUGHT_UP",
        ),
    ]
    progress = OLPReader(object(), backfill_start_block=1, data_scope="core")._backfill_progress(
        checkpoints, latest_snapshot_block=199
    )

    assert progress is not None
    assert progress["stream_count"] == 4
    assert [item["stream"] for item in progress["streams"]] == [
        "pool_created",
        "protocol_events",
        "pool_returns",
        "user_deposits",
    ]
    assert progress["progress_percent"] == "87.50"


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
        "core-flows",
        "receipt-flows",
        "user-deposits",
        "wallet-balances",
        "reconcile",
    }.issubset(OLPIndexer.JOBS)
