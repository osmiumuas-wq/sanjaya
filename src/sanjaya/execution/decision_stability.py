"""Decision stability analysis across predeclared uncertainty sets (Chapter 31.3 / F65).

Implements capability 65 (ADR-070):
- Maps how a permitted paper decision changes across a predeclared uncertainty set spanning
  data revisions, transaction costs, valuation inputs, and portfolio constraints.
- Records decision regions, exact boundary distances via 1D bisection, and the specific
  input responsible for each decision switch.
- Transitions unstable conclusions into a deterministic mandate-governed ``defer`` state
  and compares stability versus missed opportunities against the fixed baseline.
- Surfaces solver ``infeasible``, ``timeout``, and ``inaccurate`` statuses explicitly and
  runs independent constraint verification on every accepted solution.
- Strictly read-only paper-decision analysis: contains no order placement or execution path.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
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
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

UncertaintyCategory = Literal[
    "data_revision",
    "cost",
    "valuation_input",
    "portfolio_constraint",
]
PaperDecision = Literal["paper_buy", "paper_hold", "paper_trim", "paper_exit", "defer"]
SolverStatus = Literal["optimal", "infeasible", "timeout", "inaccurate"]

ZERO = Decimal("0")
ONE = Decimal("1")
TWO = Decimal("2")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class DecisionStabilityError(ValueError):
    """Invalid stability contract, solver record, or report invariant violation."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DecisionStabilityError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise DecisionStabilityError(f"{name} cannot be negative")


class UncertaintyAxis(_Record):
    """One uncertain input axis in the predeclared decision-stability set."""

    input_name: Ref
    category: UncertaintyCategory
    baseline: FiniteDecimal
    min_value: FiniteDecimal
    max_value: FiniteDecimal
    scale: PositiveDecimal = ONE

    @model_validator(mode="after")
    def _validate_axis(self) -> Self:
        if not (self.min_value <= self.baseline <= self.max_value):
            raise ValueError("must satisfy min_value <= baseline <= max_value")
        if self.min_value == self.max_value:
            raise ValueError("axis must have non-zero width (min_value < max_value)")
        return self


class SolverDecisionResult(_Record):
    """Explicit solver output carrying status, permitted paper decision, and proposed weight."""

    solver_status: SolverStatus
    decision: PaperDecision | None = None
    proposed_weight: UnitDecimal | None = None
    detail: Ref = "solver completed"

    @model_validator(mode="after")
    def _validate_solver_result(self) -> Self:
        if self.solver_status == "optimal":
            if self.decision is None:
                raise ValueError("optimal solver_status requires a permitted paper decision")
        elif self.decision is not None:
            raise ValueError(
                f"non-optimal solver_status={self.solver_status!r} cannot emit an accepted decision"
            )
        return self


class DecisionStabilityContract(_Record):
    """Mandate-governed contract defining the uncertainty set and defer thresholds."""

    analysis_id: Ref
    mandate_ref: Ref
    axes: tuple[UncertaintyAxis, ...] = Field(min_length=1)
    min_boundary_distance: PositiveDecimal = Decimal("0.05")
    min_stability_fraction: UnitDecimal = Decimal("0.85")
    grid_points_per_axis: Annotated[StrictInt, Field(ge=3, le=101)] = 11
    max_evaluations: Annotated[StrictInt, Field(ge=10, le=100_000)] = 20_000
    defer_on_instability: StrictBool = True
    random_seed: Annotated[StrictInt, Field(ge=0, le=2**31 - 1)] = 20261206

    @model_validator(mode="after")
    def _unique_axes(self) -> Self:
        if len({a.input_name for a in self.axes}) != len(self.axes):
            raise ValueError("axis input_name values must be unique")
        return self


@dataclass(frozen=True)
class DecisionSwitchRecord:
    """One recorded decision boundary switch attributed to a specific uncertain input."""

    responsible_input: str
    from_decision: PaperDecision
    to_decision: PaperDecision
    boundary_distance: Decimal
    switch_value: Decimal

    def __post_init__(self) -> None:
        if not self.responsible_input.strip():
            raise DecisionStabilityError("responsible_input cannot be empty")
        if self.from_decision == self.to_decision:
            raise DecisionStabilityError("switch must change decision")
        _check_finite(self.boundary_distance, "boundary_distance", non_negative=True)
        _check_finite(self.switch_value, "switch_value")


@dataclass(frozen=True)
class DecisionStabilityReport:
    """Complete decision-stability map, boundary distances, and governed defer verdict."""

    analysis_id: str
    mandate_ref: str
    baseline_solver_status: SolverStatus
    baseline_decision: PaperDecision | None
    baseline_constraint_verified: bool
    final_governed_decision: PaperDecision
    is_stable: bool
    deferred_due_to_instability: bool
    missed_baseline_opportunity: bool
    evaluations_used: int
    accepted_evaluations: int
    constraint_violation_count: int
    solver_failure_counts: Mapping[SolverStatus, int]
    decision_regions: Mapping[PaperDecision, int]
    stability_fraction: Decimal | None
    nearest_boundary_distance: Decimal | None
    switches: tuple[DecisionSwitchRecord, ...]
    detail: str

    def __post_init__(self) -> None:
        if not self.analysis_id.strip() or not self.mandate_ref.strip() or not self.detail.strip():
            raise DecisionStabilityError("analysis_id, mandate_ref, and detail cannot be empty")
        object.__setattr__(
            self,
            "solver_failure_counts",
            MappingProxyType(dict(self.solver_failure_counts)),
        )
        object.__setattr__(
            self,
            "decision_regions",
            MappingProxyType(dict(self.decision_regions)),
        )
        if self.stability_fraction is not None:
            _check_finite(self.stability_fraction, "stability_fraction", non_negative=True)
            if self.stability_fraction > ONE:
                raise DecisionStabilityError("stability_fraction cannot exceed 1")
        if self.nearest_boundary_distance is not None:
            _check_finite(
                self.nearest_boundary_distance, "nearest_boundary_distance", non_negative=True
            )
        if self.deferred_due_to_instability and self.final_governed_decision != "defer":
            raise DecisionStabilityError(
                "deferred_due_to_instability requires final_governed_decision == 'defer'"
            )


def evaluate_decision_stability(
    contract: DecisionStabilityContract,
    solver_fn: Callable[[Mapping[str, Decimal]], SolverDecisionResult],
    constraint_verifier_fn: Callable[[Mapping[str, Decimal], SolverDecisionResult], bool],
) -> DecisionStabilityReport:
    """Map decision regions, attribute boundary switches, and enforce mandate defer rules."""
    contract = DecisionStabilityContract.model_validate(contract)
    axes = contract.axes
    baseline_pt = {a.input_name: a.baseline for a in axes}

    evals_used = 0
    accepted_evals = 0
    constraint_violations = 0
    solver_failures: dict[SolverStatus, int] = {
        "infeasible": 0,
        "timeout": 0,
        "inaccurate": 0,
    }
    regions: dict[PaperDecision, int] = {}

    def _run_point(pt: Mapping[str, Decimal]) -> tuple[SolverDecisionResult, bool]:
        nonlocal evals_used, accepted_evals, constraint_violations
        evals_used += 1
        res = SolverDecisionResult.model_validate(solver_fn(pt))
        if res.solver_status != "optimal":
            solver_failures[res.solver_status] += 1
            return res, False
        verified = bool(constraint_verifier_fn(pt, res))
        if not verified:
            constraint_violations += 1
            return res, False
        if res.decision is None:
            raise DecisionStabilityError("optimal solver result missing decision")
        accepted_evals += 1
        regions[res.decision] = regions.get(res.decision, 0) + 1
        return res, True

    # 1. Baseline evaluation with independent constraint verification.
    base_res, base_ok = _run_point(baseline_pt)
    if not base_ok or base_res.decision is None:
        reason = (
            f"baseline solver status={base_res.solver_status}"
            if base_res.solver_status != "optimal"
            else "baseline failed independent constraint verification"
        )
        return DecisionStabilityReport(
            analysis_id=contract.analysis_id,
            mandate_ref=contract.mandate_ref,
            baseline_solver_status=base_res.solver_status,
            baseline_decision=None,
            baseline_constraint_verified=False,
            final_governed_decision="defer",
            is_stable=False,
            deferred_due_to_instability=True,
            missed_baseline_opportunity=False,
            evaluations_used=evals_used,
            accepted_evaluations=accepted_evals,
            constraint_violation_count=constraint_violations,
            solver_failure_counts=solver_failures,
            decision_regions=regions,
            stability_fraction=None,
            nearest_boundary_distance=None,
            switches=(),
            detail=f"deferred: {reason}",
        )

    baseline_decision = base_res.decision

    # 2. 1D axis sweeps + bisection to find exact boundary distance and responsible input.
    switches: list[DecisionSwitchRecord] = []
    with localcontext(_CTX):
        for axis in axes:
            step = (axis.max_value - axis.min_value) / Decimal(contract.grid_points_per_axis - 1)
            axis_vals = [
                axis.min_value + step * Decimal(i) for i in range(contract.grid_points_per_axis)
            ]
            # Check left of baseline (descending) and right of baseline (ascending) separately.
            left_vals = sorted((v for v in axis_vals if v < axis.baseline), reverse=True)
            right_vals = sorted(v for v in axis_vals if v > axis.baseline)

            for branch in (left_vals, right_vals):
                prev_val = axis.baseline
                for val in branch:
                    if evals_used >= contract.max_evaluations:
                        break
                    pt = dict(baseline_pt)
                    pt[axis.input_name] = val
                    res, ok = _run_point(pt)
                    if ok and res.decision is not None and res.decision != baseline_decision:
                        # Bisect between prev_val (baseline_decision) and val (switched).
                        lo_v = prev_val
                        hi_v = val
                        switch_dec = res.decision
                        for _ in range(18):
                            if evals_used >= contract.max_evaluations:
                                break
                            mid_v = (lo_v + hi_v) / TWO
                            mid_pt = dict(baseline_pt)
                            mid_pt[axis.input_name] = mid_v
                            m_res, m_ok = _run_point(mid_pt)
                            if m_ok and m_res.decision is not None:
                                if m_res.decision != baseline_decision:
                                    hi_v = mid_v
                                    switch_dec = m_res.decision
                                else:
                                    lo_v = mid_v
                            else:
                                break
                        dist = abs(hi_v - axis.baseline) / axis.scale
                        switches.append(
                            DecisionSwitchRecord(
                                responsible_input=axis.input_name,
                                from_decision=baseline_decision,
                                to_decision=switch_dec,
                                boundary_distance=dist,
                                switch_value=hi_v,
                            )
                        )
                        break
                    if ok and res.decision == baseline_decision:
                        prev_val = val

        # 3. Joint grid / seeded sweep across full uncertainty set for stability fraction.
        total_grid = contract.grid_points_per_axis ** len(axes)
        remaining = contract.max_evaluations - evals_used
        if remaining > 0:
            if total_grid <= remaining:
                grid_axes = []
                for a in axes:
                    st = (a.max_value - a.min_value) / Decimal(contract.grid_points_per_axis - 1)
                    grid_axes.append(
                        [
                            a.min_value + st * Decimal(i)
                            for i in range(contract.grid_points_per_axis)
                        ]
                    )
                for combo in itertools.product(*grid_axes):
                    if evals_used >= contract.max_evaluations:
                        break
                    pt = {a.input_name: val for a, val in zip(axes, combo, strict=True)}
                    _run_point(pt)
            else:
                rng = random.Random(contract.random_seed)  # noqa: S311
                while evals_used < contract.max_evaluations:
                    pt = {
                        a.input_name: a.min_value
                        + (a.max_value - a.min_value) * Decimal(str(rng.random()))
                        for a in axes
                    }
                    _run_point(pt)

        switches.sort(key=lambda s: (s.boundary_distance, s.responsible_input))
        nearest_dist = switches[0].boundary_distance if switches else None
        same_count = regions.get(baseline_decision, 0)
        stability_frac = (
            Decimal(same_count) / Decimal(accepted_evals) if accepted_evals > 0 else ZERO
        )

    no_failures = constraint_violations == 0 and sum(solver_failures.values()) == 0
    boundary_ok = nearest_dist is None or nearest_dist >= contract.min_boundary_distance
    is_stable = no_failures and stability_frac >= contract.min_stability_fraction and boundary_ok
    deferred = not is_stable and contract.defer_on_instability
    final_decision: PaperDecision = "defer" if deferred else baseline_decision
    missed_opp = deferred and baseline_decision == "paper_buy"

    detail = (
        f"stable ({stability_frac:.4f} agreement across {accepted_evals} verified evaluations)"
        if is_stable
        else (
            f"unstable (stability={stability_frac:.4f}, nearest_boundary={nearest_dist}, "
            f"solver_failures={sum(solver_failures.values())}, "
            f"constraint_violations={constraint_violations}); "
            + ("entered mandate defer state" if deferred else "retained baseline decision")
        )
    )

    return DecisionStabilityReport(
        analysis_id=contract.analysis_id,
        mandate_ref=contract.mandate_ref,
        baseline_solver_status=base_res.solver_status,
        baseline_decision=baseline_decision,
        baseline_constraint_verified=True,
        final_governed_decision=final_decision,
        is_stable=is_stable,
        deferred_due_to_instability=deferred,
        missed_baseline_opportunity=missed_opp,
        evaluations_used=evals_used,
        accepted_evaluations=accepted_evals,
        constraint_violation_count=constraint_violations,
        solver_failure_counts=solver_failures,
        decision_regions=regions,
        stability_fraction=stability_frac,
        nearest_boundary_distance=nearest_dist,
        switches=tuple(switches),
        detail=detail,
    )
