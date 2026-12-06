"""Uncertainty decomposition, correlated sensitivity, and regime coverage (Chapter 31.3 / F63).

Implements capability 63 (ADR-070):
- Separates measurement uncertainty, estimation uncertainty, model disagreement, and
  scenario assumptions into distinct typed representations.
- Preserves dependence across uncertain inputs (correlated revenue and margin shocks)
  via exact joint sample propagation, comparing against an exact/Monte-Carlo independent
  marginal-product baseline that retains nonlinear interaction variance.
- Ranks uncertain quantities by their impact on a valuation conclusion while explicitly
  recording the assumptions used to generate the ranking.
- Labels any scenario range lacking an empirically justified distribution strictly as
  ``scenario_range`` (never a probabilistic prediction interval).
- Compares empirical coverage, interval width, and abstention across ``(regime, horizon)``
  slices (including deliberate distribution shifts) and mandates explicit dependence
  assumptions for time-series conformal methods.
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
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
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
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
FrozenDecimalMap = Annotated[
    Mapping[Ref, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, FiniteDecimal]),
]
RangeLabel = Literal["scenario_range", "probabilistic_interval"]
UncertaintySourceKind = Literal[
    "measurement",
    "estimation",
    "model_disagreement",
    "scenario_assumption",
]

ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_RATE_TOL = Decimal("1e-9")


class UncertaintyDecompositionError(ValueError):
    """Invalid uncertainty band, malformed joint sample, or missing dependence assumptions."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise UncertaintyDecompositionError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise UncertaintyDecompositionError(f"{name} cannot be negative")


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise UncertaintyDecompositionError(f"{name} must be an integer >= {minimum}")


class UncertaintyComponent(_Record):
    """One separated uncertainty component (measurement, estimation, or model disagreement)."""

    source_kind: Literal["measurement", "estimation", "model_disagreement"]
    low: FiniteDecimal
    point: FiniteDecimal
    high: FiniteDecimal
    evidence_basis: Ref

    @model_validator(mode="after")
    def _validate_order(self) -> Self:
        if not (self.low <= self.point <= self.high):
            raise ValueError("must satisfy low <= point <= high")
        return self

    @property
    def width(self) -> Decimal:
        with localcontext(_CTX):
            return self.high - self.low


class ScenarioRange(_Record):
    """Scenario assumption range strictly labelled when lacking empirical distribution backing."""

    low: FiniteDecimal
    high: FiniteDecimal
    empirically_justified_distribution: StrictBool
    range_label: RangeLabel
    assumption_note: Ref

    @model_validator(mode="after")
    def _validate_scenario_label(self) -> Self:
        if self.low > self.high:
            raise ValueError("scenario low cannot exceed high")
        if not self.empirically_justified_distribution and self.range_label != "scenario_range":
            raise ValueError(
                "scenario ranges without an empirically justified distribution must remain "
                "labelled 'scenario_range'"
            )
        return self


class SeparatedUncertaintyRecord(_Record):
    """Explicitly four-way separated uncertainty representation for a single conclusion."""

    subject_id: Ref
    unit: Ref
    measurement: UncertaintyComponent
    estimation: UncertaintyComponent
    model_disagreement: UncertaintyComponent
    scenario_assumptions: ScenarioRange

    @model_validator(mode="after")
    def _validate_kinds(self) -> Self:
        if self.measurement.source_kind != "measurement":
            raise ValueError("measurement component must have source_kind='measurement'")
        if self.estimation.source_kind != "estimation":
            raise ValueError("estimation component must have source_kind='estimation'")
        if self.model_disagreement.source_kind != "model_disagreement":
            raise ValueError(
                "model_disagreement component must have source_kind='model_disagreement'"
            )
        return self


class JointInputDraw(_Record):
    """One paired draw of uncertain inputs preserving cross-input dependence."""

    draw_id: Ref
    inputs: FrozenDecimalMap = Field(min_length=1)


@dataclass(frozen=True)
class SensitivityRankItem:
    """Ranked impact of one uncertain input on the target conclusion."""

    input_name: str
    rank: int
    one_at_a_time_swing: Decimal
    swing_share: Decimal
    low_output: Decimal
    high_output: Decimal

    def __post_init__(self) -> None:
        if not self.input_name.strip():
            raise UncertaintyDecompositionError("input_name cannot be empty")
        _check_int(self.rank, "rank", minimum=1)
        _check_finite(self.one_at_a_time_swing, "one_at_a_time_swing", non_negative=True)
        _check_finite(self.swing_share, "swing_share", non_negative=True)
        if self.swing_share > ONE:
            raise UncertaintyDecompositionError("swing_share cannot exceed 1")
        _check_finite(self.low_output, "low_output")
        _check_finite(self.high_output, "high_output")
        if self.low_output > self.high_output:
            raise UncertaintyDecompositionError("low_output cannot exceed high_output")
        with localcontext(_CTX):
            if self.one_at_a_time_swing != self.high_output - self.low_output:
                raise UncertaintyDecompositionError(
                    "one_at_a_time_swing must equal high_output - low_output"
                )


@dataclass(frozen=True)
class CorrelatedSensitivityReport:
    """Joint correlated propagation summary, dependence impact, and sensitivity ranking."""

    subject_id: str
    sample_size: int
    joint_mean: Decimal
    joint_std: Decimal
    joint_min: Decimal
    joint_max: Decimal
    independent_std: Decimal
    dependence_std_ratio: Decimal | None
    ranking: tuple[SensitivityRankItem, ...]
    ranking_assumptions: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.subject_id.strip():
            raise UncertaintyDecompositionError("subject_id cannot be empty")
        _check_int(self.sample_size, "sample_size", minimum=2)
        _check_finite(self.joint_mean, "joint_mean")
        _check_finite(self.joint_std, "joint_std", non_negative=True)
        _check_finite(self.joint_min, "joint_min")
        _check_finite(self.joint_max, "joint_max")
        if not (self.joint_min <= self.joint_mean <= self.joint_max):
            raise UncertaintyDecompositionError("must satisfy joint_min <= joint_mean <= joint_max")
        _check_finite(self.independent_std, "independent_std", non_negative=True)
        if self.independent_std == ZERO:
            if self.dependence_std_ratio is not None:
                raise UncertaintyDecompositionError(
                    "dependence_std_ratio must be None when independent_std == 0"
                )
        else:
            if self.dependence_std_ratio is None:
                raise UncertaintyDecompositionError(
                    "dependence_std_ratio required when independent_std > 0"
                )
            _check_finite(self.dependence_std_ratio, "dependence_std_ratio", non_negative=True)

        ranking_t = tuple(self.ranking)
        assumptions_t = tuple(self.ranking_assumptions)
        if not ranking_t or not assumptions_t:
            raise UncertaintyDecompositionError("ranking and ranking_assumptions cannot be empty")
        if any(not isinstance(a, str) or not a.strip() for a in assumptions_t):
            raise UncertaintyDecompositionError("ranking_assumptions cannot contain blank strings")
        if len({r.input_name for r in ranking_t}) != len(ranking_t):
            raise UncertaintyDecompositionError("duplicate input_name in ranking")
        if tuple(r.rank for r in ranking_t) != tuple(range(1, len(ranking_t) + 1)):
            raise UncertaintyDecompositionError("ranking ranks must be contiguous starting at 1")
        for prev, curr in itertools.pairwise(ranking_t):
            if curr.one_at_a_time_swing > prev.one_at_a_time_swing:
                raise UncertaintyDecompositionError(
                    "ranking must be ordered by non-increasing one_at_a_time_swing"
                )
        object.__setattr__(self, "ranking", ranking_t)
        object.__setattr__(self, "ranking_assumptions", assumptions_t)


class RegimeHorizonForecast(_Record):
    """Single matured forecast opportunity for regime/horizon coverage & abstention comparison."""

    opportunity_id: Ref
    regime: Ref
    horizon_label: Ref
    abstained: StrictBool
    lower: FiniteDecimal | None = None
    upper: FiniteDecimal | None = None
    realised: FiniteDecimal

    @model_validator(mode="after")
    def _validate_interval(self) -> Self:
        if self.abstained:
            if self.lower is not None or self.upper is not None:
                raise ValueError("abstained forecast cannot carry lower/upper bounds")
        else:
            if self.lower is None or self.upper is None:
                raise ValueError("issued forecast requires both lower and upper bounds")
            if self.lower > self.upper:
                raise ValueError("lower bound cannot exceed upper bound")
        return self


@dataclass(frozen=True)
class RegimeHorizonSliceMetrics:
    """Empirical coverage, mean interval width, and abstention rate for one (regime, horizon)."""

    regime: str
    horizon_label: str
    opportunity_count: int
    issued_count: int
    abstention_rate: Decimal
    empirical_coverage: Decimal | None
    mean_interval_width: Decimal | None

    def __post_init__(self) -> None:
        if not self.regime.strip() or not self.horizon_label.strip():
            raise UncertaintyDecompositionError("regime and horizon_label cannot be empty")
        _check_int(self.opportunity_count, "opportunity_count", minimum=1)
        _check_int(self.issued_count, "issued_count", minimum=0)
        if self.issued_count > self.opportunity_count:
            raise UncertaintyDecompositionError("issued_count cannot exceed opportunity_count")
        _check_finite(self.abstention_rate, "abstention_rate", non_negative=True)
        if self.abstention_rate > ONE:
            raise UncertaintyDecompositionError("abstention_rate cannot exceed 1")
        with localcontext(_CTX):
            expected_abs = Decimal(self.opportunity_count - self.issued_count) / Decimal(
                self.opportunity_count
            )
            if abs(self.abstention_rate - expected_abs) > _RATE_TOL:
                raise UncertaintyDecompositionError(
                    "abstention_rate contradicts opportunity_count and issued_count"
                )
        if self.issued_count == 0:
            if self.empirical_coverage is not None or self.mean_interval_width is not None:
                raise UncertaintyDecompositionError(
                    "unissued slice must keep empirical_coverage and mean_interval_width as None"
                )
        else:
            if self.empirical_coverage is None or self.mean_interval_width is None:
                raise UncertaintyDecompositionError(
                    "issued slice requires empirical_coverage and mean_interval_width"
                )
            _check_finite(self.empirical_coverage, "empirical_coverage", non_negative=True)
            if self.empirical_coverage > ONE:
                raise UncertaintyDecompositionError("empirical_coverage cannot exceed 1")
            _check_finite(self.mean_interval_width, "mean_interval_width", non_negative=True)


@dataclass(frozen=True)
class RegimeHorizonCoverageReport:
    """Time-series interval evaluation across regimes and horizons with dependence assumptions."""

    method_name: str
    uses_conformal_time_series: bool
    dependence_assumptions: str
    slices: Mapping[tuple[str, str], RegimeHorizonSliceMetrics]

    def __post_init__(self) -> None:
        if not self.method_name.strip():
            raise UncertaintyDecompositionError("method_name cannot be empty")
        if not isinstance(self.uses_conformal_time_series, bool):
            raise UncertaintyDecompositionError("uses_conformal_time_series must be bool")
        if self.uses_conformal_time_series and not self.dependence_assumptions.strip():
            raise UncertaintyDecompositionError(
                "time-series conformal methods must state explicit dependence_assumptions"
            )
        frozen_slices = dict(self.slices)
        if not frozen_slices:
            raise UncertaintyDecompositionError("slices cannot be empty")
        for key, metric in frozen_slices.items():
            if not isinstance(metric, RegimeHorizonSliceMetrics):
                raise UncertaintyDecompositionError(
                    "slices values must be RegimeHorizonSliceMetrics"
                )
            if key != (metric.regime, metric.horizon_label):
                raise UncertaintyDecompositionError(
                    f"slice key {key!r} does not match {(metric.regime, metric.horizon_label)!r}"
                )
        object.__setattr__(self, "slices", MappingProxyType(frozen_slices))


def _mean_and_std(values: Sequence[Decimal]) -> tuple[Decimal, Decimal]:
    with localcontext(_CTX):
        n = Decimal(len(values))
        mu = sum(values, ZERO) / n
        var = sum(((v - mu) * (v - mu) for v in values), ZERO) / n
        return mu, (var.sqrt() if var > ZERO else ZERO)


def propagate_correlated_uncertainty(
    *,
    subject_id: str,
    draws: Sequence[JointInputDraw],
    model_fn: Callable[[Mapping[str, Decimal]], Decimal],
    ranking_assumptions: Sequence[str],
    independent_baseline_seed: int = 20261206,
) -> CorrelatedSensitivityReport:
    """Propagate paired joint draws preserving dependence and rank dominant input sensitivities.

    Computes both the true joint standard deviation (preserving cross-input correlation in
    ``draws``) and an independent-marginal product baseline standard deviation (exact
    Cartesian product when ``len(draws) ** n_inputs <= 1024``, otherwise deterministic
    seeded independent marginal draws), so nonlinear interaction variance is preserved in
    the independent baseline rather than misattributed to input correlation.
    """
    if not subject_id.strip():
        raise UncertaintyDecompositionError("subject_id cannot be empty")
    if len(draws) < 2:
        raise UncertaintyDecompositionError("at least 2 paired draws are required")
    if not ranking_assumptions or any(not a.strip() for a in ranking_assumptions):
        raise UncertaintyDecompositionError("non-empty ranking_assumptions are required")
    _check_int(independent_baseline_seed, "independent_baseline_seed", minimum=0)

    val_draws = [JointInputDraw.model_validate(d) for d in draws]
    if len({d.draw_id for d in val_draws}) != len(val_draws):
        raise UncertaintyDecompositionError("duplicate draw_id in draws")

    input_names = tuple(sorted(val_draws[0].inputs.keys()))
    for d in val_draws[1:]:
        if tuple(sorted(d.inputs.keys())) != input_names:
            raise UncertaintyDecompositionError(
                "all JointInputDraw entries must share identical keys"
            )

    with localcontext(_CTX):
        joint_outputs: list[Decimal] = []
        for d in val_draws:
            out = model_fn(MappingProxyType(dict(d.inputs)))
            _check_finite(out, f"model_fn({d.draw_id!r})")
            joint_outputs.append(out)

        joint_mean, joint_std = _mean_and_std(joint_outputs)
        joint_min = min(joint_outputs)
        joint_max = max(joint_outputs)

        # True independent-marginal product distribution (exact when small, deterministic MC else).
        marginals = [[d.inputs[name] for d in val_draws] for name in input_names]
        n_draws = len(val_draws)
        product_size = n_draws ** len(input_names)
        indep_outputs: list[Decimal] = []
        if product_size <= 1024:
            for combo in itertools.product(*marginals):
                pt = MappingProxyType(dict(zip(input_names, combo, strict=True)))
                val = model_fn(pt)
                _check_finite(val, "model_fn_independent_product")
                indep_outputs.append(val)
        else:
            rng = random.Random(independent_baseline_seed)  # noqa: S311
            for _ in range(512):
                pt = MappingProxyType(
                    {
                        name: marginals[idx][rng.randrange(n_draws)]
                        for idx, name in enumerate(input_names)
                    }
                )
                val = model_fn(pt)
                _check_finite(val, "model_fn_independent_mc")
                indep_outputs.append(val)

        _, indep_std = _mean_and_std(indep_outputs)
        dep_ratio: Decimal | None = (joint_std / indep_std) if indep_std > ZERO else None

        # One-at-a-time sensitivity swings around sample means.
        means: dict[str, Decimal] = {
            name: sum((d.inputs[name] for d in val_draws), ZERO) / Decimal(n_draws)
            for name in input_names
        }
        swings: dict[str, tuple[Decimal, Decimal, Decimal]] = {}
        for name in input_names:
            one_d_outputs: list[Decimal] = []
            for d in val_draws:
                pt_dict = dict(means)
                pt_dict[name] = d.inputs[name]
                val = model_fn(MappingProxyType(pt_dict))
                _check_finite(val, f"model_fn_marginal({name!r})")
                one_d_outputs.append(val)
            lo = min(one_d_outputs)
            hi = max(one_d_outputs)
            swings[name] = (hi - lo, lo, hi)

        total_swing = sum((s[0] for s in swings.values()), ZERO)
        ordered_names = sorted(input_names, key=lambda k: (-swings[k][0], k))
        ranking: list[SensitivityRankItem] = []
        for rank_idx, name in enumerate(ordered_names, start=1):
            sw, lo, hi = swings[name]
            share = (sw / total_swing) if total_swing > ZERO else ZERO
            ranking.append(
                SensitivityRankItem(
                    input_name=name,
                    rank=rank_idx,
                    one_at_a_time_swing=sw,
                    swing_share=share,
                    low_output=lo,
                    high_output=hi,
                )
            )

    return CorrelatedSensitivityReport(
        subject_id=subject_id.strip(),
        sample_size=n_draws,
        joint_mean=joint_mean,
        joint_std=joint_std,
        joint_min=joint_min,
        joint_max=joint_max,
        independent_std=indep_std,
        dependence_std_ratio=dep_ratio,
        ranking=tuple(ranking),
        ranking_assumptions=tuple(a.strip() for a in ranking_assumptions),
    )


def evaluate_uncertainty_by_regime_horizon(
    records: Sequence[RegimeHorizonForecast],
    *,
    method_name: str,
    uses_conformal_time_series: bool,
    dependence_assumptions: str,
) -> RegimeHorizonCoverageReport:
    """Compare empirical coverage, interval width, and abstention by (regime, horizon)."""
    if not records:
        raise UncertaintyDecompositionError("records cannot be empty")
    if uses_conformal_time_series and not dependence_assumptions.strip():
        raise UncertaintyDecompositionError(
            "time-series conformal evaluation requires explicit dependence_assumptions"
        )
    val_records = [RegimeHorizonForecast.model_validate(r) for r in records]
    if len({r.opportunity_id for r in val_records}) != len(val_records):
        raise UncertaintyDecompositionError("duplicate opportunity_id in records")

    grouped: dict[tuple[str, str], list[RegimeHorizonForecast]] = {}
    for rec in val_records:
        grouped.setdefault((rec.regime, rec.horizon_label), []).append(rec)

    slices: dict[tuple[str, str], RegimeHorizonSliceMetrics] = {}
    with localcontext(_CTX):
        for key in sorted(grouped):
            regime, horizon = key
            rows = grouped[key]
            total = len(rows)
            issued = [r for r in rows if not r.abstained]
            n_issued = len(issued)
            abstention_rate = Decimal(total - n_issued) / Decimal(total)
            if n_issued == 0:
                coverage: Decimal | None = None
                mean_width: Decimal | None = None
            else:
                covered = sum(
                    1
                    for r in issued
                    if r.lower is not None
                    and r.upper is not None
                    and r.lower <= r.realised <= r.upper
                )
                widths = [
                    r.upper - r.lower for r in issued if r.lower is not None and r.upper is not None
                ]
                coverage = Decimal(covered) / Decimal(n_issued)
                mean_width = sum(widths, ZERO) / Decimal(n_issued)

            slices[key] = RegimeHorizonSliceMetrics(
                regime=regime,
                horizon_label=horizon,
                opportunity_count=total,
                issued_count=n_issued,
                abstention_rate=abstention_rate,
                empirical_coverage=coverage,
                mean_interval_width=mean_width,
            )

    return RegimeHorizonCoverageReport(
        method_name=method_name.strip(),
        uses_conformal_time_series=uses_conformal_time_series,
        dependence_assumptions=dependence_assumptions.strip(),
        slices=slices,
    )
