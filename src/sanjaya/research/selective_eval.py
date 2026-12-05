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

from sanjaya.research.interval_scoring import POS_INF, ZERO, IntervalSetKind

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
        raise ValueError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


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
                if self.score_status == "finite":
                    if self.loss is None or not self.loss.is_finite():
                        raise ValueError("finite score_status requires finite loss")
                elif self.score_status == "infinite":
                    if self.loss != POS_INF:
                        raise ValueError("infinite score_status requires loss=+Infinity")
                elif self.score_status == "undefined":
                    if self.loss is not None:
                        raise ValueError("undefined score_status requires loss=None")
                else:
                    raise ValueError(
                        "resolved valid_issued opportunity cannot have score_status='absent'"
                    )
            else:
                if self.contained is not None or self.loss is not None:
                    raise ValueError(
                        "non-resolved opportunity cannot supply contained or scalar loss"
                    )
        else:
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


@dataclass(frozen=True)
class SelectiveEvaluationReport:
    """Complete Q03 report covering overall denominators and every declared slice."""

    candidate_id: str
    overall: SliceSelectiveReport
    by_regime: tuple[SliceSelectiveReport, ...]
    by_horizon: tuple[SliceSelectiveReport, ...]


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
    for rec in records:
        if rec.opportunity_id in seen_ids:
            raise SelectiveEvalError(f"duplicate opportunity_id: {rec.opportunity_id}")
        seen_ids.add(rec.opportunity_id)

    overall = _summarise_slice("overall", records)
    regimes = sorted({r.regime for r in records})
    horizons = sorted({r.horizon for r in records})
    by_regime = tuple(
        _summarise_slice(
            regime,
            [r for r in records if r.regime == regime],
            is_exploratory=any(r.is_exploratory_slice for r in records if r.regime == regime),
        )
        for regime in regimes
    )
    by_horizon = tuple(
        _summarise_slice(
            horizon,
            [r for r in records if r.horizon == horizon],
            is_exploratory=any(r.is_exploratory_slice for r in records if r.horizon == horizon),
        )
        for horizon in horizons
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


def compare_selective_candidates(
    baseline_id: str,
    baseline_records: Sequence[OpportunityRecord],
    challenger_id: str,
    challenger_records: Sequence[OpportunityRecord],
    *,
    max_issuance_gap: Decimal = Decimal("0.05"),
) -> MatchedCandidateComparison:
    """Compare two selective candidates on their common matured eligible target intersection."""
    if not max_issuance_gap.is_finite() or max_issuance_gap < ZERO:
        raise SelectiveEvalError("max_issuance_gap must be finite and non-negative")

    base_map = {r.opportunity_id: r for r in baseline_records}
    chal_map = {r.opportunity_id: r for r in challenger_records}
    if len(base_map) != len(baseline_records) or len(chal_map) != len(challenger_records):
        raise SelectiveEvalError("duplicate opportunity_id in candidate records")

    common_ids = sorted(
        oid
        for oid in (set(base_map) & set(chal_map))
        if base_map[oid].outcome_status == "resolved" and chal_map[oid].outcome_status == "resolved"
    )
    common_base = [base_map[oid] for oid in common_ids]
    common_chal = [chal_map[oid] for oid in common_ids]

    regime_counts: dict[str, int] = {}
    for rec in common_base:
        regime_counts[rec.regime] = regime_counts.get(rec.regime, 0) + 1

    base_rep = _summarise_slice(f"{baseline_id}:common", common_base)
    chal_rep = _summarise_slice(f"{challenger_id}:common", common_chal)

    gap: Decimal | None = None
    matched_ok = False
    if base_rep.issuance_fraction is not None and chal_rep.issuance_fraction is not None:
        gap = abs(base_rep.issuance_fraction - chal_rep.issuance_fraction)
        matched_ok = gap <= max_issuance_gap

    block_reason: str | None = None
    if not common_ids:
        block_reason = "empty common matured target intersection"
    elif not matched_ok:
        block_reason = f"issuance gap {gap} exceeds matched limit {max_issuance_gap}"
    elif not base_rep.ranking_eligible or not chal_rep.ranking_eligible:
        block_reason = (
            base_rep.ranking_block_reason
            or chal_rep.ranking_block_reason
            or "candidate ineligible for scalar ranking"
        )

    return MatchedCandidateComparison(
        baseline_id=_clean_text("baseline_id", baseline_id),
        challenger_id=_clean_text("challenger_id", challenger_id),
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
