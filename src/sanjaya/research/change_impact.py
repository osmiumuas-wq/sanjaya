"""Paired change-impact experiments and sealed replay registry (Chapter 31.4 / F70).

Implements capability 70 (ADR-070):
- Runs paired replay of an incumbent parser, model, prompt, dependency, or rule version
  against a challenger on the same sealed eligible cohort with a single joint reveal.
- Enforces the Chapter 31.4 anti-cherry-picking discipline: once a cohort is revealed,
  a modified candidate (different ``challenger_digest`` or re-submission) CANNOT run a
  confirmatory evaluation on that cohort and requires a fresh confirmatory cohort while
  retaining previously disclosed rows solely for exploration.
- Attributes output deltas to ``changed_component``, surfaces any unexplained differences on
  untouched rows, reports per-slice results, operating cost, timeout rate deltas, and
  rollback readiness, and retains all failed candidates permanently in the trial registry.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

ComponentKind = Literal["parser", "model", "prompt", "dependency", "rule"]
EvaluationMode = Literal["confirmatory", "exploratory_only"]

_VALID_COMPONENTS: frozenset[str] = frozenset({"parser", "model", "prompt", "dependency", "rule"})
_VALID_MODES: frozenset[str] = frozenset({"confirmatory", "exploratory_only"})
ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ChangeImpactError(ValueError):
    """Invalid experiment specification, post-disclosure cohort reuse, or replay mismatch."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ChangeImpactError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise ChangeImpactError(f"{name} cannot be negative")


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ChangeImpactError(f"{name} must be an integer >= {minimum}")


class ChangeImpactExperiment(_Record):
    """Pre-registered paired comparison specification with acceptance and rollback gates."""

    experiment_id: Ref
    cohort_id: Ref
    changed_component: ComponentKind
    incumbent_version: Ref
    challenger_version: Ref
    challenger_digest: Digest
    target_slice: Ref
    min_target_improvement: FiniteDecimal
    critical_non_inferiority_margin: NonNegativeDecimal
    max_cost_increase_inr: NonNegativeDecimal
    max_timeout_rate_increase: UnitDecimal
    rollback_plan_ref: Ref
    rollback_verified: StrictBool

    @model_validator(mode="after")
    def _distinct_versions(self) -> Self:
        if self.incumbent_version == self.challenger_version:
            raise ValueError("incumbent_version and challenger_version must differ")
        return self


class PairedReplayRow(_Record):
    """Single paired incumbent-vs-challenger replay row inside a sealed eligible cohort."""

    row_id: Ref
    slice_name: Ref
    incumbent_score: FiniteDecimal
    challenger_score: FiniteDecimal
    incumbent_critical_metric: FiniteDecimal
    challenger_critical_metric: FiniteDecimal
    incumbent_cost_inr: NonNegativeDecimal
    challenger_cost_inr: NonNegativeDecimal
    incumbent_timed_out: StrictBool
    challenger_timed_out: StrictBool
    component_touched: StrictBool


@dataclass(frozen=True)
class SliceImpactSummary:
    """Paired impact breakdown for one evaluation slice."""

    slice_name: str
    row_count: int
    mean_score_delta: Decimal
    mean_critical_delta: Decimal
    non_inferiority_passed: bool
    mean_cost_delta_inr: Decimal
    timeout_rate_delta: Decimal
    touched_diff_count: int
    unexplained_diff_count: int

    def __post_init__(self) -> None:
        if not self.slice_name.strip():
            raise ChangeImpactError("slice_name cannot be empty")
        _check_int(self.row_count, "row_count", minimum=1)
        _check_int(self.touched_diff_count, "touched_diff_count", minimum=0)
        _check_int(self.unexplained_diff_count, "unexplained_diff_count", minimum=0)
        if self.touched_diff_count + self.unexplained_diff_count > self.row_count:
            raise ChangeImpactError("diff counts cannot exceed row_count")
        for fn in (
            "mean_score_delta",
            "mean_critical_delta",
            "mean_cost_delta_inr",
            "timeout_rate_delta",
        ):
            _check_finite(getattr(self, fn), fn)


@dataclass(frozen=True)
class ChangeImpactReport:
    """Registered paired replay report recording acceptance, attribution, and gate verdicts."""

    experiment_id: str
    cohort_id: str
    changed_component: ComponentKind
    challenger_digest: str
    evaluation_mode: EvaluationMode
    admitted: bool
    target_improvement_passed: bool
    non_inferiority_passed: bool
    cost_gate_passed: bool
    timeout_gate_passed: bool
    no_unexplained_diffs: bool
    rollback_ready: bool
    mean_cost_delta_inr: Decimal
    timeout_rate_delta: Decimal
    attributed_diff_count: int
    unexplained_diff_row_ids: tuple[str, ...]
    slice_summaries: Mapping[str, SliceImpactSummary]
    rejection_reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.experiment_id.strip() or not self.cohort_id.strip():
            raise ChangeImpactError("experiment_id and cohort_id cannot be empty")
        if len(self.challenger_digest) != 64 or any(
            ch not in "0123456789abcdef" for ch in self.challenger_digest
        ):
            raise ChangeImpactError(
                "challenger_digest must be a 64-character lowercase hex SHA-256 digest"
            )
        for gate_name in (
            "admitted",
            "target_improvement_passed",
            "non_inferiority_passed",
            "cost_gate_passed",
            "timeout_gate_passed",
            "no_unexplained_diffs",
            "rollback_ready",
        ):
            if not isinstance(getattr(self, gate_name), bool):
                raise ChangeImpactError(f"{gate_name} must be bool")
        if self.changed_component not in _VALID_COMPONENTS:
            raise ChangeImpactError(f"invalid changed_component: {self.changed_component!r}")
        if self.evaluation_mode not in _VALID_MODES:
            raise ChangeImpactError(f"invalid evaluation_mode: {self.evaluation_mode!r}")
        _check_int(self.attributed_diff_count, "attributed_diff_count", minimum=0)
        _check_finite(self.mean_cost_delta_inr, "mean_cost_delta_inr")
        _check_finite(self.timeout_rate_delta, "timeout_rate_delta")

        frozen_slices = dict(self.slice_summaries)
        if not frozen_slices:
            raise ChangeImpactError("slice_summaries cannot be empty")
        for k, s in frozen_slices.items():
            if not isinstance(s, SliceImpactSummary) or k != s.slice_name:
                raise ChangeImpactError(f"slice_summaries key mismatch for {k!r}")
        object.__setattr__(self, "slice_summaries", MappingProxyType(frozen_slices))
        object.__setattr__(self, "unexplained_diff_row_ids", tuple(self.unexplained_diff_row_ids))
        object.__setattr__(self, "rejection_reasons", tuple(self.rejection_reasons))

        expected_admitted = (
            self.evaluation_mode == "confirmatory"
            and self.target_improvement_passed
            and self.non_inferiority_passed
            and self.cost_gate_passed
            and self.timeout_gate_passed
            and self.no_unexplained_diffs
            and self.rollback_ready
        )
        if self.admitted is not expected_admitted:
            raise ChangeImpactError("admitted flag contradicts component gates or evaluation_mode")
        if not self.admitted and not self.rejection_reasons:
            raise ChangeImpactError("rejected candidate must state rejection_reasons")


def _rows_digest(rows: Sequence[PairedReplayRow]) -> str:
    ordered = sorted(rows, key=lambda r: r.row_id)
    payload = [r.model_dump(mode="json") for r in ordered]
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


def _row_differs(row: PairedReplayRow) -> bool:
    return (
        row.challenger_score != row.incumbent_score
        or row.challenger_critical_metric != row.incumbent_critical_metric
        or row.challenger_timed_out != row.incumbent_timed_out
    )


class ChangeImpactRegistry:
    """Append-only paired replay registry enforcing one joint reveal per sealed cohort."""

    def __init__(self) -> None:
        self._revealed_cohorts: dict[str, tuple[str, str]] = {}
        self._trials: list[ChangeImpactReport] = []

    @property
    def trials(self) -> tuple[ChangeImpactReport, ...]:
        return tuple(self._trials)

    def evaluate_paired_replay(
        self,
        experiment: ChangeImpactExperiment,
        rows: Sequence[PairedReplayRow],
        *,
        allow_exploratory: bool = False,
    ) -> ChangeImpactReport:
        """Evaluate paired incumbent-vs-challenger rows with single-reveal cohort guard."""
        experiment = ChangeImpactExperiment.model_validate(experiment)
        if not rows:
            raise ChangeImpactError("paired replay rows cannot be empty")
        val_rows = [PairedReplayRow.model_validate(r) for r in rows]
        if len({r.row_id for r in val_rows}) != len(val_rows):
            raise ChangeImpactError("duplicate row_id in paired replay cohort")
        if any(e.experiment_id == experiment.experiment_id for e in self._trials):
            raise ChangeImpactError(f"duplicate experiment_id {experiment.experiment_id!r}")

        grouped: dict[str, list[PairedReplayRow]] = {}
        for r in val_rows:
            grouped.setdefault(r.slice_name, []).append(r)
        if experiment.target_slice not in grouped:
            raise ChangeImpactError(
                f"target_slice {experiment.target_slice!r} absent from replay cohort"
            )

        row_hash = _rows_digest(val_rows)
        if experiment.cohort_id in self._revealed_cohorts:
            if not allow_exploratory:
                raise ChangeImpactError(
                    f"cohort {experiment.cohort_id!r} was already disclosed; modified candidates "
                    "require a fresh confirmatory cohort (or allow_exploratory=True)"
                )
            eval_mode: EvaluationMode = "exploratory_only"
        else:
            eval_mode = "confirmatory"
            self._revealed_cohorts[experiment.cohort_id] = (experiment.challenger_digest, row_hash)

        slice_summaries: dict[str, SliceImpactSummary] = {}
        unexplained_ids: list[str] = []
        attributed_count = 0

        with localcontext(_CTX):
            for slice_name in sorted(grouped):
                s_rows = grouped[slice_name]
                n_s = Decimal(len(s_rows))
                score_d = sum((r.challenger_score - r.incumbent_score for r in s_rows), ZERO) / n_s
                crit_d = (
                    sum(
                        (
                            r.challenger_critical_metric - r.incumbent_critical_metric
                            for r in s_rows
                        ),
                        ZERO,
                    )
                    / n_s
                )
                cost_d = (
                    sum((r.challenger_cost_inr - r.incumbent_cost_inr for r in s_rows), ZERO) / n_s
                )
                to_inc = sum(1 for r in s_rows if r.incumbent_timed_out)
                to_chal = sum(1 for r in s_rows if r.challenger_timed_out)
                to_d = (Decimal(to_chal) - Decimal(to_inc)) / n_s
                ni_ok = crit_d >= -experiment.critical_non_inferiority_margin

                touched_diffs = 0
                unexpl_diffs = 0
                for r in s_rows:
                    if _row_differs(r):
                        if r.component_touched:
                            touched_diffs += 1
                            attributed_count += 1
                        else:
                            unexpl_diffs += 1
                            unexplained_ids.append(r.row_id)

                slice_summaries[slice_name] = SliceImpactSummary(
                    slice_name=slice_name,
                    row_count=len(s_rows),
                    mean_score_delta=score_d,
                    mean_critical_delta=crit_d,
                    non_inferiority_passed=ni_ok,
                    mean_cost_delta_inr=cost_d,
                    timeout_rate_delta=to_d,
                    touched_diff_count=touched_diffs,
                    unexplained_diff_count=unexpl_diffs,
                )

            n_all = Decimal(len(val_rows))
            overall_cost_delta = (
                sum((r.challenger_cost_inr - r.incumbent_cost_inr for r in val_rows), ZERO) / n_all
            )
            overall_to_inc = sum(1 for r in val_rows if r.incumbent_timed_out)
            overall_to_chal = sum(1 for r in val_rows if r.challenger_timed_out)
            overall_to_delta = (Decimal(overall_to_chal) - Decimal(overall_to_inc)) / n_all

            target_sum = slice_summaries[experiment.target_slice]
            target_ok = target_sum.mean_score_delta >= experiment.min_target_improvement
            ni_all_ok = all(s.non_inferiority_passed for s in slice_summaries.values())
            cost_ok = overall_cost_delta <= experiment.max_cost_increase_inr
            to_ok = overall_to_delta <= experiment.max_timeout_rate_increase
            no_unexplained = len(unexplained_ids) == 0
            rollback_ok = experiment.rollback_verified

        reasons: list[str] = []
        if eval_mode != "confirmatory":
            reasons.append("exploratory_only_after_cohort_disclosure")
        if not target_ok:
            reasons.append("target_improvement_below_minimum")
        if not ni_all_ok:
            failing_slices = [
                k for k, s in sorted(slice_summaries.items()) if not s.non_inferiority_passed
            ]
            reasons.append("non_inferiority_failed:" + ",".join(failing_slices))
        if not cost_ok:
            reasons.append("operating_cost_increase_exceeded")
        if not to_ok:
            reasons.append("timeout_rate_increase_exceeded")
        if not no_unexplained:
            reasons.append("unexplained_output_differences")
        if not rollback_ok:
            reasons.append("rollback_not_verified")

        admitted = not reasons
        report = ChangeImpactReport(
            experiment_id=experiment.experiment_id,
            cohort_id=experiment.cohort_id,
            changed_component=experiment.changed_component,
            challenger_digest=experiment.challenger_digest,
            evaluation_mode=eval_mode,
            admitted=admitted,
            target_improvement_passed=target_ok,
            non_inferiority_passed=ni_all_ok,
            cost_gate_passed=cost_ok,
            timeout_gate_passed=to_ok,
            no_unexplained_diffs=no_unexplained,
            rollback_ready=rollback_ok,
            mean_cost_delta_inr=overall_cost_delta,
            timeout_rate_delta=overall_to_delta,
            attributed_diff_count=attributed_count,
            unexplained_diff_row_ids=tuple(sorted(unexplained_ids)),
            slice_summaries=slice_summaries,
            rejection_reasons=tuple(reasons),
        )
        # Retain BOTH passing and failed candidates permanently in the trial registry.
        self._trials.append(report)
        return report
