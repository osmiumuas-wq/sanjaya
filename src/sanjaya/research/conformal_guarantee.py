"""Conformal GuaranteeCard and delayed-feedback replay (Chapter 35.4 / Q04).

Implements ADR-074 / Q04 (Gibbs & Candes 2021 ACI framing):
- Every interval method carries a ``GuaranteeCard`` stating method/version, target,
  claim type (``marginal``, ``conditional``, ``long_run``, ``empirical``), theorem
  reference, assumptions, calibration window, revelation order, update recursion,
  and bounded/empty-set conventions.
- Enforces strict causal feedback clocks: when freezing a forecast at ``frozen_at``,
  adaptive updates may use ONLY labels with ``revealed_at <= frozen_at``.
- Preserves unbounded (``whole_line``) and ``empty`` sets explicitly, separating
  formal inclusion from operational usability.
- Reports rolling and regime-subgroup outcomes without resetting away failed history,
  and automatically downgrades theoretical claims to ``empirical`` when delayed
  feedback or width clipping falls outside theorem scope.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from sanjaya.research.interval_scoring import ONE, ZERO, IntervalSetKind

GuaranteeClaimType = Literal["marginal", "conditional", "long_run", "empirical"]
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


class ConformalGuaranteeError(ValueError):
    """Invalid GuaranteeCard, causal replay input or calibration parameter."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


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


def _conformal_quantile(residuals: Sequence[Decimal], level: Decimal) -> Decimal:
    ordered = sorted(residuals)
    n = len(ordered)
    # Standard finite-sample conformal index ceil((n + 1) * level) clamped to [1, n].
    idx = math.ceil((n + 1) * float(level))
    clamped = max(1, min(n, idx)) - 1
    return ordered[clamped]


def run_delayed_feedback_aci_replay(
    card: GuaranteeCard,
    events: Sequence[CalibrationForecastEvent],
    *,
    nominal_alpha: Decimal = Decimal("0.2"),
    step_size: Decimal = Decimal("0.05"),
    rolling_window: int = 5,
) -> ConformalReplayReport:
    """Replay adaptive conformal inference using strictly causal label revelation times.

    At each forecast freeze time ``t``, only prior forecasts whose ``revealed_at <= t``
    have been incorporated into ``alpha_t`` and the residual calibration set. Unbounded
    (``alpha_t <= 0``) and empty (``alpha_t >= 1``) sets are preserved explicitly.
    """
    if not events:
        raise ConformalGuaranteeError("events cannot be empty")
    if not nominal_alpha.is_finite() or nominal_alpha <= ZERO or nominal_alpha >= ONE:
        raise ConformalGuaranteeError("nominal_alpha must be strictly in (0, 1)")
    if not step_size.is_finite() or step_size <= ZERO:
        raise ConformalGuaranteeError("step_size must be finite and strictly positive")
    if isinstance(rolling_window, bool) or rolling_window < 1:
        raise ConformalGuaranteeError("rolling_window must be a positive integer")

    seen_ids: set[str] = set()
    for ev in events:
        if ev.forecast_id in seen_ids:
            raise ConformalGuaranteeError(f"duplicate forecast_id: {ev.forecast_id}")
        seen_ids.add(ev.forecast_id)

    ordered = sorted(events, key=lambda item: (item.frozen_at.astimezone(UTC), item.forecast_id))

    alpha_t = nominal_alpha
    # Pending (revealed_at_utc, forecast_id, residual, error_indicator)
    pending_reveals: list[tuple[datetime, str, Decimal, Decimal]] = []
    revealed_ids: list[str] = []
    revealed_residuals: list[Decimal] = []
    delayed_observed = False

    steps: list[ConformalReplayStep] = []
    contained_history: list[bool] = []
    unbounded_count = 0
    empty_count = 0
    usable_count = 0
    regime_hits: dict[str, list[bool]] = {}

    for ev in ordered:
        freeze_utc = ev.frozen_at.astimezone(UTC)

        # Incorporate ONLY labels revealed on or before this forecast's freeze timestamp.
        still_pending: list[tuple[datetime, str, Decimal, Decimal]] = []
        newly_revealed: list[tuple[datetime, str, Decimal, Decimal]] = []
        for item in pending_reveals:
            if item[0] <= freeze_utc:
                newly_revealed.append(item)
            else:
                still_pending.append(item)
        if still_pending:
            delayed_observed = True
        pending_reveals = still_pending

        for _, rev_id, residual, err_ind in sorted(newly_revealed, key=lambda x: (x[0], x[1])):
            revealed_ids.append(rev_id)
            revealed_residuals.append(residual)
            # Gibbs & Candes (2021) ACI update: alpha_{t+1} = alpha_t + gamma * (alpha - err_t)
            alpha_t = alpha_t + step_size * (nominal_alpha - err_ind)

        # Issue prediction set at current alpha_t without silently clipping unbounded sets.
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
            radius = (
                _conformal_quantile(revealed_residuals, ONE - alpha_t)
                if revealed_residuals
                else ev.base_radius
            )
            lower = ev.point_prediction - radius
            upper = ev.point_prediction + radius
            set_kind = "point" if lower == upper else "bounded"
            contained = lower <= ev.observed <= upper
            usable = True
            usable_count += 1

        contained_history.append(contained)
        window_slice = contained_history[-rolling_window:]
        rolling_inc = Decimal(sum(1 for hit in window_slice if hit)) / Decimal(len(window_slice))
        regime_hits.setdefault(ev.regime, []).append(contained)

        steps.append(
            ConformalReplayStep(
                forecast_id=ev.forecast_id,
                regime=ev.regime,
                frozen_at=ev.frozen_at,
                revealed_at=ev.revealed_at,
                alpha_t=alpha_t,
                calibration_label_ids=tuple(revealed_ids),
                set_kind=set_kind,
                lower=lower,
                upper=upper,
                observed=ev.observed,
                contained=contained,
                operational_usable=usable,
                rolling_inclusion=rolling_inc,
            )
        )

        # Schedule this forecast's outcome to reveal ONLY at ev.revealed_at.
        err_val = ZERO if contained else ONE
        residual_val = abs(ev.observed - ev.point_prediction)
        pending_reveals.append(
            (ev.revealed_at.astimezone(UTC), ev.forecast_id, residual_val, err_val)
        )

    downgrade_reasons: list[str] = []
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
