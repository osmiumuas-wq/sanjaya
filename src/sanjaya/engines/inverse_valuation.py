"""L10 inverse valuation feasible sets, separating evidence, and consensus provenance."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
RateDecimal = Annotated[Decimal, Field(gt=-1, allow_inf_nan=False)]

ConsensusStatus = Literal["observed_licensed", "unknown"]
FitStatus = Literal[
    "multiple_feasible_paths",
    "single_constrained_match_not_unique_belief",
    "no_feasible_path_within_tolerance",
]

ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class InverseValuationError(ValueError):
    """Invalid valuation constraints, provenance conflation, or forecasting-skill claim."""


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise InverseValuationError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise InverseValuationError(f"{name} cannot be negative")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class InverseValuationConstraints(_Record):
    """Explicit valuation model constraints conditioning the inverse feasible set."""

    entity_id: Ref
    base_revenue_per_share_inr: PositiveDecimal
    target_market_price_inr: PositiveDecimal
    price_tolerance_inr: NonNegativeDecimal = Decimal("0.50")
    horizon_years: StrictInt = Field(ge=1, le=15)
    discount_rate: PositiveDecimal
    fcf_conversion_of_ebit: Annotated[Decimal, Field(gt=0, le=1, allow_inf_nan=False)]
    terminal_multiple_on_final_fcf: PositiveDecimal
    net_debt_per_share_inr: FiniteDecimal = ZERO
    basis_ref: Ref


class MarginGrowthHypothesis(_Record):
    """One candidate operating trajectory tested against the market price and constraints."""

    hypothesis_id: Ref
    operating_margin: Annotated[Decimal, Field(gt=0, le=1, allow_inf_nan=False)]
    annual_revenue_growth: RateDecimal
    label: Ref


class LicensedConsensusRecord(_Record):
    """Observed external analyst consensus strictly tied to a licensed source and cutoff."""

    source_licence_id: Ref
    provider_name: Ref
    as_of: Clock
    consensus_operating_margin: Annotated[Decimal, Field(gt=0, le=1, allow_inf_nan=False)]
    consensus_revenue_growth: RateDecimal
    analyst_count: StrictInt = Field(ge=1)


class SanjayaForecastRecord(_Record):
    """SANJAYA's independent operating forecast separate from market-implied numbers."""

    forecast_id: Ref
    operating_margin: Annotated[Decimal, Field(gt=0, le=1, allow_inf_nan=False)]
    annual_revenue_growth: RateDecimal
    evidence_ref: Ref


@dataclass(frozen=True)
class FeasiblePathMatch:
    """One price-compatible `(margin, growth)` trajectory under stated valuation constraints."""

    hypothesis_id: str
    label: str
    operating_margin: Decimal
    annual_revenue_growth: Decimal
    implied_price_inr: Decimal
    price_residual_inr: Decimal
    fits_within_tolerance: bool


@dataclass(frozen=True)
class InverseValuationReport:
    """Feasible-set inverse valuation output enforcing strict provenance separation."""

    entity_id: str
    target_market_price_inr: Decimal
    fit_status: FitStatus
    feasible_paths: tuple[FeasiblePathMatch, ...]
    candidate_evaluations: tuple[FeasiblePathMatch, ...]
    multiple_explanations_exist: bool
    unique_market_belief_claimed: bool
    separating_evidence_needed: tuple[str, ...]
    consensus_status: ConsensusStatus
    licensed_observed_consensus: LicensedConsensusRecord | None
    mechanically_implied_summary: tuple[tuple[str, Decimal, Decimal], ...]
    sanjaya_independent_forecast: SanjayaForecastRecord | None
    inverse_fit_proves_forecasting_skill: bool
    provenance_notes: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.entity_id.strip():
            raise InverseValuationError("entity_id cannot be empty")
        _check_finite(self.target_market_price_inr, "target_market_price_inr", non_negative=True)
        for flag_name in (
            "multiple_explanations_exist",
            "unique_market_belief_claimed",
            "inverse_fit_proves_forecasting_skill",
        ):
            if not isinstance(getattr(self, flag_name), bool):
                raise InverseValuationError(f"{flag_name} must be bool")
        if self.unique_market_belief_claimed is not False:
            raise InverseValuationError(
                "reverse valuation never proves a single unique market belief"
            )
        if self.inverse_fit_proves_forecasting_skill is not False:
            raise InverseValuationError(
                "inverse-fit success is never evidence of forecasting skill"
            )
        if self.licensed_observed_consensus is None and self.consensus_status != "unknown":
            raise InverseValuationError(
                "absent licensed consensus must keep consensus_status='unknown'"
            )
        if (
            self.licensed_observed_consensus is not None
            and self.consensus_status != "observed_licensed"
        ):
            raise InverseValuationError(
                "supplied licensed consensus requires consensus_status='observed_licensed'"
            )
        object.__setattr__(self, "feasible_paths", tuple(self.feasible_paths))
        object.__setattr__(self, "candidate_evaluations", tuple(self.candidate_evaluations))
        object.__setattr__(
            self, "separating_evidence_needed", tuple(self.separating_evidence_needed)
        )
        object.__setattr__(
            self, "mechanically_implied_summary", tuple(self.mechanically_implied_summary)
        )
        object.__setattr__(self, "provenance_notes", tuple(self.provenance_notes))
        if len(self.feasible_paths) >= 2 and not self.separating_evidence_needed:
            raise InverseValuationError(
                "multiple feasible paths require explicit separating_evidence_needed"
            )


def compute_implied_equity_price(
    constraints: InverseValuationConstraints,
    hypothesis: MarginGrowthHypothesis,
) -> Decimal:
    """Compute exact implied per-share equity price from `(margin, growth)` under constraints."""
    constraints = InverseValuationConstraints.model_validate(constraints)
    hypothesis = MarginGrowthHypothesis.model_validate(hypothesis)
    with localcontext(_CTX):
        rev = constraints.base_revenue_per_share_inr
        growth_factor = ONE + hypothesis.annual_revenue_growth
        disc_factor = ONE + constraints.discount_rate
        pv_sum = ZERO
        last_fcf = ZERO
        for year in range(1, constraints.horizon_years + 1):
            rev = rev * growth_factor
            ebit = rev * hypothesis.operating_margin
            fcf = ebit * constraints.fcf_conversion_of_ebit
            last_fcf = fcf
            pv_sum += fcf / (disc_factor**year)
        terminal_val = last_fcf * constraints.terminal_multiple_on_final_fcf
        pv_terminal = terminal_val / (disc_factor**constraints.horizon_years)
        return pv_sum + pv_terminal - constraints.net_debt_per_share_inr


def solve_inverse_valuation_feasible_set(
    constraints: InverseValuationConstraints,
    candidate_hypotheses: Sequence[MarginGrowthHypothesis],
    *,
    licensed_observed_consensus: LicensedConsensusRecord | None = None,
    sanjaya_independent_forecast: SanjayaForecastRecord | None = None,
) -> InverseValuationReport:
    """Return every price-compatible `(margin, growth)` path and keep provenance strict."""
    constraints = InverseValuationConstraints.model_validate(constraints)
    if not candidate_hypotheses:
        raise InverseValuationError("candidate_hypotheses cannot be empty")
    val_hyps = [MarginGrowthHypothesis.model_validate(h) for h in candidate_hypotheses]
    if len({h.hypothesis_id for h in val_hyps}) != len(val_hyps):
        raise InverseValuationError("duplicate hypothesis_id in candidate_hypotheses")

    val_consensus = (
        LicensedConsensusRecord.model_validate(licensed_observed_consensus)
        if licensed_observed_consensus is not None
        else None
    )
    val_forecast = (
        SanjayaForecastRecord.model_validate(sanjaya_independent_forecast)
        if sanjaya_independent_forecast is not None
        else None
    )

    evaluations: list[FeasiblePathMatch] = []
    feasible: list[FeasiblePathMatch] = []
    with localcontext(_CTX):
        for hyp in val_hyps:
            implied = compute_implied_equity_price(constraints, hyp)
            residual = abs(implied - constraints.target_market_price_inr)
            fits = residual <= constraints.price_tolerance_inr
            match = FeasiblePathMatch(
                hypothesis_id=hyp.hypothesis_id,
                label=hyp.label,
                operating_margin=hyp.operating_margin,
                annual_revenue_growth=hyp.annual_revenue_growth,
                implied_price_inr=implied,
                price_residual_inr=residual,
                fits_within_tolerance=fits,
            )
            evaluations.append(match)
            if fits:
                feasible.append(match)

    multiple = len(feasible) >= 2
    if multiple:
        fit_status: FitStatus = "multiple_feasible_paths"
    elif len(feasible) == 1:
        fit_status = "single_constrained_match_not_unique_belief"
    else:
        fit_status = "no_feasible_path_within_tolerance"

    separating_evidence: list[str] = []
    if multiple:
        min_m = min(p.operating_margin for p in feasible)
        max_m = max(p.operating_margin for p in feasible)
        min_g = min(p.annual_revenue_growth for p in feasible)
        max_g = max(p.annual_revenue_growth for p in feasible)
        separating_evidence.extend(
            [
                (
                    f"unit_economics_and_pricing_power: distinguish margin range "
                    f"[{min_m}, {max_m}] via gross-margin bridge, product mix, and "
                    f"operating leverage disclosures"
                ),
                (
                    f"capacity_and_reinvestment_runway: distinguish revenue growth range "
                    f"[{min_g}, {max_g}] via distributor expansion, addressable market "
                    f"capacity, and incremental ROIC"
                ),
            ]
        )

    consensus_status: ConsensusStatus = (
        "observed_licensed" if val_consensus is not None else "unknown"
    )
    notes = [
        f"conditioned_on_basis:{constraints.basis_ref}",
        "mechanically_implied_paths_are_not_observed_consensus",
        "inverse_fit_does_not_establish_forecasting_skill",
    ]
    if val_consensus is None:
        notes.append("licensed_observed_consensus_absent_marked_unknown")

    return InverseValuationReport(
        entity_id=constraints.entity_id,
        target_market_price_inr=constraints.target_market_price_inr,
        fit_status=fit_status,
        feasible_paths=tuple(feasible),
        candidate_evaluations=tuple(evaluations),
        multiple_explanations_exist=multiple,
        unique_market_belief_claimed=False,
        separating_evidence_needed=tuple(separating_evidence),
        consensus_status=consensus_status,
        licensed_observed_consensus=val_consensus,
        mechanically_implied_summary=tuple(
            (p.hypothesis_id, p.operating_margin, p.annual_revenue_growth) for p in feasible
        ),
        sanjaya_independent_forecast=val_forecast,
        inverse_fit_proves_forecasting_skill=False,
        provenance_notes=tuple(notes),
    )
