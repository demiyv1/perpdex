from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from carryscope.config import Settings
from carryscope.models import Base, ClearingEvent, OLPReconciliationResult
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
        session.commit()

    result = prune_olp_core_events(Settings(database_migrator_url=url), retain_rows=3)

    assert result == {
        "status": "PRUNED",
        "retention_rows": 3,
        "rows_before": 6,
        "events_deleted": 3,
        "reconciliations_deleted": 1,
        "rows_after": 3,
    }
    with Session(engine) as session:
        assert list(session.scalars(select(ClearingEvent.block_number).order_by(ClearingEvent.block_number))) == [4, 5, 6]
        assert session.scalar(select(func.count()).select_from(OLPReconciliationResult)) == 2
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
