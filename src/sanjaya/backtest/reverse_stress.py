"""Reverse stress search over bounded business shocks (Chapter 31.3 / F64).

Implements capability 64 (ADR-070):
- Searches within explicitly bounded shocks across demand, margins, funding availability,
  supplier continuity, and valuation assumptions to find the closest combination of
  business changes that breaches a signed mandate limit.
- Freezes the distance metric (weighted L2, L1, or L-infinity), factor bounds, scenario
  constraints, assumptions, and tolerance before searching.
- Recovers the minimum-distance failure boundary via deterministic endpoint-pinned grid
  exploration, ray bisection, and coordinate + pairwise pattern descent, then verifies
  the winning point independently under the same isolated Decimal context and constraints.
- Produces an explicit ``inconclusive`` result on search/evaluator failure, infeasible
  constraints, or budget exhaustion, reports exact search coverage, and keeps scenario
  plausibility strictly separate from event probability and its evidence.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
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

ShockCategory = Literal[
    "demand",
    "margin",
    "funding_availability",
    "supplier_continuity",
    "valuation_assumption",
]
DistanceMetric = Literal["weighted_l2", "weighted_l1", "weighted_linf"]
BreachDirection = Literal["below_floor", "above_ceiling"]
SearchStatus = Literal["breach_found", "no_breach_found", "inconclusive"]
PlausibilityTier = Literal[
    "historically_observed",
    "structurally_plausible",
    "out_of_support_extreme",
    "unassessed",
]

_VALID_STATUSES: frozenset[str] = frozenset({"breach_found", "no_breach_found", "inconclusive"})
_VALID_METRICS: frozenset[str] = frozenset({"weighted_l2", "weighted_l1", "weighted_linf"})
ZERO = Decimal("0")
ONE = Decimal("1")
TWO = Decimal("2")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ReverseStressError(ValueError):
    """Invalid reverse-stress contract, distance metric, or report invariant violation."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ReverseStressError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise ReverseStressError(f"{name} cannot be negative")


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ReverseStressError(f"{name} must be an integer >= {minimum}")


class ShockFactorBound(_Record):
    """Explicit bounded shock axis with baseline and distance normalisation scale."""

    factor_name: Ref
    category: ShockCategory
    baseline: FiniteDecimal
    min_value: FiniteDecimal
    max_value: FiniteDecimal
    scale: PositiveDecimal = ONE

    @model_validator(mode="after")
    def _validate_bounds(self) -> Self:
        if not (self.min_value <= self.baseline <= self.max_value):
            raise ValueError("must satisfy min_value <= baseline <= max_value")
        if self.min_value == self.max_value:
            raise ValueError("factor bound must have non-zero width (min_value < max_value)")
        return self


class SignedLimitRule(_Record):
    """Signed portfolio or permanent-loss limit checked during reverse stress search."""

    limit_id: Ref
    metric_name: Ref
    breach_direction: BreachDirection
    threshold: FiniteDecimal
    signed_mandate_ref: Ref

    def is_breached(self, value: Decimal) -> bool:
        _check_finite(value, "value")
        if self.breach_direction == "above_ceiling":
            return value >= self.threshold
        return value <= self.threshold


class ScenarioEvidence(_Record):
    """Explicitly separated scenario plausibility and event probability fields."""

    plausibility_tier: PlausibilityTier
    plausibility_evidence: Ref
    event_probability: UnitDecimal | None = None
    probability_evidence: Ref


class ReverseStressContract(_Record):
    """Pre-search specification freezing bounds, distance metric, limits, and tolerance."""

    search_id: Ref
    distance_metric: DistanceMetric = "weighted_l2"
    factor_bounds: tuple[ShockFactorBound, ...] = Field(min_length=1)
    limits: tuple[SignedLimitRule, ...] = Field(min_length=1)
    scenario_constraints: tuple[Ref, ...] = Field(min_length=1)
    assumptions: tuple[Ref, ...] = Field(min_length=1)
    tolerance: PositiveDecimal = Decimal("0.001")
    grid_points_per_factor: Annotated[StrictInt, Field(ge=5, le=200)] = 21
    max_evaluations: Annotated[StrictInt, Field(ge=50, le=500_000)] = 50_000
    random_seed: Annotated[StrictInt, Field(ge=0, le=2**31 - 1)] = 20261206

    @model_validator(mode="after")
    def _unique_names(self) -> Self:
        if len({f.factor_name for f in self.factor_bounds}) != len(self.factor_bounds):
            raise ValueError("factor_name values must be unique")
        if len({lim.limit_id for lim in self.limits}) != len(self.limits):
            raise ValueError("limit_id values must be unique")
        return self


@dataclass(frozen=True)
class ReverseStressReport:
    """Verified reverse-stress search outcome with binding limit, coverage, and evidence."""

    search_id: str
    status: SearchStatus
    distance_metric: DistanceMetric
    binding_limit_id: str | None
    min_distance: Decimal | None
    breaching_point: Mapping[str, Decimal] | None
    breaching_metrics: Mapping[str, Decimal] | None
    evaluations_used: int
    search_coverage: Decimal
    assumptions: tuple[str, ...]
    scenario_constraints: tuple[str, ...]
    scenario_evidence: ScenarioEvidence
    detail: str

    def __post_init__(self) -> None:
        if not self.search_id.strip() or not self.detail.strip():
            raise ReverseStressError("search_id and detail cannot be empty")
        if self.status not in _VALID_STATUSES:
            raise ReverseStressError(f"invalid status: {self.status!r}")
        if self.distance_metric not in _VALID_METRICS:
            raise ReverseStressError(f"invalid distance_metric: {self.distance_metric!r}")
        _check_int(self.evaluations_used, "evaluations_used", minimum=0)
        _check_finite(self.search_coverage, "search_coverage", non_negative=True)
        if self.search_coverage > ONE:
            raise ReverseStressError("search_coverage cannot exceed 1")
        if not isinstance(self.scenario_evidence, ScenarioEvidence):
            raise ReverseStressError("scenario_evidence must be ScenarioEvidence")

        assumptions_t = tuple(self.assumptions)
        constraints_t = tuple(self.scenario_constraints)
        if not assumptions_t or any(not isinstance(a, str) or not a.strip() for a in assumptions_t):
            raise ReverseStressError("assumptions must be non-empty non-blank strings")
        if not constraints_t or any(not isinstance(c, str) or not c.strip() for c in constraints_t):
            raise ReverseStressError("scenario_constraints must be non-empty non-blank strings")
        object.__setattr__(self, "assumptions", assumptions_t)
        object.__setattr__(self, "scenario_constraints", constraints_t)

        if self.breaching_point is not None:
            frozen_pt = dict(self.breaching_point)
            for k, v in frozen_pt.items():
                _check_finite(v, f"breaching_point[{k!r}]")
            object.__setattr__(self, "breaching_point", MappingProxyType(frozen_pt))
        if self.breaching_metrics is not None:
            frozen_m = dict(self.breaching_metrics)
            for k, v in frozen_m.items():
                _check_finite(v, f"breaching_metrics[{k!r}]")
            object.__setattr__(self, "breaching_metrics", MappingProxyType(frozen_m))

        if self.status == "breach_found":
            if (
                self.binding_limit_id is None
                or not self.binding_limit_id.strip()
                or self.min_distance is None
                or self.breaching_point is None
                or len(self.breaching_point) == 0
                or self.breaching_metrics is None
                or len(self.breaching_metrics) == 0
            ):
                raise ReverseStressError(
                    "breach_found report requires non-empty limit, min_distance, point, metrics"
                )
            _check_int(self.evaluations_used, "evaluations_used", minimum=1)
            _check_finite(self.min_distance, "min_distance", non_negative=True)
        else:
            if (
                self.binding_limit_id is not None
                or self.min_distance is not None
                or self.breaching_point is not None
                or self.breaching_metrics is not None
            ):
                raise ReverseStressError(f"status={self.status!r} cannot report breach fields")


def compute_shock_distance(
    point: Mapping[str, Decimal],
    bounds: Sequence[ShockFactorBound],
    metric: DistanceMetric,
) -> Decimal:
    """Compute predeclared normalised distance from baseline to ``point``."""
    with localcontext(_CTX):
        diffs: list[Decimal] = []
        for b in bounds:
            if b.factor_name not in point:
                raise ReverseStressError(f"point missing factor {b.factor_name!r}")
            val = point[b.factor_name]
            _check_finite(val, f"point[{b.factor_name!r}]")
            diffs.append(abs(val - b.baseline) / b.scale)
        if metric == "weighted_l2":
            sq = sum((d * d for d in diffs), ZERO)
            return sq.sqrt() if sq > ZERO else ZERO
        if metric == "weighted_l1":
            return sum(diffs, ZERO)
        if metric == "weighted_linf":
            return max(diffs, default=ZERO)
    raise ReverseStressError(f"unsupported distance_metric: {metric!r}")


def _clamp_to_bounds(
    point: Mapping[str, Decimal],
    bounds: Sequence[ShockFactorBound],
) -> dict[str, Decimal]:
    return {b.factor_name: max(b.min_value, min(b.max_value, point[b.factor_name])) for b in bounds}


def _pinned_axis_grid(bound: ShockFactorBound, n_points: int) -> list[Decimal]:
    steps = n_points - 1
    step = (bound.max_value - bound.min_value) / Decimal(steps)
    vals: list[Decimal] = []
    for i in range(steps + 1):
        if i == 0:
            vals.append(bound.min_value)
        elif i == steps:
            vals.append(bound.max_value)
        else:
            raw = bound.min_value + step * Decimal(i)
            vals.append(max(bound.min_value, min(bound.max_value, raw)))
    return vals


def _find_breached_limit(
    metrics: Mapping[str, Decimal],
    limits: Sequence[SignedLimitRule],
) -> SignedLimitRule | None:
    """Validate ALL returned metrics and limit keys before returning the first breached limit."""
    for key, val in metrics.items():
        _check_finite(val, f"metrics[{key!r}]")
    first_breach: SignedLimitRule | None = None
    for lim in limits:
        if lim.metric_name not in metrics:
            raise ReverseStressError(f"evaluator output missing metric {lim.metric_name!r}")
        if first_breach is None and lim.is_breached(metrics[lim.metric_name]):
            first_breach = lim
    return first_breach


def run_reverse_stress_search(
    contract: ReverseStressContract,
    evaluator_fn: Callable[[Mapping[str, Decimal]], Mapping[str, Decimal]],
    *,
    scenario_evidence: ScenarioEvidence,
    constraint_fn: Callable[[Mapping[str, Decimal]], bool] | None = None,
) -> ReverseStressReport:
    """Search bounded shocks for minimum-distance limit breach with independent verification."""
    contract = ReverseStressContract.model_validate(contract)
    scenario_evidence = ScenarioEvidence.model_validate(scenario_evidence)
    bounds = contract.factor_bounds
    limits = contract.limits
    baseline_pt = {b.factor_name: b.baseline for b in bounds}
    evals_used = 0
    eval_failed_reason: str | None = None

    def _inconclusive(coverage: Decimal, detail: str) -> ReverseStressReport:
        return ReverseStressReport(
            search_id=contract.search_id,
            status="inconclusive",
            distance_metric=contract.distance_metric,
            binding_limit_id=None,
            min_distance=None,
            breaching_point=None,
            breaching_metrics=None,
            evaluations_used=evals_used,
            search_coverage=min(ONE, max(ZERO, coverage)),
            assumptions=contract.assumptions,
            scenario_constraints=contract.scenario_constraints,
            scenario_evidence=scenario_evidence,
            detail=detail,
        )

    def _safe_eval(
        pt: Mapping[str, Decimal],
    ) -> tuple[SignedLimitRule | None, dict[str, Decimal]] | None:
        nonlocal evals_used, eval_failed_reason
        if eval_failed_reason is not None or evals_used >= contract.max_evaluations:
            return None
        frozen_pt = MappingProxyType(dict(pt))
        try:
            if constraint_fn is not None and not constraint_fn(frozen_pt):
                return None
            evals_used += 1
            raw = evaluator_fn(frozen_pt)
            metrics = {str(k): v for k, v in raw.items()}
            breached = _find_breached_limit(metrics, limits)
        except Exception as exc:
            eval_failed_reason = f"evaluator failed: {exc}"
            return None
        return breached, metrics

    best_point: dict[str, Decimal] | None = None
    best_dist: Decimal | None = None
    best_limit: SignedLimitRule | None = None
    best_metrics: dict[str, Decimal] | None = None

    def _consider(pt: dict[str, Decimal]) -> bool:
        nonlocal best_point, best_dist, best_limit, best_metrics
        res = _safe_eval(pt)
        if res is None:
            return False
        breached, metrics = res
        if breached is None:
            return False
        dist = compute_shock_distance(pt, bounds, contract.distance_metric)
        if best_dist is None or dist < best_dist:
            best_dist = dist
            best_point = dict(pt)
            best_limit = breached
            best_metrics = metrics
        return True

    with localcontext(_CTX):
        # 1. Check baseline first inside the same isolated Decimal context.
        base_res = _safe_eval(baseline_pt)
        if eval_failed_reason is not None:
            return _inconclusive(ZERO, eval_failed_reason)
        if base_res is not None and base_res[0] is not None:
            return ReverseStressReport(
                search_id=contract.search_id,
                status="breach_found",
                distance_metric=contract.distance_metric,
                binding_limit_id=base_res[0].limit_id,
                min_distance=ZERO,
                breaching_point=baseline_pt,
                breaching_metrics=base_res[1],
                evaluations_used=evals_used,
                search_coverage=ONE,
                assumptions=contract.assumptions,
                scenario_constraints=contract.scenario_constraints,
                scenario_evidence=scenario_evidence,
                detail="baseline already breaches signed limit",
            )

        # 2. Coarse exploration: full pinned grid if remaining budget fits, else bounded random.
        n_factors = len(bounds)
        total_grid = contract.grid_points_per_factor**n_factors
        # Reserve at least 1 evaluation for Step 4 independent verification.
        search_cap = max(evals_used, contract.max_evaluations - 1)
        budget_for_coarse = max(evals_used, (search_cap * 3) // 4)
        grid_completed = False
        grid_evals = 0

        if total_grid <= (budget_for_coarse - evals_used):
            axes = [_pinned_axis_grid(b, contract.grid_points_per_factor) for b in bounds]
            for combo in itertools.product(*axes):
                if eval_failed_reason is not None or evals_used >= budget_for_coarse:
                    break
                pt = {b.factor_name: val for b, val in zip(bounds, combo, strict=True)}
                _consider(pt)
                grid_evals += 1
            else:
                if eval_failed_reason is None:
                    grid_completed = True
            coverage = Decimal(grid_evals) / Decimal(total_grid)
        else:
            rng = random.Random(contract.random_seed)  # noqa: S311
            attempts = 0
            max_attempts = max(50, (budget_for_coarse - evals_used) * 10)
            while (
                evals_used < budget_for_coarse
                and attempts < max_attempts
                and eval_failed_reason is None
            ):
                attempts += 1
                pt = {
                    b.factor_name: b.min_value
                    + (b.max_value - b.min_value) * Decimal(str(rng.random()))
                    for b in bounds
                }
                before = evals_used
                _consider(pt)
                if evals_used > before:
                    grid_evals += 1
            coverage = Decimal(grid_evals) / Decimal(total_grid)

        if eval_failed_reason is not None:
            return _inconclusive(coverage, eval_failed_reason)

        # 3. Ray bisection + coordinate & pairwise pattern descent around best breaching point.
        if best_point is not None:
            lo_t = ZERO
            hi_t = ONE
            anchor = dict(best_point)
            for _ in range(32):
                if evals_used >= search_cap or eval_failed_reason is not None:
                    break
                mid_t = (lo_t + hi_t) / TWO
                mid_pt = {
                    b.factor_name: b.baseline + mid_t * (anchor[b.factor_name] - b.baseline)
                    for b in bounds
                }
                if _consider(mid_pt):
                    hi_t = mid_t
                else:
                    lo_t = mid_t

            max_norm_span = max((b.max_value - b.min_value) / b.scale for b in bounds)
            min_step_frac = min(
                contract.tolerance / (Decimal("10") * max(ONE, max_norm_span)),
                Decimal("0.0001"),
            )
            step_frac = Decimal("0.2")
            while (
                step_frac >= min_step_frac
                and evals_used < search_cap
                and eval_failed_reason is None
            ):
                improved = False
                if best_point is None:
                    break
                cur = dict(best_point)
                # Single-axis moves.
                for b in bounds:
                    if evals_used >= search_cap or eval_failed_reason is not None:
                        break
                    delta = (b.max_value - b.min_value) * step_frac
                    for sign in (Decimal("-1"), Decimal("1")):
                        if evals_used >= search_cap or eval_failed_reason is not None:
                            break
                        trial = dict(cur)
                        trial[b.factor_name] = trial[b.factor_name] + sign * delta
                        trial = _clamp_to_bounds(trial, bounds)
                        prev_d = best_dist
                        if (
                            _consider(trial)
                            and prev_d is not None
                            and best_dist is not None
                            and best_dist < prev_d
                        ):
                            improved = True
                            cur = dict(best_point)
                # Pairwise moves to glide along slanted failure boundaries.
                if len(bounds) >= 2:
                    for b1, b2 in itertools.combinations(bounds, 2):
                        if evals_used >= search_cap or eval_failed_reason is not None:
                            break
                        d1 = (b1.max_value - b1.min_value) * step_frac
                        d2 = (b2.max_value - b2.min_value) * step_frac
                        for s1, s2 in (
                            (Decimal("-1"), Decimal("-1")),
                            (Decimal("-1"), Decimal("1")),
                            (Decimal("1"), Decimal("-1")),
                            (Decimal("1"), Decimal("1")),
                        ):
                            if evals_used >= search_cap or eval_failed_reason is not None:
                                break
                            trial = dict(cur)
                            trial[b1.factor_name] = trial[b1.factor_name] + s1 * d1
                            trial[b2.factor_name] = trial[b2.factor_name] + s2 * d2
                            trial = _clamp_to_bounds(trial, bounds)
                            prev_d = best_dist
                            if (
                                _consider(trial)
                                and prev_d is not None
                                and best_dist is not None
                                and best_dist < prev_d
                            ):
                                improved = True
                                cur = dict(best_point)
                if not improved:
                    step_frac /= TWO

        if eval_failed_reason is not None:
            return _inconclusive(coverage, eval_failed_reason)

        if best_point is None or best_limit is None or best_dist is None or best_metrics is None:
            if grid_completed:
                return ReverseStressReport(
                    search_id=contract.search_id,
                    status="no_breach_found",
                    distance_metric=contract.distance_metric,
                    binding_limit_id=None,
                    min_distance=None,
                    breaching_point=None,
                    breaching_metrics=None,
                    evaluations_used=evals_used,
                    search_coverage=min(ONE, coverage),
                    assumptions=contract.assumptions,
                    scenario_constraints=contract.scenario_constraints,
                    scenario_evidence=scenario_evidence,
                    detail="complete bounded grid found no limit breach",
                )
            return _inconclusive(
                coverage,
                "search budget or constraint attempts exhausted without finding a breach",
            )

        # 4. Independent verification of bounds, scenario constraints, evaluator, and limits.
        for b in bounds:
            val = best_point[b.factor_name]
            if not (b.min_value <= val <= b.max_value):
                return _inconclusive(coverage, "verified breaching point escaped declared bounds")

        frozen_best = MappingProxyType(dict(best_point))
        try:
            if constraint_fn is not None and not constraint_fn(frozen_best):
                return _inconclusive(
                    coverage, "independent verification rejected scenario constraint"
                )
            evals_used += 1
            verify_metrics = {str(k): v for k, v in evaluator_fn(frozen_best).items()}
            verified_limit = _find_breached_limit(verify_metrics, limits)
        except Exception as exc:
            return _inconclusive(coverage, f"independent verification failed: {exc}")

        if verified_limit is None:
            return _inconclusive(
                coverage, "independent verification failed to reproduce limit breach"
            )

        verified_dist = compute_shock_distance(best_point, bounds, contract.distance_metric)

    return ReverseStressReport(
        search_id=contract.search_id,
        status="breach_found",
        distance_metric=contract.distance_metric,
        binding_limit_id=verified_limit.limit_id,
        min_distance=verified_dist,
        breaching_point=best_point,
        breaching_metrics=verify_metrics,
        evaluations_used=evals_used,
        search_coverage=min(ONE, coverage),
        assumptions=contract.assumptions,
        scenario_constraints=contract.scenario_constraints,
        scenario_evidence=scenario_evidence,
        detail=f"minimum-distance breach verified against {verified_limit.limit_id}",
    )
