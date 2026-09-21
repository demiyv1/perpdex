import re
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from .config import Settings
from .enums import MappingStatus
from .models import AssetMapping, AssetMappingAudit


def normalize_label(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "", value.upper())


@dataclass(frozen=True)
class MappingCandidate:
    source_symbol: str
    source_name: str
    source_asset_class: str
    canonical_symbol: str
    canonical_name: str
    canonical_asset_class: str
    conflict_detected: bool = False


@dataclass(frozen=True)
class MappingDecision:
    score: Decimal
    suggested_status: MappingStatus
    reasons: tuple[str, ...]


def score_candidate(candidate: MappingCandidate) -> MappingDecision:
    score = Decimal("0")
    reasons: list[str] = []
    if normalize_label(candidate.source_symbol) == normalize_label(candidate.canonical_symbol):
        score += Decimal("0.60")
        reasons.append("SYMBOL_EXACT")
    source_name = normalize_label(candidate.source_name)
    canonical_name = normalize_label(candidate.canonical_name)
    if source_name == canonical_name:
        score += Decimal("0.30")
        reasons.append("NAME_EXACT")
    elif source_name in canonical_name or canonical_name in source_name:
        score += Decimal("0.20")
        reasons.append("NAME_CONTAINED")
    if candidate.source_asset_class == candidate.canonical_asset_class:
        score += Decimal("0.10")
        reasons.append("ASSET_CLASS_EXACT")
    if candidate.conflict_detected:
        return MappingDecision(score, MappingStatus.NEEDS_REVIEW, (*reasons, "CONFLICT"))
    if score >= Decimal("0.95"):
        status = MappingStatus.AUTO_VERIFIED
    elif score >= Decimal("0.75"):
        status = MappingStatus.PROBABLE_MATCH
    else:
        status = MappingStatus.NEEDS_REVIEW
    return MappingDecision(score, status, tuple(reasons))


def eligible_for_cross_venue_research(status: MappingStatus) -> bool:
    return status in {
        MappingStatus.VERIFIED,
        MappingStatus.AUTO_VERIFIED,
        MappingStatus.MANUAL_VERIFIED,
    }


def apply_manual_review(
    settings: Settings,
    mapping_id: str,
    decision: MappingStatus,
    operator: str,
    reason: str,
) -> dict[str, Any]:
    if decision not in {MappingStatus.MANUAL_VERIFIED, MappingStatus.NEEDS_REVIEW}:
        raise ValueError("manual decision must be MANUAL_VERIFIED or NEEDS_REVIEW")
    if not operator.strip() or not reason.strip():
        raise ValueError("operator and reason are required")
    engine = create_engine(settings.database_compute_url, pool_pre_ping=True, poolclass=NullPool)
    with Session(engine) as session:
        mapping = session.get(AssetMapping, mapping_id)
        if mapping is None:
            raise ValueError("mapping not found")
        previous = {"status": mapping.status, "mapping_version": mapping.mapping_version}
        mapping.status = decision.value
        mapping.mapping_version = f"manual:{uuid.uuid4()}"
        current = {"status": mapping.status, "mapping_version": mapping.mapping_version}
        session.add(
            AssetMappingAudit(
                id=str(uuid.uuid4()),
                mapping_id=mapping.id,
                previous_value=previous,
                new_value=current,
                operator=operator.strip(),
                reason=reason.strip(),
            )
        )
        session.commit()
    engine.dispose()
    return {"mapping_id": mapping_id, **current, "audit_written": True}
