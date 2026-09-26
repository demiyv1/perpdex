import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from carryscope.collector import run_job
from carryscope.config import Settings
from carryscope.models import Base, VariationalListingSnapshot, VariationalMarketSnapshotCurrent
from carryscope.olp_monitor import OLPIndexer
from carryscope.protocol_volume import fetch_variational_volume
from carryscope.providers import VariationalPublicProvider
from carryscope.variational_snapshot import (
    capture_variational_market_snapshot,
    current_or_refresh_for_entry,
    read_variational_market_snapshot,
)

FIXTURE = Path(__file__).parent / "fixtures" / "variational_live_stats.json"


def _settings(tmp_path: object) -> tuple[Settings, object]:
    url = f"sqlite+pysqlite:///{tmp_path}/canonical-snapshot.sqlite"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    return (
        Settings(
            data_mode="live",
            database_url=url,
            database_ingest_url=url,
            database_compute_url=url,
            variational_min_request_interval_seconds=0,
        ),
        engine,
    )


def test_canonical_snapshot_is_shared_and_entry_refreshes_only_after_sixty_seconds(
    tmp_path: object,
) -> None:
    settings, engine = _settings(tmp_path)
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    current = [datetime(2026, 9, 23, 0, 0, tzinfo=UTC)]
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=payload, request=request)

    provider = VariationalPublicProvider(
        settings,
        transport=httpx.MockTransport(handler),
        clock=lambda: current[0],
    )
    first, first_refreshed = capture_variational_market_snapshot(
        settings, provider=provider, now=current[0]
    )
    assert first_refreshed
    assert calls == 1

    current[0] += timedelta(seconds=30)
    second = current_or_refresh_for_entry(settings, provider=provider, now=current[0])
    assert second.content_hash == first.content_hash
    assert calls == 1

    persisted = read_variational_market_snapshot(settings, now=current[0])
    assert persisted.cache_status == "FRESH"
    assert persisted.stats.num_markets == 4

    current[0] += timedelta(seconds=31)
    third = current_or_refresh_for_entry(settings, provider=provider, now=current[0])
    assert third.retrieved_at == current[0]
    assert calls == 2
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(VariationalMarketSnapshotCurrent)) == 1
    engine.dispose()


def test_collectors_and_hourly_listing_history_read_postgres_without_upstream(
    tmp_path: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings, engine = _settings(tmp_path)
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    observed_at = datetime.now(UTC).replace(microsecond=0)
    provider = VariationalPublicProvider(
        settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload, request=request)
        ),
        clock=lambda: observed_at,
    )
    capture_variational_market_snapshot(settings, provider=provider, now=observed_at)

    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("consumer attempted a duplicate upstream request")

    monkeypatch.setattr(VariationalPublicProvider, "snapshot", forbidden)
    result = run_job(settings, "observation", scheduled_at=observed_at)
    assert result["rows"] == 4

    with httpx.Client(trust_env=False) as client:
        volume = fetch_variational_volume(client, settings)
    assert volume.volume_24h_usd == Decimal("1234567.8901")
    assert volume.evidence["source"] == "POSTGRES_CANONICAL_SNAPSHOT"

    indexer = OLPIndexer(settings, database_url=settings.database_ingest_url)
    try:
        history = indexer.run("listings")
    finally:
        indexer.close()
    assert history["upstream_refreshed"] is False
    assert history["rows_written"] == 4
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(VariationalListingSnapshot)) == 4
    engine.dispose()


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="PostgreSQL integration only")
def test_postgres_advisory_lock_coalesces_cross_process_refreshes() -> None:
    admin_url = os.environ["TEST_POSTGRES_URL"]
    schema = "carryscope_variational_snapshot_lock_test"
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
    settings = Settings(
        data_mode="live",
        database_url=test_url,
        database_ingest_url=test_url,
        database_compute_url=test_url,
        variational_min_request_interval_seconds=0,
    )
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    observed_at = datetime(2026, 9, 23, 0, 0, tzinfo=UTC)
    count_lock = threading.Lock()
    calls = 0

    def provider() -> VariationalPublicProvider:
        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            with count_lock:
                calls += 1
            return httpx.Response(200, json=payload, request=request)

        return VariationalPublicProvider(
            settings,
            transport=httpx.MockTransport(handler),
            clock=lambda: observed_at,
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(
                executor.map(
                    lambda item: capture_variational_market_snapshot(
                        settings,
                        provider=item,
                        now=observed_at,
                    ),
                    [provider(), provider()],
                )
            )
        assert calls == 1
        assert sorted(refreshed for _, refreshed in results) == [False, True]
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin_engine.dispose()
