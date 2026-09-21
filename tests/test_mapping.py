from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from carryscope.config import Settings
from carryscope.enums import MappingStatus
from carryscope.mapping import (
    MappingCandidate,
    apply_manual_review,
    eligible_for_cross_venue_research,
    score_candidate,
)
from carryscope.models import (
    AssetMapping,
    AssetMappingAudit,
    Base,
    CanonicalAsset,
    MarketRegistry,
)
from carryscope.providers import discover_tradexyz_dex


def test_exact_candidate_can_be_auto_verified() -> None:
    decision = score_candidate(
        MappingCandidate("NVDA", "NVIDIA", "Equity", "NVDA", "NVIDIA", "Equity")
    )
    assert decision.suggested_status == MappingStatus.AUTO_VERIFIED
    assert str(decision.score) == "1.00"


def test_conflict_always_requires_review() -> None:
    decision = score_candidate(
        MappingCandidate(
            "GOLD",
            "Gold",
            "Commodity",
            "GOLD",
            "Gold",
            "Commodity",
            conflict_detected=True,
        )
    )
    assert decision.suggested_status == MappingStatus.NEEDS_REVIEW


def test_only_verified_mapping_enters_research() -> None:
    assert eligible_for_cross_venue_research(MappingStatus.AUTO_VERIFIED) is True
    assert eligible_for_cross_venue_research(MappingStatus.PROBABLE_MATCH) is False


def test_tradexyz_is_discovered_not_hardcoded() -> None:
    selected, status = discover_tradexyz_dex(
        {"dex_candidates": ["fixture:abc", "fixture:xyz"]}, "xyz"
    )
    assert selected == "fixture:xyz"
    assert status == "DISCOVERED_EXPECTED_MATCH"
    assert discover_tradexyz_dex({"dex_candidates": ["fixture:abc"]}, "xyz") == (
        None,
        "DEX_NEEDS_REVIEW",
    )


def test_manual_review_writes_audit(tmp_path: object) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path}/mapping.sqlite"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            CanonicalAsset(
                id="asset-1",
                canonical_identity="fixture:asset-1",
                symbol="ONE",
                name="Asset One",
                asset_class="Commodity",
            )
        )
        session.add(
            MarketRegistry(
                id="market-1",
                canonical_asset_id="asset-1",
                platform="fixture",
                source_market_id="source-1",
                symbol="ONE",
                name="Asset One",
                instrument_type="PERP",
                market_status="TRADABLE",
                first_seen_at=datetime(2026, 9, 12, tzinfo=UTC),
                last_seen_at=datetime(2026, 9, 12, tzinfo=UTC),
            )
        )
        session.add(
            AssetMapping(
                id="mapping-1",
                canonical_asset_id="asset-1",
                source_market_id="market-1",
                status="NEEDS_REVIEW",
                confidence=Decimal("0.70"),
                evidence={},
                mapping_version="candidate-v1",
            )
        )
        session.commit()
    result = apply_manual_review(
        Settings(database_compute_url=database_url),
        "mapping-1",
        MappingStatus.MANUAL_VERIFIED,
        "reviewer@example.invalid",
        "source contract manually compared",
    )
    assert result["status"] == "MANUAL_VERIFIED"
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AssetMappingAudit)) == 1
    engine.dispose()
