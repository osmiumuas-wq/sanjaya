"""A75 durable workflow supervisor with expiring leases, fencing tokens, and fault classes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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

WorkflowState = Literal[
    "due",
    "claimed",
    "running",
    "verifying",
    "completed",
    "deferred",
    "superseded",
    "suspended",
    "cancelled",
    "failed",
]
FaultCategory = Literal[
    "transient_error",
    "permanent_input_error",
    "negative_research_result",
    "unknown_external_effect",
]

_TERMINAL_STATES: frozenset[WorkflowState] = frozenset(
    {"completed", "failed", "cancelled", "superseded"}
)


class WorkflowSupervisorError(ValueError):
    """Fencing token rejection, expired lease, illegal state jump, or retry exhaustion."""


def _ensure_utc(stamp: datetime, name: str) -> datetime:
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise WorkflowSupervisorError(f"{name} must be timezone-aware")
    return stamp.astimezone(UTC)


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class TransitionEvent(_Record):
    """Append-only transition audit event with fencing token and policy metadata."""

    sequence_no: StrictInt = Field(ge=1)
    obligation_id: Ref
    from_state: WorkflowState
    to_state: WorkflowState
    prior_version: StrictInt = Field(ge=0)
    new_version: StrictInt = Field(ge=1)
    trigger: Ref
    policy_version: Ref
    actor: Ref
    occurred_at: Clock
    reason: Ref
    fencing_token: StrictInt = Field(ge=0)


class SupervisedWorkflowRecord(_Record):
    """Mutable-via-supervisor durable workflow state with lease and checkpoint metadata."""

    obligation_id: Ref
    scope: Ref
    workflow_version: Ref
    policy_version: Ref
    state: WorkflowState
    version: StrictInt = Field(ge=1)
    fencing_token: StrictInt = Field(ge=0)
    lease_holder: Ref | None = None
    lease_expires_at: Clock | None = None
    checkpoint_stage: Ref | None = None
    retry_count: StrictInt = Field(ge=0)
    max_retries: StrictInt = Field(ge=0)
    outcome_kind: Literal[
        "pending",
        "positive_verified",
        "negative_research_result",
        "permanent_input_error",
        "transient_retry_exhausted",
        "cancelled",
        "superseded",
    ] = "pending"
    unknown_external_effect_pending: StrictBool = False
    accepted_generation: StrictInt | None = None


@dataclass(frozen=True)
class EffectPrecheckVerdict:
    """Authority & fencing check performed by effect adapters immediately prior to dispatch."""

    permitted: bool
    obligation_id: str
    fencing_token: int
    reason: str


class DurableWorkflowSupervisor:
    """Supervises durable workflow states, monotonic fencing tokens, retries, and checkpoints."""

    def __init__(self, *, max_retries: int = 2) -> None:
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
            raise WorkflowSupervisorError("max_retries must be integer >= 0")
        self._max_retries = max_retries
        self._workflows: dict[str, SupervisedWorkflowRecord] = {}
        self._journal: list[TransitionEvent] = []
        self._scope_active: dict[str, bool] = {}

    @property
    def journal(self) -> tuple[TransitionEvent, ...]:
        return tuple(self._journal)

    def get(self, obligation_id: str) -> SupervisedWorkflowRecord:
        if obligation_id not in self._workflows:
            raise WorkflowSupervisorError(f"unknown obligation_id {obligation_id!r}")
        return self._workflows[obligation_id]

    def set_scope_active(self, scope: str, *, active: bool) -> None:
        self._scope_active[scope.strip()] = active

    def _is_scope_active(self, scope: str) -> bool:
        return self._scope_active.get(scope, True)

    def _append_transition(
        self,
        *,
        prev: SupervisedWorkflowRecord,
        next_rec: SupervisedWorkflowRecord,
        trigger: str,
        actor: str,
        occurred_at: datetime,
        reason: str,
    ) -> SupervisedWorkflowRecord:
        self._journal.append(
            TransitionEvent(
                sequence_no=len(self._journal) + 1,
                obligation_id=prev.obligation_id,
                from_state=prev.state,
                to_state=next_rec.state,
                prior_version=prev.version,
                new_version=next_rec.version,
                trigger=trigger,
                policy_version=next_rec.policy_version,
                actor=actor,
                occurred_at=occurred_at,
                reason=reason,
                fencing_token=next_rec.fencing_token,
            )
        )
        self._workflows[prev.obligation_id] = next_rec
        return next_rec

    def register_due_obligation(
        self,
        *,
        obligation_id: str,
        scope: str,
        workflow_version: str,
        policy_version: str,
    ) -> SupervisedWorkflowRecord:
        clean_id = obligation_id.strip()
        if not clean_id or clean_id in self._workflows:
            raise WorkflowSupervisorError(f"invalid or duplicate obligation_id {clean_id!r}")
        rec = SupervisedWorkflowRecord(
            obligation_id=clean_id,
            scope=scope.strip(),
            workflow_version=workflow_version.strip(),
            policy_version=policy_version.strip(),
            state="due",
            version=1,
            fencing_token=0,
            retry_count=0,
            max_retries=self._max_retries,
        )
        self._workflows[clean_id] = rec
        return rec

    def claim_obligation(
        self,
        obligation_id: str,
        *,
        worker_id: str,
        now: datetime,
        lease_ttl_seconds: int = 60,
    ) -> SupervisedWorkflowRecord:
        """Atomically claim a due obligation, issuing an incremented monotonic fencing token."""
        rec = self.get(obligation_id)
        now_utc = _ensure_utc(now, "now")
        if lease_ttl_seconds <= 0:
            raise WorkflowSupervisorError("lease_ttl_seconds must be positive")
        if not self._is_scope_active(rec.scope):
            raise WorkflowSupervisorError(f"scope {rec.scope!r} is suspended")
        if rec.state != "due":
            raise WorkflowSupervisorError(
                f"obligation {obligation_id!r} cannot be claimed from state {rec.state!r}"
            )
        if rec.unknown_external_effect_pending:
            raise WorkflowSupervisorError("unknown external effect must be reconciled before claim")

        new_token = rec.fencing_token + 1
        next_rec = rec.model_copy(
            update={
                "state": "claimed",
                "version": rec.version + 1,
                "fencing_token": new_token,
                "lease_holder": worker_id.strip(),
                "lease_expires_at": now_utc + timedelta(seconds=lease_ttl_seconds),
            }
        )
        return self._append_transition(
            prev=rec,
            next_rec=next_rec,
            trigger="claim",
            actor=worker_id.strip(),
            occurred_at=now_utc,
            reason=f"claimed_with_fence_{new_token}",
        )

    def start_running(
        self,
        obligation_id: str,
        *,
        worker_id: str,
        fencing_token: int,
        now: datetime,
    ) -> SupervisedWorkflowRecord:
        """Transition claimed obligation to running after verifying lease & fencing token."""
        rec = self.get(obligation_id)
        now_utc = _ensure_utc(now, "now")
        self._verify_worker_authority(
            rec, worker_id=worker_id, fencing_token=fencing_token, now=now_utc
        )
        if rec.state != "claimed":
            raise WorkflowSupervisorError(
                f"start_running requires claimed state, got {rec.state!r}"
            )
        next_rec = rec.model_copy(update={"state": "running", "version": rec.version + 1})
        return self._append_transition(
            prev=rec,
            next_rec=next_rec,
            trigger="start_running",
            actor=worker_id.strip(),
            occurred_at=now_utc,
            reason="admitted_workflow_started",
        )

    def save_checkpoint(
        self,
        obligation_id: str,
        *,
        worker_id: str,
        fencing_token: int,
        checkpoint_stage: str,
        now: datetime,
    ) -> SupervisedWorkflowRecord:
        """Persist checkpoint only if caller holds current fencing token and active lease."""
        rec = self.get(obligation_id)
        now_utc = _ensure_utc(now, "now")
        self._verify_worker_authority(
            rec, worker_id=worker_id, fencing_token=fencing_token, now=now_utc
        )
        if rec.state != "running":
            raise WorkflowSupervisorError(
                f"save_checkpoint requires running state, got {rec.state!r}"
            )
        next_rec = rec.model_copy(
            update={
                "checkpoint_stage": checkpoint_stage.strip(),
                "version": rec.version + 1,
            }
        )
        self._workflows[obligation_id] = next_rec
        return next_rec

    def verify_effect_authority(
        self,
        obligation_id: str,
        *,
        worker_id: str,
        fencing_token: int,
        now: datetime,
    ) -> EffectPrecheckVerdict:
        """Immediate pre-send adapter authority check rejecting stale fences or expired leases."""
        rec = self.get(obligation_id)
        now_utc = _ensure_utc(now, "now")
        try:
            self._verify_worker_authority(
                rec, worker_id=worker_id, fencing_token=fencing_token, now=now_utc
            )
            return EffectPrecheckVerdict(
                permitted=True,
                obligation_id=rec.obligation_id,
                fencing_token=fencing_token,
                reason="authority_current",
            )
        except WorkflowSupervisorError as exc:
            return EffectPrecheckVerdict(
                permitted=False,
                obligation_id=rec.obligation_id,
                fencing_token=fencing_token,
                reason=str(exc),
            )

    def reclaim_expired_lease(
        self,
        obligation_id: str,
        *,
        supervisor_id: str,
        now: datetime,
        unknown_external_effect_in_flight: bool = False,
    ) -> SupervisedWorkflowRecord:
        """Assume verification ownership under a fresh fence when active lease expires."""
        rec = self.get(obligation_id)
        now_utc = _ensure_utc(now, "now")
        if rec.state not in {"claimed", "running"}:
            raise WorkflowSupervisorError(
                f"reclaim_expired_lease requires claimed/running, got {rec.state!r}"
            )
        if rec.lease_expires_at is None or now_utc <= rec.lease_expires_at:
            raise WorkflowSupervisorError("active lease has not yet expired")

        new_token = rec.fencing_token + 1
        next_rec = rec.model_copy(
            update={
                "state": "verifying",
                "version": rec.version + 1,
                "fencing_token": new_token,
                "lease_holder": supervisor_id.strip(),
                "lease_expires_at": None,
                "unknown_external_effect_pending": unknown_external_effect_in_flight,
            }
        )
        return self._append_transition(
            prev=rec,
            next_rec=next_rec,
            trigger="lease_expired_takeover",
            actor=supervisor_id.strip(),
            occurred_at=now_utc,
            reason="supervisor_reclaimed_expired_lease",
        )

    def reconcile_and_requeue(
        self,
        obligation_id: str,
        *,
        supervisor_id: str,
        now: datetime,
        effect_confirmed_resolved: bool,
    ) -> SupervisedWorkflowRecord:
        """Return a verified/reconciled workflow back to due so another worker can resume."""
        rec = self.get(obligation_id)
        now_utc = _ensure_utc(now, "now")
        if rec.state not in {"verifying", "deferred", "suspended"}:
            raise WorkflowSupervisorError(f"cannot requeue from state {rec.state!r}")
        if not effect_confirmed_resolved or not self._is_scope_active(rec.scope):
            raise WorkflowSupervisorError("unresolved effect or inactive scope blocks requeue")
        next_rec = rec.model_copy(
            update={
                "state": "due",
                "version": rec.version + 1,
                "unknown_external_effect_pending": False,
                "lease_holder": None,
                "lease_expires_at": None,
            }
        )
        return self._append_transition(
            prev=rec,
            next_rec=next_rec,
            trigger="reconciled_requeue",
            actor=supervisor_id.strip(),
            occurred_at=now_utc,
            reason="reconciled_ready_to_resume_from_checkpoint",
        )

    def commit_completion(
        self,
        obligation_id: str,
        *,
        worker_id: str,
        fencing_token: int,
        accepted_generation: int,
        negative_research_result: bool = False,
        now: datetime,
    ) -> SupervisedWorkflowRecord:
        """Atomically commit completion (idempotent on repeat; validates token before writing)."""
        rec = self.get(obligation_id)
        now_utc = _ensure_utc(now, "now")
        if rec.state in _TERMINAL_STATES:
            return rec
        self._verify_worker_authority(
            rec, worker_id=worker_id, fencing_token=fencing_token, now=now_utc
        )
        if rec.state not in {"running", "verifying"}:
            raise WorkflowSupervisorError(f"cannot complete from state {rec.state!r}")
        outcome = "negative_research_result" if negative_research_result else "positive_verified"
        next_rec = rec.model_copy(
            update={
                "state": "completed",
                "version": rec.version + 1,
                "outcome_kind": outcome,
                "accepted_generation": accepted_generation,
                "lease_holder": None,
                "lease_expires_at": None,
            }
        )
        return self._append_transition(
            prev=rec,
            next_rec=next_rec,
            trigger="commit_completion",
            actor=worker_id.strip(),
            occurred_at=now_utc,
            reason=f"committed_{outcome}",
        )

    def handle_fault(
        self,
        obligation_id: str,
        *,
        worker_id: str,
        fencing_token: int,
        fault_category: FaultCategory,
        now: datetime,
        reason: str,
    ) -> SupervisedWorkflowRecord:
        """Apply Plan 32.3/32.4 fault semantics across transient/permanent/negative/unknown."""
        rec = self.get(obligation_id)
        now_utc = _ensure_utc(now, "now")
        if rec.state in _TERMINAL_STATES:
            return rec
        self._verify_worker_authority(
            rec, worker_id=worker_id, fencing_token=fencing_token, now=now_utc
        )

        if fault_category == "negative_research_result":
            return self.commit_completion(
                obligation_id,
                worker_id=worker_id,
                fencing_token=fencing_token,
                accepted_generation=rec.version,
                negative_research_result=True,
                now=now_utc,
            )
        if fault_category == "permanent_input_error":
            next_rec = rec.model_copy(
                update={
                    "state": "failed",
                    "version": rec.version + 1,
                    "outcome_kind": "permanent_input_error",
                    "lease_holder": None,
                    "lease_expires_at": None,
                }
            )
            return self._append_transition(
                prev=rec,
                next_rec=next_rec,
                trigger="permanent_input_error",
                actor=worker_id.strip(),
                occurred_at=now_utc,
                reason=reason.strip(),
            )
        if fault_category == "unknown_external_effect":
            next_rec = rec.model_copy(
                update={
                    "state": "suspended",
                    "version": rec.version + 1,
                    "unknown_external_effect_pending": True,
                    "lease_holder": None,
                    "lease_expires_at": None,
                }
            )
            return self._append_transition(
                prev=rec,
                next_rec=next_rec,
                trigger="unknown_external_effect",
                actor=worker_id.strip(),
                occurred_at=now_utc,
                reason=reason.strip(),
            )

        # Transient error (e.g. provider timeout): retry if under ceiling, else mark failed!
        new_retry = rec.retry_count + 1
        if new_retry > rec.max_retries:
            next_rec = rec.model_copy(
                update={
                    "state": "failed",
                    "version": rec.version + 1,
                    "retry_count": new_retry,
                    "outcome_kind": "transient_retry_exhausted",
                    "lease_holder": None,
                    "lease_expires_at": None,
                }
            )
            return self._append_transition(
                prev=rec,
                next_rec=next_rec,
                trigger="retry_ceiling_exhausted",
                actor=worker_id.strip(),
                occurred_at=now_utc,
                reason=f"exhausted_{rec.max_retries}_retries:{reason.strip()}",
            )
        next_rec = rec.model_copy(
            update={
                "state": "deferred",
                "version": rec.version + 1,
                "retry_count": new_retry,
                "lease_holder": None,
                "lease_expires_at": None,
            }
        )
        return self._append_transition(
            prev=rec,
            next_rec=next_rec,
            trigger="transient_retry_deferred",
            actor=worker_id.strip(),
            occurred_at=now_utc,
            reason=f"retry_{new_retry}:{reason.strip()}",
        )

    def _verify_worker_authority(
        self,
        rec: SupervisedWorkflowRecord,
        *,
        worker_id: str,
        fencing_token: int,
        now: datetime,
    ) -> None:
        if not self._is_scope_active(rec.scope):
            raise WorkflowSupervisorError(f"scope {rec.scope!r} is suspended")
        if fencing_token != rec.fencing_token:
            raise WorkflowSupervisorError(
                f"stale fencing token {fencing_token} != current {rec.fencing_token}"
            )
        if rec.lease_holder != worker_id.strip():
            raise WorkflowSupervisorError(
                f"worker {worker_id!r} does not hold lease ({rec.lease_holder!r})"
            )
        if rec.lease_expires_at is not None and now > rec.lease_expires_at:
            raise WorkflowSupervisorError("worker lease expired")
