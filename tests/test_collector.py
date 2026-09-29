import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from carryscope.collector import run_job
from carryscope.config import Settings
from carryscope.models import (
    Base,
    CanonicalAsset,
    IngestRun,
    ListingEvent,
    MarketObservation,
    MarketRegistry,
    RawApiResponse,
    SchemaChangeEvent,
    SourceSchemaVersion,
)
from carryscope.repository import DatabaseRepository


def test_fixture_capture_is_persisted_once(tmp_path: object) -> None:
    database_path = str(tmp_path) + "/collector.sqlite"
    database_url = f"sqlite+pysqlite:///{database_path}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    settings = Settings(database_ingest_url=database_url)
    scheduled_at = datetime(2026, 9, 12, 0, 5, tzinfo=UTC)

    first = run_job(settings, "discovery", scheduled_at=scheduled_at, persist=True)
    second = run_job(settings, "discovery", scheduled_at=scheduled_at, persist=True)
    assert first["persistence"] == "CAPTURED"
    assert second["persistence"] == "ALREADY_CAPTURED"

    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(IngestRun)) == 1
        assert session.scalar(select(func.count()).select_from(RawApiResponse)) == 1
    engine.dispose()


def test_missing_values_are_not_coerced_to_zero() -> None:
    result = run_job(Settings(), "funding-sync")
    assert result["validation_status"] == "NOT_TESTED"
    assert result["persistence"] == "SKIPPED"


def test_schedule_sync_internal_failure_does_not_undo_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import carryscope.collector as collector_module

    class DiscoveryProvider:
        def discover(self) -> dict[str, object]:
            return {"listings": [{"ticker": "NEWS", "name": "Swap on New"}]}

    monkeypatch.setattr(collector_module, "provider_for", lambda settings, job: DiscoveryProvider())
    monkeypatch.setattr(collector_module, "persist_raw_capture", lambda *args: "CAPTURED")

    def fail_sync(*args: object) -> dict[str, object]:
        raise RuntimeError("document unavailable")

    monkeypatch.setattr(collector_module, "maybe_sync_swap_schedules", fail_sync)
    result = collector_module.run_job(Settings(data_mode="live"), "discovery", persist=True)
    assert result["status"] == "COMPLETE"
    assert result["persistence"] == "CAPTURED"
    assert result["swap_schedule_sync"] == {
        "status": "PARTIAL",
        "reason": "SCHEDULE_SYNC_INTERNAL_ERROR",
    }


def test_failed_persist_is_recorded_without_error_body(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    import carryscope.collector as collector_module

    database_url = f"sqlite+pysqlite:///{tmp_path}/failed-ingest.sqlite"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    settings = Settings(database_ingest_url=database_url)
    scheduled = datetime(2026, 9, 14, 6, 0, tzinfo=UTC)

    def fail_persist(*args: object) -> str:
        raise RuntimeError("sensitive upstream body must not be stored")

    monkeypatch.setattr(collector_module, "persist_raw_capture", fail_persist)
    with pytest.raises(RuntimeError):
        collector_module.run_job(settings, "discovery", scheduled_at=scheduled, persist=True)
    with Session(engine) as session:
        run = session.scalar(select(IngestRun))
        assert run is not None
        assert run.status == "FAILED"
        assert run.error == {"error_type": "RuntimeError"}
    engine.dispose()


def test_live_observation_normalizes_variational_rows_idempotently(tmp_path: object) -> None:
    database_path = str(tmp_path) + "/live.sqlite"
    database_url = f"sqlite+pysqlite:///{database_path}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    settings = Settings(
        data_mode="live",
        database_ingest_url=database_url,
    )
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "variational_live_stats.json").read_text(
            encoding="utf-8"
        )
    )
    scheduled_at = datetime(2026, 9, 12, 1, 2, tzinfo=UTC)

    from carryscope.collector import persist_raw_capture

    first = persist_raw_capture(settings, "observation", scheduled_at, payload)
    second = persist_raw_capture(settings, "observation", scheduled_at, payload)
    assert first == "CAPTURED"
    assert second == "ALREADY_CAPTURED"
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(CanonicalAsset)) == 4
        assert session.scalar(select(func.count()).select_from(MarketRegistry)) == 4
        assert session.scalar(select(func.count()).select_from(MarketObservation)) == 4
        swap = session.get(MarketRegistry, "variational:XTESTS")
        assert swap is not None
        assert swap.instrument_type == "SWAP"
        assert swap.classification_status == "PARTIAL"
        observation = session.scalar(
            select(MarketObservation).where(MarketObservation.market_id == "variational:XTESTS")
        )
        assert observation is not None
        assert observation.source_timestamp is None
        assert observation.raw_funding_rate == 0
        assert observation.metrics["trading_status"] == "UNKNOWN"
        assert observation.metrics["trading_status_reason"] == "UNMAPPED_SWAP_SCHEDULE"
        assert observation.metrics["trading_schedule_version"] == "variational-swap-hours-v1"
    fallback = DatabaseRepository(Settings(data_mode="live", database_url=database_url))
    fallback_markets = fallback.markets()
    assert len(fallback_markets) == 4
    assert (
        next(item for item in fallback_markets if item["symbol"] == "XTESTS")["freshness"]
        == "STALE_PERSISTED"
    )
    assert (
        next(item for item in fallback_markets if item["symbol"] == "XTESTS")["trading_status"]
        == "UNKNOWN"
    )
    assert len(fallback.assets()) == 4
    fallback.engine.dispose()
    engine.dispose()


def test_live_discovery_only_persists_raw_when_market_set_changes(tmp_path: object) -> None:
    database_path = str(tmp_path) + "/discovery.sqlite"
    database_url = f"sqlite+pysqlite:///{database_path}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    settings = Settings(data_mode="live", database_ingest_url=database_url)
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "variational_live_stats.json").read_text(
            encoding="utf-8"
        )
    )
    scheduled_at = datetime(2026, 9, 12, 1, 5, tzinfo=UTC)

    from carryscope.collector import persist_raw_capture

    assert persist_raw_capture(settings, "discovery", scheduled_at, payload) == "CAPTURED"
    assert (
        persist_raw_capture(
            settings,
            "discovery",
            scheduled_at + timedelta(minutes=5),
            payload,
        )
        == "NO_MARKET_CHANGE"
    )
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(IngestRun)) == 2
        assert session.scalar(select(func.count()).select_from(RawApiResponse)) == 1
        assert session.scalar(select(func.count()).select_from(ListingEvent)) == 4
        assert {event.event_type for event in session.scalars(select(ListingEvent))} == {
            "BASELINE_OBSERVED"
        }
    engine.dispose()


def test_listing_monitor_tracks_add_remove_and_reappearance(tmp_path: object) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path}/listing-monitor.sqlite"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    settings = Settings(data_mode="live", database_ingest_url=database_url)
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "variational_live_stats.json").read_text(
            encoding="utf-8"
        )
    )
    added = json.loads(json.dumps(payload))
    added["listings"].append(
        {
            "ticker": "NEWS",
            "name": "New Perpetual",
            "mark_price": "10",
            "volume_24h": "1",
            "open_interest": {
                "long_open_interest": "2",
                "short_open_interest": "1",
            },
            "funding_rate": "0.0001",
            "funding_interval_s": 3600,
        }
    )
    removed = json.loads(json.dumps(added))
    removed["listings"] = [item for item in removed["listings"] if item["ticker"] != "NEWS"]
    start = datetime(2026, 9, 12, 3, 0, tzinfo=UTC)

    from carryscope.collector import persist_raw_capture

    assert persist_raw_capture(settings, "discovery", start, payload) == "CAPTURED"
    assert (
        persist_raw_capture(settings, "discovery", start + timedelta(minutes=5), added)
        == "CAPTURED"
    )
    assert (
        persist_raw_capture(settings, "discovery", start + timedelta(minutes=10), removed)
        == "CAPTURED"
    )
    assert (
        persist_raw_capture(settings, "discovery", start + timedelta(minutes=15), removed)
        == "NO_MARKET_CHANGE"
    )
    assert (
        persist_raw_capture(settings, "discovery", start + timedelta(minutes=20), removed)
        == "NO_MARKET_CHANGE"
    )
    assert (
        persist_raw_capture(settings, "discovery", start + timedelta(minutes=25), removed)
        == "NO_MARKET_CHANGE"
    )
    with Session(engine) as session:
        confirmed_removed = session.get(MarketRegistry, "variational:NEWS")
        assert confirmed_removed is not None
        assert confirmed_removed.market_status == "NO_LONGER_OBSERVED"

    assert (
        persist_raw_capture(settings, "discovery", start + timedelta(minutes=30), added)
        == "CAPTURED"
    )

    with Session(engine) as session:
        events = list(
            session.scalars(
                select(ListingEvent)
                .where(ListingEvent.market_id == "variational:NEWS")
                .order_by(ListingEvent.detected_at)
            )
        )
        assert [event.event_type for event in events] == [
            "FIRST_SEEN_BY_CARRYSCOPE",
            "NO_LONGER_OBSERVED",
            "REAPPEARED",
        ]
        market = session.get(MarketRegistry, "variational:NEWS")
        assert market is not None
        assert market.market_status == "OBSERVED"
    engine.dispose()


def test_listing_backfill_uses_retained_quote_evidence(tmp_path: object) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path}/listing-backfill.sqlite"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    settings = Settings(data_mode="live", database_ingest_url=database_url)
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "variational_live_stats.json").read_text(
            encoding="utf-8"
        )
    )
    start = datetime.now(UTC).replace(microsecond=0)
    payload["listings"][1]["quotes"]["updated_at"] = (start - timedelta(seconds=30)).isoformat()

    from carryscope.collector import backfill_listing_events, persist_raw_capture

    persist_raw_capture(settings, "discovery", start, payload)
    persist_raw_capture(settings, "observation", start + timedelta(seconds=5), payload)
    with Session(engine) as session:
        session.query(ListingEvent).delete()
        session.commit()

    result = backfill_listing_events(settings)
    assert result["baseline_events_created"] == 4
    assert result["first_valid_tradable_events_created"] == 1
    with Session(engine) as session:
        btc_events = {
            event.event_type
            for event in session.scalars(
                select(ListingEvent).where(ListingEvent.market_id == "variational:BTC")
            )
        }
        assert btc_events == {"BASELINE_OBSERVED", "FIRST_VALID_TRADABLE"}
    engine.dispose()


def test_live_schema_change_creates_open_audit_event(tmp_path: object) -> None:
    database_path = str(tmp_path) + "/schema-change.sqlite"
    database_url = f"sqlite+pysqlite:///{database_path}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    settings = Settings(data_mode="live", database_ingest_url=database_url)
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "variational_live_stats.json").read_text(
            encoding="utf-8"
        )
    )
    changed = json.loads(json.dumps(payload))
    changed["new_top_level_field"] = "future"
    scheduled_at = datetime(2026, 9, 12, 2, 2, tzinfo=UTC)

    from carryscope.collector import persist_raw_capture

    persist_raw_capture(settings, "observation", scheduled_at, payload)
    persist_raw_capture(settings, "observation", scheduled_at + timedelta(hours=1), changed)
    with Session(engine) as session:
        event = session.scalar(select(SchemaChangeEvent))
        assert event is not None
        assert event.status == "OPEN"
        assert event.change_set["previous_fingerprint"] != event.change_set["current_fingerprint"]
    engine.dispose()


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="PostgreSQL integration only")
def test_postgres_schema_version_is_flushed_before_change_event() -> None:
    from carryscope.collector import persist_raw_capture

    admin_url = os.environ["TEST_POSTGRES_URL"]
    schema = "carryscope_collector_fk_test"
    admin_engine = create_engine(admin_url)
    with admin_engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_url = (
        make_url(admin_url)
        .update_query_dict({"options": f"-csearch_path={schema}"})
        .render_as_string(hide_password=False)
    )
    engine = create_engine(test_url)
    Base.metadata.create_all(engine)
    settings = Settings(data_mode="live", database_ingest_url=test_url)
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "variational_live_stats.json").read_text(
            encoding="utf-8"
        )
    )
    changed = json.loads(json.dumps(payload))
    changed["new_top_level_field"] = "future"
    scheduled = datetime(2026, 9, 14, 0, 0, tzinfo=UTC)
    try:
        assert persist_raw_capture(settings, "observation", scheduled, payload) == "CAPTURED"
        assert (
            persist_raw_capture(settings, "observation", scheduled + timedelta(hours=1), changed)
            == "CAPTURED"
        )
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(SourceSchemaVersion)) == 2
            assert session.scalar(select(func.count()).select_from(SchemaChangeEvent)) == 1
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin_engine.dispose()
