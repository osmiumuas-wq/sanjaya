"""Autonomy Ladder R -> A0 -> A1 -> A2 -> A3 promotion & demotion gate (Plan Ch. 8.6, 14.2)."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator

AutonomyLevel = Literal["R", "A0", "A1", "A2", "A3"]

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")

_R_TO_A0_SLA_DAYS = 20
_A0_TO_A1_DAYS = 20
_A1_TO_A2_DAYS = 40  # 8 clean trading weeks
_A2_TO_A3_DAYS = 63  # 1 clean trading quarter


class AutonomyMetrics(BaseModel):
    """Operational metrics evaluated for Autonomy Ladder promotion or demotion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    current_level: AutonomyLevel
    data_sla_clean_days: StrictInt = Field(ge=0)
    playbooks_passed_g0_g6: StrictBool
    clean_days_at_current_level: StrictInt = Field(ge=0)
    kernel_breaches: StrictInt = Field(ge=0)
    reconciliation_errors: StrictInt = Field(ge=0)
    unknown_order_states: StrictInt = Field(ge=0)
    unexplained_orders: StrictInt = Field(ge=0)
    undelivered_notices: StrictInt = Field(ge=0)
    repeated_data_failures: StrictBool = False
    operational_errors: StrictInt = Field(default=0, ge=0)
    risk_brake_tripped: StrictBool = False
    system_fault: StrictBool = False
    owner_signature_ref: str | None = None

    @field_validator("owner_signature_ref")
    @classmethod
    def _clean_signature_ref(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if _CONTROL_CHAR_RE.search(value):
            raise ValueError("owner_signature_ref cannot contain control characters")
        cleaned = value.strip()
        return cleaned if cleaned else None


class AutonomyTransitionVerdict(BaseModel):
    """Deterministic transition decision preserving Plan 8.6 safety bounds (no A4)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    current_level: AutonomyLevel
    recommended_level: AutonomyLevel
    action: Literal["promote", "hold", "demote"]
    requires_owner_signature: bool
    reasons: tuple[str, ...]
    is_investment_advice: Literal[False] = False


def evaluate_autonomy_transition(metrics: AutonomyMetrics) -> AutonomyTransitionVerdict:
    """Apply automatic demotions before promotion readiness checks (no A4 exists)."""
    metrics = AutonomyMetrics.model_validate(metrics)
    lvl = metrics.current_level

    integrity_fault = any(
        count > 0
        for count in (
            metrics.kernel_breaches,
            metrics.reconciliation_errors,
            metrics.unknown_order_states,
            metrics.unexplained_orders,
            metrics.undelivered_notices,
        )
    )
    any_operational_fault = (
        integrity_fault
        or metrics.operational_errors > 0
        or metrics.repeated_data_failures
        or metrics.risk_brake_tripped
        or metrics.system_fault
    )

    if lvl == "A3":
        if metrics.system_fault:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A0",
                action="demote",
                requires_owner_signature=False,
                reasons=("demote_A3_to_A0:system_fault",),
            )
        if integrity_fault:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A1",
                action="demote",
                requires_owner_signature=False,
                reasons=("demote_A3_to_A1:integrity_or_order_error",),
            )
        if (
            metrics.risk_brake_tripped
            or metrics.operational_errors > 0
            or (metrics.repeated_data_failures)
        ):
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A2",
                action="demote",
                requires_owner_signature=False,
                reasons=("demote_A3_to_A2:brake_or_operational_fault",),
            )
    elif lvl == "A2":
        if metrics.system_fault:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A0",
                action="demote",
                requires_owner_signature=False,
                reasons=("demote_A2_to_A0:system_fault",),
            )
        if (
            integrity_fault
            or metrics.operational_errors > 0
            or metrics.risk_brake_tripped
            or metrics.repeated_data_failures
        ):
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A1",
                action="demote",
                requires_owner_signature=False,
                reasons=("demote_A2_to_A1:kernel_reconciliation_order_data_or_brake_fault",),
            )
    elif lvl == "A1" and any_operational_fault:
        return AutonomyTransitionVerdict(
            current_level=lvl,
            recommended_level="A0",
            action="demote",
            requires_owner_signature=False,
            reasons=("demote_A1_to_A0:operational_or_integrity_error",),
        )
    elif lvl == "A0" and (metrics.repeated_data_failures or metrics.system_fault):
        return AutonomyTransitionVerdict(
            current_level=lvl,
            recommended_level="R",
            action="demote",
            requires_owner_signature=False,
            reasons=("demote_A0_to_R:repeated_data_failures_or_system_fault",),
        )

    if any_operational_fault:
        return AutonomyTransitionVerdict(
            current_level=lvl,
            recommended_level=lvl,
            action="hold",
            requires_owner_signature=False,
            reasons=("hold:non_clean_operational_metrics",),
        )

    if lvl == "R":
        if metrics.data_sla_clean_days >= _R_TO_A0_SLA_DAYS and metrics.playbooks_passed_g0_g6:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A0",
                action="promote",
                requires_owner_signature=False,
                reasons=("promote_R_to_A0:20d_data_sla_and_playbooks_g0_g6_passed",),
            )
        return AutonomyTransitionVerdict(
            current_level=lvl,
            recommended_level="R",
            action="hold",
            requires_owner_signature=False,
            reasons=("hold_R:awaiting_20d_data_sla_or_g0_g6",),
        )

    if lvl == "A0":
        if metrics.clean_days_at_current_level >= _A0_TO_A1_DAYS:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A1",
                action="promote",
                requires_owner_signature=False,
                reasons=("promote_A0_to_A1:20_clean_shadow_days",),
            )
        return AutonomyTransitionVerdict(
            current_level=lvl,
            recommended_level="A0",
            action="hold",
            requires_owner_signature=False,
            reasons=("hold_A0:awaiting_20_clean_shadow_days",),
        )

    if lvl == "A1":
        if metrics.clean_days_at_current_level < _A1_TO_A2_DAYS:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A1",
                action="hold",
                requires_owner_signature=False,
                reasons=("hold_A1:awaiting_8_clean_weeks",),
            )
        if metrics.owner_signature_ref is None:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A1",
                action="hold",
                requires_owner_signature=True,
                reasons=("hold_A1:awaiting_owner_signature_for_A2",),
            )
        return AutonomyTransitionVerdict(
            current_level=lvl,
            recommended_level="A2",
            action="promote",
            requires_owner_signature=True,
            reasons=("promote_A1_to_A2:8_clean_weeks_and_owner_signature",),
        )

    if lvl == "A2":
        if metrics.clean_days_at_current_level < _A2_TO_A3_DAYS:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A2",
                action="hold",
                requires_owner_signature=False,
                reasons=("hold_A2:awaiting_1_clean_quarter",),
            )
        if metrics.owner_signature_ref is None:
            return AutonomyTransitionVerdict(
                current_level=lvl,
                recommended_level="A2",
                action="hold",
                requires_owner_signature=True,
                reasons=("hold_A2:awaiting_owner_signature_for_A3",),
            )
        return AutonomyTransitionVerdict(
            current_level=lvl,
            recommended_level="A3",
            action="promote",
            requires_owner_signature=True,
            reasons=("promote_A2_to_A3:1_clean_quarter_and_owner_signature",),
        )

    return AutonomyTransitionVerdict(
        current_level="A3",
        recommended_level="A3",
        action="hold",
        requires_owner_signature=False,
        reasons=("maximum_autonomy_A3_reached_no_A4",),
    )
