"""Provider-independent daily buyback contract; no implicit production data source.

Adapters must supply attributable, finalized executions and verified day coverage.
Transfers, burns and announcements never become purchases through aggregation.
"""

from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class BuybackEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    platform: str = Field(min_length=1)
    network: str = Field(min_length=1)
    transaction_id: str = Field(min_length=1)
    execution_index: str = Field(min_length=1)
    event_type: Literal["PURCHASE", "TRANSFER", "BURN", "ANNOUNCEMENT"]
    occurred_at: datetime
    token_id: str = Field(min_length=1)  # network-qualified contract/native asset identity
    quantity: Decimal = Field(gt=0, max_digits=78, decimal_places=36)
    payment_asset_id: str | None = None
    payment_quantity: Decimal | None = Field(default=None, ge=0, max_digits=78, decimal_places=36)
    usd_value: Decimal | None = Field(default=None, ge=0, max_digits=78, decimal_places=36)
    valuation_source: str | None = None
    valuation_at: datetime | None = None
    evidence_uri: str = Field(min_length=1)
    attribution_evidence: str | None = None
    methodology_version: str = Field(min_length=1)
    finalized: bool = False
    valid: bool = True

    @field_validator("occurred_at", "valuation_at")
    @classmethod
    def aware_utc(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("timestamps must include a timezone")
            return value.astimezone(UTC)
        return value

    @model_validator(mode="after")
    def coherent_amounts(self) -> "BuybackEvent":
        if (self.payment_asset_id is None) != (self.payment_quantity is None):
            raise ValueError("payment asset and amount must be supplied together")
        if self.payment_asset_id is not None and not self.payment_asset_id.strip():
            raise ValueError("payment asset cannot be blank")
        if self.usd_value is not None and (
            not self.valuation_source or self.valuation_at is None
        ):
            raise ValueError("USD valuation requires a source and timestamp")
        return self

    @property
    def identity(self) -> tuple[str, str, str]:
        return self.network, self.transaction_id, self.execution_index


class BuybackDay(BaseModel):
    model_config = ConfigDict(frozen=True)

    platform: str
    day_utc: date
    coverage: Literal["COMPLETE", "PARTIAL", "UNKNOWN"]
    status: Literal["COMPLETE", "PARTIAL", "UNKNOWN"]
    purchase_count: int
    quantities_by_token: dict[str, Decimal]
    payments_by_asset: dict[str, Decimal]
    observed_usd_subtotal: Decimal | None
    missing_payment_count: int
    missing_valuation_count: int
    excluded_purchase_count: int
    evidence_uris: list[str]


def aggregate_buyback_day(
    events: list[BuybackEvent],
    *,
    platform: str,
    day_utc: date,
    coverage: Literal["COMPLETE", "PARTIAL", "UNKNOWN"],
) -> BuybackDay:
    """Aggregate one UTC day from a resolved effective event set.

    Exact duplicate executions are idempotent. Conflicting versions must be
    resolved by the adapter's correction/reorg ledger, never by input order.
    A complete empty day is zero; an unknown/partial empty day remains unknown.
    """
    unique: dict[tuple[str, str, str], BuybackEvent] = {}
    for event in events:
        if event.platform != platform or event.occurred_at.date() != day_utc:
            continue
        prior = unique.get(event.identity)
        if prior is not None and prior != event:
            raise ValueError(f"unresolved execution conflict: {event.identity}")
        unique[event.identity] = event

    purchases = [event for event in unique.values() if event.event_type == "PURCHASE"]
    accepted = [
        event for event in purchases
        if event.valid and event.finalized and event.attribution_evidence
        and event.attribution_evidence.strip()
    ]
    excluded = sum(event.valid for event in purchases) - len(accepted)
    missing_payment = sum(event.payment_quantity is None for event in accepted)
    missing_usd = sum(event.usd_value is None for event in accepted)
    quantities: dict[str, Decimal] = {}
    payments: dict[str, Decimal] = {}
    usd: Decimal | None = None
    # Inputs allow 78 digits. Reserve enough precision for any in-memory batch
    # including differing scales, rather than inheriting Decimal's default 28.
    with localcontext() as context:
        context.prec = 160 + len(str(len(accepted)))
        for event in accepted:
            quantities[event.token_id] = quantities.get(event.token_id, Decimal(0)) + event.quantity
            if event.payment_quantity is not None and event.payment_asset_id is not None:
                asset = event.payment_asset_id
                payments[asset] = payments.get(asset, Decimal(0)) + event.payment_quantity
            if event.usd_value is not None:
                usd = (usd if usd is not None else Decimal(0)) + event.usd_value
    status: Literal["COMPLETE", "PARTIAL", "UNKNOWN"] = coverage
    if excluded or missing_payment or missing_usd:
        status = "PARTIAL" if coverage != "UNKNOWN" else "UNKNOWN"
    if not accepted and coverage == "COMPLETE" and excluded == 0:
        usd = Decimal(0)
    return BuybackDay(
        platform=platform, day_utc=day_utc, coverage=coverage, status=status,
        purchase_count=len(accepted), quantities_by_token=quantities,
        payments_by_asset=payments, observed_usd_subtotal=usd,
        missing_payment_count=missing_payment, missing_valuation_count=missing_usd,
        excluded_purchase_count=excluded,
        evidence_uris=sorted({event.evidence_uri for event in accepted}),
    )
