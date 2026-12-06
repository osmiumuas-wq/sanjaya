"""L13 frozen-cohort Coffee Can screens, survivorship preservation, and missingness checks."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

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

CompanyCohortStatus = Literal["active", "delisted", "failed"]
ScreenVerdict = Literal["passed", "failed_annual_threshold", "insufficient_evidence"]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ScreenSelectionBiasError(ValueError):
    """Invalid cohort freeze, denominator omission, or selection-bias inference."""


def _check_finite(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ScreenSelectionBiasError(f"{name} must be a finite Decimal")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class AnnualFundamentalRow(_Record):
    """One fiscal year observation supporting an annual screen check."""

    fiscal_year: StrictInt = Field(ge=1950, le=2100)
    filing_available: StrictBool
    revenue_growth: FiniteDecimal | None = None
    roce: FiniteDecimal | None = None

    @model_validator(mode="after")
    def _validate_availability(self) -> Self:
        if self.filing_available and (self.revenue_growth is None or self.roce is None):
            raise ValueError("available filing must supply both revenue_growth and roce")
        return self


class CohortCompanyRecord(_Record):
    """Pre-event frozen cohort member including delisted/failed firms and missing years."""

    entity_id: Ref
    status: CompanyCohortStatus
    annual_rows: tuple[AnnualFundamentalRow, ...] = Field(min_length=1)
    realised_return: FiniteDecimal | None = None
    baseline_return: FiniteDecimal | None = None

    @model_validator(mode="after")
    def _unique_years(self) -> Self:
        years = [r.fiscal_year for r in self.annual_rows]
        if len(set(years)) != len(years):
            raise ValueError("duplicate fiscal_year in annual_rows")
        return self


@dataclass(frozen=True)
class CompanyScreenOutcome:
    """Per-company Coffee Can evaluation preserving failed years and missing-filing status."""

    entity_id: str
    status: CompanyCohortStatus
    verdict: ScreenVerdict
    eligible_for_screen_portfolio: bool
    missing_years: tuple[int, ...]
    failed_years: tuple[int, ...]
    mean_revenue_growth: Decimal | None
    mean_roce: Decimal | None
    failed_despite_high_average: bool
    realised_return: Decimal | None
    baseline_return: Decimal | None


@dataclass(frozen=True)
class FrozenCohortScreenReport:
    """Full Coffee Can evaluation over an event-date frozen cohort preserving all firms."""

    cohort_id: str
    event_date: datetime
    cohort_sha256: str
    required_years: tuple[int, ...]
    baseline_label: str
    frozen_cohort_count: int
    retained_delisted_or_failed_count: int
    passed_count: int
    failed_threshold_count: int
    insufficient_evidence_count: int
    insufficient_treated_as_eligible: bool
    insufficient_retained_in_denominator: bool
    passed_mean_return: Decimal | None
    passed_mean_baseline_return: Decimal | None
    passed_excess_vs_baseline: Decimal | None
    full_cohort_mean_return: Decimal | None
    outcomes: tuple[CompanyScreenOutcome, ...]

    def __post_init__(self) -> None:
        if self.insufficient_treated_as_eligible is not False:
            raise ScreenSelectionBiasError("insufficient_evidence cannot be marked eligible")
        if not self.insufficient_retained_in_denominator:
            raise ScreenSelectionBiasError(
                "insufficient_evidence records must remain in cohort denominator"
            )
        if (
            self.passed_count + self.failed_threshold_count + self.insufficient_evidence_count
            != self.frozen_cohort_count
        ):
            raise ScreenSelectionBiasError("outcome counts do not sum to frozen_cohort_count")
        object.__setattr__(self, "required_years", tuple(self.required_years))
        object.__setattr__(self, "outcomes", tuple(self.outcomes))


def _cohort_sha256(
    *,
    cohort_id: str,
    event_date: datetime,
    required_years: Sequence[int],
    companies: Sequence[CohortCompanyRecord],
) -> str:
    canonical = {
        "cohort_id": cohort_id,
        "event_date": event_date.astimezone(UTC).isoformat(),
        "required_years": list(required_years),
        "companies": [c.model_dump(mode="json") for c in companies],
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(raw).hexdigest()


def freeze_and_evaluate_coffee_can_cohort(
    *,
    cohort_id: str,
    event_date: datetime,
    required_years: Sequence[int],
    companies: Sequence[CohortCompanyRecord],
    min_revenue_growth: Decimal = Decimal("0.10"),
    min_roce: Decimal = Decimal("0.15"),
    baseline_label: str = "matched_equal_weight_universe",
) -> FrozenCohortScreenReport:
    """Freeze cohort at event_date, evaluate each year strictly, and keep full denominators."""
    if not cohort_id.strip() or not baseline_label.strip():
        raise ScreenSelectionBiasError("cohort_id and baseline_label cannot be empty")
    if event_date.tzinfo is None or event_date.utcoffset() is None:
        raise ScreenSelectionBiasError("event_date must be timezone-aware")
    _check_finite(min_revenue_growth, "min_revenue_growth")
    _check_finite(min_roce, "min_roce")
    req_years = tuple(sorted(set(required_years)))
    if not req_years:
        raise ScreenSelectionBiasError("required_years cannot be empty")
    if not companies:
        raise ScreenSelectionBiasError("companies cannot be empty")
    val_companies = [CohortCompanyRecord.model_validate(c) for c in companies]
    if len({c.entity_id for c in val_companies}) != len(val_companies):
        raise ScreenSelectionBiasError("duplicate entity_id in frozen cohort")

    cohort_digest = _cohort_sha256(
        cohort_id=cohort_id.strip(),
        event_date=event_date,
        required_years=req_years,
        companies=val_companies,
    )

    outcomes: list[CompanyScreenOutcome] = []
    passed_returns: list[Decimal] = []
    passed_baselines: list[Decimal] = []
    cohort_returns: list[Decimal] = []
    retained_non_active = 0

    with localcontext(_CTX):
        for comp in val_companies:
            if comp.status in {"delisted", "failed"}:
                retained_non_active += 1
            if comp.realised_return is not None:
                cohort_returns.append(comp.realised_return)

            by_yr = {r.fiscal_year: r for r in comp.annual_rows}
            missing_yrs = tuple(
                yr for yr in req_years if yr not in by_yr or not by_yr[yr].filing_available
            )
            if missing_yrs:
                outcomes.append(
                    CompanyScreenOutcome(
                        entity_id=comp.entity_id,
                        status=comp.status,
                        verdict="insufficient_evidence",
                        eligible_for_screen_portfolio=False,
                        missing_years=missing_yrs,
                        failed_years=(),
                        mean_revenue_growth=None,
                        mean_roce=None,
                        failed_despite_high_average=False,
                        realised_return=comp.realised_return,
                        baseline_return=comp.baseline_return,
                    )
                )
                continue

            growths: list[Decimal] = []
            roces: list[Decimal] = []
            failed_yrs: list[int] = []
            for yr in req_years:
                row = by_yr[yr]
                rev_g = row.revenue_growth
                roce_v = row.roce
                if rev_g is None or roce_v is None:
                    raise ScreenSelectionBiasError("available row missing growth or roce")
                growths.append(rev_g)
                roces.append(roce_v)
                if rev_g < min_revenue_growth or roce_v < min_roce:
                    failed_yrs.append(yr)

            mean_g = sum(growths, ZERO) / Decimal(len(req_years))
            mean_r = sum(roces, ZERO) / Decimal(len(req_years))
            high_avg = mean_g >= min_revenue_growth and mean_r >= min_roce
            if failed_yrs:
                outcomes.append(
                    CompanyScreenOutcome(
                        entity_id=comp.entity_id,
                        status=comp.status,
                        verdict="failed_annual_threshold",
                        eligible_for_screen_portfolio=False,
                        missing_years=(),
                        failed_years=tuple(failed_yrs),
                        mean_revenue_growth=mean_g,
                        mean_roce=mean_r,
                        failed_despite_high_average=high_avg,
                        realised_return=comp.realised_return,
                        baseline_return=comp.baseline_return,
                    )
                )
            else:
                outcomes.append(
                    CompanyScreenOutcome(
                        entity_id=comp.entity_id,
                        status=comp.status,
                        verdict="passed",
                        eligible_for_screen_portfolio=True,
                        missing_years=(),
                        failed_years=(),
                        mean_revenue_growth=mean_g,
                        mean_roce=mean_r,
                        failed_despite_high_average=False,
                        realised_return=comp.realised_return,
                        baseline_return=comp.baseline_return,
                    )
                )
                if comp.realised_return is not None and comp.baseline_return is not None:
                    passed_returns.append(comp.realised_return)
                    passed_baselines.append(comp.baseline_return)

        passed_mean = (
            sum(passed_returns, ZERO) / Decimal(len(passed_returns)) if passed_returns else None
        )
        base_mean = (
            sum(passed_baselines, ZERO) / Decimal(len(passed_baselines))
            if passed_baselines
            else None
        )
        excess = (
            (passed_mean - base_mean) if passed_mean is not None and base_mean is not None else None
        )
        full_mean = (
            sum(cohort_returns, ZERO) / Decimal(len(cohort_returns)) if cohort_returns else None
        )

    return FrozenCohortScreenReport(
        cohort_id=cohort_id.strip(),
        event_date=event_date.astimezone(UTC),
        cohort_sha256=cohort_digest,
        required_years=req_years,
        baseline_label=baseline_label.strip(),
        frozen_cohort_count=len(val_companies),
        retained_delisted_or_failed_count=retained_non_active,
        passed_count=sum(1 for o in outcomes if o.verdict == "passed"),
        failed_threshold_count=sum(1 for o in outcomes if o.verdict == "failed_annual_threshold"),
        insufficient_evidence_count=sum(
            1 for o in outcomes if o.verdict == "insufficient_evidence"
        ),
        insufficient_treated_as_eligible=False,
        insufficient_retained_in_denominator=True,
        passed_mean_return=passed_mean,
        passed_mean_baseline_return=base_mean,
        passed_excess_vs_baseline=excess,
        full_cohort_mean_return=full_mean,
        outcomes=tuple(outcomes),
    )


class CuratedWinnerEntity(_Record):
    """Single ex-post successful case included in a qualitative curriculum collection."""

    entity_id: Ref
    realised_return: FiniteDecimal
    selection_basis: Ref


@dataclass(frozen=True)
class CuratedCollectionAssessment:
    """Explicit epistemic status: curated winner collections generate hypotheses, not returns."""

    collection_id: str
    sample_count: int
    descriptive_sample_mean_return: Decimal
    generates_hypotheses_only: bool
    valid_population_return_estimate: bool
    reason: str

    def __post_init__(self) -> None:
        if self.generates_hypotheses_only is not True:
            raise ScreenSelectionBiasError("curated collections can only generate hypotheses")
        if self.valid_population_return_estimate is not False:
            raise ScreenSelectionBiasError(
                "curated collections never provide valid population return estimates"
            )
        _check_finite(self.descriptive_sample_mean_return, "descriptive_sample_mean_return")


def assess_curated_winner_collection(
    *,
    collection_id: str,
    entities: Sequence[CuratedWinnerEntity],
) -> CuratedCollectionAssessment:
    """Record descriptive mean while blocking population return inference from winner sets."""
    if not collection_id.strip():
        raise ScreenSelectionBiasError("collection_id cannot be empty")
    if not entities:
        raise ScreenSelectionBiasError("entities cannot be empty")
    val_ent = [CuratedWinnerEntity.model_validate(e) for e in entities]
    with localcontext(_CTX):
        sample_mean = sum((e.realised_return for e in val_ent), ZERO) / Decimal(len(val_ent))
    return CuratedCollectionAssessment(
        collection_id=collection_id.strip(),
        sample_count=len(val_ent),
        descriptive_sample_mean_return=sample_mean,
        generates_hypotheses_only=True,
        valid_population_return_estimate=False,
        reason="ex_post_winner_selection_generates_hypotheses_not_population_returns",
    )
