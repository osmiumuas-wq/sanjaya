"""L04 finite annual valuation with explicit cash-flow, rate and bridge bases."""

from calendar import monthrange
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

from sanjaya.ingest.exchange.eod import IST

Prices = Literal["real", "nominal"]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Money = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegative = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
Rate = Annotated[Decimal, Field(gt=-1, allow_inf_nan=False)]
Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class MoneyBasis(_Input):
    claimant: Literal["enterprise", "equity"]
    currency: Currency
    prices: Prices
    unit_scale: Ref
    price_base_on: date | None = None

    @model_validator(mode="after")
    def _base_matches_prices(self) -> Self:
        if (self.prices == "real") != (self.price_base_on is not None):
            raise ValueError("real price basis requires a base date and nominal basis omits it")
        return self


class InflationAssumption(_Input):
    currency: Currency
    annual_rate: Rate
    on: date
    known_at: Clock
    source_ref: Ref


def _decimal(value: Fraction) -> Decimal:
    with localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN)):
        return Decimal(value.numerator) / Decimal(value.denominator)


def _fisher(rate: Decimal, inflation: Decimal, target: Prices) -> Fraction:
    rate_factor = 1 + Fraction(rate)
    price_factor = 1 + Fraction(inflation)
    return (rate_factor * price_factor if target == "nominal" else rate_factor / price_factor) - 1


def _display_rate(value: Fraction) -> Decimal:
    rounded = _decimal(value)
    if rounded > -1:
        return rounded
    # Retain a positive discount factor even when 28 digits would round to -100%.
    margin = 1 + value
    precision = Decimal(margin.denominator).adjusted() - Decimal(margin.numerator).adjusted() + 3
    with localcontext(Context(prec=max(28, precision), rounding=ROUND_HALF_EVEN)):
        return Decimal(value.numerator) / Decimal(value.denominator)


class DiscountRate(_Input):
    basis: MoneyBasis
    annual_rate: Rate
    valuation_on: date
    known_at: Clock
    source_ref: Ref
    purpose: Literal["valuation"] = "valuation"
    inflation: InflationAssumption | None = None
    pre_conversion_rate: Rate | None = None
    pre_conversion_known_at: Clock | None = None

    @model_validator(mode="after")
    def _conversion_is_auditable(self) -> Self:
        missing = (
            self.inflation is None,
            self.pre_conversion_rate is None,
            self.pre_conversion_known_at is None,
        )
        if any(missing) and not all(missing):
            raise ValueError("converted rate requires both original rate and inflation assumption")
        if (
            self.inflation is not None
            and self.pre_conversion_rate is not None
            and self.pre_conversion_known_at is not None
            and (
                self.inflation.currency != self.basis.currency
                or self.inflation.on != self.valuation_on
                or max(self.inflation.known_at, self.pre_conversion_known_at) != self.known_at
                or _display_rate(
                    _fisher(self.pre_conversion_rate, self.inflation.annual_rate, self.basis.prices)
                )
                != self.annual_rate
            )
        ):
            raise ValueError("inflation conversion does not reproduce the stated rate")
        return self


class TaxAssumption(_Input):
    ref: Ref
    jurisdiction: Ref
    effective_from: date
    effective_to: date
    annual_rate: Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]
    known_at: Clock

    @model_validator(mode="after")
    def _valid_effective_window(self) -> Self:
        if self.effective_from > self.effective_to:
            raise ValueError("tax assumption effective_from cannot exceed effective_to")
        return self


class AnnualCashFlow(_Input):
    basis: MoneyBasis
    amount: Money
    year: Annotated[StrictInt, Field(ge=1, le=100)]
    paid_on: date
    known_at: Clock
    source_ref: Ref
    tax_ref: Ref | None = None


class EquityBridge(_Input):
    basis: MoneyBasis
    on: date
    known_at: Clock
    source_ref: Ref
    excess_cash: NonNegative
    non_operating_assets: NonNegative
    debt: NonNegative
    non_controlling_interests: NonNegative
    other_claims: NonNegative


@dataclass(frozen=True)
class DiscountedLine:
    source_ref: str
    known_at: datetime
    paid_on: date
    year: int
    undiscounted: Decimal
    present_value: Decimal
    tax_ref: str | None


@dataclass(frozen=True)
class ValuationResult:
    as_of: datetime
    rate: DiscountRate
    lines: tuple[DiscountedLine, ...]
    enterprise_value: Decimal | None
    equity_value: Decimal | None
    bridge: EquityBridge | None
    tax_assumptions: tuple[TaxAssumption, ...]


def _cutoff(as_of: datetime, on: date) -> datetime:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("valuation cut-off must be timezone-aware")
    if on > as_of.astimezone(IST).date():
        raise ValueError("valuation date is in the future")
    return as_of.astimezone(UTC)


def _available(known_at: datetime, cutoff: datetime, on: date) -> bool:
    return known_at <= cutoff and known_at.astimezone(IST).date() <= on


def _rate_on_date(rate: DiscountRate, cutoff: datetime) -> None:
    if not _available(rate.known_at, cutoff, rate.valuation_on):
        raise ValueError("valuation rate was not available at the valuation cut-off")
    if rate.basis.prices == "real" and rate.basis.price_base_on != rate.valuation_on:
        raise ValueError("real rate basis requires valuation-date prices")


def convert_discount_rate(
    rate: DiscountRate,
    inflation: InflationAssumption,
    *,
    target: Prices,
    as_of: datetime,
) -> DiscountRate:
    """Apply one explicitly sourced Fisher conversion to a valuation rate."""
    rate = DiscountRate.model_validate_json(rate.model_dump_json())
    inflation = InflationAssumption.model_validate_json(inflation.model_dump_json())
    cutoff = _cutoff(as_of, rate.valuation_on)
    _rate_on_date(rate, cutoff)
    if rate.inflation is not None:
        raise ValueError("discount rate was already converted for inflation")
    if (
        rate.basis.prices == target
        or rate.basis.currency != inflation.currency
        or inflation.on != rate.valuation_on
        or not _available(inflation.known_at, cutoff, inflation.on)
    ):
        raise ValueError("incompatible inflation basis, conversion direction or availability")
    return DiscountRate.model_validate(
        {
            **rate.model_dump(),
            "basis": {
                **rate.basis.model_dump(),
                "prices": target,
                "price_base_on": rate.valuation_on if target == "real" else None,
            },
            "annual_rate": _display_rate(_fisher(rate.annual_rate, inflation.annual_rate, target)),
            "inflation": inflation,
            "pre_conversion_rate": rate.annual_rate,
            "pre_conversion_known_at": rate.known_at,
            "known_at": max(rate.known_at, inflation.known_at),
        }
    )


def _anniversary(on: date, years: int) -> date:
    year = on.year + years
    if year > date.max.year:
        raise ValueError("cash-flow period exceeds the supported calendar")
    return date(year, on.month, min(on.day, monthrange(year, on.month)[1]))


def discount_cash_flows(
    rate: DiscountRate,
    flows: Sequence[AnnualCashFlow],
    *,
    as_of: datetime,
    equity_bridge: EquityBridge | None = None,
    taxes: Sequence[TaxAssumption] = (),
) -> ValuationResult:
    """Discount after-tax forecast amounts under an explicit annual period convention."""
    rate = DiscountRate.model_validate_json(rate.model_dump_json())
    on = rate.valuation_on
    cutoff = _cutoff(as_of, on)
    _rate_on_date(rate, cutoff)
    if not flows:
        raise ValueError("valuation requires at least one cash-flow period")
    normalised = sorted(
        (AnnualCashFlow.model_validate_json(item.model_dump_json()) for item in flows),
        key=lambda flow: flow.year,
    )
    assumptions = {
        item.ref: item
        for item in (TaxAssumption.model_validate_json(raw.model_dump_json()) for raw in taxes)
    }
    if len(assumptions) != len(taxes):
        raise ValueError("duplicate tax assumption reference")
    used_taxes: dict[str, TaxAssumption] = {}
    lines: list[DiscountedLine] = []
    present_value = Fraction(0)
    annual = (
        _fisher(rate.pre_conversion_rate, rate.inflation.annual_rate, rate.basis.prices)
        if rate.inflation is not None and rate.pre_conversion_rate is not None
        else Fraction(rate.annual_rate)
    )
    for expected_year, item in enumerate(normalised, start=1):
        if item.basis != rate.basis:
            raise ValueError("cash-flow and discount-rate basis must agree")
        if not _available(item.known_at, cutoff, on):
            raise ValueError("cash-flow assumption was not available at the valuation cut-off")
        if item.year != expected_year or item.paid_on != _anniversary(on, item.year):
            raise ValueError("cash-flow periods must be consecutive annual anniversaries")
        if item.tax_ref is not None:
            tax = assumptions.get(item.tax_ref)
            if (
                tax is None
                or tax.effective_from > _anniversary(on, item.year - 1)
                or tax.effective_to < item.paid_on
                or not _available(tax.known_at, cutoff, on)
            ):
                raise ValueError("tax assumption does not cover the cash-flow period or cut-off")
            used_taxes[tax.ref] = tax
        pv = Fraction(item.amount) / (1 + annual) ** item.year
        present_value += pv
        lines.append(
            DiscountedLine(
                item.source_ref,
                item.known_at,
                item.paid_on,
                item.year,
                item.amount,
                _decimal(pv),
                item.tax_ref,
            )
        )

    value = _decimal(present_value)
    enterprise = value if rate.basis.claimant == "enterprise" else None
    equity = value if rate.basis.claimant == "equity" else None
    if equity_bridge is not None:
        equity_bridge = EquityBridge.model_validate_json(equity_bridge.model_dump_json())
        if (
            enterprise is None
            or equity_bridge.basis != rate.basis
            or equity_bridge.on != on
            or not _available(equity_bridge.known_at, cutoff, on)
        ):
            raise ValueError("equity bridge requires a matching dated enterprise valuation basis")
        equity = _decimal(
            present_value
            + Fraction(equity_bridge.excess_cash)
            + Fraction(equity_bridge.non_operating_assets)
            - Fraction(equity_bridge.debt)
            - Fraction(equity_bridge.non_controlling_interests)
            - Fraction(equity_bridge.other_claims),
        )
    return ValuationResult(
        cutoff,
        rate,
        tuple(lines),
        enterprise,
        equity,
        equity_bridge,
        tuple(used_taxes.values()),
    )
