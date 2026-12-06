"""L14 label-interval purging, embargo boundary enforcement, and training-only scaling."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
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

EndpointConvention = Literal["closed", "half_open_right"]
EmbargoUnitKind = Literal["calendar_days", "trading_sessions"]

_VALID_CONVENTIONS: frozenset[str] = frozenset({"closed", "half_open_right"})
_VALID_EMBARGO_UNITS: frozenset[str] = frozenset({"calendar_days", "trading_sessions"})
ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class OverlapValidationError(ValueError):
    """Invalid interval boundary, embargo violation, data leakage, or holdout exhaustion."""


def _ensure_utc(stamp: datetime, name: str) -> datetime:
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise OverlapValidationError(f"{name} must be timezone-aware")
    return stamp.astimezone(UTC)


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class LabelledObservation(_Record):
    """Point-in-time observation carrying feature origin and realised label information span."""

    obs_id: Ref
    feature_available_at: Clock
    label_start_at: Clock
    label_end_at: Clock
    feature_value: FiniteDecimal

    @model_validator(mode="after")
    def _validate_chronology(self) -> Self:
        if self.label_start_at < self.feature_available_at:
            raise ValueError("label_start_at cannot precede feature_available_at")
        if self.label_end_at < self.label_start_at:
            raise ValueError("label_end_at cannot precede label_start_at")
        return self


def intervals_overlap(
    start_a: datetime,
    end_a: datetime,
    start_b: datetime,
    end_b: datetime,
    *,
    convention: EndpointConvention,
) -> bool:
    """Test whether two intervals overlap under explicit closed or half-open right rules."""
    if convention not in _VALID_CONVENTIONS:
        raise OverlapValidationError(f"invalid EndpointConvention: {convention!r}")
    sa = _ensure_utc(start_a, "start_a")
    ea = _ensure_utc(end_a, "end_a")
    sb = _ensure_utc(start_b, "start_b")
    eb = _ensure_utc(end_b, "end_b")
    if ea < sa or eb < sb:
        raise OverlapValidationError("interval end cannot precede start")

    if convention == "closed":
        return sa <= eb and sb <= ea
    # Half-open [start, end): an empty zero-width [t, t) never overlaps anything, and touching
    # intervals [a, t) and [t, b) are strictly disjoint.
    if sa == ea or sb == eb:
        return False
    return sa < eb and sb < ea


def _point_in_interval(
    point: datetime,
    start: datetime,
    end: datetime,
    *,
    convention: EndpointConvention,
) -> bool:
    if convention == "closed":
        return start <= point <= end
    return start <= point < end


@dataclass(frozen=True)
class TrainingOnlyScaler:
    """Standardiser parameters fit strictly on post-purge, post-embargo training observations."""

    fit_obs_ids: tuple[str, ...]
    mean_value: Decimal
    std_value: Decimal

    def transform(self, value: Decimal) -> Decimal:
        """Apply frozen training-only parameters without ever re-estimating on validation rows."""
        if not isinstance(value, Decimal) or not value.is_finite():
            raise OverlapValidationError("value to transform must be a finite Decimal")
        if self.std_value == ZERO:
            return ZERO
        with localcontext(_CTX):
            return (value - self.mean_value) / self.std_value


@dataclass(frozen=True)
class PurgedEmbargoedSplit:
    """Result of purging label overlap, embargoing post-val rows, and fitting train-only scaler."""

    convention: EndpointConvention
    embargo_unit_kind: EmbargoUnitKind
    embargo_units: int
    val_start: datetime
    val_end: datetime
    embargo_until: datetime | date
    validation_obs_ids: tuple[str, ...]
    purged_obs_ids: tuple[str, ...]
    embargoed_obs_ids: tuple[str, ...]
    train_obs_ids: tuple[str, ...]
    scaler: TrainingOnlyScaler
    scaled_validation_values: Mapping[str, Decimal]

    def __post_init__(self) -> None:
        train_set = set(self.train_obs_ids)
        val_set = set(self.validation_obs_ids)
        purged_set = set(self.purged_obs_ids)
        emb_set = set(self.embargoed_obs_ids)
        if set(self.scaler.fit_obs_ids) != train_set:
            raise OverlapValidationError(
                "scaler fit_obs_ids must match surviving train_obs_ids exactly"
            )
        if not train_set.isdisjoint(val_set | purged_set | emb_set):
            raise OverlapValidationError("training scaler leaked validation/purged/embargoed ids")
        object.__setattr__(
            self,
            "scaled_validation_values",
            MappingProxyType(dict(self.scaled_validation_values)),
        )


def _compute_session_embargo_cutoff(
    *,
    val_end_utc: datetime,
    embargo_units: int,
    trading_sessions: Sequence[date] | None,
) -> date:
    if not trading_sessions:
        raise OverlapValidationError(
            "trading_sessions must be supplied when embargo_unit_kind='trading_sessions'"
        )
    ordered = sorted(set(trading_sessions))
    if len(ordered) != len(list(trading_sessions)) or list(trading_sessions) != ordered:
        raise OverlapValidationError("trading_sessions must be strictly increasing unique dates")
    end_date = val_end_utc.date()
    eligible_after = [i for i, d in enumerate(ordered) if d <= end_date]
    if not eligible_after:
        raise OverlapValidationError("val_end date precedes first declared trading session")
    end_idx = eligible_after[-1]
    cutoff_idx = end_idx + embargo_units
    if cutoff_idx >= len(ordered):
        raise OverlapValidationError("trading_sessions ends before embargo window closes")
    return ordered[cutoff_idx]


def build_purged_embargoed_split(
    observations: Sequence[LabelledObservation],
    *,
    val_start: datetime,
    val_end: datetime,
    convention: EndpointConvention,
    embargo_units: int,
    embargo_unit_kind: EmbargoUnitKind = "calendar_days",
    trading_sessions: Sequence[date] | None = None,
) -> PurgedEmbargoedSplit:
    """Build leakage-free split: purge overlapping pre-val labels, embargo post-val, scale train."""
    if convention not in _VALID_CONVENTIONS:
        raise OverlapValidationError(f"invalid EndpointConvention: {convention!r}")
    if embargo_unit_kind not in _VALID_EMBARGO_UNITS:
        raise OverlapValidationError(f"invalid EmbargoUnitKind: {embargo_unit_kind!r}")
    if isinstance(embargo_units, bool) or not isinstance(embargo_units, int) or embargo_units < 0:
        raise OverlapValidationError("embargo_units must be a non-negative integer")

    vs = _ensure_utc(val_start, "val_start")
    ve = _ensure_utc(val_end, "val_end")
    if ve < vs:
        raise OverlapValidationError("val_end cannot precede val_start")
    if not observations:
        raise OverlapValidationError("observations cannot be empty")
    val_obs = [LabelledObservation.model_validate(o) for o in observations]
    if len({o.obs_id for o in val_obs}) != len(val_obs):
        raise OverlapValidationError("duplicate obs_id in observations")

    embargo_session_cutoff: date | None = None
    embargo_dt_cutoff: datetime
    if embargo_unit_kind == "calendar_days":
        embargo_dt_cutoff = ve + timedelta(days=embargo_units)
        embargo_until: datetime | date = embargo_dt_cutoff
    else:
        embargo_session_cutoff = _compute_session_embargo_cutoff(
            val_end_utc=ve,
            embargo_units=embargo_units,
            trading_sessions=trading_sessions,
        )
        embargo_until = embargo_session_cutoff
        embargo_dt_cutoff = ve

    validation_rows: list[LabelledObservation] = []
    purged_ids: list[str] = []
    embargoed_ids: list[str] = []
    train_rows: list[LabelledObservation] = []

    for obs in val_obs:
        if _point_in_interval(obs.feature_available_at, vs, ve, convention=convention):
            validation_rows.append(obs)
            continue

        if obs.feature_available_at < vs:
            # Pre-validation row whose label span overlaps [vs, ve] leaks future validation info!
            if intervals_overlap(
                obs.label_start_at,
                obs.label_end_at,
                vs,
                ve,
                convention=convention,
            ):
                purged_ids.append(obs.obs_id)
            else:
                train_rows.append(obs)
            continue

        # Post-validation observation (feature_available_at >= ve under half_open or > ve closed).
        if embargo_units > 0:
            if embargo_unit_kind == "calendar_days":
                in_embargo = _point_in_interval(
                    obs.feature_available_at,
                    ve,
                    embargo_dt_cutoff,
                    convention=convention,
                )
            else:
                assert_cutoff = embargo_session_cutoff
                if assert_cutoff is None:
                    raise OverlapValidationError("missing session cutoff")
                obs_day = obs.feature_available_at.date()
                in_embargo = (
                    (obs_day <= assert_cutoff)
                    if convention == "closed"
                    else (obs_day < assert_cutoff)
                )
            if in_embargo:
                embargoed_ids.append(obs.obs_id)
                continue
        train_rows.append(obs)

    if not train_rows:
        raise OverlapValidationError("no surviving training observations after purge/embargo")

    with localcontext(_CTX):
        vals = [r.feature_value for r in train_rows]
        n_dec = Decimal(len(vals))
        mean_v = sum(vals, ZERO) / n_dec
        variance = sum(((x - mean_v) ** 2 for x in vals), ZERO) / n_dec
        std_v = variance.sqrt() if variance > ZERO else ZERO

    scaler = TrainingOnlyScaler(
        fit_obs_ids=tuple(r.obs_id for r in train_rows),
        mean_value=mean_v,
        std_value=std_v,
    )
    scaled_val = {r.obs_id: scaler.transform(r.feature_value) for r in validation_rows}

    return PurgedEmbargoedSplit(
        convention=convention,
        embargo_unit_kind=embargo_unit_kind,
        embargo_units=embargo_units,
        val_start=vs,
        val_end=ve,
        embargo_until=embargo_until,
        validation_obs_ids=tuple(r.obs_id for r in validation_rows),
        purged_obs_ids=tuple(purged_ids),
        embargoed_obs_ids=tuple(embargoed_ids),
        train_obs_ids=tuple(r.obs_id for r in train_rows),
        scaler=scaler,
        scaled_validation_values=scaled_val,
    )


class CumulativeHoldoutTracker:
    """Enforces cumulative trial registration and non-resetting holdout exposure budgets."""

    def __init__(self, *, holdout_id: str, max_confirmatory_exposures: int) -> None:
        if not holdout_id.strip():
            raise OverlapValidationError("holdout_id cannot be empty")
        if (
            isinstance(max_confirmatory_exposures, bool)
            or not isinstance(max_confirmatory_exposures, int)
            or max_confirmatory_exposures < 1
        ):
            raise OverlapValidationError("max_confirmatory_exposures must be integer >= 1")
        self.holdout_id = holdout_id.strip()
        self.max_confirmatory_exposures = max_confirmatory_exposures
        self._registered_trials: list[str] = []

    @property
    def exposure_count(self) -> int:
        return len(self._registered_trials)

    @property
    def registered_trials(self) -> tuple[str, ...]:
        return tuple(self._registered_trials)

    def register_confirmatory_trial(self, trial_id: str) -> int:
        """Register one trial cumulatively; refuse once holdout exposure limit is reached."""
        clean_id = trial_id.strip()
        if not clean_id:
            raise OverlapValidationError("trial_id cannot be empty")
        if clean_id in self._registered_trials:
            raise OverlapValidationError(f"duplicate trial_id {clean_id!r}")
        if len(self._registered_trials) >= self.max_confirmatory_exposures:
            raise OverlapValidationError(
                f"cumulative holdout exposure limit {self.max_confirmatory_exposures} "
                f"exhausted on {self.holdout_id!r}"
            )
        self._registered_trials.append(clean_id)
        return len(self._registered_trials)
