from datetime import date
from decimal import Decimal

from carryscope.enums import FundingDirectionModel, MappingStatus, RunClass
from carryscope.research import (
    EligibilityInput,
    evaluate_eligibility,
    funding_direction_factor,
    listing_entry_eligible,
    rolling_opportunity_identity,
    rolling_schedule,
)


def valid_eligibility() -> EligibilityInput:
    return EligibilityInput(
        run_class=RunClass.PRODUCTION,
        cohort_type="ROLLING_30D",
        mapping_status=MappingStatus.VERIFIED,
        entry_successful=True,
        funding_direction_model=FundingDirectionModel.EXPLICIT_BILATERAL,
        funding_history_complete=True,
        exit_successful=True,
        critical_data_gap=False,
        full_30d_elapsed=True,
        timestamps_within_tolerance=True,
        final_result_present=True,
        final_result_immutable=True,
    )


def test_eligibility_is_fail_closed() -> None:
    assert evaluate_eligibility(valid_eligibility()).eligible is True
    invalid = EligibilityInput(
        **{**valid_eligibility().__dict__, "funding_history_complete": False}
    )
    result = evaluate_eligibility(invalid)
    assert result.eligible is False
    assert result.reasons == ("FUNDING_GAP",)


def test_unverified_single_rate_has_no_direction_factor() -> None:
    assert (
        funding_direction_factor(
            FundingDirectionModel.SINGLE_RATE_AMBIGUOUS,
            "LONG",
            documented_long_factor=Decimal("1"),
        )
        is None
    )


def test_verified_factor_must_still_be_supplied() -> None:
    assert funding_direction_factor(FundingDirectionModel.EXPLICIT_BILATERAL, "SHORT") is None
    assert funding_direction_factor(
        FundingDirectionModel.EXPLICIT_BILATERAL,
        "SHORT",
        documented_short_factor=Decimal("-1"),
    ) == Decimal("-1")


def test_rolling_schedule_and_identity_are_deterministic() -> None:
    entry, end = rolling_schedule(date(2026, 9, 12))
    assert entry.isoformat() == "2026-09-12T00:05:00+00:00"
    assert (end - entry).days == 30
    identity = rolling_opportunity_identity("asset-1", date(2026, 9, 12), RunClass.PRODUCTION)
    assert identity == "asset-1:ROLLING_30D:2026-09-12:PRODUCTION"


def test_listing_starts_from_first_valid_tradable_observation() -> None:
    allowed, reasons = listing_entry_eligible(
        {
            "market_present": True,
            "price": "100",
            "quote_stale": False,
            "market_status": "TRADABLE",
            "mapping_status": "VERIFIED",
        }
    )
    assert allowed is True
    assert reasons == ()
    blocked, blocked_reasons = listing_entry_eligible(
        {
            "market_present": True,
            "price": None,
            "quote_stale": True,
            "market_status": "HALTED",
            "mapping_status": "NEEDS_REVIEW",
        }
    )
    assert blocked is False
    assert set(blocked_reasons) == {
        "PRICE_MISSING",
        "QUOTE_STALE",
        "MARKET_NOT_TRADABLE",
        "MAPPING_UNVERIFIED",
    }
