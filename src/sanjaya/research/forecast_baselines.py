"""L15 honest operational forecast baselines, archive immutability, and horizon scoring."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]

BaselineKind = Literal["last_value", "seasonal_naive"]
SeasonalityKind = Literal["nonseasonal", "seasonal"]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ForecastBaselineError(ValueError):
    """Invalid baseline seasonality assumption, mismatched mask/origin, or history rewrite."""


def _check_finite(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ForecastBaselineError(f"{name} must be a finite Decimal")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class FrozenBaselineSpec(_Record):
    """Predeclared operational baseline frozen prior to evaluation comparisons."""

    baseline_id: Ref
    baseline_kind: BaselineKind
    target_definition: Ref
    target_seasonality: SeasonalityKind
    seasonal_period: StrictInt | None = Field(default=None, ge=2, le=366)
    frozen_at: Clock

    @model_validator(mode="after")
    def _validate_seasonality_contract(self) -> Self:
        if self.baseline_kind == "seasonal_naive":
            if self.target_seasonality == "nonseasonal":
                raise ValueError("cannot impose seasonal_naive assumption on a nonseasonal target")
            if self.seasonal_period is None:
                raise ValueError("seasonal_naive baseline requires seasonal_period >= 2")
        elif self.seasonal_period is not None:
            raise ValueError("last_value baseline cannot set a seasonal_period")
        return self


class PairedForecastEntry(_Record):
    """Paired candidate and frozen baseline predictions with explicit origin/horizon/maturity."""

    entry_id: Ref
    entity_id: Ref
    target_definition: Ref
    origin_at: Clock
    horizon: StrictInt = Field(ge=1)
    matured: StrictBool
    candidate_target_definition: Ref
    candidate_origin_at: Clock
    candidate_horizon: StrictInt = Field(ge=1)
    candidate_matured: StrictBool
    candidate_forecast: FiniteDecimal
    baseline_forecast: FiniteDecimal
    realised_value: FiniteDecimal | None = None

    @model_validator(mode="after")
    def _validate_realised(self) -> Self:
        if self.matured and self.realised_value is None:
            raise ValueError("matured observation must carry realised_value")
        if not self.matured and self.realised_value is not None:
            raise ValueError("immature observation cannot carry realised_value")
        return self


@dataclass(frozen=True)
class ArchivedForecast:
    """Immutable historical forecast record sealed by (entity, target, origin, horizon)."""

    entity_id: str
    target_definition: str
    origin_at: datetime
    horizon: int
    forecast_value: Decimal
    recorded_at: datetime


class ImmutableForecastArchive:
    """Append-only archive preventing later revisions from rewriting an existing old forecast."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str, datetime, int], ArchivedForecast] = {}

    def record_forecast(
        self,
        *,
        entity_id: str,
        target_definition: str,
        origin_at: datetime,
        horizon: int,
        forecast_value: Decimal,
        recorded_at: datetime,
    ) -> ArchivedForecast:
        clean_entity = entity_id.strip()
        clean_target = target_definition.strip()
        if not clean_entity or not clean_target:
            raise ForecastBaselineError("entity_id and target_definition cannot be empty")
        if origin_at.tzinfo is None or origin_at.utcoffset() is None:
            raise ForecastBaselineError("origin_at must be timezone-aware")
        if recorded_at.tzinfo is None or recorded_at.utcoffset() is None:
            raise ForecastBaselineError("recorded_at must be timezone-aware")
        if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
            raise ForecastBaselineError("horizon must be an integer >= 1")
        _check_finite(forecast_value, "forecast_value")

        origin_utc = origin_at.astimezone(UTC)
        rec_utc = recorded_at.astimezone(UTC)
        key = (clean_entity, clean_target, origin_utc, horizon)
        if key in self._records:
            raise ForecastBaselineError(
                f"later revision cannot rewrite archived forecast for key {key!r}"
            )
        entry = ArchivedForecast(
            entity_id=clean_entity,
            target_definition=clean_target,
            origin_at=origin_utc,
            horizon=horizon,
            forecast_value=forecast_value,
            recorded_at=rec_utc,
        )
        self._records[key] = entry
        return entry

    def get(
        self,
        *,
        entity_id: str,
        target_definition: str,
        origin_at: datetime,
        horizon: int,
    ) -> ArchivedForecast | None:
        if origin_at.tzinfo is None or origin_at.utcoffset() is None:
            raise ForecastBaselineError("origin_at must be timezone-aware")
        key = (entity_id.strip(), target_definition.strip(), origin_at.astimezone(UTC), horizon)
        return self._records.get(key)


@dataclass(frozen=True)
class HorizonErrorSummary:
    """Forecast error and maturity coverage for one prediction horizon."""

    horizon: int
    total_count: int
    matured_count: int
    coverage: Decimal
    candidate_mae: Decimal | None
    baseline_mae: Decimal | None
    mae_improvement: Decimal | None


@dataclass(frozen=True)
class BaselineComparisonReport:
    """Horizon-by-horizon comparison between candidate and frozen operational baseline."""

    baseline_id: str
    target_definition: str
    total_entries: int
    total_matured: int
    overall_coverage: Decimal
    by_horizon: Mapping[int, HorizonErrorSummary]

    def __post_init__(self) -> None:
        frozen_h = dict(self.by_horizon)
        object.__setattr__(self, "by_horizon", MappingProxyType(frozen_h))


def generate_baseline_forecasts(
    history_values: Sequence[Decimal],
    spec: FrozenBaselineSpec,
    *,
    horizons: Sequence[int],
) -> Mapping[int, Decimal]:
    """Generate exact last-value or seasonal-naive forecasts across requested horizons."""
    spec = FrozenBaselineSpec.model_validate(spec)
    if not history_values:
        raise ForecastBaselineError("history_values cannot be empty")
    for idx, val in enumerate(history_values):
        _check_finite(val, f"history_values[{idx}]")
    if not horizons:
        raise ForecastBaselineError("horizons cannot be empty")
    unique_h = sorted(set(horizons))
    if len(unique_h) != len(list(horizons)):
        raise ForecastBaselineError("duplicate horizons")
    for h in unique_h:
        if isinstance(h, bool) or not isinstance(h, int) or h < 1:
            raise ForecastBaselineError("every horizon must be an integer >= 1")

    out: dict[int, Decimal] = {}
    if spec.baseline_kind == "last_value":
        last = history_values[-1]
        for h in unique_h:
            out[h] = last
    else:
        period = spec.seasonal_period
        if period is None:
            raise ForecastBaselineError("seasonal_naive requires seasonal_period")
        if len(history_values) < period:
            raise ForecastBaselineError(
                f"history length {len(history_values)} shorter than seasonal_period {period}"
            )
        for h in unique_h:
            idx = -period + ((h - 1) % period)
            out[h] = history_values[idx]
    return MappingProxyType(out)


def compare_against_frozen_baseline(
    entries: Sequence[PairedForecastEntry],
    *,
    spec: FrozenBaselineSpec,
) -> BaselineComparisonReport:
    """Compare candidate vs frozen baseline enforcing identical origin/target/horizon/maturity."""
    spec = FrozenBaselineSpec.model_validate(spec)
    if not entries:
        raise ForecastBaselineError("entries cannot be empty")
    val_entries = [PairedForecastEntry.model_validate(e) for e in entries]
    if len({e.entry_id for e in val_entries}) != len(val_entries):
        raise ForecastBaselineError("duplicate entry_id in entries")

    by_h: dict[int, list[PairedForecastEntry]] = {}
    for entry in val_entries:
        if entry.origin_at < spec.frozen_at:
            raise ForecastBaselineError("baseline spec must be frozen at or before origin_at")
        if (
            entry.target_definition != spec.target_definition
            or entry.candidate_target_definition != spec.target_definition
        ):
            raise ForecastBaselineError("target_definition mismatch between candidate and baseline")
        if entry.origin_at != entry.candidate_origin_at:
            raise ForecastBaselineError("as-of origin mismatch between candidate and baseline")
        if entry.horizon != entry.candidate_horizon:
            raise ForecastBaselineError("horizon mismatch between candidate and baseline")
        if entry.matured != entry.candidate_matured:
            raise ForecastBaselineError("maturity mask mismatch between candidate and baseline")
        by_h.setdefault(entry.horizon, []).append(entry)

    horizon_summaries: dict[int, HorizonErrorSummary] = {}
    total_matured = 0
    with localcontext(_CTX):
        for h in sorted(by_h):
            rows = by_h[h]
            matured_rows = [r for r in rows if r.matured and r.realised_value is not None]
            m_count = len(matured_rows)
            total_matured += m_count
            cov = Decimal(m_count) / Decimal(len(rows))
            if m_count > 0:
                cand_errs = [
                    abs(r.candidate_forecast - r.realised_value)
                    for r in matured_rows
                    if r.realised_value is not None
                ]
                base_errs = [
                    abs(r.baseline_forecast - r.realised_value)
                    for r in matured_rows
                    if r.realised_value is not None
                ]
                c_mae = sum(cand_errs, ZERO) / Decimal(m_count)
                b_mae = sum(base_errs, ZERO) / Decimal(m_count)
                imp = b_mae - c_mae
            else:
                c_mae = None
                b_mae = None
                imp = None
            horizon_summaries[h] = HorizonErrorSummary(
                horizon=h,
                total_count=len(rows),
                matured_count=m_count,
                coverage=cov,
                candidate_mae=c_mae,
                baseline_mae=b_mae,
                mae_improvement=imp,
            )
        overall_cov = Decimal(total_matured) / Decimal(len(val_entries))

    return BaselineComparisonReport(
        baseline_id=spec.baseline_id,
        target_definition=spec.target_definition,
        total_entries=len(val_entries),
        total_matured=total_matured,
        overall_coverage=overall_cov,
        by_horizon=horizon_summaries,
    )
