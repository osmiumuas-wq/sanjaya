"""Division limits, opportunity-first allocator, and Panic Protocol (Plan 14.1, 14.7, 15.7-15.8)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictBool,
    StringConstraints,
)

_DEC_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_ZERO = Decimal("0")
_PAISA = Decimal("0.01")
_Q6 = Decimal("0.000001")

CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
UnitFraction = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]
PositiveUnitDecimal = Annotated[Decimal, Field(gt=0, le=1, allow_inf_nan=False)]

ActiveDivision = Literal["compounders", "value", "workouts", "buffett_factor"]
AllDivision = Literal["compounders", "value", "workouts", "buffett_factor", "reserve"]

FrozenReasonsMap = Annotated[
    Mapping[str, tuple[str, ...]],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[str, tuple[str, ...]]),
]
FrozenStrStrMap = Annotated[
    Mapping[str, str],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[str, str]),
]


class DivisionAllocationError(ValueError):
    """Raised when capital or division inputs violate unlevered portfolio bounds."""


@dataclass(frozen=True)
class DivisionSpec:
    """Charters and capital caps per division from MASTER_PLAN.md 14.1 and 15.7."""

    name: AllDivision
    min_sleeve_fraction: Decimal
    max_sleeve_fraction: Decimal
    max_position_fraction: Decimal
    trim_position_fraction: Decimal | None = None
    max_failed_deal_loss_fraction: Decimal | None = None
    min_after_tax_cagr: Decimal | None = None


DIVISION_SPECS: Mapping[AllDivision, DivisionSpec] = MappingProxyType(
    {
        "compounders": DivisionSpec(
            name="compounders",
            min_sleeve_fraction=Decimal("0.50"),
            max_sleeve_fraction=Decimal("0.80"),
            max_position_fraction=Decimal("0.15"),
            trim_position_fraction=Decimal("0.25"),
        ),
        "value": DivisionSpec(
            name="value",
            min_sleeve_fraction=Decimal("0.00"),
            max_sleeve_fraction=Decimal("0.15"),
            max_position_fraction=Decimal("0.02"),
        ),
        "workouts": DivisionSpec(
            name="workouts",
            min_sleeve_fraction=Decimal("0.00"),
            max_sleeve_fraction=Decimal("0.20"),
            max_position_fraction=Decimal("0.05"),
            max_failed_deal_loss_fraction=Decimal("0.01"),
            min_after_tax_cagr=Decimal("0.15"),
        ),
        "buffett_factor": DivisionSpec(
            name="buffett_factor",
            min_sleeve_fraction=Decimal("0.00"),
            max_sleeve_fraction=Decimal("0.30"),
            max_position_fraction=Decimal("0.04"),
        ),
        "reserve": DivisionSpec(
            name="reserve",
            min_sleeve_fraction=Decimal("0.05"),
            max_sleeve_fraction=Decimal("0.40"),
            max_position_fraction=Decimal("1.00"),
        ),
    }
)


def _q2_floor(value: Decimal) -> Decimal:
    return value.quantize(_PAISA, rounding=ROUND_FLOOR)


class PanicMarketState(BaseModel):
    """Market drawdown, valuation, and dry-powder snapshot for Section 15.8."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    nifty500_tri_drawdown_pct: UnitFraction
    market_valuation_cheapest_quintile: StrictBool = False
    total_capital_inr: PositiveDecimal
    dry_powder_inr: NonNegativeDecimal
    index_parking_inr: NonNegativeDecimal = _ZERO


class PanicCandidate(BaseModel):
    """Wish-list company evaluated for deployment during a Panic Protocol stage."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: CleanStr
    has_pre_fall_thesis_and_buy_below: StrictBool
    price_at_or_below_buy_below: StrictBool
    idiosyncratic_excess_drop_pct: NonNegativeDecimal
    unreviewed_negative_filing_5d: StrictBool = False


class PanicEvaluation(BaseModel):
    """Stage determination, deployable capital, daily cap, and eligible wish-list names."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stage: Literal[0, 1, 2, 3]
    max_dry_powder_deploy_fraction: Decimal
    deployable_inr: Decimal
    daily_cap_inr: Decimal
    index_parking_deployable_inr: Decimal
    eligible_symbols: tuple[str, ...]
    rejected_reasons: FrozenReasonsMap
    is_investment_advice: Literal[False] = False


def evaluate_panic_protocol(
    market: PanicMarketState,
    candidates: Sequence[PanicCandidate],
) -> PanicEvaluation:
    """Evaluate Plan 15.8 three-stage deployment, 5% daily cap, and candidate screens."""
    market = PanicMarketState.model_validate(market)

    if market.nifty500_tri_drawdown_pct >= Decimal("0.30"):
        stage: Literal[0, 1, 2, 3] = 3
        fraction = Decimal("1.00")
        parking_deploy = _q2_floor(market.index_parking_inr)
    elif (
        market.nifty500_tri_drawdown_pct >= Decimal("0.20")
        or market.market_valuation_cheapest_quintile
    ):
        stage = 2
        fraction = Decimal("0.60")
        parking_deploy = _ZERO.quantize(_PAISA)
    elif market.nifty500_tri_drawdown_pct >= Decimal("0.10"):
        stage = 1
        fraction = Decimal("0.25")
        parking_deploy = _ZERO.quantize(_PAISA)
    else:
        stage = 0
        fraction = Decimal("0.00")
        parking_deploy = _ZERO.quantize(_PAISA)

    with localcontext(_DEC_CTX):
        deployable_dry = _q2_floor(market.dry_powder_inr * fraction)
        deployable_total = deployable_dry + parking_deploy
        daily_cap = _q2_floor(min(deployable_total, market.total_capital_inr * Decimal("0.05")))

    eligible: list[str] = []
    rejected: dict[str, tuple[str, ...]] = {}
    for raw in candidates:
        cand = PanicCandidate.model_validate(raw)
        reasons: list[str] = []
        if stage == 0:
            reasons.append("panic_protocol_stage_0_inactive")
        if not cand.has_pre_fall_thesis_and_buy_below:
            reasons.append("missing_pre_fall_thesis_or_buy_below")
        if not cand.price_at_or_below_buy_below:
            reasons.append("price_above_buy_below")
        if cand.idiosyncratic_excess_drop_pct > Decimal("0.10"):
            reasons.append("idiosyncratic_drop_above_10pct")
        if cand.unreviewed_negative_filing_5d:
            reasons.append("unreviewed_negative_filing_within_5d")

        if reasons:
            rejected[cand.symbol] = tuple(reasons)
        else:
            eligible.append(cand.symbol)

    return PanicEvaluation(
        stage=stage,
        max_dry_powder_deploy_fraction=fraction,
        deployable_inr=deployable_total,
        daily_cap_inr=daily_cap,
        index_parking_deployable_inr=parking_deploy,
        eligible_symbols=tuple(eligible),
        rejected_reasons=MappingProxyType(rejected),
    )


class AllocationOpportunity(BaseModel):
    """Single evening capital allocation candidate evaluated under Plan 14.7."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: CleanStr
    division: ActiveDivision
    expected_after_tax_cagr: FiniteDecimal
    certainty_weight: PositiveUnitDecimal
    requested_inr: PositiveDecimal
    odds_eligible: StrictBool
    workout_failed_deal_loss_pct: NonNegativeDecimal | None = None


class AllocatedTranche(BaseModel):
    """Approved capital allocation slice bounded by division and portfolio ceilings."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: CleanStr
    division: ActiveDivision
    allocated_inr: Decimal
    score: Decimal
    limiting_constraint: str | None = None


class CapitalAllocationPlan(BaseModel):
    """Unlevered opportunity-first evening capital allocation result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_capital_inr: Decimal
    reserve_floor_inr: Decimal
    total_allocated_inr: Decimal
    remaining_cash_inr: Decimal
    allocations: tuple[AllocatedTranche, ...]
    rejected: FrozenStrStrMap
    is_investment_advice: Literal[False] = False


def allocate_evening_capital(
    total_capital_inr: Decimal,
    available_cash_inr: Decimal,
    current_division_exposure_inr: Mapping[ActiveDivision, Decimal],
    opportunities: Sequence[AllocationOpportunity],
    *,
    reserve_floor_pct: Decimal = Decimal("0.05"),
) -> CapitalAllocationPlan:
    """Rank opportunities by certainty-adjusted after-tax return inside division caps."""
    if (
        not isinstance(total_capital_inr, Decimal)
        or not total_capital_inr.is_finite()
        or total_capital_inr <= _ZERO
    ):
        raise DivisionAllocationError("total_capital_inr must be finite Decimal > 0")
    if (
        not isinstance(available_cash_inr, Decimal)
        or not available_cash_inr.is_finite()
        or available_cash_inr < _ZERO
        or available_cash_inr > total_capital_inr
    ):
        raise DivisionAllocationError(
            "available_cash_inr must be Decimal in [0, total_capital_inr]"
        )
    if (
        not isinstance(reserve_floor_pct, Decimal)
        or not reserve_floor_pct.is_finite()
        or reserve_floor_pct < _ZERO
        or reserve_floor_pct > Decimal("0.40")
    ):
        raise DivisionAllocationError("reserve_floor_pct must be Decimal in [0, 0.40]")

    valid_divisions: frozenset[str] = frozenset(
        {"compounders", "value", "workouts", "buffett_factor"}
    )
    unknown_divs = [div for div in current_division_exposure_inr if div not in valid_divisions]
    if unknown_divs:
        raise DivisionAllocationError(f"unknown division exposure keys: {unknown_divs!r}")

    div_exposure: dict[ActiveDivision, Decimal] = {}
    exposure_sum = _ZERO
    with localcontext(_DEC_CTX):
        for div_name in ("compounders", "value", "workouts", "buffett_factor"):
            val = current_division_exposure_inr.get(div_name, _ZERO)
            if not isinstance(val, Decimal) or not val.is_finite() or val < _ZERO:
                raise DivisionAllocationError(f"negative or non-finite exposure for {div_name}")
            div_exposure[div_name] = val
            exposure_sum += val
        if exposure_sum > total_capital_inr:
            raise DivisionAllocationError(
                "total current division exposure exceeds total_capital_inr"
            )

        reserve_floor_inr = (total_capital_inr * reserve_floor_pct).quantize(_PAISA)
        cash_budget = max(_ZERO, available_cash_inr - reserve_floor_inr)
        exposure_headroom = max(_ZERO, total_capital_inr - exposure_sum)
        global_remaining = _q2_floor(min(cash_budget, exposure_headroom))

    scored: list[tuple[Decimal, AllocationOpportunity]] = []
    rejected: dict[str, str] = {}
    seen_symbols: set[str] = set()
    for raw_opp in opportunities:
        opp = AllocationOpportunity.model_validate(raw_opp)
        if opp.symbol in seen_symbols:
            raise DivisionAllocationError(f"duplicate opportunity symbol {opp.symbol!r}")
        seen_symbols.add(opp.symbol)
        if not opp.odds_eligible:
            rejected[opp.symbol] = "odds_ineligible"
            continue
        if opp.division == "workouts":
            workout_spec = DIVISION_SPECS["workouts"]
            min_cagr = workout_spec.min_after_tax_cagr or Decimal("0.15")
            max_loss = workout_spec.max_failed_deal_loss_fraction or Decimal("0.01")
            if opp.expected_after_tax_cagr < min_cagr:
                rejected[opp.symbol] = "workout_cagr_below_15pct"
                continue
            if (
                opp.workout_failed_deal_loss_pct is None
                or opp.workout_failed_deal_loss_pct > max_loss
            ):
                rejected[opp.symbol] = "workout_failed_deal_loss_above_1pct"
                continue
        if opp.expected_after_tax_cagr <= _ZERO:
            rejected[opp.symbol] = "non_positive_expected_cagr"
            continue

        with localcontext(_DEC_CTX):
            score = (opp.expected_after_tax_cagr * opp.certainty_weight).quantize(_Q6)
        scored.append((score, opp))

    scored.sort(key=lambda item: (-item[0], item[1].symbol, item[1].division))

    allocations: list[AllocatedTranche] = []
    total_allocated = _ZERO
    with localcontext(_DEC_CTX):
        for score, opp in scored:
            spec = DIVISION_SPECS[opp.division]
            sleeve_room = max(
                _ZERO, total_capital_inr * spec.max_sleeve_fraction - div_exposure[opp.division]
            )
            pos_cap = _q2_floor(total_capital_inr * spec.max_position_fraction)
            raw_alloc = min(opp.requested_inr, pos_cap, sleeve_room, global_remaining)
            alloc = _q2_floor(raw_alloc)

            if alloc <= _ZERO:
                rejected[opp.symbol] = "division_or_reserve_cap_exhausted"
                continue

            limit_note: str | None = None
            if alloc < opp.requested_inr:
                if alloc == pos_cap:
                    limit_note = "capped_by_division_position_limit"
                elif alloc == _q2_floor(sleeve_room):
                    limit_note = "capped_by_division_sleeve_ceiling"
                elif cash_budget < exposure_headroom:
                    limit_note = "capped_by_reserve_floor_or_cash"
                else:
                    limit_note = "capped_by_portfolio_capital_ceiling"

            div_exposure[opp.division] += alloc
            global_remaining -= alloc
            total_allocated += alloc
            allocations.append(
                AllocatedTranche(
                    symbol=opp.symbol,
                    division=opp.division,
                    allocated_inr=alloc,
                    score=score,
                    limiting_constraint=limit_note,
                )
            )
        remaining_cash = available_cash_inr - total_allocated

    return CapitalAllocationPlan(
        total_capital_inr=total_capital_inr,
        reserve_floor_inr=reserve_floor_inr,
        total_allocated_inr=total_allocated,
        remaining_cash_inr=remaining_cash,
        allocations=tuple(allocations),
        rejected=MappingProxyType(rejected),
    )
