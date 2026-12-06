"""Uncertainty decomposition, correlated sensitivity, and regime coverage (Chapter 31.3 / F63).

Implements capability 63 (ADR-070):
- Separates measurement uncertainty, estimation uncertainty, model disagreement, and
  scenario assumptions into distinct typed representations.
- Preserves dependence across uncertain inputs (correlated revenue and margin shocks)
  via exact joint sample / Cholesky-correlated propagation rather than assuming
  independence.
- Ranks uncertain quantities by their impact on a valuation conclusion while explicitly
  recording the assumptions used to generate the ranking.
- Labels any scenario range lacking an empirically justified distribution strictly as
  ``scenario_range`` (never a probabilistic prediction interval).
- Compares empirical coverage, interval width, and abstention across ``(regime, horizon)``
  slices (including deliberate distribution shifts) and mandates explicit dependence
  assumptions for time-series conformal methods.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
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
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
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
    inputs: dict[Ref, FiniteDecimal] = Field(min_length=1)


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
        if isinstance(self.rank, bool) or self.rank < 1:
            raise UncertaintyDecompositionError("rank must be an integer >= 1")
        _check_finite(self.one_at_a_time_swing, "one_at_a_time_swing", non_negative=True)
        _check_finite(self.swing_share, "swing_share", non_negative=True)
        _check_finite(self.low_output, "low_output")
        _check_finite(self.high_output, "high_output")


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
        if isinstance(self.sample_size, bool) or self.sample_size < 2:
            raise UncertaintyDecompositionError("sample_size must be an integer >= 2")
        _check_finite(self.joint_mean, "joint_mean")
        _check_finite(self.joint_std, "joint_std", non_negative=True)
        _check_finite(self.joint_min, "joint_min")
        _check_finite(self.joint_max, "joint_max")
        if self.joint_min > self.joint_max:
            raise UncertaintyDecompositionError("joint_min cannot exceed joint_max")
        _check_finite(self.independent_std, "independent_std", non_negative=True)
        if self.dependence_std_ratio is not None:
            _check_finite(self.dependence_std_ratio, "dependence_std_ratio", non_negative=True)
        if not self.ranking or not self.ranking_assumptions:
            raise UncertaintyDecompositionError("ranking and ranking_assumptions cannot be empty")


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
        if isinstance(self.opportunity_count, bool) or self.opportunity_count < 1:
            raise UncertaintyDecompositionError("opportunity_count must be >= 1")
        if (
            isinstance(self.issued_count, bool)
            or self.issued_count < 0
            or self.issued_count > self.opportunity_count
        ):
            raise UncertaintyDecompositionError("invalid issued_count")
        _check_finite(self.abstention_rate, "abstention_rate", non_negative=True)
        if self.abstention_rate > ONE:
            raise UncertaintyDecompositionError("abstention_rate cannot exceed 1")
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
        if self.uses_conformal_time_series and not self.dependence_assumptions.strip():
            raise UncertaintyDecompositionError(
                "time-series conformal methods must state explicit dependence_assumptions"
            )
        if not self.slices:
            raise UncertaintyDecompositionError("slices cannot be empty")
        object.__setattr__(self, "slices", MappingProxyType(dict(self.slices)))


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
) -> CorrelatedSensitivityReport:
    """Propagate paired joint draws preserving dependence and rank dominant input sensitivities.

    Computes both the true joint standard deviation (preserving cross-input correlation in
    ``draws``) and an independent-marginal baseline standard deviation (combining each input's
    marginal 1D variance in quadrature around the sample mean) so correlation-driven risk
    amplification is explicitly visible.
    """
    if not subject_id.strip():
        raise UncertaintyDecompositionError("subject_id cannot be empty")
    if len(draws) < 2:
        raise UncertaintyDecompositionError("at least 2 paired draws are required")
    if not ranking_assumptions or any(not a.strip() for a in ranking_assumptions):
        raise UncertaintyDecompositionError("non-empty ranking_assumptions are required")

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
            out = model_fn(d.inputs)
            _check_finite(out, f"model_fn({d.draw_id!r})")
            joint_outputs.append(out)

        joint_mean, joint_std = _mean_and_std(joint_outputs)
        joint_min = min(joint_outputs)
        joint_max = max(joint_outputs)

        # Baseline input means for one-at-a-time sensitivity swings and independent-marginal std.
        means: dict[str, Decimal] = {}
        for name in input_names:
            vals = [d.inputs[name] for d in val_draws]
            means[name] = sum(vals, ZERO) / Decimal(len(vals))

        swings: dict[str, tuple[Decimal, Decimal, Decimal]] = {}
        indep_var_sum = ZERO
        for name in input_names:
            one_d_outputs: list[Decimal] = []
            for d in val_draws:
                pt = dict(means)
                pt[name] = d.inputs[name]
                val = model_fn(pt)
                _check_finite(val, f"model_fn_marginal({name!r})")
                one_d_outputs.append(val)
            lo = min(one_d_outputs)
            hi = max(one_d_outputs)
            swings[name] = (hi - lo, lo, hi)
            _, marginal_std = _mean_and_std(one_d_outputs)
            indep_var_sum += marginal_std * marginal_std

        indep_std = indep_var_sum.sqrt() if indep_var_sum > ZERO else ZERO
        dep_ratio: Decimal | None = (joint_std / indep_std) if indep_std > ZERO else None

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
        sample_size=len(val_draws),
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
