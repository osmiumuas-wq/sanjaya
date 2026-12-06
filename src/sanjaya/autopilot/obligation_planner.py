"""A74 autonomous obligation planner, supersession, and missed-tick reconciliation."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from hashlib import sha256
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
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

ObligationKind = Literal[
    "trading_session_poll",
    "portfolio_reconcile",
    "filing_ingestion",
    "forecast_maturity_score",
    "maintenance_backup",
]
ObligationDisposition = Literal[
    "due",
    "completed",
    "deferred_with_reason",
    "superseded",
    "escalated",
]


class ObligationPlannerError(ValueError):
    """Invalid obligation calendar window, duplicate key conflict, or unresolved tick gap."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def compute_business_run_key(
    *,
    obligation_id: str,
    input_generation: int,
    workflow_version: str,
) -> str:
    """Derive stable retry-preserving business identity from (obligation, generation, version)."""
    canonical = json.dumps(
        {
            "obligation_id": obligation_id.strip(),
            "input_generation": input_generation,
            "workflow_version": workflow_version.strip(),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256(canonical).hexdigest()


class CalendarSessionRule(_Record):
    """Explicit trading/maintenance calendar metadata for one date."""

    session_date: date
    is_trading_day: StrictBool
    is_holiday: StrictBool = False
    holiday_name: Ref | None = None

    @model_validator(mode="after")
    def _validate_calendar(self) -> Self:
        if self.session_date.weekday() >= 5 and self.is_trading_day:
            raise ValueError("weekend cannot be marked a normal trading day without override")
        if self.is_holiday and self.is_trading_day:
            raise ValueError("holiday cannot simultaneously have is_trading_day=True")
        return self


class SourceTriggerEvent(_Record):
    """Calendar tick, filing arrival, portfolio trigger, or maintenance policy event."""

    event_id: Ref
    obligation_kind: ObligationKind
    scope: Ref
    source_event_id: Ref
    event_date: date
    due_start: Clock
    due_end: Clock
    input_generation: StrictInt = Field(ge=1)
    workflow_version: Ref
    policy_version: Ref
    prerequisites: tuple[Ref, ...] = ()
    completion_predicate: Ref

    @model_validator(mode="after")
    def _validate_window(self) -> Self:
        if self.due_end < self.due_start:
            raise ValueError("due_end cannot precede due_start")
        return self


class PlannedObligation(_Record):
    """Durable planned obligation with business identity, deadline, and disposition."""

    obligation_id: Ref
    business_run_key: Digest
    obligation_kind: ObligationKind
    scope: Ref
    source_event_id: Ref
    event_date: date
    due_start: Clock
    due_end: Clock
    input_generation: StrictInt = Field(ge=1)
    workflow_version: Ref
    policy_version: Ref
    prerequisites: tuple[Ref, ...]
    completion_predicate: Ref
    disposition: ObligationDisposition
    disposition_reason: Ref | None = None
    supersedes_obligation_id: Ref | None = None
    attempt_count: StrictInt = Field(default=1, ge=1)


@dataclass(frozen=True)
class PlannerReconciliationReport:
    """Result of planning calendar/event work and discovering missed scheduler ticks."""

    planned_obligations: tuple[PlannedObligation, ...]
    deduplicated_event_count: int
    skipped_weekend_or_holiday_events: tuple[str, ...]
    superseded_obligation_ids: tuple[str, ...]
    expected_tick_ids: tuple[str, ...]
    completed_tick_ids: tuple[str, ...]
    missed_tick_ids: tuple[str, ...]
    escalated_missed_obligation_ids: tuple[str, ...]
    unaccounted_obligations_count: int

    def __post_init__(self) -> None:
        if self.unaccounted_obligations_count != 0:
            raise ObligationPlannerError(
                "every required obligation must be completed, deferred, superseded, or escalated"
            )
        object.__setattr__(self, "planned_obligations", tuple(self.planned_obligations))
        object.__setattr__(
            self,
            "skipped_weekend_or_holiday_events",
            tuple(self.skipped_weekend_or_holiday_events),
        )
        object.__setattr__(self, "superseded_obligation_ids", tuple(self.superseded_obligation_ids))
        object.__setattr__(self, "expected_tick_ids", tuple(self.expected_tick_ids))
        object.__setattr__(self, "completed_tick_ids", tuple(self.completed_tick_ids))
        object.__setattr__(self, "missed_tick_ids", tuple(self.missed_tick_ids))
        object.__setattr__(
            self,
            "escalated_missed_obligation_ids",
            tuple(self.escalated_missed_obligation_ids),
        )


class AutonomousObligationPlanner:
    """Maintains durable expected work inventory, deduplication, deadlines, and missed ticks."""

    def __init__(self) -> None:
        self._by_id: dict[str, PlannedObligation] = {}
        self._seen_source_events: dict[tuple[str, str, int], str] = {}
        self._deduplicated_count = 0
        self._skipped_non_trading: list[str] = []

    @property
    def obligations(self) -> Mapping[str, PlannedObligation]:
        return MappingProxyType(dict(self._by_id))

    def schedule_trigger(
        self,
        trigger: SourceTriggerEvent,
        *,
        calendar: Mapping[date, CalendarSessionRule],
        supersedes_obligation_id: str | None = None,
    ) -> PlannedObligation | None:
        """Register an obligation from a calendar or filing trigger, deduplicating events."""
        trigger = SourceTriggerEvent.model_validate(trigger)
        dedup_key = (trigger.scope, trigger.source_event_id, trigger.input_generation)
        if dedup_key in self._seen_source_events:
            self._deduplicated_count += 1
            existing_id = self._seen_source_events[dedup_key]
            existing = self._by_id[existing_id]
            updated = existing.model_copy(update={"attempt_count": existing.attempt_count + 1})
            self._by_id[existing_id] = updated
            return updated

        if trigger.obligation_kind == "trading_session_poll":
            cal_rule = calendar.get(trigger.event_date)
            if cal_rule is None:
                if trigger.event_date.weekday() >= 5:
                    self._skipped_non_trading.append(trigger.event_id)
                    return None
            else:
                cal_rule = CalendarSessionRule.model_validate(cal_rule)
                if not cal_rule.is_trading_day or cal_rule.is_holiday:
                    self._skipped_non_trading.append(trigger.event_id)
                    return None

        ob_id = f"ob:{trigger.scope}:{trigger.source_event_id}:g{trigger.input_generation}"
        run_key = compute_business_run_key(
            obligation_id=ob_id,
            input_generation=trigger.input_generation,
            workflow_version=trigger.workflow_version,
        )

        clean_super: str | None = None
        if supersedes_obligation_id is not None:
            clean_super = supersedes_obligation_id.strip()
            if clean_super not in self._by_id:
                raise ObligationPlannerError(f"unknown supersedes_obligation_id {clean_super!r}")
            old_ob = self._by_id[clean_super]
            if old_ob.input_generation >= trigger.input_generation:
                raise ObligationPlannerError(
                    "superseding obligation must carry strictly newer input_generation"
                )
            self._by_id[clean_super] = old_ob.model_copy(
                update={
                    "disposition": "superseded",
                    "disposition_reason": f"superseded_by:{ob_id}",
                }
            )

        ob = PlannedObligation(
            obligation_id=ob_id,
            business_run_key=run_key,
            obligation_kind=trigger.obligation_kind,
            scope=trigger.scope,
            source_event_id=trigger.source_event_id,
            event_date=trigger.event_date,
            due_start=trigger.due_start,
            due_end=trigger.due_end,
            input_generation=trigger.input_generation,
            workflow_version=trigger.workflow_version,
            policy_version=trigger.policy_version,
            prerequisites=trigger.prerequisites,
            completion_predicate=trigger.completion_predicate,
            disposition="due",
            supersedes_obligation_id=clean_super,
        )
        self._by_id[ob_id] = ob
        self._seen_source_events[dedup_key] = ob_id
        return ob

    def update_filing_deadline(
        self,
        obligation_id: str,
        *,
        new_due_end: datetime,
        reason: str,
    ) -> PlannedObligation:
        """Adjust filing deadline explicitly while validating window bounds."""
        if obligation_id not in self._by_id:
            raise ObligationPlannerError(f"unknown obligation_id {obligation_id!r}")
        if new_due_end.tzinfo is None or new_due_end.utcoffset() is None:
            raise ObligationPlannerError("new_due_end must be timezone-aware")
        clean_reason = reason.strip()
        if not clean_reason:
            raise ObligationPlannerError("deadline update requires non-empty reason")
        existing = self._by_id[obligation_id]
        due_end_utc = new_due_end.astimezone(UTC)
        if due_end_utc < existing.due_start:
            raise ObligationPlannerError("new_due_end cannot precede due_start")
        updated = existing.model_copy(
            update={"due_end": due_end_utc, "disposition_reason": clean_reason}
        )
        self._by_id[obligation_id] = updated
        return updated

    def set_disposition(
        self,
        obligation_id: str,
        *,
        disposition: ObligationDisposition,
        reason: str,
    ) -> PlannedObligation:
        """Record an explicit disposition (completed, deferred_with_reason, escalated, etc.)."""
        if obligation_id not in self._by_id:
            raise ObligationPlannerError(f"unknown obligation_id {obligation_id!r}")
        clean_reason = reason.strip()
        if not clean_reason:
            raise ObligationPlannerError("disposition change requires reason")
        updated = self._by_id[obligation_id].model_copy(
            update={"disposition": disposition, "disposition_reason": clean_reason}
        )
        self._by_id[obligation_id] = updated
        return updated

    def reconcile_expected_ticks(
        self,
        *,
        expected_tick_event_ids: Sequence[str],
        completed_tick_event_ids: Sequence[str],
        escalate_missed: bool = True,
    ) -> PlannerReconciliationReport:
        """Compare expected scheduler ticks against completed ticks and escalate missed work."""
        exp_clean = tuple(sorted({e.strip() for e in expected_tick_event_ids if e.strip()}))
        comp_clean = tuple(sorted({c.strip() for c in completed_tick_event_ids if c.strip()}))
        missed = tuple(e for e in exp_clean if e not in set(comp_clean))

        escalated_obs: list[str] = []
        if escalate_missed:
            for tick_event in missed:
                for ob_id, ob in sorted(self._by_id.items()):
                    if ob.source_event_id == tick_event and ob.disposition == "due":
                        self._by_id[ob_id] = ob.model_copy(
                            update={
                                "disposition": "escalated",
                                "disposition_reason": f"missed_scheduler_tick:{tick_event}",
                            }
                        )
                        escalated_obs.append(ob_id)

        unaccounted = sum(
            1
            for ob in self._by_id.values()
            if ob.disposition
            not in {"due", "completed", "deferred_with_reason", "superseded", "escalated"}
        )
        superseded = tuple(
            sorted(
                ob.obligation_id for ob in self._by_id.values() if ob.disposition == "superseded"
            )
        )
        return PlannerReconciliationReport(
            planned_obligations=tuple(self._by_id.values()),
            deduplicated_event_count=self._deduplicated_count,
            skipped_weekend_or_holiday_events=tuple(self._skipped_non_trading),
            superseded_obligation_ids=superseded,
            expected_tick_ids=exp_clean,
            completed_tick_ids=comp_clean,
            missed_tick_ids=missed,
            escalated_missed_obligation_ids=tuple(escalated_obs),
            unaccounted_obligations_count=unaccounted,
        )
