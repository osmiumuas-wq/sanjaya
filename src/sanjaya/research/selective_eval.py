"""Selective prediction denominators, regime slices and fallback evaluation (Chapter 35.3 / Q03).

Implements ADR-074 / Q03 (Geifman & El-Yaniv 2019 risk-coverage framing):
- Separates ``issuance_fraction = valid_issued / eligible`` (known at deadline) from
  ``interval_inclusion = contained / resolved_valid_issued`` (known later under Q01)
  and ``selective_risk`` (mean loss on resolved valid issued forecasts).
- Keeps ``pending``, ``unavailable``, ``unresolvable``, ``abstained``, ``invalid_attempt``,
  ``undelivered``, and ``missing`` counts explicit.
- Never renders an unissued slice's inclusion as ``0%`` or ``100%`` (returns ``None``).
- Blocks all-abstaining candidates and undefined-loss candidates from winning predictive
  leaderboards, and refuses to assign zero fallback loss when fallback loss is undefined.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sanjaya.research.interval_scoring import ONE, POS_INF, ZERO, IntervalSetKind

IssuanceStatus = Literal[
    "valid_issued",
    "abstained",
    "invalid_attempt",
    "undelivered",
    "missing",
]
OutcomeResolutionStatus = Literal["resolved", "pending", "unavailable", "unresolvable"]
OpportunityScoreStatus = Literal["finite", "infinite", "undefined", "absent"]

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


class SelectiveEvalError(ValueError):
    """Invalid selective evaluation record or comparison configuration."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise SelectiveEvalError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise SelectiveEvalError(f"{name} must not be empty")
    return cleaned


def _require_non_neg_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise SelectiveEvalError(f"{name} must be a non-negative integer")
    return value


class OpportunityRecord(BaseModel):
    """One eligible forecasting opportunity evaluated under Q03 denominators."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    opportunity_id: str = Field(min_length=1)
    regime: str = Field(min_length=1)
    horizon: str = Field(min_length=1)
    issuance_status: IssuanceStatus
    outcome_status: OutcomeResolutionStatus
    set_kind: IntervalSetKind | None = None
    contained: bool | None = None
    score_status: OpportunityScoreStatus = "absent"
    loss: Decimal | None = Field(default=None, allow_inf_nan=True)
    fallback_loss: Decimal | None = None
    is_exploratory_slice: bool = False

    @field_validator("opportunity_id", "regime", "horizon")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @model_validator(mode="after")
    def _validate_invariants(self) -> Self:
        if self.fallback_loss is not None and not self.fallback_loss.is_finite():
            raise ValueError("fallback_loss must be finite when supplied")
        if self.issuance_status == "valid_issued":
            if self.set_kind is None:
                raise ValueError("valid_issued opportunity requires set_kind")
            if self.outcome_status == "resolved":
                if self.contained is None:
                    raise ValueError("resolved valid_issued opportunity requires contained bool")
                if self.set_kind == "empty":
                    if (
                        self.contained is not False
                        or self.score_status != "undefined"
                        or self.loss is not None
                    ):
                        raise ValueError(
                            "empty set requires contained=False, score_status='undefined', "
                            "loss=None"
                        )
                elif self.set_kind == "whole_line":
                    if (
                        self.contained is not True
                        or self.score_status != "infinite"
                        or self.loss != POS_INF
                    ):
                        raise ValueError(
                            "whole_line set requires contained=True, score_status='infinite', "
                            "loss=+Infinity"
                        )
                else:
                    if self.score_status != "finite":
                        raise ValueError(
                            f"resolved {self.set_kind!r} set requires score_status='finite'"
                        )
                    if self.loss is None or not self.loss.is_finite():
                        raise ValueError("finite score_status requires finite loss")
            else:
                if self.score_status != "absent":
                    raise ValueError("non-resolved opportunity must have score_status='absent'")
                if self.contained is not None or self.loss is not None:
                    raise ValueError(
                        "non-resolved opportunity cannot supply contained or scalar loss"
                    )
        else:
            if self.set_kind is not None:
                raise ValueError("non-issued opportunity cannot supply set_kind")
            if self.score_status != "absent":
                raise ValueError("non-issued opportunity must have score_status='absent'")
            if self.contained is not None or self.loss is not None:
                raise ValueError("non-issued opportunity cannot supply contained or scalar loss")
        return self


@dataclass(frozen=True)
class SliceSelectiveReport:
    """Q03 two-denominator summary for one predeclared or exploratory slice."""

    slice_name: str
    is_exploratory: bool
    eligible_count: int
    valid_issued_count: int
    abstained_count: int
    invalid_attempt_count: int
    undelivered_count: int
    missing_count: int
    resolved_valid_issued_count: int
    pending_count: int
    unavailable_count: int
    unresolvable_count: int
    contained_count: int
    undefined_loss_count: int
    infinite_loss_count: int
    issuance_fraction: Decimal | None
    interval_inclusion: Decimal | None
    selective_risk: Decimal | None
    full_policy_loss: Decimal | None
    full_policy_limitation: str | None
    ranking_eligible: bool
    ranking_block_reason: str | None

    def __post_init__(self) -> None:
        _clean_text("slice_name", self.slice_name)
        for attr in (
            "eligible_count",
            "valid_issued_count",
            "abstained_count",
            "invalid_attempt_count",
            "undelivered_count",
            "missing_count",
            "resolved_valid_issued_count",
            "pending_count",
            "unavailable_count",
            "unresolvable_count",
            "contained_count",
            "undefined_loss_count",
            "infinite_loss_count",
        ):
            _require_non_neg_int(attr, getattr(self, attr))
        if (
            self.valid_issued_count
            + self.abstained_count
            + self.invalid_attempt_count
            + self.undelivered_count
            + self.missing_count
            != self.eligible_count
        ):
            raise SelectiveEvalError("issuance counts must partition eligible_count")
        if self.resolved_valid_issued_count > self.valid_issued_count:
            raise SelectiveEvalError("resolved_valid_issued_count cannot exceed valid_issued_count")
        if self.contained_count > self.resolved_valid_issued_count:
            raise SelectiveEvalError("contained_count cannot exceed resolved_valid_issued_count")
        if self.undefined_loss_count + self.infinite_loss_count > self.resolved_valid_issued_count:
            raise SelectiveEvalError("special loss counts exceed resolved_valid_issued_count")
        if (self.eligible_count == 0) != (self.issuance_fraction is None):
            raise SelectiveEvalError("issuance_fraction is None iff eligible_count == 0")
        if self.issuance_fraction is not None and (
            not self.issuance_fraction.is_finite()
            or self.issuance_fraction < ZERO
            or self.issuance_fraction > ONE
        ):
            raise SelectiveEvalError("issuance_fraction must be finite and in [0, 1]")
        if (self.resolved_valid_issued_count == 0) != (self.interval_inclusion is None):
            raise SelectiveEvalError(
                "interval_inclusion is None iff resolved_valid_issued_count == 0"
            )
        if self.interval_inclusion is not None and (
            not self.interval_inclusion.is_finite()
            or self.interval_inclusion < ZERO
            or self.interval_inclusion > ONE
        ):
            raise SelectiveEvalError("interval_inclusion must be finite and in [0, 1]")
        if (
            self.valid_issued_count == 0
            or self.resolved_valid_issued_count == 0
            or self.undefined_loss_count > 0
        ) and self.ranking_eligible:
            raise SelectiveEvalError(
                "slice with zero issued, zero resolved, or undefined losses cannot be "
                "ranking_eligible"
            )
        if self.ranking_eligible == (self.ranking_block_reason is not None):
            raise SelectiveEvalError(
                "ranking_block_reason must be provided iff ranking_eligible is False"
            )


@dataclass(frozen=True)
class SelectiveEvaluationReport:
    """Complete Q03 report covering overall denominators and every declared slice."""

    candidate_id: str
    overall: SliceSelectiveReport
    by_regime: tuple[SliceSelectiveReport, ...]
    by_horizon: tuple[SliceSelectiveReport, ...]

    def __post_init__(self) -> None:
        _clean_text("candidate_id", self.candidate_id)


def _summarise_slice(
    slice_name: str,
    records: Sequence[OpportunityRecord],
    *,
    is_exploratory: bool = False,
) -> SliceSelectiveReport:
    eligible = len(records)
    valid_issued = [r for r in records if r.issuance_status == "valid_issued"]
    abstained = sum(1 for r in records if r.issuance_status == "abstained")
    invalid_attempts = sum(1 for r in records if r.issuance_status == "invalid_attempt")
    undelivered = sum(1 for r in records if r.issuance_status == "undelivered")
    missing = sum(1 for r in records if r.issuance_status == "missing")

    resolved_issued = [r for r in valid_issued if r.outcome_status == "resolved"]
    pending = sum(1 for r in records if r.outcome_status == "pending")
    unavailable = sum(1 for r in records if r.outcome_status == "unavailable")
    unresolvable = sum(1 for r in records if r.outcome_status == "unresolvable")

    contained = sum(1 for r in resolved_issued if r.contained is True)
    undefined_losses = sum(1 for r in resolved_issued if r.score_status == "undefined")
    infinite_losses = sum(1 for r in resolved_issued if r.score_status == "infinite")
    finite_losses = [
        r.loss for r in resolved_issued if r.score_status == "finite" and r.loss is not None
    ]

    issuance_fraction = Decimal(len(valid_issued)) / Decimal(eligible) if eligible > 0 else None
    interval_inclusion = (
        Decimal(contained) / Decimal(len(resolved_issued)) if resolved_issued else None
    )

    ranking_eligible = True
    ranking_block_reason: str | None = None
    selective_risk: Decimal | None = None

    if len(valid_issued) == 0:
        ranking_eligible = False
        ranking_block_reason = "all-abstaining or zero-issued candidate cannot win leaderboard"
    elif not resolved_issued:
        ranking_eligible = False
        ranking_block_reason = "no resolved valid issued forecasts available"
    elif undefined_losses > 0:
        ranking_eligible = False
        ranking_block_reason = (
            f"{undefined_losses} resolved valid issued forecast(s) have undefined scalar loss; "
            "cannot rank by dropping undefined outputs"
        )
    elif infinite_losses > 0:
        selective_risk = POS_INF
    else:
        selective_risk = sum(finite_losses, ZERO) / Decimal(len(resolved_issued))

    # Full forecast-and-fallback policy evaluation across all resolvable eligible targets.
    resolvable = [r for r in records if r.outcome_status == "resolved"]
    full_policy_loss: Decimal | None = None
    full_policy_limitation: str | None = None
    if not resolvable:
        full_policy_limitation = "no resolvable eligible targets"
    else:
        policy_terms: list[Decimal] = []
        has_inf = False
        missing_fallback = False
        has_undefined = False
        for rec in resolvable:
            if rec.issuance_status == "valid_issued":
                if rec.score_status == "undefined":
                    has_undefined = True
                elif rec.score_status == "infinite":
                    has_inf = True
                elif rec.loss is not None:
                    policy_terms.append(rec.loss)
            else:
                if rec.fallback_loss is None:
                    missing_fallback = True
                else:
                    policy_terms.append(rec.fallback_loss)
        if has_undefined:
            full_policy_limitation = (
                "undefined scalar loss among valid issued forecasts prevents full-policy mean"
            )
        elif missing_fallback:
            full_policy_limitation = (
                "abstention/non-issued fallback has no defined loss; refusing to assign zero loss"
            )
        elif has_inf:
            full_policy_loss = POS_INF
        else:
            full_policy_loss = sum(policy_terms, ZERO) / Decimal(len(resolvable))

    return SliceSelectiveReport(
        slice_name=slice_name,
        is_exploratory=is_exploratory,
        eligible_count=eligible,
        valid_issued_count=len(valid_issued),
        abstained_count=abstained,
        invalid_attempt_count=invalid_attempts,
        undelivered_count=undelivered,
        missing_count=missing,
        resolved_valid_issued_count=len(resolved_issued),
        pending_count=pending,
        unavailable_count=unavailable,
        unresolvable_count=unresolvable,
        contained_count=contained,
        undefined_loss_count=undefined_losses,
        infinite_loss_count=infinite_losses,
        issuance_fraction=issuance_fraction,
        interval_inclusion=interval_inclusion,
        selective_risk=selective_risk,
        full_policy_loss=full_policy_loss,
        full_policy_limitation=full_policy_limitation,
        ranking_eligible=ranking_eligible,
        ranking_block_reason=ranking_block_reason,
    )


def evaluate_selective_predictions(
    candidate_id: str,
    records: Sequence[OpportunityRecord],
) -> SelectiveEvaluationReport:
    """Compute Q03 two-denominator selective evaluation overall and per regime/horizon slice."""
    cleaned_id = _clean_text("candidate_id", candidate_id)
    seen_ids: set[str] = set()
    by_regime_buckets: dict[str, list[OpportunityRecord]] = {}
    by_horizon_buckets: dict[str, list[OpportunityRecord]] = {}
    any_exploratory = False
    for rec in records:
        if rec.opportunity_id in seen_ids:
            raise SelectiveEvalError(f"duplicate opportunity_id: {rec.opportunity_id}")
        seen_ids.add(rec.opportunity_id)
        by_regime_buckets.setdefault(rec.regime, []).append(rec)
        by_horizon_buckets.setdefault(rec.horizon, []).append(rec)
        if rec.is_exploratory_slice:
            any_exploratory = True

    overall = _summarise_slice("overall", records, is_exploratory=any_exploratory)
    by_regime = tuple(
        _summarise_slice(
            regime,
            bucket,
            is_exploratory=any(r.is_exploratory_slice for r in bucket),
        )
        for regime, bucket in sorted(by_regime_buckets.items())
    )
    by_horizon = tuple(
        _summarise_slice(
            horizon,
            bucket,
            is_exploratory=any(r.is_exploratory_slice for r in bucket),
        )
        for horizon, bucket in sorted(by_horizon_buckets.items())
    )
    return SelectiveEvaluationReport(
        candidate_id=cleaned_id,
        overall=overall,
        by_regime=by_regime,
        by_horizon=by_horizon,
    )


@dataclass(frozen=True)
class MatchedCandidateComparison:
    """Q03 comparison of two candidates on common matured targets with matched issuance."""

    baseline_id: str
    challenger_id: str
    common_matured_count: int
    common_regime_counts: tuple[tuple[str, int], ...]
    baseline_issuance: Decimal | None
    challenger_issuance: Decimal | None
    issuance_gap: Decimal | None
    matched_issuance_ok: bool
    baseline_report: SliceSelectiveReport
    challenger_report: SliceSelectiveReport
    comparison_allowed: bool
    block_reason: str | None

    def __post_init__(self) -> None:
        _clean_text("baseline_id", self.baseline_id)
        _clean_text("challenger_id", self.challenger_id)
        if self.baseline_id == self.challenger_id:
            raise SelectiveEvalError("baseline_id and challenger_id must differ")
        _require_non_neg_int("common_matured_count", self.common_matured_count)
        if self.comparison_allowed == (self.block_reason is not None):
            raise SelectiveEvalError(
                "block_reason must be provided iff comparison_allowed is False"
            )
        if self.comparison_allowed and (
            self.common_matured_count == 0
            or not self.matched_issuance_ok
            or not self.baseline_report.ranking_eligible
            or not self.challenger_report.ranking_eligible
            or self.baseline_report.is_exploratory
            or self.challenger_report.is_exploratory
        ):
            raise SelectiveEvalError(
                "comparison_allowed=True contradicts common count, issuance match, "
                "ranking eligibility, or exploratory slice status"
            )


def compare_selective_candidates(
    baseline_id: str,
    baseline_records: Sequence[OpportunityRecord],
    challenger_id: str,
    challenger_records: Sequence[OpportunityRecord],
    *,
    max_issuance_gap: Decimal = Decimal("0.05"),
) -> MatchedCandidateComparison:
    """Compare two selective candidates on their common matured eligible target intersection."""
    clean_base = _clean_text("baseline_id", baseline_id)
    clean_chal = _clean_text("challenger_id", challenger_id)
    if clean_base == clean_chal:
        raise SelectiveEvalError("baseline_id and challenger_id must differ")
    if not max_issuance_gap.is_finite() or max_issuance_gap < ZERO or max_issuance_gap > ONE:
        raise SelectiveEvalError("max_issuance_gap must be finite and in [0, 1]")

    base_map = {r.opportunity_id: r for r in baseline_records}
    chal_map = {r.opportunity_id: r for r in challenger_records}
    if len(base_map) != len(baseline_records) or len(chal_map) != len(challenger_records):
        raise SelectiveEvalError("duplicate opportunity_id in candidate records")

    shared_ids = sorted(set(base_map) & set(chal_map))
    for oid in shared_ids:
        b = base_map[oid]
        c = chal_map[oid]
        if (
            b.regime != c.regime
            or b.horizon != c.horizon
            or b.outcome_status != c.outcome_status
            or b.is_exploratory_slice != c.is_exploratory_slice
        ):
            raise SelectiveEvalError(
                f"conflicting opportunity metadata for {oid!r} between baseline and challenger"
            )

    common_ids = [oid for oid in shared_ids if base_map[oid].outcome_status == "resolved"]
    common_base = [base_map[oid] for oid in common_ids]
    common_chal = [chal_map[oid] for oid in common_ids]
    is_exploratory = any(r.is_exploratory_slice for r in common_base)

    regime_counts: dict[str, int] = {}
    for rec in common_base:
        regime_counts[rec.regime] = regime_counts.get(rec.regime, 0) + 1

    base_rep = _summarise_slice(f"{clean_base}:common", common_base, is_exploratory=is_exploratory)
    chal_rep = _summarise_slice(f"{clean_chal}:common", common_chal, is_exploratory=is_exploratory)

    gap: Decimal | None = None
    matched_ok = False
    if base_rep.issuance_fraction is not None and chal_rep.issuance_fraction is not None:
        gap = abs(base_rep.issuance_fraction - chal_rep.issuance_fraction)
        matched_ok = gap <= max_issuance_gap

    block_reason: str | None = None
    if not common_ids:
        block_reason = "empty common matured target intersection"
    elif is_exploratory:
        block_reason = "exploratory post hoc slices cannot support confirmatory comparison"
    elif not matched_ok:
        block_reason = f"issuance gap {gap} exceeds matched limit {max_issuance_gap}"
    elif not base_rep.ranking_eligible or not chal_rep.ranking_eligible:
        block_reason = (
            base_rep.ranking_block_reason
            or chal_rep.ranking_block_reason
            or "candidate ineligible for scalar ranking"
        )

    return MatchedCandidateComparison(
        baseline_id=clean_base,
        challenger_id=clean_chal,
        common_matured_count=len(common_ids),
        common_regime_counts=tuple(sorted(regime_counts.items())),
        baseline_issuance=base_rep.issuance_fraction,
        challenger_issuance=chal_rep.issuance_fraction,
        issuance_gap=gap,
        matched_issuance_ok=matched_ok,
        baseline_report=base_rep,
        challenger_report=chal_rep,
        comparison_allowed=block_reason is None,
        block_reason=block_reason,
    )
