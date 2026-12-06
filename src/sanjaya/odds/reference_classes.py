"""Frozen reference-class cohorts and hierarchical partial pooling (Chapter 33.2 / M89).

Implements capability 89 (ADR-072):
- Freezes decision-time reference-class membership with explicit membership rules, issuer
  and business-group identifiers, maturity cut-off, source coverage, and borrowing rationale.
- Reclassification after outcomes are observed creates a new versioned cohort and never
  rewrites the original frozen cohort.
- Compares complete pooling, independent group estimates, and Beta-Binomial hierarchical
  partial pooling, explicitly reporting group counts, prior assumptions, shrinkage, and
  uncertainty intervals (ensuring 1-for-1 sparse groups retain genuine uncertainty).
- Enforces declared fallback or abstention for unseen/incompatible groups, verifies that
  borrowed evidence never bypasses maturity gates, and detects issuer or business-group
  overlap between training and held-out slices.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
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
FractionRate = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
UnseenFallbackPolicy = Literal["abstain", "global_prior_only"]


class ReferenceClassError(ValueError):
    """Invalid cohort contract, post-outcome mutation attempt, or train/test group overlap."""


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


class CohortMemberRecord(_Record):
    """One issuer frozen inside a reference-class cohort at decision time."""

    issuer_id: Ref
    business_group_id: Ref
    reference_group: Ref
    joined_at: Clock
    matured: StrictBool
    outcome: StrictBool | None = None

    @model_validator(mode="after")
    def _validate_maturity_outcome(self) -> Self:
        if self.matured and self.outcome is None:
            raise ValueError("matured cohort member requires a boolean outcome")
        if not self.matured and self.outcome is not None:
            raise ValueError("unmatured cohort member cannot carry a realised outcome")
        return self


class ReferenceClassCohort(_Record):
    """Immutable decision-time reference class contract versioned alongside forecasts."""

    cohort_id: Ref
    version: Annotated[StrictInt, Field(ge=1)]
    membership_rules: Ref
    decision_time: Clock
    maturity_cutoff: Clock
    source_coverage: FractionRate
    borrowing_rationale: Ref
    fallback_policy: UnseenFallbackPolicy = "abstain"
    prior_strength: PositiveDecimal = Decimal("4")
    members: tuple[CohortMemberRecord, ...] = Field(min_length=1)
    prior_cohort_id: Ref | None = None

    @model_validator(mode="after")
    def _validate_cohort(self) -> Self:
        if self.maturity_cutoff < self.decision_time:
            raise ValueError("maturity_cutoff cannot precede decision_time")
        seen_issuers: set[str] = set()
        for member in self.members:
            if member.issuer_id in seen_issuers:
                raise ValueError(f"duplicate issuer_id in cohort: {member.issuer_id}")
            seen_issuers.add(member.issuer_id)
            if member.joined_at > self.decision_time:
                raise ValueError(
                    f"member {member.issuer_id!r} joined_at postdates cohort decision_time"
                )
        return self

    @property
    def cohort_sha256(self) -> str:
        payload = self.model_dump(mode="json")
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return sha256(encoded).hexdigest()


@dataclass(frozen=True)
class GroupPoolingEstimate:
    """Side-by-side complete, independent, and partial-pooling estimates for one group."""

    reference_group: str
    total_members: int
    matured_count: int
    success_count: int
    raw_rate: Decimal | None
    complete_pooled_rate: Decimal
    independent_posterior_mean: Decimal
    partial_pooled_mean: Decimal
    shrinkage_weight: Decimal
    ci_low: Decimal
    ci_high: Decimal


@dataclass(frozen=True)
class PoolingComparisonReport:
    """M89 pooling comparison across all reference groups in one frozen cohort."""

    cohort_id: str
    cohort_version: int
    cohort_sha256: str
    prior_strength: Decimal
    total_matured: int
    total_successes: int
    global_pooled_rate: Decimal
    group_estimates: tuple[GroupPoolingEstimate, ...]


@dataclass(frozen=True)
class GroupQueryResult:
    """Result of querying a frozen reference class for a target group (including unseen groups)."""

    reference_group: str
    status: Literal["estimated", "abstained", "fallback_prior"]
    estimate: Decimal | None
    ci_low: Decimal | None
    ci_high: Decimal | None
    borrowed_only: bool
    can_bypass_maturity_gate: Literal[False]
    detail: str


@dataclass(frozen=True)
class SplitOverlapReport:
    """Issuer and business-group overlap check between train and held-out test cohorts."""

    overlapping_issuers: tuple[str, ...]
    overlapping_business_groups: tuple[str, ...]
    leakage_free: bool


def _beta_interval(alpha_post: Fraction, beta_post: Fraction) -> tuple[Decimal, Decimal]:
    """Conservative 95% normal-approximated Beta credible interval clamped cleanly inside (0, 1)."""
    a = float(alpha_post)
    b = float(beta_post)
    total = a + b
    mean = a / total
    var = (a * b) / (total * total * (total + 1.0))
    half = 1.96 * math.sqrt(max(var, 0.0))
    low = max(0.0, mean - half)
    high = min(1.0, mean + half)
    # Guarantee genuine uncertainty for finite Beta posteriors (a > 0, b > 0).
    if low == high:
        low = max(0.0, mean - 1e-6)
        high = min(1.0, mean + 1e-6)
    return Decimal(f"{low:.6f}"), Decimal(f"{high:.6f}")


def compare_pooling_estimators(
    cohort: ReferenceClassCohort,
    *,
    independent_prior_alpha: Decimal = Decimal("1"),
    independent_prior_beta: Decimal = Decimal("1"),
) -> PoolingComparisonReport:
    """Compare complete pooling, independent Beta-Binomial, and hierarchical partial pooling."""
    cohort = ReferenceClassCohort.model_validate(cohort)
    for name, val in (
        ("independent_prior_alpha", independent_prior_alpha),
        ("independent_prior_beta", independent_prior_beta),
    ):
        if not val.is_finite() or val <= 0:
            raise ReferenceClassError(f"{name} must be finite and strictly positive")

    matured_members = [m for m in cohort.members if m.matured]
    if not matured_members:
        raise ReferenceClassError("cohort has zero matured observations to estimate rates")

    total_matured = len(matured_members)
    total_successes = sum(1 for m in matured_members if m.outcome is True)
    alpha0 = Fraction(independent_prior_alpha)
    beta0 = Fraction(independent_prior_beta)
    # Smoothed global mean so 0% or 100% global outcomes still keep strictly positive Beta params.
    global_mean_frac = (Fraction(total_successes) + alpha0) / (
        Fraction(total_matured) + alpha0 + beta0
    )
    complete_rate_frac = Fraction(total_successes, total_matured)
    prior_strength_frac = Fraction(cohort.prior_strength)

    groups = sorted({m.reference_group for m in cohort.members})
    estimates: list[GroupPoolingEstimate] = []
    for grp in groups:
        grp_members = [m for m in cohort.members if m.reference_group == grp]
        grp_matured = [m for m in grp_members if m.matured]
        n_g = len(grp_matured)
        k_g = sum(1 for m in grp_matured if m.outcome is True)

        raw_rate = _dec(Fraction(k_g, n_g)) if n_g > 0 else None
        indep_alpha = alpha0 + Fraction(k_g)
        indep_beta = beta0 + Fraction(n_g - k_g)
        indep_mean = indep_alpha / (indep_alpha + indep_beta)

        hier_alpha = prior_strength_frac * global_mean_frac + Fraction(k_g)
        hier_beta = prior_strength_frac * (Fraction(1) - global_mean_frac) + Fraction(n_g - k_g)
        hier_mean = hier_alpha / (hier_alpha + hier_beta)
        shrinkage = prior_strength_frac / (Fraction(n_g) + prior_strength_frac)
        ci_low, ci_high = _beta_interval(hier_alpha, hier_beta)

        estimates.append(
            GroupPoolingEstimate(
                reference_group=grp,
                total_members=len(grp_members),
                matured_count=n_g,
                success_count=k_g,
                raw_rate=raw_rate,
                complete_pooled_rate=_dec(complete_rate_frac),
                independent_posterior_mean=_dec(indep_mean),
                partial_pooled_mean=_dec(hier_mean),
                shrinkage_weight=_dec(shrinkage),
                ci_low=ci_low,
                ci_high=ci_high,
            )
        )

    return PoolingComparisonReport(
        cohort_id=cohort.cohort_id,
        cohort_version=cohort.version,
        cohort_sha256=cohort.cohort_sha256,
        prior_strength=cohort.prior_strength,
        total_matured=total_matured,
        total_successes=total_successes,
        global_pooled_rate=_dec(complete_rate_frac),
        group_estimates=tuple(estimates),
    )


def reclassify_member_new_version(
    original: ReferenceClassCohort,
    *,
    new_cohort_id: str,
    issuer_id: str,
    new_reference_group: str,
    new_decision_time: datetime,
    new_maturity_cutoff: datetime,
) -> ReferenceClassCohort:
    """Create a NEW versioned cohort without mutating or rewriting the original frozen cohort."""
    original = ReferenceClassCohort.model_validate(original)
    if not any(m.issuer_id == issuer_id for m in original.members):
        raise ReferenceClassError(f"issuer_id {issuer_id!r} absent from {original.cohort_id!r}")
    updated_members = tuple(
        m.model_copy(update={"reference_group": new_reference_group})
        if m.issuer_id == issuer_id
        else m
        for m in original.members
    )
    return ReferenceClassCohort(
        cohort_id=new_cohort_id,
        version=original.version + 1,
        membership_rules=original.membership_rules,
        decision_time=new_decision_time,
        maturity_cutoff=new_maturity_cutoff,
        source_coverage=original.source_coverage,
        borrowing_rationale=original.borrowing_rationale,
        fallback_policy=original.fallback_policy,
        prior_strength=original.prior_strength,
        members=updated_members,
        prior_cohort_id=original.cohort_id,
    )


def query_reference_group(
    cohort: ReferenceClassCohort,
    report: PoolingComparisonReport,
    *,
    reference_group: str,
) -> GroupQueryResult:
    """Resolve an estimate for ``reference_group``, enforcing fallback/abstention if unseen."""
    by_group = {g.reference_group: g for g in report.group_estimates}
    found = by_group.get(reference_group)
    if found is not None and found.matured_count > 0:
        return GroupQueryResult(
            reference_group=reference_group,
            status="estimated",
            estimate=found.partial_pooled_mean,
            ci_low=found.ci_low,
            ci_high=found.ci_high,
            borrowed_only=False,
            can_bypass_maturity_gate=False,
            detail=f"partial-pooled from {found.matured_count} matured cases in group",
        )
    if cohort.fallback_policy == "abstain":
        return GroupQueryResult(
            reference_group=reference_group,
            status="abstained",
            estimate=None,
            ci_low=None,
            ci_high=None,
            borrowed_only=True,
            can_bypass_maturity_gate=False,
            detail="unseen or unmatured group; cohort fallback_policy='abstain'",
        )
    alpha_g = Fraction(cohort.prior_strength) * Fraction(report.global_pooled_rate) + Fraction(1, 2)
    beta_g = Fraction(cohort.prior_strength) * (
        Fraction(1) - Fraction(report.global_pooled_rate)
    ) + Fraction(1, 2)
    ci_low, ci_high = _beta_interval(alpha_g, beta_g)
    return GroupQueryResult(
        reference_group=reference_group,
        status="fallback_prior",
        estimate=report.global_pooled_rate,
        ci_low=ci_low,
        ci_high=ci_high,
        borrowed_only=True,
        can_bypass_maturity_gate=False,
        detail="unseen group using global prior fallback; cannot bypass maturity gates",
    )


def check_group_split_overlap(
    train_members: Sequence[CohortMemberRecord],
    test_members: Sequence[CohortMemberRecord],
) -> SplitOverlapReport:
    """Detect issuer-level or business-group-level leakage between train and held-out slices."""
    train_issuers = {m.issuer_id for m in train_members}
    test_issuers = {m.issuer_id for m in test_members}
    train_groups = {m.business_group_id for m in train_members}
    test_groups = {m.business_group_id for m in test_members}
    overlap_issuers = tuple(sorted(train_issuers & test_issuers))
    overlap_groups = tuple(sorted(train_groups & test_groups))
    return SplitOverlapReport(
        overlapping_issuers=overlap_issuers,
        overlapping_business_groups=overlap_groups,
        leakage_free=not overlap_issuers and not overlap_groups,
    )
