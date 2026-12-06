"""Decision stability analysis across predeclared uncertainty sets (Chapter 31.3 / F65).

Implements capability 65 (ADR-070):
- Maps how a permitted paper decision changes across a predeclared uncertainty set spanning
  data revisions, transaction costs, valuation inputs, and portfolio constraints.
- Records unbiased joint-sweep decision regions, exact boundary distances via 1D and
  multi-factor ray bisection, and the specific input responsible for each decision switch.
- Transitions unstable or budget-truncated conclusions into a deterministic mandate-governed
  ``defer`` state and compares stability versus missed opportunities against the baseline.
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

_PAPER_DECISIONS: frozenset[str] = frozenset(
    {"paper_buy", "paper_hold", "paper_trim", "paper_exit", "defer"}
)
_SOLVER_STATUSES: frozenset[str] = frozenset({"optimal", "infeasible", "timeout", "inaccurate"})
_FAILURE_STATUSES: frozenset[str] = frozenset({"infeasible", "timeout", "inaccurate"})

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


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise DecisionStabilityError(f"{name} must be an integer >= {minimum}")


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
        elif self.decision is not None or self.proposed_weight is not None:
            raise ValueError(
                f"non-optimal solver_status={self.solver_status!r} cannot emit a decision "
                "or proposed_weight"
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
        if self.from_decision not in _PAPER_DECISIONS or self.to_decision not in _PAPER_DECISIONS:
            raise DecisionStabilityError("decisions must be permitted paper decisions")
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
        if self.baseline_solver_status not in _SOLVER_STATUSES:
            raise DecisionStabilityError(
                f"invalid baseline_solver_status: {self.baseline_solver_status!r}"
            )
        if self.final_governed_decision not in _PAPER_DECISIONS:
            raise DecisionStabilityError(
                f"invalid final_governed_decision: {self.final_governed_decision!r}"
            )
        if self.baseline_decision is not None and self.baseline_decision not in _PAPER_DECISIONS:
            raise DecisionStabilityError(f"invalid baseline_decision: {self.baseline_decision!r}")
        for flag_name in (
            "baseline_constraint_verified",
            "is_stable",
            "deferred_due_to_instability",
            "missed_baseline_opportunity",
        ):
            if not isinstance(getattr(self, flag_name), bool):
                raise DecisionStabilityError(f"{flag_name} must be bool")

        _check_int(self.evaluations_used, "evaluations_used", minimum=1)
        _check_int(self.accepted_evaluations, "accepted_evaluations", minimum=0)
        _check_int(self.constraint_violation_count, "constraint_violation_count", minimum=0)

        frozen_failures: dict[SolverStatus, int] = dict(self.solver_failure_counts)
        for k, v in frozen_failures.items():
            if k not in _FAILURE_STATUSES:
                raise DecisionStabilityError(f"invalid solver_failure_counts key: {k!r}")
            _check_int(v, f"solver_failure_counts[{k!r}]", minimum=0)
        object.__setattr__(self, "solver_failure_counts", MappingProxyType(frozen_failures))

        frozen_regions: dict[PaperDecision, int] = dict(self.decision_regions)
        for k, v in frozen_regions.items():
            if k not in _PAPER_DECISIONS:
                raise DecisionStabilityError(f"invalid decision_regions key: {k!r}")
            _check_int(v, f"decision_regions[{k!r}]", minimum=0)
        object.__setattr__(self, "decision_regions", MappingProxyType(frozen_regions))

        total_failures = sum(frozen_failures.values())
        if (
            self.accepted_evaluations + self.constraint_violation_count + total_failures
            != self.evaluations_used
        ):
            raise DecisionStabilityError(
                "accepted_evaluations + constraint_violation_count + solver_failures "
                "must equal evaluations_used"
            )
        if sum(frozen_regions.values()) > self.accepted_evaluations:
            raise DecisionStabilityError(
                "decision_regions counts cannot exceed accepted_evaluations"
            )

        switches_t = tuple(self.switches)
        for sw in switches_t:
            if not isinstance(sw, DecisionSwitchRecord):
                raise DecisionStabilityError("switches entries must be DecisionSwitchRecord")
        object.__setattr__(self, "switches", switches_t)

        if self.stability_fraction is not None:
            _check_finite(self.stability_fraction, "stability_fraction", non_negative=True)
            if self.stability_fraction > ONE:
                raise DecisionStabilityError("stability_fraction cannot exceed 1")
        if self.nearest_boundary_distance is not None:
            _check_finite(
                self.nearest_boundary_distance, "nearest_boundary_distance", non_negative=True
            )

        if (len(switches_t) == 0) != (self.nearest_boundary_distance is None):
            raise DecisionStabilityError(
                "nearest_boundary_distance must be None iff switches is empty"
            )
        if switches_t and self.nearest_boundary_distance != min(
            s.boundary_distance for s in switches_t
        ):
            raise DecisionStabilityError(
                "nearest_boundary_distance must equal minimum switch boundary_distance"
            )

        if self.baseline_constraint_verified:
            if self.baseline_solver_status != "optimal" or self.baseline_decision is None:
                raise DecisionStabilityError(
                    "verified baseline requires optimal solver_status and non-None decision"
                )
        else:
            if (
                self.baseline_decision is not None
                or self.stability_fraction is not None
                or self.is_stable
                or switches_t
            ):
                raise DecisionStabilityError(
                    "unverified baseline cannot carry decision, stability, or switches"
                )

        if self.is_stable and (
            self.deferred_due_to_instability
            or self.constraint_violation_count > 0
            or total_failures > 0
        ):
            raise DecisionStabilityError(
                "is_stable cannot be True with defer, constraint violations, or solver failures"
            )
        if self.deferred_due_to_instability and self.final_governed_decision != "defer":
            raise DecisionStabilityError(
                "deferred_due_to_instability requires final_governed_decision == 'defer'"
            )
        if self.missed_baseline_opportunity and not (
            self.deferred_due_to_instability and self.baseline_decision == "paper_buy"
        ):
            raise DecisionStabilityError(
                "missed_baseline_opportunity requires deferred paper_buy baseline"
            )


def _pinned_axis_vals(axis: UncertaintyAxis, n_points: int) -> list[Decimal]:
    steps = n_points - 1
    step = (axis.max_value - axis.min_value) / Decimal(steps)
    vals: list[Decimal] = []
    for i in range(steps + 1):
        if i == 0:
            vals.append(axis.min_value)
        elif i == steps:
            vals.append(axis.max_value)
        else:
            raw = axis.min_value + step * Decimal(i)
            vals.append(max(axis.min_value, min(axis.max_value, raw)))
    return vals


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

    def _run_point(
        pt: Mapping[str, Decimal], *, record_region: bool
    ) -> tuple[SolverDecisionResult, bool]:
        nonlocal evals_used, accepted_evals, constraint_violations
        evals_used += 1
        frozen_pt = MappingProxyType(dict(pt))
        res = SolverDecisionResult.model_validate(solver_fn(frozen_pt))
        if res.solver_status != "optimal":
            solver_failures[res.solver_status] += 1
            return res, False
        verified = bool(constraint_verifier_fn(frozen_pt, res))
        if not verified:
            constraint_violations += 1
            return res, False
        if res.decision is None:
            raise DecisionStabilityError("optimal solver result missing decision")
        accepted_evals += 1
        if record_region:
            regions[res.decision] = regions.get(res.decision, 0) + 1
        return res, True

    with localcontext(_CTX):
        # 1. Baseline evaluation with independent constraint verification inside _CTX.
        base_res, base_ok = _run_point(baseline_pt, record_region=False)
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

        # 2. 1D axis sweeps + bisection (does NOT bias joint region counts).
        switches: list[DecisionSwitchRecord] = []
        all_axes_swept = True
        for axis in axes:
            if evals_used >= contract.max_evaluations:
                all_axes_swept = False
                break
            axis_vals = _pinned_axis_vals(axis, contract.grid_points_per_axis)
            left_vals = sorted((v for v in axis_vals if v < axis.baseline), reverse=True)
            right_vals = sorted(v for v in axis_vals if v > axis.baseline)

            for branch in (left_vals, right_vals):
                prev_val = axis.baseline
                for val in branch:
                    if evals_used >= contract.max_evaluations:
                        all_axes_swept = False
                        break
                    pt = dict(baseline_pt)
                    pt[axis.input_name] = val
                    res, ok = _run_point(pt, record_region=False)
                    if ok and res.decision is not None and res.decision != baseline_decision:
                        lo_v = prev_val
                        hi_v = val
                        switch_dec = res.decision
                        for _ in range(18):
                            if evals_used >= contract.max_evaluations:
                                break
                            mid_v = (lo_v + hi_v) / TWO
                            mid_pt = dict(baseline_pt)
                            mid_pt[axis.input_name] = mid_v
                            m_res, m_ok = _run_point(mid_pt, record_region=False)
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

        # 3. Unbiased joint sweep across the full uncertainty set (populates decision_regions
        #    and also captures multi-factor/diagonal switches missed by 1D sweeps).
        total_grid = contract.grid_points_per_axis ** len(axes)
        remaining = contract.max_evaluations - evals_used
        joint_points_evaluated = 0
        closest_joint_switch: tuple[Decimal, dict[str, Decimal], PaperDecision] | None = None

        def _check_joint_point(pt: dict[str, Decimal]) -> None:
            nonlocal joint_points_evaluated, closest_joint_switch
            res, ok = _run_point(pt, record_region=True)
            joint_points_evaluated += 1
            if ok and res.decision is not None and res.decision != baseline_decision:
                sq = sum(
                    (((pt[a.input_name] - a.baseline) / a.scale) ** 2 for a in axes),
                    ZERO,
                )
                d = sq.sqrt() if sq > ZERO else ZERO
                if closest_joint_switch is None or d < closest_joint_switch[0]:
                    closest_joint_switch = (d, dict(pt), res.decision)

        if remaining > 0:
            if total_grid <= remaining:
                grid_axes = [_pinned_axis_vals(a, contract.grid_points_per_axis) for a in axes]
                for combo in itertools.product(*grid_axes):
                    if evals_used >= contract.max_evaluations:
                        break
                    pt = {a.input_name: val for a, val in zip(axes, combo, strict=True)}
                    _check_joint_point(pt)
            else:
                rng = random.Random(contract.random_seed)  # noqa: S311
                while evals_used < contract.max_evaluations:
                    pt = {
                        a.input_name: a.min_value
                        + (a.max_value - a.min_value) * Decimal(str(rng.random()))
                        for a in axes
                    }
                    _check_joint_point(pt)

        # Record any multi-factor/diagonal switch discovered in Step 3 (with ray bisection).
        if closest_joint_switch is not None:
            _j_dist, j_pt, j_dec = closest_joint_switch
            # Ray-bisect from baseline to j_pt if budget allows, without polluting region counts.
            lo_t = ZERO
            hi_t = ONE
            cur_pt = j_pt
            cur_dec = j_dec
            for _ in range(14):
                if evals_used >= contract.max_evaluations:
                    break
                mid_t = (lo_t + hi_t) / TWO
                mid_pt = {
                    a.input_name: a.baseline + mid_t * (j_pt[a.input_name] - a.baseline)
                    for a in axes
                }
                m_res, m_ok = _run_point(mid_pt, record_region=False)
                if m_ok and m_res.decision is not None:
                    if m_res.decision != baseline_decision:
                        hi_t = mid_t
                        cur_pt = mid_pt
                        cur_dec = m_res.decision
                    else:
                        lo_t = mid_t
                else:
                    break
            sq_ref = sum(
                (((cur_pt[a.input_name] - a.baseline) / a.scale) ** 2 for a in axes),
                ZERO,
            )
            refined_dist = sq_ref.sqrt() if sq_ref > ZERO else ZERO
            dominant_axis = max(
                axes,
                key=lambda a: (abs(cur_pt[a.input_name] - a.baseline) / a.scale, a.input_name),
            )
            # Only append if it is strictly closer than existing 1D switches or no 1D switch found.
            existing_min = min((s.boundary_distance for s in switches), default=None)
            if existing_min is None or refined_dist < existing_min:
                switches.append(
                    DecisionSwitchRecord(
                        responsible_input=dominant_axis.input_name,
                        from_decision=baseline_decision,
                        to_decision=cur_dec,
                        boundary_distance=refined_dist,
                        switch_value=cur_pt[dominant_axis.input_name],
                    )
                )

        switches.sort(key=lambda s: (s.boundary_distance, s.responsible_input))
        nearest_dist = switches[0].boundary_distance if switches else None
        region_total = sum(regions.values())
        same_count = regions.get(baseline_decision, 0)
        stability_frac: Decimal | None = (
            Decimal(same_count) / Decimal(region_total) if region_total > 0 else None
        )

        no_failures = constraint_violations == 0 and sum(solver_failures.values()) == 0
        coverage_complete = all_axes_swept and joint_points_evaluated > 0
        boundary_ok = nearest_dist is None or nearest_dist >= contract.min_boundary_distance
        is_stable = (
            coverage_complete
            and no_failures
            and stability_frac is not None
            and stability_frac >= contract.min_stability_fraction
            and boundary_ok
        )
        deferred = not is_stable and contract.defer_on_instability
        final_decision: PaperDecision = "defer" if deferred else baseline_decision
        missed_opp = deferred and baseline_decision == "paper_buy"

        if is_stable and stability_frac is not None:
            detail = f"stable ({stability_frac:.4f} agreement across {region_total} joint points)"
        elif not coverage_complete:
            detail = (
                f"budget exhausted before full uncertainty sweep "
                f"(all_axes_swept={all_axes_swept}, joint_points={joint_points_evaluated}); "
                + ("entered mandate defer state" if deferred else "retained baseline decision")
            )
        else:
            stab_str = f"{stability_frac:.4f}" if stability_frac is not None else "None"
            detail = (
                f"unstable (stability={stab_str}, nearest_boundary={nearest_dist}, "
                f"solver_failures={sum(solver_failures.values())}, "
                f"constraint_violations={constraint_violations}); "
                + ("entered mandate defer state" if deferred else "retained baseline decision")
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
