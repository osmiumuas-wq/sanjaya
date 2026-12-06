"""Paired ComparisonContract, dependence preservation and materiality gates (Chapter 35.6 / Q06).

Implements ADR-074 / Q06:
- Binds paired baseline-versus-challenger comparisons to an explicit ``ComparisonContract``
  preserving target-date alignment, sampling unit, cluster/business-group dependence,
  minimum independent cluster count, materiality floor ``delta``, non-inferiority margin,
  and separate resource constraints (never subtracting rupees from a forecasting score).
- Deduplicates identical ``observation_key`` rows before inference so repeating every
  observation 100 times produces zero extra information and an identical interval.
- Aggregates multiple distinct deadlines sharing one ``outcome_cluster_id`` into a single
  cluster-level paired difference using predeclared deadline weights (rejecting duplicate
  ``(outcome_cluster_id, deadline_id)`` entries that would corrupt weights).
- Runs exact ``Decimal`` cluster-paired bootstrap with conservative symmetric quantile
  indices (zero float64 overflow or rounding-up bias) and requires the lower uncertainty
  bound to exceed ``delta`` for superiority and ``-non_inferiority_margin`` for
  non-inferiority.
"""

from __future__ import annotations

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from sanjaya.research.interval_scoring import ONE, TWO, ZERO

ScoreDirection = Literal["lower_is_better", "higher_is_better"]
ComparisonDecision = Literal[
    "admitted_superior",
    "failed_materiality",
    "failed_resource_gate",
    "non_inferior_only",
    "inconclusive",
    "insufficient_independent_clusters",
]
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_BOOTSTRAP_RESAMPLES = 100_000


class ComparisonError(ValueError):
    """Invalid ComparisonContract, mismatched target dates or conflicting duplicate keys."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ComparisonError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ComparisonError(f"{name} must not be empty")
    return cleaned


def _require_pos_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ComparisonError(f"{name} must be a positive integer")
    return value


class ComparisonContract(BaseModel):
    """Chapter 35.6 pre-registered contract for paired dependence-preserving comparisons."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    comparison_id: str = Field(min_length=1)
    baseline_id: str = Field(min_length=1)
    challenger_id: str = Field(min_length=1)
    score_unit: str = Field(min_length=1)
    score_direction: ScoreDirection = "lower_is_better"
    sampling_unit: str = Field(min_length=1)
    block_design: str = Field(min_length=1)
    min_independent_clusters: StrictInt = Field(ge=2)
    minimum_meaningful_effect: Decimal = Field(ge=ZERO)
    non_inferiority_margin: Decimal = Field(ge=ZERO)
    uncertainty_method: str = Field(min_length=1)
    confidence_level: Decimal = Field(default=Decimal("0.95"), gt=ZERO, lt=ONE)
    max_cost_inr: Decimal | None = Field(default=None, ge=ZERO)
    max_latency_ms: Decimal | None = Field(default=None, ge=ZERO)

    @field_validator(
        "comparison_id",
        "baseline_id",
        "challenger_id",
        "score_unit",
        "sampling_unit",
        "block_design",
        "uncertainty_method",
    )
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @model_validator(mode="after")
    def _validate_contract(self) -> Self:
        if self.baseline_id == self.challenger_id:
            raise ValueError("baseline_id and challenger_id must differ")
        for attr in (
            "minimum_meaningful_effect",
            "non_inferiority_margin",
            "confidence_level",
            "max_cost_inr",
            "max_latency_ms",
        ):
            val = getattr(self, attr)
            if val is not None and not val.is_finite():
                raise ValueError(f"{attr} must be finite")
        return self


class PairedObservation(BaseModel):
    """One paired baseline-versus-challenger observation tied to an outcome cluster."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    observation_key: str = Field(min_length=1)
    outcome_cluster_id: str = Field(min_length=1)
    baseline_target_date: date
    challenger_target_date: date
    deadline_id: str = Field(min_length=1)
    deadline_weight: Decimal = Field(default=ONE, gt=ZERO)
    baseline_loss: Decimal
    challenger_loss: Decimal

    @field_validator("observation_key", "outcome_cluster_id", "deadline_id")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @model_validator(mode="after")
    def _validate_numbers(self) -> Self:
        for attr in ("deadline_weight", "baseline_loss", "challenger_loss"):
            if not getattr(self, attr).is_finite():
                raise ValueError(f"{attr} must be finite")
        return self


@dataclass(frozen=True)
class ResourceUsage:
    """Separate cost and latency measurements kept in their own physical/currency units."""

    cost_inr: Decimal | None = None
    latency_ms: Decimal | None = None

    def __post_init__(self) -> None:
        if self.cost_inr is not None and (not self.cost_inr.is_finite() or self.cost_inr < ZERO):
            raise ComparisonError("cost_inr must be finite and non-negative")
        if self.latency_ms is not None and (
            not self.latency_ms.is_finite() or self.latency_ms < ZERO
        ):
            raise ComparisonError("latency_ms must be finite and non-negative")


@dataclass(frozen=True)
class ComparisonResult:
    """Q06 paired comparison decision keeping cluster counts, bounds and resource gates distinct."""

    comparison_id: str
    score_unit: str
    raw_row_count: int
    deduplicated_observation_count: int
    effective_cluster_count: int
    point_improvement: Decimal
    lower_confidence_bound: Decimal | None
    upper_confidence_bound: Decimal | None
    passes_superiority_materiality: bool
    passes_non_inferiority: bool
    passes_resource_gate: bool
    resource_gate_failures: tuple[str, ...]
    decision: ComparisonDecision
    admitted: bool
    detail: str

    def __post_init__(self) -> None:
        _clean_text("comparison_id", self.comparison_id)
        _clean_text("score_unit", self.score_unit)
        _clean_text("detail", self.detail)
        _require_pos_int("raw_row_count", self.raw_row_count)
        _require_pos_int("deduplicated_observation_count", self.deduplicated_observation_count)
        _require_pos_int("effective_cluster_count", self.effective_cluster_count)
        if not (
            self.raw_row_count
            >= self.deduplicated_observation_count
            >= self.effective_cluster_count
        ):
            raise ComparisonError("counts must satisfy raw >= deduplicated >= effective_clusters")
        if not self.point_improvement.is_finite():
            raise ComparisonError("point_improvement must be finite")
        if self.decision == "insufficient_independent_clusters":
            if self.lower_confidence_bound is not None or self.upper_confidence_bound is not None:
                raise ComparisonError("insufficient clusters cannot report confidence bounds")
        else:
            if (
                self.lower_confidence_bound is None
                or self.upper_confidence_bound is None
                or not self.lower_confidence_bound.is_finite()
                or not self.upper_confidence_bound.is_finite()
                or self.lower_confidence_bound > self.upper_confidence_bound
            ):
                raise ComparisonError("finite ordered confidence bounds required")
        if self.passes_resource_gate != (len(self.resource_gate_failures) == 0):
            raise ComparisonError(
                "passes_resource_gate must match absence of resource_gate_failures"
            )
        if self.admitted != (self.decision == "admitted_superior"):
            raise ComparisonError("admitted must be True iff decision == 'admitted_superior'")
        if self.admitted and not (
            self.passes_superiority_materiality and self.passes_resource_gate
        ):
            raise ComparisonError("admitted challenger requires materiality and resource gates")


def _paired_improvement(obs: PairedObservation, direction: ScoreDirection) -> Decimal:
    if direction == "lower_is_better":
        return obs.baseline_loss - obs.challenger_loss
    return obs.challenger_loss - obs.baseline_loss


def evaluate_comparison(
    contract: ComparisonContract,
    observations: Sequence[PairedObservation],
    *,
    challenger_resources: ResourceUsage | None = None,
    bootstrap_resamples: int = 1000,
    seed: int = 20261205,
) -> ComparisonResult:
    """Run a Q06 dependence-preserving paired comparison with deduplication and materiality."""
    if (
        isinstance(bootstrap_resamples, bool)
        or not isinstance(bootstrap_resamples, int)
        or bootstrap_resamples < 100
        or bootstrap_resamples > MAX_BOOTSTRAP_RESAMPLES
    ):
        raise ComparisonError(
            f"bootstrap_resamples must be an integer in [100, {MAX_BOOTSTRAP_RESAMPLES}]"
        )
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ComparisonError("seed must be an integer, not bool")
    if not observations:
        raise ComparisonError("observations cannot be empty")

    # 1. Refuse mismatched target dates and deduplicate identical observation keys.
    deduped: dict[str, PairedObservation] = {}
    for obs in observations:
        if obs.baseline_target_date != obs.challenger_target_date:
            raise ComparisonError(
                f"mismatched target dates for {obs.observation_key!r}: "
                f"{obs.baseline_target_date} != {obs.challenger_target_date}"
            )
        existing = deduped.get(obs.observation_key)
        if existing is None:
            deduped[obs.observation_key] = obs
        elif existing != obs:
            raise ComparisonError(f"conflicting duplicate observation_key {obs.observation_key!r}")

    # 2. Collapse distinct deadlines sharing one outcome_cluster_id into ONE weighted cluster delta.
    cluster_rows: dict[str, list[PairedObservation]] = {}
    seen_cluster_deadlines: set[tuple[str, str]] = set()
    for key in sorted(deduped):
        obs = deduped[key]
        cd_key = (obs.outcome_cluster_id, obs.deadline_id)
        if cd_key in seen_cluster_deadlines:
            raise ComparisonError(
                f"duplicate deadline_id {obs.deadline_id!r} inside cluster "
                f"{obs.outcome_cluster_id!r} would corrupt declared deadline weights"
            )
        seen_cluster_deadlines.add(cd_key)
        cluster_rows.setdefault(obs.outcome_cluster_id, []).append(obs)

    cluster_deltas: list[Decimal] = []
    for cluster_id in sorted(cluster_rows):
        rows = cluster_rows[cluster_id]
        total_w = sum((r.deadline_weight for r in rows), ZERO)
        weighted_sum = sum(
            (r.deadline_weight * _paired_improvement(r, contract.score_direction) for r in rows),
            ZERO,
        )
        cluster_deltas.append(weighted_sum / total_w)

    effective_clusters = len(cluster_deltas)
    cluster_count_dec = Decimal(effective_clusters)
    point_improvement = sum(cluster_deltas, ZERO) / cluster_count_dec

    # 3. Resource gates stay strictly in their own INR / millisecond units.
    res_failures: list[str] = []
    if contract.max_cost_inr is not None:
        if challenger_resources is None or challenger_resources.cost_inr is None:
            res_failures.append("missing challenger cost_inr for registered max_cost_inr gate")
        elif challenger_resources.cost_inr > contract.max_cost_inr:
            res_failures.append(
                f"cost_inr {challenger_resources.cost_inr} exceeds cap {contract.max_cost_inr}"
            )
    if contract.max_latency_ms is not None:
        if challenger_resources is None or challenger_resources.latency_ms is None:
            res_failures.append("missing challenger latency_ms for registered max_latency_ms gate")
        elif challenger_resources.latency_ms > contract.max_latency_ms:
            res_failures.append(
                f"latency_ms {challenger_resources.latency_ms} exceeds cap "
                f"{contract.max_latency_ms}"
            )
    passes_resource = not res_failures

    if effective_clusters < contract.min_independent_clusters:
        return ComparisonResult(
            comparison_id=contract.comparison_id,
            score_unit=contract.score_unit,
            raw_row_count=len(observations),
            deduplicated_observation_count=len(deduped),
            effective_cluster_count=effective_clusters,
            point_improvement=point_improvement,
            lower_confidence_bound=None,
            upper_confidence_bound=None,
            passes_superiority_materiality=False,
            passes_non_inferiority=False,
            passes_resource_gate=passes_resource,
            resource_gate_failures=tuple(res_failures),
            decision="insufficient_independent_clusters",
            admitted=False,
            detail=(
                f"effective clusters ({effective_clusters}) below registered minimum "
                f"({contract.min_independent_clusters}); descriptive difference only"
            ),
        )

    # 4. Deterministic exact-Decimal cluster-paired bootstrap with conservative symmetric indices.
    rng = random.Random(seed)  # noqa: S311
    boot_means: list[Decimal] = []
    for _ in range(bootstrap_resamples):
        sample_sum = ZERO
        for _ in range(effective_clusters):
            sample_sum += cluster_deltas[rng.randrange(effective_clusters)]
        boot_means.append(sample_sum / cluster_count_dec)
    boot_means.sort()

    tail = (ONE - contract.confidence_level) / TWO
    last_idx = Decimal(bootstrap_resamples - 1)
    lo_idx = int((tail * last_idx).to_integral_value(rounding=ROUND_FLOOR))
    hi_idx = int(((ONE - tail) * last_idx).to_integral_value(rounding=ROUND_CEILING))
    lower_bound = boot_means[lo_idx]
    upper_bound = boot_means[hi_idx]

    passes_superiority = lower_bound > contract.minimum_meaningful_effect
    passes_non_inf = lower_bound > -contract.non_inferiority_margin

    if passes_superiority and passes_resource:
        decision: ComparisonDecision = "admitted_superior"
        admitted = True
        detail = (
            f"lower bound {lower_bound} > delta {contract.minimum_meaningful_effect} "
            "and resource gates passed"
        )
    elif passes_superiority and not passes_resource:
        decision = "failed_resource_gate"
        admitted = False
        detail = "; ".join(res_failures)
    elif lower_bound > ZERO and not passes_superiority:
        decision = "failed_materiality"
        admitted = False
        detail = (
            f"statistically positive lower bound {lower_bound} does not exceed "
            f"materiality floor {contract.minimum_meaningful_effect}"
        )
    elif passes_non_inf:
        decision = "non_inferior_only"
        admitted = False
        detail = (
            f"lower bound {lower_bound} satisfies non-inferiority margin "
            f"-{contract.non_inferiority_margin} without establishing superiority"
        )
    else:
        decision = "inconclusive"
        admitted = False
        detail = f"lower bound {lower_bound} establishes neither superiority nor non-inferiority"

    return ComparisonResult(
        comparison_id=contract.comparison_id,
        score_unit=contract.score_unit,
        raw_row_count=len(observations),
        deduplicated_observation_count=len(deduped),
        effective_cluster_count=effective_clusters,
        point_improvement=point_improvement,
        lower_confidence_bound=lower_bound,
        upper_confidence_bound=upper_bound,
        passes_superiority_materiality=passes_superiority,
        passes_non_inferiority=passes_non_inf,
        passes_resource_gate=passes_resource,
        resource_gate_failures=tuple(res_failures),
        decision=decision,
        admitted=admitted,
        detail=detail,
    )
