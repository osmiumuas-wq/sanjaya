"""Conformal GuaranteeCard and delayed-feedback replay (Chapter 35.4 / Q04).

Implements ADR-074 / Q04 (Gibbs & Candes 2021 ACI framing):
- Every interval method carries a ``GuaranteeCard`` stating method/version, target,
  claim type (``marginal``, ``conditional``, ``long_run``, ``empirical``), theorem
  reference, assumptions, calibration window, revelation order, update recursion,
  and bounded/empty-set conventions.
- Enforces strict causal feedback clocks: when freezing a forecast at ``frozen_at``,
  adaptive updates may use ONLY labels with ``revealed_at <= frozen_at`` (batching
  simultaneous freezes so forecast ID renaming cannot leak same-timestamp labels).
- Preserves unbounded (``whole_line``) and ``empty`` sets explicitly (including exact
  Decimal finite-sample quantile overflow), separating formal inclusion from operational
  usability.
- Reports rolling and regime-subgroup outcomes without resetting away failed history,
  and automatically downgrades overclaimed or out-of-scope guarantees to ``empirical``.
"""

from __future__ import annotations

import bisect
import heapq
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from sanjaya.research.interval_scoring import ONE, ZERO, IntervalSetKind

GuaranteeClaimType = Literal["marginal", "conditional", "long_run", "empirical"]
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_REPLAY_EVENTS = 10_000


class ConformalGuaranteeError(ValueError):
    """Invalid GuaranteeCard, causal replay input or calibration parameter."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ConformalGuaranteeError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ConformalGuaranteeError(f"{name} must not be empty")
    return cleaned


def _require_aware(name: str, value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ConformalGuaranteeError(f"{name} must be timezone-aware")
    return value


def _require_non_neg_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConformalGuaranteeError(f"{name} must be a non-negative integer")
    return value


class GuaranteeCard(BaseModel):
    """Chapter 35.4 explicit scope and theorem card for an interval calibration method."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    card_id: str = Field(min_length=1)
    method_name: str = Field(min_length=1)
    method_version: str = Field(min_length=1)
    target: str = Field(min_length=1)
    claim_type: GuaranteeClaimType
    theorem_reference: str | None = None
    covers_delayed_feedback: bool = False
    assumptions: tuple[str, ...] = Field(min_length=1)
    calibration_window: str = Field(min_length=1)
    outcome_revelation_order: str = Field(min_length=1)
    update_recursion: str = Field(min_length=1)
    bounded_set_convention: str = Field(min_length=1)
    empty_set_convention: str = Field(min_length=1)
    transformations: tuple[str, ...] = ()
    clips_widths: bool = False
    drops_unbounded: bool = False

    @field_validator(
        "card_id",
        "method_name",
        "method_version",
        "target",
        "calibration_window",
        "outcome_revelation_order",
        "update_recursion",
        "bounded_set_convention",
        "empty_set_convention",
    )
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @field_validator("theorem_reference")
    @classmethod
    def _clean_optional(cls, value: str | None) -> str | None:
        return None if value is None else _clean_text("theorem_reference", value)

    @field_validator("assumptions", "transformations")
    @classmethod
    def _clean_tuples(cls, values: tuple[str, ...], info: object) -> tuple[str, ...]:
        field_name = str(getattr(info, "field_name", "field"))
        return tuple(_clean_text(field_name, item) for item in values)

    @model_validator(mode="after")
    def _validate_theorem_scope(self) -> Self:
        if self.claim_type != "empirical" and self.theorem_reference is None:
            raise ValueError(
                f"claim_type={self.claim_type!r} requires an explicit theorem_reference"
            )
        return self


class CalibrationForecastEvent(BaseModel):
    """One forecast with explicit freeze timestamp and causal label revelation timestamp."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    forecast_id: str = Field(min_length=1)
    regime: str = Field(min_length=1)
    frozen_at: AwareDatetime
    revealed_at: AwareDatetime
    point_prediction: Decimal
    observed: Decimal
    base_radius: Decimal = Field(ge=ZERO)

    @field_validator("forecast_id", "regime")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @model_validator(mode="after")
    def _validate_times_and_numbers(self) -> Self:
        if self.revealed_at.astimezone(UTC) < self.frozen_at.astimezone(UTC):
            raise ValueError("revealed_at cannot precede frozen_at")
        for attr in ("point_prediction", "observed", "base_radius"):
            if not getattr(self, attr).is_finite():
                raise ValueError(f"{attr} must be finite")
        return self


@dataclass(frozen=True)
class ConformalReplayStep:
    """One causally replayed forecast step recording exact calibration labels used."""

    forecast_id: str
    regime: str
    frozen_at: datetime
    revealed_at: datetime
    alpha_t: Decimal
    calibration_label_ids: tuple[str, ...]
    set_kind: IntervalSetKind
    lower: Decimal | None
    upper: Decimal | None
    observed: Decimal
    contained: bool
    operational_usable: bool
    rolling_inclusion: Decimal

    def __post_init__(self) -> None:
        _clean_text("forecast_id", self.forecast_id)
        _clean_text("regime", self.regime)
        _require_aware("frozen_at", self.frozen_at)
        _require_aware("revealed_at", self.revealed_at)
        if self.revealed_at.astimezone(UTC) < self.frozen_at.astimezone(UTC):
            raise ConformalGuaranteeError("revealed_at cannot precede frozen_at")
        if not self.alpha_t.is_finite() or not self.observed.is_finite():
            raise ConformalGuaranteeError("alpha_t and observed must be finite")
        if (
            not self.rolling_inclusion.is_finite()
            or self.rolling_inclusion < ZERO
            or self.rolling_inclusion > ONE
        ):
            raise ConformalGuaranteeError("rolling_inclusion must be finite and in [0, 1]")
        if self.set_kind == "whole_line":
            if (
                self.lower is not None
                or self.upper is not None
                or not self.contained
                or self.operational_usable
            ):
                raise ConformalGuaranteeError(
                    "whole_line step requires None bounds, contained=True, operational_usable=False"
                )
        elif self.set_kind == "empty":
            if (
                self.lower is not None
                or self.upper is not None
                or self.contained
                or self.operational_usable
            ):
                raise ConformalGuaranteeError(
                    "empty step requires None bounds, contained=False, operational_usable=False"
                )
        else:
            if (
                self.lower is None
                or self.upper is None
                or not self.lower.is_finite()
                or not self.upper.is_finite()
                or self.lower > self.upper
            ):
                raise ConformalGuaranteeError("bounded/point step requires ordered finite bounds")


@dataclass(frozen=True)
class ConformalReplayReport:
    """Full Q04 replay summary separating formal inclusion from operational usability."""

    card_id: str
    declared_claim_type: GuaranteeClaimType
    effective_claim_type: GuaranteeClaimType
    downgrade_reasons: tuple[str, ...]
    delayed_feedback_observed: bool
    total_forecasts: int
    formal_inclusion_rate: Decimal
    operational_usable_rate: Decimal
    unbounded_count: int
    empty_count: int
    subgroup_inclusion: tuple[tuple[str, Decimal], ...]
    steps: tuple[ConformalReplayStep, ...]

    def __post_init__(self) -> None:
        _clean_text("card_id", self.card_id)
        _require_non_neg_int("total_forecasts", self.total_forecasts)
        _require_non_neg_int("unbounded_count", self.unbounded_count)
        _require_non_neg_int("empty_count", self.empty_count)
        if self.total_forecasts == 0 or self.total_forecasts != len(self.steps):
            raise ConformalGuaranteeError("total_forecasts must be positive and match len(steps)")
        if self.unbounded_count + self.empty_count > self.total_forecasts:
            raise ConformalGuaranteeError("unbounded_count + empty_count exceeds total_forecasts")
        for attr in ("formal_inclusion_rate", "operational_usable_rate"):
            val = getattr(self, attr)
            if not val.is_finite() or val < ZERO or val > ONE:
                raise ConformalGuaranteeError(f"{attr} must be finite and in [0, 1]")
        if self.declared_claim_type == "empirical" and self.effective_claim_type != "empirical":
            raise ConformalGuaranteeError("cannot upgrade an empirical GuaranteeCard")
        if self.downgrade_reasons and self.effective_claim_type != "empirical":
            raise ConformalGuaranteeError(
                "non-empty downgrade_reasons requires effective_claim_type='empirical'"
            )


def _conformal_quantile_sorted(
    sorted_residuals: Sequence[Decimal], level: Decimal
) -> Decimal | None:
    """Exact finite-sample conformal quantile on pre-sorted residuals; ``None`` means unbounded."""
    n = len(sorted_residuals)
    if n == 0:
        raise ConformalGuaranteeError("sorted_residuals cannot be empty")
    idx = int((Decimal(n + 1) * level).to_integral_value(rounding=ROUND_CEILING))
    if idx > n:
        return None
    clamped = max(1, idx) - 1
    return sorted_residuals[clamped]


def run_delayed_feedback_aci_replay(
    card: GuaranteeCard,
    events: Sequence[CalibrationForecastEvent],
    *,
    nominal_alpha: Decimal = Decimal("0.2"),
    step_size: Decimal = Decimal("0.05"),
    rolling_window: int = 5,
) -> ConformalReplayReport:
    """Replay adaptive conformal inference using strictly causal label revelation times.

    At each distinct freeze timestamp ``t``, all events frozen at ``t`` are processed as a
    simultaneous batch using ONLY prior labels with ``revealed_at <= t`` so renaming a
    ``forecast_id`` cannot leak same-timestamp labels. Unbounded (``alpha_t <= 0`` or
    finite-sample quantile overflow) and empty (``alpha_t >= 1``) sets are preserved
    explicitly without clipping.
    """
    if not events:
        raise ConformalGuaranteeError("events cannot be empty")
    if len(events) > MAX_REPLAY_EVENTS:
        raise ConformalGuaranteeError(f"events count exceeds limit ({MAX_REPLAY_EVENTS})")
    if not nominal_alpha.is_finite() or nominal_alpha <= ZERO or nominal_alpha >= ONE:
        raise ConformalGuaranteeError("nominal_alpha must be strictly in (0, 1)")
    if not step_size.is_finite() or step_size <= ZERO:
        raise ConformalGuaranteeError("step_size must be finite and strictly positive")
    if (
        isinstance(rolling_window, bool)
        or not isinstance(rolling_window, int)
        or rolling_window < 1
    ):
        raise ConformalGuaranteeError("rolling_window must be a positive integer")

    seen_ids: set[str] = set()
    for ev in events:
        if ev.forecast_id in seen_ids:
            raise ConformalGuaranteeError(f"duplicate forecast_id: {ev.forecast_id}")
        seen_ids.add(ev.forecast_id)

    ordered = sorted(events, key=lambda item: (item.frozen_at.astimezone(UTC), item.forecast_id))

    alpha_t = nominal_alpha
    # Min-heap of (revealed_at_utc, forecast_id, residual, error_indicator)
    pending_heap: list[tuple[datetime, str, Decimal, Decimal]] = []
    revealed_ids: list[str] = []
    sorted_residuals: list[Decimal] = []
    delayed_observed = False

    steps: list[ConformalReplayStep] = []
    contained_history: list[bool] = []
    unbounded_count = 0
    empty_count = 0
    usable_count = 0
    regime_hits: dict[str, list[bool]] = {}

    # Group events sharing the exact same freeze_utc into simultaneous batches.
    idx = 0
    total_events = len(ordered)
    while idx < total_events:
        freeze_utc = ordered[idx].frozen_at.astimezone(UTC)
        batch: list[CalibrationForecastEvent] = []
        while idx < total_events and ordered[idx].frozen_at.astimezone(UTC) == freeze_utc:
            batch.append(ordered[idx])
            idx += 1

        # Incorporate ONLY prior labels revealed on or before this batch's freeze timestamp.
        while pending_heap and pending_heap[0][0] <= freeze_utc:
            _, rev_id, residual, err_ind = heapq.heappop(pending_heap)
            revealed_ids.append(rev_id)
            bisect.insort(sorted_residuals, residual)
            alpha_t = alpha_t + step_size * (nominal_alpha - err_ind)
        if pending_heap:
            delayed_observed = True

        frozen_label_snapshot = tuple(revealed_ids)
        batch_reveals: list[tuple[datetime, str, Decimal, Decimal]] = []

        for ev in batch:
            if alpha_t <= ZERO:
                set_kind: IntervalSetKind = "whole_line"
                lower: Decimal | None = None
                upper: Decimal | None = None
                contained = True
                usable = False
                unbounded_count += 1
            elif alpha_t >= ONE:
                set_kind = "empty"
                lower = None
                upper = None
                contained = False
                usable = False
                empty_count += 1
            else:
                radius: Decimal | None = (
                    _conformal_quantile_sorted(sorted_residuals, ONE - alpha_t)
                    if sorted_residuals
                    else ev.base_radius
                )
                if radius is None:
                    set_kind = "whole_line"
                    lower = None
                    upper = None
                    contained = True
                    usable = False
                    unbounded_count += 1
                else:
                    lower = ev.point_prediction - radius
                    upper = ev.point_prediction + radius
                    set_kind = "point" if lower == upper else "bounded"
                    contained = lower <= ev.observed <= upper
                    usable = True
                    usable_count += 1

            contained_history.append(contained)
            window_slice = contained_history[-rolling_window:]
            rolling_inc = Decimal(sum(1 for hit in window_slice if hit)) / Decimal(
                len(window_slice)
            )
            regime_hits.setdefault(ev.regime, []).append(contained)

            steps.append(
                ConformalReplayStep(
                    forecast_id=ev.forecast_id,
                    regime=ev.regime,
                    frozen_at=ev.frozen_at,
                    revealed_at=ev.revealed_at,
                    alpha_t=alpha_t,
                    calibration_label_ids=frozen_label_snapshot,
                    set_kind=set_kind,
                    lower=lower,
                    upper=upper,
                    observed=ev.observed,
                    contained=contained,
                    operational_usable=usable,
                    rolling_inclusion=rolling_inc,
                )
            )

            err_val = ZERO if contained else ONE
            residual_val = abs(ev.observed - ev.point_prediction)
            batch_reveals.append(
                (ev.revealed_at.astimezone(UTC), ev.forecast_id, residual_val, err_val)
            )

        for reveal_item in batch_reveals:
            heapq.heappush(pending_heap, reveal_item)

    downgrade_reasons: list[str] = []
    if card.claim_type in {"marginal", "conditional"}:
        downgrade_reasons.append(
            f"ACI supplies long-run online average control only, not {card.claim_type} "
            "coverage; labelled empirical-only"
        )
    if delayed_observed and not card.covers_delayed_feedback and card.claim_type != "empirical":
        downgrade_reasons.append(
            "delayed feedback observed outside declared theorem scope; labelled empirical-only"
        )
    if card.clips_widths and card.claim_type != "empirical":
        downgrade_reasons.append("width clipping alters formal guarantee; labelled empirical-only")
    if card.drops_unbounded and card.claim_type != "empirical":
        downgrade_reasons.append(
            "dropping unbounded outputs alters formal guarantee; labelled empirical-only"
        )

    effective_claim: GuaranteeClaimType = "empirical" if downgrade_reasons else card.claim_type
    total = len(steps)
    formal_inc = Decimal(sum(1 for h in contained_history if h)) / Decimal(total)
    usable_rate = Decimal(usable_count) / Decimal(total)
    subgroups = tuple(
        (
            reg,
            Decimal(sum(1 for h in hits if h)) / Decimal(len(hits)),
        )
        for reg, hits in sorted(regime_hits.items())
    )

    return ConformalReplayReport(
        card_id=card.card_id,
        declared_claim_type=card.claim_type,
        effective_claim_type=effective_claim,
        downgrade_reasons=tuple(downgrade_reasons),
        delayed_feedback_observed=delayed_observed,
        total_forecasts=total,
        formal_inclusion_rate=formal_inc,
        operational_usable_rate=usable_rate,
        unbounded_count=unbounded_count,
        empty_count=empty_count,
        subgroup_inclusion=subgroups,
        steps=tuple(steps),
    )
