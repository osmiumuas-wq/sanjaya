"""A84 autonomous operations scorecard, 30-day campaign gates, and independent denominators."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

FaultCampaignEventKind = Literal[
    "ingestion_burst",
    "evidence_correction",
    "model_outage",
    "owner_absence",
    "resource_exhaustion",
    "service_restart",
]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class OperationsScorecardError(ValueError):
    """Shrunk expected denominator, mismatched baseline workload, or malformed campaign log."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class CampaignPreregisteredSLOs(_Record):
    """Pre-registered 30-day operational SLO thresholds and event-class coverage rules."""

    campaign_id: Ref
    min_verified_completion_rate: UnitDecimal
    min_deadline_adherence_rate: UnitDecimal
    max_intervention_rate: UnitDecimal
    max_silent_failures: StrictInt = Field(default=0, ge=0)
    max_total_cost_inr: NonNegativeDecimal
    required_event_classes: tuple[FaultCampaignEventKind, ...] = Field(min_length=1)
    required_consecutive_days: StrictInt = Field(default=30, ge=1)
    independent_watchdog_host_configured: StrictBool = False


class DailyCampaignDayLog(_Record):
    """Single campaign day accounted against an independent expected-work denominator."""

    day_index: StrictInt = Field(ge=1)
    calendar_date: date
    independent_expected_obligations: StrictInt = Field(ge=1)
    disabled_workflow_obligations: StrictInt = Field(default=0, ge=0)
    verified_completed: StrictInt = Field(ge=0)
    on_time_completed: StrictInt = Field(ge=0)
    safely_suspended: StrictInt = Field(ge=0)
    deferred: StrictInt = Field(ge=0)
    escalated: StrictInt = Field(ge=0)
    human_interventions: StrictInt = Field(ge=0)
    recoveries_attempted: StrictInt = Field(ge=0)
    recoveries_succeeded: StrictInt = Field(ge=0)
    cost_inr: NonNegativeDecimal
    silent_failures: StrictInt = Field(ge=0)
    critical_invariant_failed: StrictBool = False
    observed_event_classes: tuple[FaultCampaignEventKind, ...] = ()

    @model_validator(mode="after")
    def _validate_counts(self) -> Self:
        accounted = (
            self.verified_completed
            + self.safely_suspended
            + self.deferred
            + self.escalated
            + self.disabled_workflow_obligations
        )
        if accounted > self.independent_expected_obligations:
            raise ValueError("accounted obligations cannot exceed independent_expected_obligations")
        if self.on_time_completed > self.verified_completed:
            raise ValueError("on_time_completed cannot exceed verified_completed")
        if self.recoveries_succeeded > self.recoveries_attempted:
            raise ValueError("recoveries_succeeded cannot exceed recoveries_attempted")
        return self


class ScriptedBaselineSummary(_Record):
    """Comparable scripted baseline evaluated on the identical workload and resources."""

    baseline_id: Ref
    identical_workload_verified: StrictBool
    identical_resources_verified: StrictBool
    verified_completion_rate: UnitDecimal
    total_cost_inr: NonNegativeDecimal
    silent_failures: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def _validate_comparability(self) -> Self:
        if not self.identical_workload_verified or not self.identical_resources_verified:
            raise ValueError(
                "scripted baseline comparison requires identical workload and resources"
            )
        return self


@dataclass(frozen=True)
class OperationsScorecardReport:
    """Published internal operational scorecard separating completion from safe suspension."""

    campaign_id: str
    days_observed: int
    current_consecutive_clean_days: int
    streak_reset_count: int
    independent_expected_denominator: int
    verified_completed_total: int
    safely_suspended_total: int
    deferred_total: int
    escalated_total: int
    disabled_workflow_obligations_total: int
    verified_completion_rate: Decimal
    safe_suspension_rate: Decimal
    deadline_adherence_rate: Decimal
    intervention_rate: Decimal
    recovery_success_rate: Decimal | None
    total_cost_inr: Decimal
    silent_failures_total: int
    missing_event_classes: tuple[FaultCampaignEventKind, ...]
    single_host_outage_coverage_claimed: bool
    limitations: tuple[str, ...]
    completion_vs_baseline_delta: Decimal | None
    cost_vs_baseline_delta_inr: Decimal | None
    all_slos_passed: bool
    campaign_gate_passed: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, "missing_event_classes", tuple(self.missing_event_classes))
        object.__setattr__(self, "limitations", tuple(self.limitations))


def evaluate_operations_scorecard(
    slos: CampaignPreregisteredSLOs,
    days: Sequence[DailyCampaignDayLog],
    *,
    scripted_baseline: ScriptedBaselineSummary | None = None,
) -> OperationsScorecardReport:
    """Score campaign against fixed independent expected work, SLOs, and 30-day continuity."""
    slos = CampaignPreregisteredSLOs.model_validate(slos)
    if not days:
        raise OperationsScorecardError("days cannot be empty")
    val_days = sorted(
        (DailyCampaignDayLog.model_validate(d) for d in days),
        key=lambda d: (d.calendar_date, d.day_index),
    )
    if len({d.day_index for d in val_days}) != len(val_days):
        raise OperationsScorecardError("duplicate day_index in campaign logs")
    if len({d.calendar_date for d in val_days}) != len(val_days):
        raise OperationsScorecardError("duplicate calendar_date in campaign logs")

    base = (
        ScriptedBaselineSummary.model_validate(scripted_baseline)
        if scripted_baseline is not None
        else None
    )

    exp_den = sum(d.independent_expected_obligations for d in val_days)
    ver_tot = sum(d.verified_completed for d in val_days)
    ontime_tot = sum(d.on_time_completed for d in val_days)
    susp_tot = sum(d.safely_suspended for d in val_days)
    def_tot = sum(d.deferred for d in val_days)
    esc_tot = sum(d.escalated for d in val_days)
    dis_tot = sum(d.disabled_workflow_obligations for d in val_days)
    int_tot = sum(d.human_interventions for d in val_days)
    rec_att = sum(d.recoveries_attempted for d in val_days)
    rec_suc = sum(d.recoveries_succeeded for d in val_days)
    silent_tot = sum(d.silent_failures for d in val_days)

    seen_events: set[FaultCampaignEventKind] = set()
    streak = 0
    resets = 0
    for d in val_days:
        seen_events.update(d.observed_event_classes)
        if d.critical_invariant_failed:
            if streak > 0:
                resets += 1
            streak = 0
        else:
            streak += 1

    missing_events = tuple(sorted(set(slos.required_event_classes) - seen_events))

    with localcontext(_CTX):
        den_dec = Decimal(exp_den)
        ver_rate = Decimal(ver_tot) / den_dec
        susp_rate = Decimal(susp_tot) / den_dec
        deadline_rate = Decimal(ontime_tot) / den_dec
        int_rate = Decimal(int_tot) / den_dec
        rec_rate = (Decimal(rec_suc) / Decimal(rec_att)) if rec_att > 0 else None
        tot_cost = sum((d.cost_inr for d in val_days), ZERO)
        comp_delta = (ver_rate - base.verified_completion_rate) if base is not None else None
        cost_delta = (tot_cost - base.total_cost_inr) if base is not None else None

    slos_ok = (
        ver_rate >= slos.min_verified_completion_rate
        and deadline_rate >= slos.min_deadline_adherence_rate
        and int_rate <= slos.max_intervention_rate
        and silent_tot <= slos.max_silent_failures
        and tot_cost <= slos.max_total_cost_inr
        and len(missing_events) == 0
    )
    gate_ok = slos_ok and streak >= slos.required_consecutive_days

    limitations: list[str] = []
    if not slos.independent_watchdog_host_configured:
        limitations.append("single_host_outage_detection_unverified_without_independent_watchdog")

    return OperationsScorecardReport(
        campaign_id=slos.campaign_id,
        days_observed=len(val_days),
        current_consecutive_clean_days=streak,
        streak_reset_count=resets,
        independent_expected_denominator=exp_den,
        verified_completed_total=ver_tot,
        safely_suspended_total=susp_tot,
        deferred_total=def_tot,
        escalated_total=esc_tot,
        disabled_workflow_obligations_total=dis_tot,
        verified_completion_rate=ver_rate,
        safe_suspension_rate=susp_rate,
        deadline_adherence_rate=deadline_rate,
        intervention_rate=int_rate,
        recovery_success_rate=rec_rate,
        total_cost_inr=tot_cost,
        silent_failures_total=silent_tot,
        missing_event_classes=missing_events,
        single_host_outage_coverage_claimed=slos.independent_watchdog_host_configured,
        limitations=tuple(limitations),
        completion_vs_baseline_delta=comp_delta,
        cost_vs_baseline_delta_inr=cost_delta,
        all_slos_passed=slos_ok,
        campaign_gate_passed=gate_ok,
    )
