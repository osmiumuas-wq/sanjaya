"""L03 industrial steady-state growth and funding consistency check."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from sanjaya.engines.accounting import IssuerSector
from sanjaya.ingest.exchange.eod import IST

Amount = Annotated[Decimal, Field(allow_inf_nan=False)]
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


class GrowthFundingCase(BaseModel):
    """Annual assumptions in one currency and unit scale, with a dated evidence source."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    issuer_ref: Ref
    scenario_ref: Ref
    sector: IssuerSector
    timing: Literal["steady_state_annual_end", "finite_transition", "other"]
    base_period_end: date
    known_at: AwareDatetime
    source_ref: Ref
    currency: Currency
    unit_scale: Ref
    nopat: Amount
    growth_rate: Amount
    incremental_return: Amount
    stated_reinvestment: Amount | None
    cash_available: Amount | None
    tolerance: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)] = Decimal(0)


@dataclass(frozen=True)
class GrowthFundingResult:
    status: Literal["reconciled", "inconsistent", "insufficient_evidence", "inapplicable"]
    assumptions: GrowthFundingCase | None = None
    implied_reinvestment: Decimal | None = None
    stated_reinvestment: Decimal | None = None
    reinvestment_residual: Decimal | None = None
    steady_state_fcf: Decimal | None = None
    cash_after_required_reinvestment: Decimal | None = None
    additional_funding_needed: Decimal | None = None
    issues: tuple[str, ...] = ()


def _decimal(value: Fraction | None) -> Decimal | None:
    if value is None:
        return None
    with localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN)):
        return Decimal(value.numerator) / Decimal(value.denominator)


def reconcile_growth_funding(case: GrowthFundingCase, *, as_of: datetime) -> GrowthFundingResult:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("growth funding cut-off must be timezone-aware")
    case = GrowthFundingCase.model_validate_json(case.model_dump_json())
    if (
        case.known_at.astimezone(UTC) > as_of.astimezone(UTC)
        or case.base_period_end > case.known_at.astimezone(IST).date()
    ):
        return GrowthFundingResult(
            "insufficient_evidence", issues=("base assumptions are unavailable",)
        )
    if (
        case.sector != "industrial"
        or case.timing != "steady_state_annual_end"
        or case.nopat <= 0
        or case.incremental_return <= 0
        or case.growth_rate < 0
    ):
        return GrowthFundingResult(
            "inapplicable",
            assumptions=case,
            issues=("unsupported sector, timing or economics",),
        )
    base = Fraction(case.nopat)
    required = base * Fraction(case.growth_rate) / Fraction(case.incremental_return)
    residual = (
        Fraction(case.stated_reinvestment) - required
        if case.stated_reinvestment is not None
        else None
    )
    surplus = Fraction(case.cash_available) - required if case.cash_available is not None else None
    issues: list[str] = []
    if residual is None:
        issues.append("stated reinvestment is missing")
    if surplus is None:
        issues.append("cash available for reinvestment is missing")
    if residual is not None and abs(residual) > Fraction(case.tolerance):
        issues.append("stated reinvestment disagrees with growth and incremental return")
        status = "inconsistent"
    elif issues:
        status = "insufficient_evidence"
    else:
        status = "reconciled"
    return GrowthFundingResult(
        status=status,
        assumptions=case,
        implied_reinvestment=_decimal(required),
        stated_reinvestment=case.stated_reinvestment,
        reinvestment_residual=_decimal(residual),
        steady_state_fcf=_decimal(base - required),
        cash_after_required_reinvestment=_decimal(surplus),
        additional_funding_needed=_decimal(
            max(-surplus, Fraction(0)) if surplus is not None else None
        ),
        issues=tuple(issues),
    )
