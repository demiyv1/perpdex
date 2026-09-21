from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from enum import StrEnum

ZERO = Decimal("0")
TEN_THOUSAND = Decimal("10000")


class PositionSide(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"


class ExecutionPhase(StrEnum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"


class NetExposureDirection(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"
    BALANCED = "BALANCED"


@dataclass(frozen=True)
class NettingMetrics:
    gross_oi: Decimal
    user_net_oi: Decimal
    net_exposure_abs: Decimal
    net_exposure_direction: NetExposureDirection
    net_exposure_ratio: Decimal | None
    natural_netting_ratio: Decimal | None


@dataclass(frozen=True)
class BookLevel:
    price: Decimal
    quantity: Decimal


@dataclass(frozen=True)
class FillResult:
    requested_notional: Decimal
    filled_notional: Decimal
    filled_quantity: Decimal
    vwap: Decimal | None
    complete: bool
    consumed_levels: tuple[tuple[Decimal, Decimal], ...]


def decimal(value: str | int | Decimal) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def netting_metrics(long_oi: Decimal, short_oi: Decimal) -> NettingMetrics:
    long_oi, short_oi = decimal(long_oi), decimal(short_oi)
    gross = long_oi + short_oi
    net = long_oi - short_oi
    absolute = abs(net)
    direction = (
        NetExposureDirection.LONG
        if net > ZERO
        else NetExposureDirection.SHORT
        if net < ZERO
        else NetExposureDirection.BALANCED
    )
    if gross == ZERO:
        return NettingMetrics(gross, net, absolute, direction, None, None)
    ratio = absolute / gross
    return NettingMetrics(gross, net, absolute, direction, ratio, Decimal("1") - ratio)


def consume_l2(levels: Iterable[BookLevel], target_notional: Decimal) -> FillResult:
    target = decimal(target_notional)
    if target <= ZERO:
        raise ValueError("target_notional must be positive")
    remaining = target
    filled_notional = ZERO
    filled_quantity = ZERO
    consumed: list[tuple[Decimal, Decimal]] = []
    for level in levels:
        if level.price <= ZERO or level.quantity <= ZERO:
            raise ValueError("book levels must have positive price and quantity")
        available_notional = level.price * level.quantity
        take_notional = min(remaining, available_notional)
        take_quantity = take_notional / level.price
        consumed.append((level.price, take_quantity))
        filled_notional += take_notional
        filled_quantity += take_quantity
        remaining -= take_notional
        if remaining == ZERO:
            break
    vwap = filled_notional / filled_quantity if filled_quantity else None
    return FillResult(
        requested_notional=target,
        filled_notional=filled_notional,
        filled_quantity=filled_quantity,
        vwap=vwap,
        complete=remaining == ZERO,
        consumed_levels=tuple(consumed),
    )


def execution_cost(
    mark: Decimal,
    vwap: Decimal,
    quantity: Decimal,
    side: PositionSide,
    phase: ExecutionPhase,
) -> Decimal:
    mark, vwap, quantity = decimal(mark), decimal(vwap), decimal(quantity)
    if min(mark, vwap, quantity) <= ZERO:
        raise ValueError("mark, vwap and quantity must be positive")
    if (side, phase) in {
        (PositionSide.LONG, ExecutionPhase.ENTRY),
        (PositionSide.SHORT, ExecutionPhase.EXIT),
    }:
        return (vwap - mark) * quantity
    return (mark - vwap) * quantity


def slippage_bps(cost_usd: Decimal, reference_notional_usd: Decimal) -> Decimal:
    notional = decimal(reference_notional_usd)
    if notional <= ZERO:
        raise ValueError("reference_notional_usd must be positive")
    return decimal(cost_usd) / notional * TEN_THOUSAND


def funding_event_cash_cost(
    quantity: Decimal,
    reference_price: Decimal,
    raw_rate_decimal: Decimal,
    verified_direction_factor: Decimal | None,
) -> Decimal | None:
    if verified_direction_factor is None:
        return None
    return (
        decimal(quantity)
        * decimal(reference_price)
        * decimal(raw_rate_decimal)
        * decimal(verified_direction_factor)
    )


def quantize_usd(value: Decimal) -> Decimal:
    return decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def all_in_cost(
    entry_execution: Decimal,
    carry: Decimal,
    exit_execution: Decimal,
    fees: Decimal = ZERO,
) -> Decimal:
    return sum(map(decimal, (entry_execution, carry, exit_execution, fees)), ZERO)


def advantage(tradexyz_cost: Decimal, variational_cost: Decimal) -> Decimal:
    return decimal(tradexyz_cost) - decimal(variational_cost)


def ranking_allowed(sample_size: int) -> bool:
    return sample_size >= 10
