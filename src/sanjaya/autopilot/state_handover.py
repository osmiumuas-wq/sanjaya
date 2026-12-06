"""A85 deterministic state explanation report, authenticated controls, and handover replay."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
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
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

JournalKind = Literal[
    "task_running",
    "task_completed",
    "task_due",
    "scope_suspended",
    "spend_update",
    "permission_set",
    "signature_queued",
    "scheduled_next",
    "pause_scope",
    "revoke_delegation",
    "handover_requested",
    "handover_completed",
    "in_flight_reconciled",
    "resume_scope",
]
ControlAction = Literal["pause_scope", "revoke_delegation", "request_handover", "resume_scope"]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class StateHandoverError(ValueError):
    """Unauthenticated control, stale interface generation, paused mutation, or replay drift."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class HandoverJournalRecord(_Record):
    """Durable append-only operational journal entry backing every state statement."""

    seq: StrictInt = Field(ge=1)
    record_id: Ref
    record_kind: JournalKind
    scope: Ref
    target_id: Ref
    generation: StrictInt = Field(ge=1)
    detail: Ref
    spent_delta_inr: NonNegativeDecimal = ZERO
    reserved_delta_inr: FiniteDecimal = ZERO
    occurred_at: Clock
    owner_absent: StrictBool = False


class OwnerControlCommand(_Record):
    """Authenticated owner control command validated against current interface generation."""

    command_id: Ref
    action: ControlAction
    scope: Ref
    owner_authenticated: StrictBool
    expected_interface_generation: StrictInt = Field(ge=1)
    prerequisites_verified: StrictBool = False
    reason: Ref
    issued_at: Clock


@dataclass(frozen=True)
class LinkedStateStatement:
    """Single human-facing state entry linked directly to its durable journal record."""

    item_id: str
    scope: str
    summary: str
    durable_record_id: str
    generation: int


@dataclass(frozen=True)
class StateExplanationReport:
    """Deterministic current-state report built solely by replaying the durable journal."""

    as_of_seq: int
    interface_generation: int
    owner_absent: bool
    handover_status: Literal["none", "in_progress", "completed"]
    running_items: tuple[LinkedStateStatement, ...]
    completed_items: tuple[LinkedStateStatement, ...]
    due_items: tuple[LinkedStateStatement, ...]
    suspended_or_paused_scopes: tuple[LinkedStateStatement, ...]
    reconciling_in_flight_effects: tuple[LinkedStateStatement, ...]
    money_spent_inr: Decimal
    money_reserved_inr: Decimal
    active_permissions: tuple[LinkedStateStatement, ...]
    pending_signatures: tuple[LinkedStateStatement, ...]
    next_scheduled_actions: tuple[LinkedStateStatement, ...]


def replay_state_from_journal(journal: Sequence[HandoverJournalRecord]) -> StateExplanationReport:
    """Reconstruct exact operational, financial, permission, and handover state from journal."""
    if not journal:
        return StateExplanationReport(
            as_of_seq=0,
            interface_generation=1,
            owner_absent=False,
            handover_status="none",
            running_items=(),
            completed_items=(),
            due_items=(),
            suspended_or_paused_scopes=(),
            reconciling_in_flight_effects=(),
            money_spent_inr=ZERO,
            money_reserved_inr=ZERO,
            active_permissions=(),
            pending_signatures=(),
            next_scheduled_actions=(),
        )

    val_j = [HandoverJournalRecord.model_validate(r) for r in journal]
    running: dict[str, LinkedStateStatement] = {}
    completed: dict[str, LinkedStateStatement] = {}
    due: dict[str, LinkedStateStatement] = {}
    suspended: dict[str, LinkedStateStatement] = {}
    in_flight: dict[str, LinkedStateStatement] = {}
    perms: dict[str, LinkedStateStatement] = {}
    sigs: dict[str, LinkedStateStatement] = {}
    next_actions: dict[str, LinkedStateStatement] = {}

    spent = ZERO
    reserved = ZERO
    iface_gen = 1
    owner_absent = False
    handover_status: Literal["none", "in_progress", "completed"] = "none"

    with localcontext(_CTX):
        for entry in val_j:
            if entry.generation > iface_gen:
                iface_gen = entry.generation
            owner_absent = entry.owner_absent
            stmt = LinkedStateStatement(
                item_id=entry.target_id,
                scope=entry.scope,
                summary=entry.detail,
                durable_record_id=entry.record_id,
                generation=entry.generation,
            )
            spent += entry.spent_delta_inr
            reserved += entry.reserved_delta_inr

            kind = entry.record_kind
            if kind == "task_due":
                due[entry.target_id] = stmt
            elif kind == "task_running":
                due.pop(entry.target_id, None)
                running[entry.target_id] = stmt
            elif kind == "task_completed":
                running.pop(entry.target_id, None)
                due.pop(entry.target_id, None)
                in_flight.pop(entry.target_id, None)
                completed[entry.target_id] = stmt
            elif kind == "scope_suspended":
                suspended[entry.scope] = stmt
            elif kind == "pause_scope":
                suspended[entry.scope] = stmt
                # Currently running items on that scope enter reconciling-in-flight status!
                for tid, r_stmt in running.items():
                    if r_stmt.scope == entry.scope:
                        in_flight[tid] = r_stmt
            elif kind == "in_flight_reconciled":
                in_flight.pop(entry.target_id, None)
                running.pop(entry.target_id, None)
                completed[entry.target_id] = stmt
            elif kind == "resume_scope":
                suspended.pop(entry.scope, None)
            elif kind == "permission_set":
                perms[entry.scope] = stmt
            elif kind == "revoke_delegation":
                perms.pop(entry.scope, None)
            elif kind == "signature_queued":
                sigs[entry.target_id] = stmt
            elif kind == "scheduled_next":
                next_actions[entry.target_id] = stmt
            elif kind == "handover_requested":
                handover_status = "in_progress"
            elif kind == "handover_completed":
                handover_status = "completed"

    return StateExplanationReport(
        as_of_seq=val_j[-1].seq,
        interface_generation=iface_gen,
        owner_absent=owner_absent,
        handover_status=handover_status,
        running_items=tuple(running.values()),
        completed_items=tuple(completed.values()),
        due_items=tuple(due.values()),
        suspended_or_paused_scopes=tuple(suspended.values()),
        reconciling_in_flight_effects=tuple(in_flight.values()),
        money_spent_inr=spent,
        money_reserved_inr=max(ZERO, reserved),
        active_permissions=tuple(perms.values()),
        pending_signatures=tuple(sigs.values()),
        next_scheduled_actions=tuple(next_actions.values()),
    )


class OwnerHandoverController:
    """Journal-backed runtime enforcing pause generations, authenticated controls, and replay."""

    def __init__(self) -> None:
        self._journal: list[HandoverJournalRecord] = []
        self._interface_generation = 1

    @property
    def journal(self) -> tuple[HandoverJournalRecord, ...]:
        return tuple(self._journal)

    @property
    def interface_generation(self) -> int:
        return self._interface_generation

    def append_event(
        self,
        *,
        record_id: str,
        record_kind: JournalKind,
        scope: str,
        target_id: str,
        detail: str,
        occurred_at: datetime,
        spent_delta_inr: Decimal = ZERO,
        reserved_delta_inr: Decimal = ZERO,
        owner_absent: bool = False,
    ) -> HandoverJournalRecord:
        if record_kind == "task_running":
            current = self.explain_state()
            paused_scopes = {s.scope for s in current.suspended_or_paused_scopes}
            if scope.strip() in paused_scopes:
                raise StateHandoverError(
                    f"scope {scope!r} is paused/suspended; new dependent effects are blocked"
                )
        entry = HandoverJournalRecord(
            seq=len(self._journal) + 1,
            record_id=record_id.strip(),
            record_kind=record_kind,
            scope=scope.strip(),
            target_id=target_id.strip(),
            generation=self._interface_generation,
            detail=detail.strip(),
            spent_delta_inr=spent_delta_inr,
            reserved_delta_inr=reserved_delta_inr,
            occurred_at=occurred_at,
            owner_absent=owner_absent,
        )
        self._journal.append(entry)
        return entry

    def apply_owner_control(self, cmd: OwnerControlCommand) -> HandoverJournalRecord:
        """Apply pause, delegation revocation, handover, or resume via authenticated interface."""
        cmd = OwnerControlCommand.model_validate(cmd)
        if not cmd.owner_authenticated:
            raise StateHandoverError("unauthenticated owner control refused")
        if cmd.expected_interface_generation != self._interface_generation:
            raise StateHandoverError(
                f"stale interface generation {cmd.expected_interface_generation} != "
                f"current {self._interface_generation}"
            )

        current = self.explain_state()
        if cmd.action == "resume_scope":
            if not cmd.prerequisites_verified:
                raise StateHandoverError("resume_scope requires current prerequisites verified")
            in_flight_for_scope = [
                f.item_id for f in current.reconciling_in_flight_effects if f.scope == cmd.scope
            ]
            if in_flight_for_scope:
                raise StateHandoverError(
                    f"cannot resume {cmd.scope!r} while in-flight effects reconcile: "
                    f"{in_flight_for_scope!r}"
                )

        action_to_journal: dict[ControlAction, JournalKind] = {
            "pause_scope": "pause_scope",
            "revoke_delegation": "revoke_delegation",
            "request_handover": "handover_requested",
            "resume_scope": "resume_scope",
        }
        self._interface_generation += 1
        entry = HandoverJournalRecord(
            seq=len(self._journal) + 1,
            record_id=cmd.command_id,
            record_kind=action_to_journal[cmd.action],
            scope=cmd.scope,
            target_id=cmd.scope,
            generation=self._interface_generation,
            detail=cmd.reason,
            occurred_at=cmd.issued_at,
        )
        self._journal.append(entry)
        return entry

    def explain_state(self) -> StateExplanationReport:
        """Produce deterministic current-state report matching durable journal replay."""
        return replay_state_from_journal(self._journal)
