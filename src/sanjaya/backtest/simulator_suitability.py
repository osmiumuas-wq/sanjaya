"""Simulator suitability by intended use and dependence negative controls (Chapter 33.3 / M93).

Implements capability 93 (ADR-072):
- Freezes a ``SimulatorValidityContract`` per ``(horizon, regime, population,
  output_interpretation)`` including calibration/evaluation windows, block-resampling
  method, acceptance bounds, and minimum historical sample size.
- Evaluates marginal revenue/margin behaviour alongside within-issuer persistence,
  cross-issuer shock clustering, and joint revenue/margin contractions against both
  observed series and a deterministic regime-respecting block-bootstrap challenger.
- Supports within-regime independent circular-shift negative controls that preserve
  marginal and within-issuer serial structure while breaking common-time alignment, and
  explicitly rejects destructive negative controls (e.g. per-step i.i.d. shuffles) that
  destroy within-issuer persistence.
- Enforces that a marginal-only model cannot be admitted for ``joint_risk_probability``
  estimation while still allowing explicitly hypothetical stress scenarios, and ensures
  repeated synthetic paths never fabricate additional independent historical evidence.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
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
IntendedUse = Literal[
    "joint_risk_probability",
    "marginal_distribution",
    "hypothetical_stress_scenario",
]
SuitabilityStatus = Literal["supported", "failed", "insufficient_evidence"]
BlockResamplingMethod = Literal["moving_block", "circular_block", "stationary_block"]

_ALL_USES: frozenset[IntendedUse] = frozenset(
    {"joint_risk_probability", "marginal_distribution", "hypothetical_stress_scenario"}
)
_ALL_STATUSES: frozenset[SuitabilityStatus] = frozenset(
    {"supported", "failed", "insufficient_evidence"}
)
ZERO = Decimal("0")
ONE = Decimal("1")
NEG_ONE = Decimal("-1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class SimulatorSuitabilityError(ValueError):
    """Invalid validity contract, malformed panel, or inconsistent simulator evaluation."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise SimulatorSuitabilityError(f"{name} must be a finite Decimal")


def _check_range(value: Decimal, name: str, lo: Decimal, hi: Decimal) -> None:
    _check_finite(value, name)
    if value < lo or value > hi:
        raise SimulatorSuitabilityError(f"{name} must lie in [{lo}, {hi}]")


def _check_pos_int(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise SimulatorSuitabilityError(f"{name} must be a positive integer")


def _mean(values: Sequence[Decimal]) -> Decimal:
    if not values:
        raise SimulatorSuitabilityError("cannot compute mean of empty sequence")
    with localcontext(_CTX):
        return sum(values, ZERO) / Decimal(len(values))


def _std(values: Sequence[Decimal]) -> Decimal:
    if not values:
        raise SimulatorSuitabilityError("cannot compute std of empty sequence")
    with localcontext(_CTX):
        mu = _mean(values)
        var = sum(((v - mu) * (v - mu) for v in values), ZERO) / Decimal(len(values))
        return var.sqrt() if var > ZERO else ZERO


def _lag1_autocorr(series: Sequence[Decimal]) -> Decimal | None:
    if len(series) < 3:
        return None
    x = series[:-1]
    y = series[1:]
    with localcontext(_CTX):
        mx = _mean(x)
        my = _mean(y)
        num = sum(((a - mx) * (b - my) for a, b in zip(x, y, strict=True)), ZERO)
        dx = sum(((a - mx) * (a - mx) for a in x), ZERO)
        dy = sum(((b - my) * (b - my) for b in y), ZERO)
        denom = (dx * dy).sqrt()
        if denom == ZERO:
            return None
        val = num / denom
        return max(NEG_ONE, min(ONE, val))


class SimulatorValidityContract(_Record):
    """Frozen Chapter 33.3 suitability contract per horizon, regime, population, and use."""

    simulator_id: Ref
    simulator_version: Ref
    horizon_periods: Annotated[StrictInt, Field(ge=1, le=240)]
    regime: Ref
    population: Ref
    output_interpretation: IntendedUse
    calibration_start: date
    calibration_end: date
    evaluation_start: date
    evaluation_end: date
    block_resampling_method: BlockResamplingMethod = "circular_block"
    block_length: Annotated[StrictInt, Field(ge=2, le=60)] = 3
    min_historical_periods: Annotated[StrictInt, Field(ge=4, le=1000)] = 8
    challenger_paths: Annotated[StrictInt, Field(ge=5, le=500)] = 25
    revenue_contraction_threshold: FiniteDecimal = Decimal("-0.05")
    margin_contraction_threshold: FiniteDecimal = Decimal("-0.02")
    marginal_mean_tolerance: PositiveDecimal = Decimal("0.03")
    marginal_std_tolerance: PositiveDecimal = Decimal("0.04")
    persistence_tolerance: PositiveDecimal = Decimal("0.20")
    shock_clustering_tolerance: PositiveDecimal = Decimal("0.15")
    joint_contraction_tolerance: PositiveDecimal = Decimal("0.10")
    negative_control_persistence_tolerance: PositiveDecimal = Decimal("0.20")
    negative_control_clustering_reduction_min: PositiveDecimal = Decimal("0.10")
    random_seed: Annotated[StrictInt, Field(ge=0, le=2**31 - 1)] = 20261206

    @model_validator(mode="after")
    def _validate_windows(self) -> Self:
        if self.calibration_end < self.calibration_start:
            raise ValueError("calibration_end cannot precede calibration_start")
        if self.evaluation_end < self.evaluation_start:
            raise ValueError("evaluation_end cannot precede evaluation_start")
        if self.evaluation_start <= self.calibration_end:
            raise ValueError("evaluation_start must strictly follow calibration_end")
        return self


class PanelObservation(_Record):
    """Single issuer-period revenue growth and margin change observation."""

    issuer_id: Ref
    period_index: Annotated[StrictInt, Field(ge=0)]
    observed_on: date
    regime: Ref
    revenue_growth: FiniteDecimal
    margin_change: FiniteDecimal


class IssuerHistoryPanel(_Record):
    """Aligned multi-issuer panel within declared regime boundaries."""

    panel_id: Ref
    observations: tuple[PanelObservation, ...] = Field(min_length=4)

    @model_validator(mode="after")
    def _validate_panel(self) -> Self:
        seen: set[tuple[str, int]] = set()
        by_issuer: dict[str, list[PanelObservation]] = {}
        period_regimes: dict[int, set[str]] = {}
        period_dates: dict[int, set[date]] = {}
        for obs in self.observations:
            key = (obs.issuer_id, obs.period_index)
            if key in seen:
                raise ValueError(f"duplicate observation key {key!r}")
            seen.add(key)
            by_issuer.setdefault(obs.issuer_id, []).append(obs)
            period_regimes.setdefault(obs.period_index, set()).add(obs.regime)
            period_dates.setdefault(obs.period_index, set()).add(obs.observed_on)

        if len(by_issuer) < 2:
            raise ValueError("panel requires at least two issuers to measure cross-issuer shocks")

        ref_periods = sorted({obs.period_index for obs in self.observations})
        if len(ref_periods) < 3:
            raise ValueError("panel requires at least three periods to measure persistence")
        expected_contiguous = list(range(ref_periods[0], ref_periods[0] + len(ref_periods)))
        if ref_periods != expected_contiguous:
            raise ValueError("period_index values must be contiguous across the panel")

        for issuer_id, rows in by_issuer.items():
            issuer_periods = sorted(r.period_index for r in rows)
            if issuer_periods != ref_periods:
                raise ValueError(
                    f"issuer {issuer_id!r} does not cover the full aligned period grid"
                )

        for p_idx, regimes in period_regimes.items():
            if len(regimes) != 1:
                raise ValueError(f"period {p_idx} carries conflicting regime labels")
        for p_idx, dates in period_dates.items():
            if len(dates) != 1:
                raise ValueError(f"period {p_idx} carries conflicting observed_on dates")

        ordered_dates = [next(iter(period_dates[p])) for p in ref_periods]
        if any(b <= a for a, b in itertools.pairwise(ordered_dates)):
            raise ValueError("observed_on dates must strictly increase with period_index")
        return self

    @property
    def issuer_ids(self) -> tuple[str, ...]:
        return tuple(sorted({obs.issuer_id for obs in self.observations}))

    @property
    def period_indices(self) -> tuple[int, ...]:
        return tuple(sorted({obs.period_index for obs in self.observations}))

    @property
    def period_count(self) -> int:
        return len(self.period_indices)

    @property
    def issuer_count(self) -> int:
        return len(self.issuer_ids)


@dataclass(frozen=True)
class PanelStatistics:
    """Marginal, persistence, cross-issuer shock clustering, and joint-contraction metrics."""

    marginal_revenue_mean: Decimal
    marginal_revenue_std: Decimal
    marginal_margin_mean: Decimal
    marginal_margin_std: Decimal
    within_issuer_revenue_persistence: Decimal
    within_issuer_margin_persistence: Decimal
    cross_issuer_shock_clustering: Decimal
    joint_revenue_margin_contraction_rate: Decimal

    def __post_init__(self) -> None:
        _check_finite(self.marginal_revenue_mean, "marginal_revenue_mean")
        _check_finite(self.marginal_margin_mean, "marginal_margin_mean")
        _check_finite(self.marginal_revenue_std, "marginal_revenue_std")
        _check_finite(self.marginal_margin_std, "marginal_margin_std")
        if self.marginal_revenue_std < ZERO or self.marginal_margin_std < ZERO:
            raise SimulatorSuitabilityError("standard deviations cannot be negative")
        _check_range(
            self.within_issuer_revenue_persistence,
            "within_issuer_revenue_persistence",
            NEG_ONE,
            ONE,
        )
        _check_range(
            self.within_issuer_margin_persistence,
            "within_issuer_margin_persistence",
            NEG_ONE,
            ONE,
        )
        _check_range(self.cross_issuer_shock_clustering, "cross_issuer_shock_clustering", ZERO, ONE)
        _check_range(
            self.joint_revenue_margin_contraction_rate,
            "joint_revenue_margin_contraction_rate",
            ZERO,
            ONE,
        )


@dataclass(frozen=True)
class NegativeControlResult:
    """Verification of a common-time negative control against observed panel statistics."""

    control_kind: str
    valid_negative_control: bool
    marginal_preserved: bool
    persistence_preserved: bool
    clustering_materially_reduced: bool
    observed_clustering: Decimal
    control_clustering: Decimal
    clustering_reduction: Decimal
    observed_revenue_persistence: Decimal
    control_revenue_persistence: Decimal
    observed_margin_persistence: Decimal
    control_margin_persistence: Decimal
    rejection_reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.control_kind.strip():
            raise SimulatorSuitabilityError("control_kind cannot be empty")
        expected_valid = (
            self.marginal_preserved
            and self.persistence_preserved
            and self.clustering_materially_reduced
        )
        if self.valid_negative_control is not expected_valid:
            raise SimulatorSuitabilityError(
                "valid_negative_control contradicts component check flags"
            )
        if self.valid_negative_control and self.rejection_reasons:
            raise SimulatorSuitabilityError("valid negative control cannot carry rejection_reasons")
        if not self.valid_negative_control and not self.rejection_reasons:
            raise SimulatorSuitabilityError("invalid negative control must state rejection_reasons")
        _check_range(self.observed_clustering, "observed_clustering", ZERO, ONE)
        _check_range(self.control_clustering, "control_clustering", ZERO, ONE)
        _check_finite(self.clustering_reduction, "clustering_reduction")
        _check_range(
            self.observed_revenue_persistence, "observed_revenue_persistence", NEG_ONE, ONE
        )
        _check_range(self.control_revenue_persistence, "control_revenue_persistence", NEG_ONE, ONE)
        _check_range(self.observed_margin_persistence, "observed_margin_persistence", NEG_ONE, ONE)
        _check_range(self.control_margin_persistence, "control_margin_persistence", NEG_ONE, ONE)


@dataclass(frozen=True)
class SimulatorSuitabilityReport:
    """Suitability verdict per intended use with historical sample size and uncertainty."""

    simulator_id: str
    simulator_version: str
    declared_use: IntendedUse
    declared_use_status: SuitabilityStatus
    intended_use_statuses: Mapping[IntendedUse, SuitabilityStatus]
    historical_sample_size: int
    synthetic_path_count: int
    historical_standard_error_factor: Decimal
    marginal_passed: bool
    persistence_passed: bool
    shock_clustering_passed: bool
    joint_contraction_passed: bool
    observed_stats: PanelStatistics
    candidate_stats: PanelStatistics
    challenger_stats: PanelStatistics
    negative_control: NegativeControlResult
    failure_reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.simulator_id.strip() or not self.simulator_version.strip():
            raise SimulatorSuitabilityError("simulator_id and simulator_version cannot be empty")
        frozen_statuses: dict[IntendedUse, SuitabilityStatus] = dict(self.intended_use_statuses)
        if set(frozen_statuses) != _ALL_USES:
            raise SimulatorSuitabilityError(
                "intended_use_statuses must cover all three IntendedUse categories"
            )
        for status_val in frozen_statuses.values():
            if status_val not in _ALL_STATUSES:
                raise SimulatorSuitabilityError(f"invalid SuitabilityStatus: {status_val!r}")
        object.__setattr__(self, "intended_use_statuses", MappingProxyType(frozen_statuses))

        if self.declared_use not in _ALL_USES:
            raise SimulatorSuitabilityError(f"invalid declared_use: {self.declared_use!r}")
        if self.declared_use_status != frozen_statuses[self.declared_use]:
            raise SimulatorSuitabilityError(
                "declared_use_status must match intended_use_statuses[declared_use]"
            )
        _check_pos_int(self.historical_sample_size, "historical_sample_size")
        _check_pos_int(self.synthetic_path_count, "synthetic_path_count")
        _check_finite(self.historical_standard_error_factor, "historical_standard_error_factor")
        if self.historical_standard_error_factor <= ZERO:
            raise SimulatorSuitabilityError("historical_standard_error_factor must be positive")
        # Hard M93 invariant: joint_risk_probability CANNOT be supported without ALL checks.
        if frozen_statuses["joint_risk_probability"] == "supported" and not (
            self.marginal_passed
            and self.persistence_passed
            and self.shock_clustering_passed
            and self.joint_contraction_passed
            and self.negative_control.valid_negative_control
        ):
            raise SimulatorSuitabilityError(
                "joint_risk_probability cannot be supported unless marginal, dependence, "
                "and negative-control checks all pass"
            )


def _panel_grid(
    panel: IssuerHistoryPanel,
) -> tuple[tuple[str, ...], tuple[int, ...], dict[tuple[str, int], PanelObservation]]:
    issuers = panel.issuer_ids
    periods = panel.period_indices
    grid = {(o.issuer_id, o.period_index): o for o in panel.observations}
    return issuers, periods, grid


def _regime_blocks(
    periods: tuple[int, ...],
    period_regime: dict[int, str],
) -> list[list[int]]:
    blocks: list[list[int]] = []
    for p in periods:
        if not blocks or period_regime[blocks[-1][0]] != period_regime[p]:
            blocks.append([p])
        else:
            blocks[-1].append(p)
    return blocks


def compute_panel_statistics(
    panel: IssuerHistoryPanel,
    *,
    revenue_contraction_threshold: Decimal,
    margin_contraction_threshold: Decimal,
) -> PanelStatistics:
    """Compute marginal, within-issuer persistence, cross-issuer clustering, and joint stats."""
    panel = IssuerHistoryPanel.model_validate(panel)
    _check_finite(revenue_contraction_threshold, "revenue_contraction_threshold")
    _check_finite(margin_contraction_threshold, "margin_contraction_threshold")

    issuers, periods, grid = _panel_grid(panel)
    revs = [grid[(i, p)].revenue_growth for i in issuers for p in periods]
    margins = [grid[(i, p)].margin_change for i in issuers for p in periods]

    rev_acfs: list[Decimal] = []
    margin_acfs: list[Decimal] = []
    for i in issuers:
        r_series = [grid[(i, p)].revenue_growth for p in periods]
        m_series = [grid[(i, p)].margin_change for p in periods]
        r_acf = _lag1_autocorr(r_series)
        m_acf = _lag1_autocorr(m_series)
        if r_acf is None or m_acf is None:
            raise SimulatorSuitabilityError(
                f"issuer {i!r} has zero-variance revenue or margin series; cannot compute "
                "within-issuer persistence"
            )
        rev_acfs.append(r_acf)
        margin_acfs.append(m_acf)

    n_issuers = len(issuers)
    total_pairs = Decimal(n_issuers * (n_issuers - 1) // 2)
    with localcontext(_CTX):
        period_pair_rates: list[Decimal] = []
        for p in periods:
            k_t = sum(
                1 for i in issuers if grid[(i, p)].revenue_growth <= revenue_contraction_threshold
            )
            co_pairs = Decimal(k_t * (k_t - 1) // 2)
            period_pair_rates.append(co_pairs / total_pairs)

        joint_hits = sum(
            1
            for i in issuers
            for p in periods
            if grid[(i, p)].revenue_growth <= revenue_contraction_threshold
            and grid[(i, p)].margin_change <= margin_contraction_threshold
        )
        joint_rate = Decimal(joint_hits) / Decimal(len(issuers) * len(periods))

    return PanelStatistics(
        marginal_revenue_mean=_mean(revs),
        marginal_revenue_std=_std(revs),
        marginal_margin_mean=_mean(margins),
        marginal_margin_std=_std(margins),
        within_issuer_revenue_persistence=_mean(rev_acfs),
        within_issuer_margin_persistence=_mean(margin_acfs),
        cross_issuer_shock_clustering=_mean(period_pair_rates),
        joint_revenue_margin_contraction_rate=joint_rate,
    )


def _validate_seed(seed: int) -> None:
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise SimulatorSuitabilityError("seed must be a non-negative integer")


def build_circular_shift_negative_control(
    panel: IssuerHistoryPanel,
    *,
    seed: int,
) -> IssuerHistoryPanel:
    """Independently circular-shift each issuer within declared contiguous regime blocks.

    Preserves each issuer's marginal distribution, joint revenue/margin co-movement, and
    within-issuer serial persistence while disrupting cross-issuer common-time alignment.
    """
    panel = IssuerHistoryPanel.model_validate(panel)
    _validate_seed(seed)
    rng = random.Random(seed)  # noqa: S311
    issuers, periods, grid = _panel_grid(panel)
    period_regime = {p: grid[(issuers[0], p)].regime for p in periods}
    period_date = {p: grid[(issuers[0], p)].observed_on for p in periods}
    blocks = _regime_blocks(periods, period_regime)

    new_obs: list[PanelObservation] = []
    for block in blocks:
        block_len = len(block)
        if block_len <= 1:
            shifts = [0] * len(issuers)
        elif len(issuers) <= block_len:
            # Draw distinct per-issuer shifts independently from the seed while guaranteeing
            # issuers are dispersed across distinct offsets (breaking common-time alignment).
            shifts = rng.sample(range(block_len), len(issuers))
        else:
            # Balanced coverage of all offsets shuffled by the seed.
            pool = [k % block_len for k in range(len(issuers))]
            rng.shuffle(pool)
            shifts = pool

        for issuer_id, shift in zip(issuers, shifts, strict=True):
            for pos, target_period in enumerate(block):
                src_period = block[(pos - shift) % block_len]
                src = grid[(issuer_id, src_period)]
                new_obs.append(
                    PanelObservation(
                        issuer_id=issuer_id,
                        period_index=target_period,
                        observed_on=period_date[target_period],
                        regime=period_regime[target_period],
                        revenue_growth=src.revenue_growth,
                        margin_change=src.margin_change,
                    )
                )

    return IssuerHistoryPanel(
        panel_id=f"{panel.panel_id}-circular-shift-negctrl",
        observations=tuple(new_obs),
    )


def build_iid_shuffle_negative_control(
    panel: IssuerHistoryPanel,
    *,
    seed: int,
) -> IssuerHistoryPanel:
    """Destructive per-step i.i.d. shuffle within regime blocks (for rejection testing).

    Destroys within-issuer lag-1 persistence; ``evaluate_negative_control`` must reject
    this transformation when persistence matters to the comparison.
    """
    panel = IssuerHistoryPanel.model_validate(panel)
    _validate_seed(seed)
    rng = random.Random(seed)  # noqa: S311
    issuers, periods, grid = _panel_grid(panel)
    period_regime = {p: grid[(issuers[0], p)].regime for p in periods}
    period_date = {p: grid[(issuers[0], p)].observed_on for p in periods}
    blocks = _regime_blocks(periods, period_regime)

    new_obs: list[PanelObservation] = []
    for block in blocks:
        for issuer_id in issuers:
            shuffled = list(block)
            rng.shuffle(shuffled)
            for target_period, src_period in zip(block, shuffled, strict=True):
                src = grid[(issuer_id, src_period)]
                new_obs.append(
                    PanelObservation(
                        issuer_id=issuer_id,
                        period_index=target_period,
                        observed_on=period_date[target_period],
                        regime=period_regime[target_period],
                        revenue_growth=src.revenue_growth,
                        margin_change=src.margin_change,
                    )
                )

    return IssuerHistoryPanel(
        panel_id=f"{panel.panel_id}-iid-shuffle-negctrl",
        observations=tuple(new_obs),
    )


def evaluate_negative_control(
    observed_panel: IssuerHistoryPanel,
    control_panel: IssuerHistoryPanel,
    contract: SimulatorValidityContract,
    *,
    control_kind: str = "circular_shift",
) -> NegativeControlResult:
    """Verify a negative control retains marginal & serial structure and reduces clustering."""
    observed_panel = IssuerHistoryPanel.model_validate(observed_panel)
    control_panel = IssuerHistoryPanel.model_validate(control_panel)
    contract = SimulatorValidityContract.model_validate(contract)

    if (
        observed_panel.issuer_ids != control_panel.issuer_ids
        or observed_panel.period_indices != control_panel.period_indices
    ):
        raise SimulatorSuitabilityError(
            "negative control panel must share exact issuer_ids and period_indices with observed"
        )

    obs_grid = {(o.issuer_id, o.period_index): o for o in observed_panel.observations}
    ctrl_grid = {(o.issuer_id, o.period_index): o for o in control_panel.observations}
    for key, obs in obs_grid.items():
        if ctrl_grid[key].regime != obs.regime:
            raise SimulatorSuitabilityError(f"negative control crossed regime boundary at {key!r}")

    obs_stats = compute_panel_statistics(
        observed_panel,
        revenue_contraction_threshold=contract.revenue_contraction_threshold,
        margin_contraction_threshold=contract.margin_contraction_threshold,
    )
    ctrl_stats = compute_panel_statistics(
        control_panel,
        revenue_contraction_threshold=contract.revenue_contraction_threshold,
        margin_contraction_threshold=contract.margin_contraction_threshold,
    )

    reasons: list[str] = []
    with localcontext(_CTX):
        marginal_ok = (
            abs(obs_stats.marginal_revenue_mean - ctrl_stats.marginal_revenue_mean)
            <= contract.marginal_mean_tolerance
            and abs(obs_stats.marginal_revenue_std - ctrl_stats.marginal_revenue_std)
            <= contract.marginal_std_tolerance
            and abs(obs_stats.marginal_margin_mean - ctrl_stats.marginal_margin_mean)
            <= contract.marginal_mean_tolerance
            and abs(obs_stats.marginal_margin_std - ctrl_stats.marginal_margin_std)
            <= contract.marginal_std_tolerance
        )
        if not marginal_ok:
            reasons.append("marginal_statistics_altered")

        persistence_ok = (
            abs(
                obs_stats.within_issuer_revenue_persistence
                - ctrl_stats.within_issuer_revenue_persistence
            )
            <= contract.negative_control_persistence_tolerance
            and abs(
                obs_stats.within_issuer_margin_persistence
                - ctrl_stats.within_issuer_margin_persistence
            )
            <= contract.negative_control_persistence_tolerance
        )
        if not persistence_ok:
            reasons.append("destroyed_within_issuer_persistence")

        reduction = (
            obs_stats.cross_issuer_shock_clustering - ctrl_stats.cross_issuer_shock_clustering
        )
        clustering_reduced = reduction >= contract.negative_control_clustering_reduction_min
        if not clustering_reduced:
            reasons.append("insufficient_shared_timing_reduction")

    return NegativeControlResult(
        control_kind=control_kind,
        valid_negative_control=marginal_ok and persistence_ok and clustering_reduced,
        marginal_preserved=marginal_ok,
        persistence_preserved=persistence_ok,
        clustering_materially_reduced=clustering_reduced,
        observed_clustering=obs_stats.cross_issuer_shock_clustering,
        control_clustering=ctrl_stats.cross_issuer_shock_clustering,
        clustering_reduction=reduction,
        observed_revenue_persistence=obs_stats.within_issuer_revenue_persistence,
        control_revenue_persistence=ctrl_stats.within_issuer_revenue_persistence,
        observed_margin_persistence=obs_stats.within_issuer_margin_persistence,
        control_margin_persistence=ctrl_stats.within_issuer_margin_persistence,
        rejection_reasons=tuple(reasons),
    )


def _sample_block_indices(
    block: Sequence[int],
    *,
    method: BlockResamplingMethod,
    block_length: int,
    rng: random.Random,
) -> list[int]:
    n = len(block)
    b_len = min(block_length, n)
    sampled: list[int] = []
    while len(sampled) < n:
        if method == "moving_block":
            max_start = max(0, n - b_len)
            start_pos = rng.randint(0, max_start)
            chunk = [block[start_pos + k] for k in range(b_len)]
        elif method == "stationary_block":
            start_pos = rng.randrange(n)
            p_stop = 1.0 / b_len
            chunk = []
            cur = start_pos
            while len(chunk) < n - len(sampled):
                chunk.append(block[cur % n])
                cur += 1
                if rng.random() < p_stop:
                    break
        else:  # circular_block
            start_pos = rng.randrange(n)
            chunk = [block[(start_pos + k) % n] for k in range(b_len)]
        sampled.extend(chunk)
    return sampled[:n]


def build_block_bootstrap_challenger(
    observed_panel: IssuerHistoryPanel,
    contract: SimulatorValidityContract,
) -> tuple[IssuerHistoryPanel, ...]:
    """Generate deterministic regime-respecting block-bootstrap challenger paths."""
    observed_panel = IssuerHistoryPanel.model_validate(observed_panel)
    contract = SimulatorValidityContract.model_validate(contract)
    rng = random.Random(contract.random_seed)  # noqa: S311
    issuers, periods, grid = _panel_grid(observed_panel)
    period_regime = {p: grid[(issuers[0], p)].regime for p in periods}
    period_date = {p: grid[(issuers[0], p)].observed_on for p in periods}
    blocks = _regime_blocks(periods, period_regime)

    paths: list[IssuerHistoryPanel] = []
    for path_idx in range(contract.challenger_paths):
        candidate_panel: IssuerHistoryPanel | None = None
        # Retry up to 20 times if a random draw lands on a zero-variance resampled path.
        for _attempt in range(20):
            sampled_src_periods: list[int] = []
            for block in blocks:
                sampled_src_periods.extend(
                    _sample_block_indices(
                        block,
                        method=contract.block_resampling_method,
                        block_length=contract.block_length,
                        rng=rng,
                    )
                )
            obs_list: list[PanelObservation] = []
            for target_period, src_period in zip(periods, sampled_src_periods, strict=True):
                for issuer_id in issuers:
                    src = grid[(issuer_id, src_period)]
                    obs_list.append(
                        PanelObservation(
                            issuer_id=issuer_id,
                            period_index=target_period,
                            observed_on=period_date[target_period],
                            regime=period_regime[target_period],
                            revenue_growth=src.revenue_growth,
                            margin_change=src.margin_change,
                        )
                    )
            panel = IssuerHistoryPanel(
                panel_id=f"{observed_panel.panel_id}-bootstrap-{path_idx}",
                observations=tuple(obs_list),
            )
            try:
                compute_panel_statistics(
                    panel,
                    revenue_contraction_threshold=contract.revenue_contraction_threshold,
                    margin_contraction_threshold=contract.margin_contraction_threshold,
                )
            except SimulatorSuitabilityError:
                continue
            candidate_panel = panel
            break
        if candidate_panel is None:
            raise SimulatorSuitabilityError(
                "block-bootstrap challenger failed to sample a non-degenerate path after 20 retries"
            )
        paths.append(candidate_panel)
    return tuple(paths)


def _aggregate_path_stats(
    paths: Sequence[IssuerHistoryPanel],
    *,
    revenue_contraction_threshold: Decimal,
    margin_contraction_threshold: Decimal,
) -> PanelStatistics:
    per_path = [
        compute_panel_statistics(
            p,
            revenue_contraction_threshold=revenue_contraction_threshold,
            margin_contraction_threshold=margin_contraction_threshold,
        )
        for p in paths
    ]
    return PanelStatistics(
        marginal_revenue_mean=_mean([s.marginal_revenue_mean for s in per_path]),
        marginal_revenue_std=_mean([s.marginal_revenue_std for s in per_path]),
        marginal_margin_mean=_mean([s.marginal_margin_mean for s in per_path]),
        marginal_margin_std=_mean([s.marginal_margin_std for s in per_path]),
        within_issuer_revenue_persistence=_mean(
            [s.within_issuer_revenue_persistence for s in per_path]
        ),
        within_issuer_margin_persistence=_mean(
            [s.within_issuer_margin_persistence for s in per_path]
        ),
        cross_issuer_shock_clustering=_mean([s.cross_issuer_shock_clustering for s in per_path]),
        joint_revenue_margin_contraction_rate=_mean(
            [s.joint_revenue_margin_contraction_rate for s in per_path]
        ),
    )


def evaluate_simulator_suitability(
    contract: SimulatorValidityContract,
    observed_panel: IssuerHistoryPanel,
    simulated_paths: Sequence[IssuerHistoryPanel],
    *,
    negative_control_panel: IssuerHistoryPanel | None = None,
    negative_control_kind: str = "circular_shift",
) -> SimulatorSuitabilityReport:
    """Evaluate simulator suitability per intended use against observations and bootstrap.

    Hard rules enforced:
    - A model passing only marginal checks cannot be admitted for ``joint_risk_probability``.
    - A failed probability model may still support ``hypothetical_stress_scenario``.
    - Repeated synthetic paths cannot create additional independent historical evidence:
      ``historical_sample_size`` and ``historical_standard_error_factor`` depend strictly
      on observed history, never on ``len(simulated_paths)``.
    - Challenger statistics from the block-bootstrap baseline are reported alongside
      candidate statistics for diagnostic comparison.
    """
    contract = SimulatorValidityContract.model_validate(contract)
    observed_panel = IssuerHistoryPanel.model_validate(observed_panel)
    if not simulated_paths:
        raise SimulatorSuitabilityError("simulated_paths cannot be empty")
    validated_paths = tuple(IssuerHistoryPanel.model_validate(p) for p in simulated_paths)

    if observed_panel.period_count < contract.horizon_periods:
        raise SimulatorSuitabilityError(
            f"observed_panel has {observed_panel.period_count} periods < "
            f"contract.horizon_periods={contract.horizon_periods}"
        )

    for obs in observed_panel.observations:
        if obs.observed_on < contract.evaluation_start or obs.observed_on > contract.evaluation_end:
            raise SimulatorSuitabilityError(
                "observed_panel contains observations outside the frozen evaluation window"
            )
        if obs.regime != contract.regime:
            raise SimulatorSuitabilityError(
                f"observed_panel regime {obs.regime!r} does not match contract {contract.regime!r}"
            )

    for path in validated_paths:
        if path.issuer_count != observed_panel.issuer_count:
            raise SimulatorSuitabilityError(
                "simulated path issuer_count must match observed_panel issuer_count"
            )
        if path.period_count != observed_panel.period_count:
            raise SimulatorSuitabilityError(
                "simulated path period_count must match observed_panel period_count"
            )
        for obs in path.observations:
            if obs.regime != contract.regime:
                raise SimulatorSuitabilityError(
                    f"simulated path {path.panel_id!r} regime {obs.regime!r} "
                    f"does not match contract {contract.regime!r}"
                )
            if obs.observed_on <= contract.calibration_end:
                raise SimulatorSuitabilityError(
                    f"simulated path {path.panel_id!r} leaks observations inside the "
                    "calibration window"
                )

    obs_stats = compute_panel_statistics(
        observed_panel,
        revenue_contraction_threshold=contract.revenue_contraction_threshold,
        margin_contraction_threshold=contract.margin_contraction_threshold,
    )
    cand_stats = _aggregate_path_stats(
        validated_paths,
        revenue_contraction_threshold=contract.revenue_contraction_threshold,
        margin_contraction_threshold=contract.margin_contraction_threshold,
    )
    challenger_paths = build_block_bootstrap_challenger(observed_panel, contract)
    challenger_stats = _aggregate_path_stats(
        challenger_paths,
        revenue_contraction_threshold=contract.revenue_contraction_threshold,
        margin_contraction_threshold=contract.margin_contraction_threshold,
    )

    neg_panel = (
        build_circular_shift_negative_control(observed_panel, seed=contract.random_seed)
        if negative_control_panel is None
        else negative_control_panel
    )
    neg_result = evaluate_negative_control(
        observed_panel,
        neg_panel,
        contract,
        control_kind=negative_control_kind,
    )

    historical_n = observed_panel.period_count
    with localcontext(_CTX):
        se_factor = ONE / Decimal(historical_n).sqrt()
        marginal_ok = (
            abs(obs_stats.marginal_revenue_mean - cand_stats.marginal_revenue_mean)
            <= contract.marginal_mean_tolerance
            and abs(obs_stats.marginal_revenue_std - cand_stats.marginal_revenue_std)
            <= contract.marginal_std_tolerance
            and abs(obs_stats.marginal_margin_mean - cand_stats.marginal_margin_mean)
            <= contract.marginal_mean_tolerance
            and abs(obs_stats.marginal_margin_std - cand_stats.marginal_margin_std)
            <= contract.marginal_std_tolerance
        )
        persistence_ok = (
            abs(
                obs_stats.within_issuer_revenue_persistence
                - cand_stats.within_issuer_revenue_persistence
            )
            <= contract.persistence_tolerance
            and abs(
                obs_stats.within_issuer_margin_persistence
                - cand_stats.within_issuer_margin_persistence
            )
            <= contract.persistence_tolerance
        )
        clustering_ok = (
            abs(obs_stats.cross_issuer_shock_clustering - cand_stats.cross_issuer_shock_clustering)
            <= contract.shock_clustering_tolerance
        )
        joint_ok = (
            abs(
                obs_stats.joint_revenue_margin_contraction_rate
                - cand_stats.joint_revenue_margin_contraction_rate
            )
            <= contract.joint_contraction_tolerance
        )

    failures: list[str] = []
    if historical_n < contract.min_historical_periods:
        failures.append(
            f"insufficient_historical_periods ({historical_n} < {contract.min_historical_periods})"
        )
    if not marginal_ok:
        failures.append("marginal_distribution_mismatch")
    if not persistence_ok:
        failures.append("within_issuer_persistence_mismatch")
    if not clustering_ok:
        failures.append("cross_issuer_shock_clustering_mismatch")
    if not joint_ok:
        failures.append("joint_revenue_margin_contraction_mismatch")
    if not neg_result.valid_negative_control:
        failures.append("invalid_negative_control:" + ",".join(neg_result.rejection_reasons))

    statuses: dict[IntendedUse, SuitabilityStatus]
    if historical_n < contract.min_historical_periods:
        statuses = {
            "marginal_distribution": "insufficient_evidence",
            "joint_risk_probability": "insufficient_evidence",
            "hypothetical_stress_scenario": "supported",
        }
    else:
        marginal_status: SuitabilityStatus = "supported" if marginal_ok else "failed"
        if not marginal_ok or not (persistence_ok and clustering_ok and joint_ok):
            joint_status: SuitabilityStatus = "failed"
        elif not neg_result.valid_negative_control:
            joint_status = "insufficient_evidence"
        else:
            joint_status = "supported"
        statuses = {
            "marginal_distribution": marginal_status,
            "joint_risk_probability": joint_status,
            "hypothetical_stress_scenario": "supported",
        }

    return SimulatorSuitabilityReport(
        simulator_id=contract.simulator_id,
        simulator_version=contract.simulator_version,
        declared_use=contract.output_interpretation,
        declared_use_status=statuses[contract.output_interpretation],
        intended_use_statuses=statuses,
        historical_sample_size=historical_n,
        synthetic_path_count=len(validated_paths),
        historical_standard_error_factor=se_factor,
        marginal_passed=marginal_ok,
        persistence_passed=persistence_ok,
        shock_clustering_passed=clustering_ok,
        joint_contraction_passed=joint_ok,
        observed_stats=obs_stats,
        candidate_stats=cand_stats,
        challenger_stats=challenger_stats,
        negative_control=neg_result,
        failure_reasons=tuple(failures),
    )
