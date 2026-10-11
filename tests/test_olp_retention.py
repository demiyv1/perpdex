from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from carryscope.config import Settings
from carryscope.models import (
    Base,
    ClearingEvent,
    CoreOLPExternalFlow,
    OLPReconciliationResult,
    OLPUserDepositEvent,
    SettlementPool,
    SettlementPoolParty,
)
from carryscope.olp_monitor import OLPReader
from carryscope.olp_retention import prune_olp_core_events


def _event(index: int, event_type: str) -> ClearingEvent:
    timestamp = datetime(2026, 9, 1, tzinfo=UTC) + timedelta(minutes=index)
    return ClearingEvent(
        id=f"event-{index}",
        created_at=timestamp,
        chain_id=42161,
        block_number=index,
        block_hash="0x" + f"{index:064x}",
        block_timestamp=timestamp,
        tx_hash="0x" + f"{index:064x}",
        log_index=0,
        event_type=event_type,
        pool_address=f"0x{index:040x}",
        party_one=f"0x{index + 100:040x}",
        party_two=None,
        party_one_amount_raw=Decimal(index * 1_000_000),
        party_two_amount_raw=None,
        party_one_amount=Decimal(index),
        party_two_amount=None,
        pool_uuid_decimal=Decimal(index),
        pool_uuid_string=f"00000000-0000-0000-0000-{index:012d}",
        rfq_uuid_decimal=Decimal(index + 1),
        rfq_uuid_string=f"00000000-0000-0000-0000-{index + 1:012d}",
        parent_quote_uuid_decimal=None,
        parent_quote_uuid_string=None,
        source_address=f"0x{index + 200:040x}",
        reconciled=True,
        reconciliation_difference_raw=Decimal(0),
        parser_version="test-v1",
        raw_json={"index": index},
    )


def _reconciliation(index: int) -> OLPReconciliationResult:
    return OLPReconciliationResult(
        id=f"reconciliation-{index}",
        created_at=datetime(2026, 9, 1, tzinfo=UTC) + timedelta(minutes=index),
        clearing_event_id=f"event-{index}",
        chain_id=42161,
        tx_hash="0x" + f"{index:064x}",
        log_index=0,
        status="PASS",
        reconciliation_path="DIRECT",
        expected_amount_raw=Decimal(index * 1_000_000),
        matched_amount_raw=Decimal(index * 1_000_000),
        direct_amount_raw=Decimal(index * 1_000_000),
        source_to_oracle_amount_raw=Decimal(0),
        oracle_to_pool_amount_raw=Decimal(0),
        difference_raw=Decimal(0),
        receipt_status="0x1",
        receipt_to=f"0x{index:040x}",
        calculation_version="test-v1",
        evidence={"index": index},
    )


def _external_flow(index: int) -> CoreOLPExternalFlow:
    timestamp = datetime(2026, 9, 1, tzinfo=UTC) + timedelta(minutes=index)
    return CoreOLPExternalFlow(
        id=f"external-{index}",
        created_at=timestamp,
        chain_id=42161,
        block_number=index,
        block_hash="0x" + f"{index:064x}",
        block_timestamp=timestamp,
        tx_hash="0x" + f"{index + 10_000:064x}",
        log_index=0,
        direction="INFLOW" if index % 2 else "OUTFLOW",
        counterparty_address=f"0x{index + 500:040x}",
        counterparty_role="unknown",
        amount_raw=Decimal(index * 1_000_000),
        amount_usdc=Decimal(index),
    )


def _user_deposit(index: int, timestamp: datetime) -> OLPUserDepositEvent:
    return OLPUserDepositEvent(
        id=f"deposit-{index}",
        chain_id=42161,
        block_number=index,
        block_hash="0x" + f"{index + 20_000:064x}",
        block_timestamp=timestamp,
        tx_hash="0x" + f"{index + 30_000:064x}",
        event_log_index=index,
        transfer_log_index=index + 1,
        pool_address=f"0x{index + 1_000:040x}",
        pool_uuid_decimal=Decimal(index),
        depositor_address=f"0x{index + 2_000:040x}",
        transaction_sender=f"0x{index + 3_000:040x}",
        call_selector="0x9180f580",
        call_amount_raw=Decimal(index * 1_000_000 + 100_000),
        transfer_amount_raw=Decimal(index * 1_000_000),
        amount_usdc=Decimal(index),
        classification="VERIFIED_USER_SIDE",
        quality_status="PASS",
        na_reason=None,
        parser_version="test-v1",
        evidence={},
    )


def test_retention_keeps_newest_rows_and_matching_reconciliations(tmp_path: Path) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'olp-retention.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for index in range(1, 7):
            event_type = "olp_to_pool_transfer" if index % 2 == 0 else "pool_created"
            session.add(_event(index, event_type))
            if event_type == "olp_to_pool_transfer":
                session.add(_reconciliation(index))
            session.add(_external_flow(index))
        session.add(_user_deposit(1, datetime(2020, 1, 1, tzinfo=UTC)))
        session.add(_user_deposit(2, datetime.now(UTC)))
        session.commit()

    result = prune_olp_core_events(
        Settings(database_migrator_url=url),
        retain_rows=3,
        external_retain_rows=2,
    )

    assert result == {
        "status": "PRUNED",
        "retention_rows": 3,
        "rows_before": 6,
        "events_deleted": 3,
        "reconciliations_deleted": 1,
        "rows_after": 3,
        "external_flow_retention_rows": 2,
        "external_flows_before": 6,
        "external_flows_deleted": 4,
        "external_flows_after": 2,
        "user_deposit_retention_days": 35,
        "user_deposits_before": 2,
        "user_deposits_deleted": 1,
        "user_deposits_after": 1,
    }
    with Session(engine) as session:
        assert list(
            session.scalars(select(ClearingEvent.block_number).order_by(ClearingEvent.block_number))
        ) == [4, 5, 6]
        assert session.scalar(select(func.count()).select_from(OLPReconciliationResult)) == 2
        assert list(
            session.scalars(
                select(CoreOLPExternalFlow.block_number).order_by(CoreOLPExternalFlow.block_number)
            )
        ) == [5, 6]
        assert list(session.scalars(select(OLPUserDepositEvent.block_number))) == [2]
    engine.dispose()


def test_public_search_never_reaches_past_bounded_window(tmp_path: Path) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'olp-public-window.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for index in range(1, 9):
            session.add(
                _event(
                    index,
                    "olp_to_pool_transfer" if index % 2 == 0 else "pool_created",
                )
            )
        session.commit()

    reader = OLPReader(engine, public_event_limit=5)
    old_rows, old_total = reader.settlement_page(search=f"0x{1:040x}")
    new_rows, new_total = reader.settlement_page(search=f"0x{8:040x}")
    transfer_rows, transfer_total = reader.settlement_page(
        "olp_to_pool_transfer", offset=0, limit=2
    )

    assert old_rows == []
    assert old_total == 0
    assert [row["block_number"] for row in new_rows] == [8]
    assert new_total == 1
    assert [row["block_number"] for row in transfer_rows] == [8, 6]
    assert transfer_total == 3
    engine.dispose()


def test_pool_and_ledger_search_support_counterparty_hash_and_pool_address(
    tmp_path: Path,
) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'olp-search.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    pool_address = f"0x{7:040x}"
    counterparty = f"0x{777:040x}"
    creation_tx = "0x" + f"{700:064x}"
    transfer = _event(8, "olp_to_pool_transfer")
    transfer.pool_address = pool_address
    transfer_tx = transfer.tx_hash
    with Session(engine) as session:
        session.add_all(
            [
                SettlementPool(
                    id="pool-search",
                    pool_address=pool_address,
                    pool_uuid_decimal=Decimal(7),
                    pool_uuid_string="00000000-0000-0000-0000-000000000007",
                    creator_address=f"0x{70:040x}",
                    created_block=7,
                    created_tx=creation_tx,
                    block_hash="0x" + f"{7:064x}",
                    chain_created_at=datetime(2026, 9, 1, tzinfo=UTC),
                    initial_other_addresses=[counterparty],
                    creation_rfq_uuid_decimal=None,
                    creation_rfq_uuid_string=None,
                    creation_parent_quote_uuid_decimal=None,
                    creation_parent_quote_uuid_string=None,
                    active=True,
                ),
                SettlementPoolParty(
                    id="party-search",
                    pool_address=pool_address,
                    party_address=counterparty,
                    source="pool_created",
                    first_seen_block=7,
                    first_seen_tx=creation_tx,
                    first_seen_at=datetime(2026, 9, 1, tzinfo=UTC),
                ),
                transfer,
            ]
        )
        session.commit()

    reader = OLPReader(engine, public_event_limit=10)
    for query in (counterparty, creation_tx, pool_address):
        pool_rows, pool_total = reader.pool_page(
            search=query,
            sort="created",
            offset=0,
            limit=10,
        )
        assert pool_total == 1
        assert pool_rows[0]["pool_address"] == pool_address
        assert pool_rows[0]["created_tx"] == creation_tx

    counterparty_events, counterparty_total = reader.settlement_page(search=counterparty)
    hash_events, hash_total = reader.settlement_page(search=transfer_tx)
    pool_events, pool_total = reader.settlement_page(search=pool_address)

    assert counterparty_total == 1
    assert counterparty_events[0]["pool_address"] == pool_address
    assert hash_total == 1
    assert hash_events[0]["tx_hash"] == transfer_tx
    assert pool_total == 1
    assert pool_events[0]["pool_address"] == pool_address
    engine.dispose()
