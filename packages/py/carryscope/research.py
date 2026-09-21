from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from .enums import FundingDirectionModel, MappingStatus, RunClass

VERIFIED_MAPPINGS = {
    MappingStatus.VERIFIED,
    MappingStatus.AUTO_VERIFIED,
    MappingStatus.MANUAL_VERIFIED,
}

VERIFIED_FUNDING_MODELS = {
    FundingDirectionModel.EXPLICIT_BILATERAL,
    FundingDirectionModel.VERIFIED_SYMMETRIC,
    FundingDirectionModel.MANUAL_VERIFIED,
}


@dataclass(frozen=True)
class EligibilityInput:
    run_class: RunClass
    cohort_type: str
    mapping_status: MappingStatus
    entry_successful: bool
    funding_direction_model: FundingDirectionModel
    funding_history_complete: bool
    exit_successful: bool
    critical_data_gap: bool
    full_30d_elapsed: bool
    timestamps_within_tolerance: bool
    final_result_present: bool
    final_result_immutable: bool


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    reasons: tuple[str, ...]


def funding_direction_factor(
    model: FundingDirectionModel,
    side: str,
    documented_long_factor: Decimal | None = None,
    documented_short_factor: Decimal | None = None,
) -> Decimal | None:
    if model not in VERIFIED_FUNDING_MODELS:
        return None
    if side == "LONG":
        return documented_long_factor
    if side == "SHORT":
        return documented_short_factor
    raise ValueError("side must be LONG or SHORT")


def evaluate_eligibility(value: EligibilityInput) -> EligibilityResult:
    checks: list[tuple[bool, str]] = [
        (value.run_class == RunClass.PRODUCTION, "NOT_PRODUCTION"),
        (value.cohort_type == "ROLLING_30D", "WRONG_COHORT_TYPE"),
        (value.mapping_status in VERIFIED_MAPPINGS, "MAPPING_UNVERIFIED"),
        (value.entry_successful, "ENTRY_FAILED"),
        (value.funding_direction_model in VERIFIED_FUNDING_MODELS, "FUNDING_SCHEMA_UNVERIFIED"),
        (value.funding_history_complete, "FUNDING_GAP"),
        (value.exit_successful, "EXIT_FAILED"),
        (not value.critical_data_gap, "CRITICAL_DATA_GAP"),
        (value.full_30d_elapsed, "NOT_MATURED"),
        (value.timestamps_within_tolerance, "TIME_MISMATCH"),
        (value.final_result_present, "FINAL_MISSING"),
        (value.final_result_immutable, "FINAL_NOT_IMMUTABLE"),
    ]
    reasons = tuple(reason for passed, reason in checks if not passed)
    return EligibilityResult(not reasons, reasons)


def rolling_schedule(day: date) -> tuple[datetime, datetime]:
    entry = datetime.combine(day, time(0, 5), tzinfo=UTC)
    return entry, entry + timedelta(days=30)


def rolling_opportunity_identity(asset_id: str, day: date, run_class: RunClass) -> str:
    return f"{asset_id}:ROLLING_30D:{day.isoformat()}:{run_class.value}"


def listing_entry_eligible(observation: dict[str, Any]) -> tuple[bool, tuple[str, ...]]:
    checks = [
        (bool(observation.get("market_present")), "MARKET_NOT_PRESENT"),
        (observation.get("price") is not None, "PRICE_MISSING"),
        (not bool(observation.get("quote_stale")), "QUOTE_STALE"),
        (observation.get("market_status") == "TRADABLE", "MARKET_NOT_TRADABLE"),
        (
            observation.get("mapping_status") in {status.value for status in VERIFIED_MAPPINGS},
            "MAPPING_UNVERIFIED",
        ),
    ]
    reasons = tuple(reason for passed, reason in checks if not passed)
    return not reasons, reasons
