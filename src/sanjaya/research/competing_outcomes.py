"""Competing outcomes cumulative incidence and missing-outcome bounds (Chapter 33.2 / M90).

Implements capability 90 (ADR-072):
- Declares an explicit estimand contract (entry time, at-risk population, mutually
  exclusive terminal events, horizon, and last verified observation).
- Separates ``completed``, ``withdrawn``, ``other_competing``, ``still_open`` (pending),
  and ``unknown_ascertainment`` (missing mature outcomes) cleanly in the schema.
- Computes competing-risk cumulative incidence over the full at-risk cohort (10 cases
  with 6 withdrawn and 4 completed yields ``0.4``, never ``1.0``) with sum across
  mutually exclusive causes guaranteed ``<= 1``.
- Computes exact assumption-free bounds for fixed-horizon binary outcomes (e.g. 2
  successes, 4 failures, 4 missing -> ``[0.2, 0.6]``, keeping threshold ``0.5``
  ``unresolved``) and evaluates predeclared missingness sensitivity scenarios explicitly.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Rate = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]
CaseStatus = Literal[
    "completed",
    "withdrawn",
    "other_competing",
    "still_open",
    "unknown_ascertainment",
]
ThresholdVerdict = Literal["above_threshold", "below_threshold", "unresolved"]

ZERO = Decimal("0")
ONE = Decimal("1")


class CompetingOutcomeError(ValueError):
    """Invalid estimand contract, duplicate case ID, or inconsistent follow-up record."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _dec(value: Fraction) -> Decimal:
    with localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN)):
        return Decimal(value.numerator) / Decimal(value.denominator)


class CompetingOutcomeContract(_Record):
    """Pre-registered Chapter 33.2 estimand and terminal-event definitions."""

    estimand_id: Ref
    estimand_description: Ref
    entry_time_rule: Ref
    at_risk_population: Ref
    terminal_events: tuple[Ref, ...] = Field(min_length=2)
    horizon_days: Annotated[StrictInt, Field(ge=1, le=365 * 50)]

    @model_validator(mode="after")
    def _distinct_terminal_events(self) -> Self:
        if len(set(self.terminal_events)) != len(self.terminal_events):
            raise ValueError("terminal_events must be mutually exclusive and unique")
        return self


class CaseFollowUp(_Record):
    """One cohort member's follow-up status separating pending from missing ascertainment."""

    case_id: Ref
    entered_at: Clock
    last_verified_at: Clock
    status: CaseStatus
    binary_outcome: StrictBool | None = None

    @model_validator(mode="after")
    def _validate_follow_up(self) -> Self:
        if self.last_verified_at < self.entered_at:
            raise ValueError("last_verified_at cannot precede entered_at")
        if (
            self.status in {"still_open", "unknown_ascertainment"}
            and self.binary_outcome is not None
        ):
            raise ValueError(f"status={self.status!r} cannot carry an observed binary_outcome")
        return self


class SensitivityScenario(_Record):
    """Predeclared sensitivity assumption about missing mature outcomes."""

    scenario_name: Ref
    assumed_missing_success_rate: Rate


@dataclass(frozen=True)
class CompetingIncidenceReport:
    """Competing-risk cumulative incidence over the full at-risk cohort."""

    estimand_id: str
    at_risk_count: int
    completed_count: int
    withdrawn_count: int
    other_competing_count: int
    still_open_count: int
    unknown_ascertainment_count: int
    completion_incidence: Decimal
    withdrawal_incidence: Decimal
    other_competing_incidence: Decimal
    total_terminal_incidence: Decimal
    completion_upper_bound: Decimal

    def __post_init__(self) -> None:
        if self.total_terminal_incidence > ONE:
            raise CompetingOutcomeError(
                "cumulative incidences across mutually exclusive causes cannot exceed 1"
            )
        if self.completion_incidence > self.completion_upper_bound:
            raise CompetingOutcomeError("completion_incidence cannot exceed upper bound")


@dataclass(frozen=True)
class SensitivityEvaluation:
    """Result of one predeclared missing-outcome sensitivity scenario."""

    scenario_name: str
    assumed_missing_success_rate: Decimal
    implied_proportion: Decimal
    exceeds_threshold: bool


@dataclass(frozen=True)
class MissingOutcomeBoundsReport:
    """Assumption-free bounds and sensitivity analysis for fixed-horizon binary outcomes."""

    estimand_id: str
    cohort_size: int
    observed_success_count: int
    observed_failure_count: int
    missing_mature_count: int
    pending_count: int
    lower_bound: Decimal
    upper_bound: Decimal
    threshold: Decimal
    threshold_verdict: ThresholdVerdict
    sensitivity_results: tuple[SensitivityEvaluation, ...]
    conclusion_changes_under_sensitivity: bool


def compute_competing_incidence(
    contract: CompetingOutcomeContract,
    cases: Sequence[CaseFollowUp],
) -> CompetingIncidenceReport:
    """Compute mutually exclusive cumulative incidences over the full at-risk cohort."""
    contract = CompetingOutcomeContract.model_validate(contract)
    if not cases:
        raise CompetingOutcomeError("at-risk cohort cannot be empty")
    validated = [CaseFollowUp.model_validate(c) for c in cases]
    if len({c.case_id for c in validated}) != len(validated):
        raise CompetingOutcomeError("duplicate case_id in cohort")

    n = len(validated)
    completed = sum(1 for c in validated if c.status == "completed")
    withdrawn = sum(1 for c in validated if c.status == "withdrawn")
    other = sum(1 for c in validated if c.status == "other_competing")
    still_open = sum(1 for c in validated if c.status == "still_open")
    unknown = sum(1 for c in validated if c.status == "unknown_ascertainment")

    comp_inc = Fraction(completed, n)
    with_inc = Fraction(withdrawn, n)
    other_inc = Fraction(other, n)
    total_term = comp_inc + with_inc + other_inc
    comp_upper = Fraction(completed + still_open + unknown, n)

    return CompetingIncidenceReport(
        estimand_id=contract.estimand_id,
        at_risk_count=n,
        completed_count=completed,
        withdrawn_count=withdrawn,
        other_competing_count=other,
        still_open_count=still_open,
        unknown_ascertainment_count=unknown,
        completion_incidence=_dec(comp_inc),
        withdrawal_incidence=_dec(with_inc),
        other_competing_incidence=_dec(other_inc),
        total_terminal_incidence=_dec(total_term),
        completion_upper_bound=_dec(comp_upper),
    )


def compute_missing_outcome_bounds(
    contract: CompetingOutcomeContract,
    cases: Sequence[CaseFollowUp],
    *,
    threshold: Decimal,
    scenarios: Sequence[SensitivityScenario] = (),
) -> MissingOutcomeBoundsReport:
    """Compute assumption-free [lower, upper] bounds for realised binary cohort proportion.

    Keeps pending (``still_open``) targets strictly distinct from genuinely missing mature
    outcomes (``unknown_ascertainment``), evaluates whether ``threshold`` is resolved under
    assumption-free bounds, and exposes when predeclared sensitivity assumptions flip the
    threshold verdict.
    """
    contract = CompetingOutcomeContract.model_validate(contract)
    if not threshold.is_finite() or threshold < ZERO or threshold > ONE:
        raise CompetingOutcomeError("threshold must be finite and in [0, 1]")
    if not cases:
        raise CompetingOutcomeError("cohort cannot be empty")
    validated = [CaseFollowUp.model_validate(c) for c in cases]
    if len({c.case_id for c in validated}) != len(validated):
        raise CompetingOutcomeError("duplicate case_id in cohort")

    validated_scenarios = [SensitivityScenario.model_validate(s) for s in scenarios]
    if len({s.scenario_name for s in validated_scenarios}) != len(validated_scenarios):
        raise CompetingOutcomeError("duplicate scenario_name")

    pending = [c for c in validated if c.status == "still_open"]
    missing_mature = [c for c in validated if c.status == "unknown_ascertainment"]
    observed = [c for c in validated if c.status not in {"still_open", "unknown_ascertainment"}]
    for c in observed:
        if c.binary_outcome is None:
            raise CompetingOutcomeError(
                f"observed case {c.case_id!r} requires explicit binary_outcome for binary bounds"
            )

    successes = sum(1 for c in observed if c.binary_outcome is True)
    failures = sum(1 for c in observed if c.binary_outcome is False)
    mature_total = len(observed) + len(missing_mature)
    if mature_total == 0:
        raise CompetingOutcomeError("no matured cohort members available for fixed-horizon bounds")

    low_frac = Fraction(successes, mature_total)
    high_frac = Fraction(successes + len(missing_mature), mature_total)
    thresh_frac = Fraction(threshold)

    if low_frac > thresh_frac:
        verdict: ThresholdVerdict = "above_threshold"
    elif high_frac < thresh_frac:
        verdict = "below_threshold"
    else:
        verdict = "unresolved"

    sens_out: list[SensitivityEvaluation] = []
    for scen in validated_scenarios:
        implied_frac = (
            Fraction(successes)
            + Fraction(len(missing_mature)) * Fraction(scen.assumed_missing_success_rate)
        ) / Fraction(mature_total)
        sens_out.append(
            SensitivityEvaluation(
                scenario_name=scen.scenario_name,
                assumed_missing_success_rate=scen.assumed_missing_success_rate,
                implied_proportion=_dec(implied_frac),
                exceeds_threshold=implied_frac > thresh_frac,
            )
        )

    exceeds_flags = {s.exceeds_threshold for s in sens_out}
    flips = len(exceeds_flags) > 1

    return MissingOutcomeBoundsReport(
        estimand_id=contract.estimand_id,
        cohort_size=len(validated),
        observed_success_count=successes,
        observed_failure_count=failures,
        missing_mature_count=len(missing_mature),
        pending_count=len(pending),
        lower_bound=_dec(low_frac),
        upper_bound=_dec(high_frac),
        threshold=threshold,
        threshold_verdict=verdict,
        sensitivity_results=tuple(sens_out),
        conclusion_changes_under_sensitivity=flips,
    )
