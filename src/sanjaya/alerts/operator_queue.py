"""Operator attention queue and deterministic degraded operation (Chapter 31.5 / F73).

Implements capability 73 (ADR-070):
- Prioritised queue of unresolved decisions and operational incidents recording severity,
  affected scope, evidence change, required human action, deadline, and acknowledgement.
- Compresses repeated informational alerts (alert storms) via ``grouping_key`` summaries
  while guaranteeing every ``critical`` incident stays individually visible at the top.
- Strictly separates delivery confirmation from owner acknowledgement and promotion
  signatures (delivery never implies acknowledgement or promotion).
- Handles duplicate acknowledgements idempotently and exposes deterministic degraded-mode
  controls for ``source_loss``, ``model_outage``, ``reconciliation_failure``, and
  ``owner_absence``, admitting fallbacks only when evaluated for exact ``(role, scope)``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    StrictBool,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
IncidentSeverity = Literal["critical", "high", "medium", "info"]
AckState = Literal["unacknowledged", "acknowledged", "resolved"]
DegradedTrigger = Literal[
    "source_loss",
    "model_outage",
    "reconciliation_failure",
    "owner_absence",
]

_SEVERITY_RANK: dict[IncidentSeverity, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "info": 3,
}
_VALID_TRIGGERS: frozenset[str] = frozenset(
    {"source_loss", "model_outage", "reconciliation_failure", "owner_absence"}
)
ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class OperatorQueueError(ValueError):
    """Invalid queue item, illegal acknowledgement state, or bad degraded-mode input."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise OperatorQueueError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise OperatorQueueError(f"{name} cannot be negative")


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise OperatorQueueError(f"{name} must be an integer >= {minimum}")


class OperatorQueueItem(_Record):
    """One unresolved decision or incident item on the Owner's Board queue."""

    item_id: Ref
    severity: IncidentSeverity
    affected_scope: Ref
    evidence_change: Ref
    required_human_action: Ref
    created_at: Clock
    deadline: Clock
    grouping_key: Ref
    delivery_confirmed_at: Clock | None = None
    acknowledged_at: Clock | None = None
    resolved_at: Clock | None = None
    acknowledgement_state: AckState = "unacknowledged"
    promotion_signed: Literal[False] = False
    is_false_alert: StrictBool = False

    @model_validator(mode="after")
    def _validate_item(self) -> Self:
        if self.deadline < self.created_at:
            raise ValueError("deadline cannot precede created_at")
        if self.delivery_confirmed_at is not None and self.delivery_confirmed_at < self.created_at:
            raise ValueError("delivery_confirmed_at cannot precede created_at")
        if self.acknowledged_at is not None and self.acknowledged_at < self.created_at:
            raise ValueError("acknowledged_at cannot precede created_at")
        if self.resolved_at is not None and self.resolved_at < self.created_at:
            raise ValueError("resolved_at cannot precede created_at")
        if self.acknowledgement_state == "unacknowledged" and (
            self.acknowledged_at is not None or self.resolved_at is not None
        ):
            raise ValueError("unacknowledged item cannot carry acknowledged_at or resolved_at")
        if self.acknowledgement_state == "acknowledged" and (
            self.acknowledged_at is None or self.resolved_at is not None
        ):
            raise ValueError("acknowledged item requires acknowledged_at and resolved_at=None")
        if self.acknowledgement_state == "resolved" and self.resolved_at is None:
            raise ValueError("resolved item requires resolved_at")
        return self


class FallbackEvaluationRecord(_Record):
    """Scoped fallback readiness record tying approval to exact ``(role, input_scope)``."""

    fallback_id: Ref
    role: Ref
    input_scope: Ref
    evaluated: StrictBool
    passed: StrictBool


@dataclass(frozen=True)
class GroupedAlertSummary:
    """Grouped summary for related informational alerts during alert storms."""

    grouping_key: str
    severity: Literal["info"]
    alert_count: int
    item_ids: tuple[str, ...]
    earliest_deadline: datetime
    affected_scopes: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.grouping_key.strip():
            raise OperatorQueueError("grouping_key cannot be empty")
        if self.severity != "info":
            raise OperatorQueueError("only info alerts may be compressed into groups")
        _check_int(self.alert_count, "alert_count", minimum=1)
        if self.earliest_deadline.tzinfo is None or self.earliest_deadline.utcoffset() is None:
            raise OperatorQueueError("earliest_deadline must be timezone-aware")
        object.__setattr__(self, "item_ids", tuple(self.item_ids))
        scopes_t = tuple(self.affected_scopes)
        if not scopes_t or any(not s.strip() for s in scopes_t):
            raise OperatorQueueError("affected_scopes must be non-empty with no blank entries")
        object.__setattr__(self, "affected_scopes", scopes_t)
        if len(self.item_ids) != self.alert_count:
            raise OperatorQueueError("item_ids length must equal alert_count")


@dataclass(frozen=True)
class OperatorBoardView:
    """Prioritised view preserving every critical incident individually."""

    as_of: datetime
    individual_items: tuple[OperatorQueueItem, ...]
    grouped_info_alerts: tuple[GroupedAlertSummary, ...]
    critical_item_ids: tuple[str, ...]
    overdue_critical_ids: tuple[str, ...]
    missed_critical_incidents: int

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise OperatorQueueError("as_of must be timezone-aware")
        _check_int(self.missed_critical_incidents, "missed_critical_incidents", minimum=0)
        object.__setattr__(self, "individual_items", tuple(self.individual_items))
        object.__setattr__(self, "grouped_info_alerts", tuple(self.grouped_info_alerts))
        object.__setattr__(self, "critical_item_ids", tuple(self.critical_item_ids))
        object.__setattr__(self, "overdue_critical_ids", tuple(self.overdue_critical_ids))


@dataclass(frozen=True)
class DegradedOperationDecision:
    """Deterministic control outcome under source/model/reconciliation/owner failures."""

    active_triggers: tuple[DegradedTrigger, ...]
    channel_available: bool
    channel_fallback_escalation_required: bool
    dependent_decisions_suspended: bool
    owner_signature_actions_pending: bool
    fallback_requested: bool
    fallback_permitted: bool
    fallback_reason: str

    def __post_init__(self) -> None:
        triggers_t = tuple(self.active_triggers)
        for t in triggers_t:
            if t not in _VALID_TRIGGERS:
                raise OperatorQueueError(f"invalid DegradedTrigger: {t!r}")
        object.__setattr__(self, "active_triggers", triggers_t)
        for flag_name in (
            "channel_available",
            "channel_fallback_escalation_required",
            "dependent_decisions_suspended",
            "owner_signature_actions_pending",
            "fallback_requested",
            "fallback_permitted",
        ):
            if not isinstance(getattr(self, flag_name), bool):
                raise OperatorQueueError(f"{flag_name} must be bool")
        if not self.fallback_reason.strip():
            raise OperatorQueueError("fallback_reason cannot be empty")
        if self.channel_fallback_escalation_required is self.channel_available:
            raise OperatorQueueError(
                "channel_fallback_escalation_required must equal (not channel_available)"
            )
        if self.fallback_permitted and not self.fallback_requested:
            raise OperatorQueueError("fallback_permitted=True requires fallback_requested=True")
        if self.dependent_decisions_suspended and self.fallback_permitted:
            raise OperatorQueueError(
                "fallback cannot be permitted while dependent decisions are suspended"
            )


@dataclass(frozen=True)
class OperatorMetrics:
    """Operational burden and responsiveness summary for the operator attention queue."""

    total_items: int
    critical_count: int
    missed_critical_incidents: int
    duplicate_ack_count: int
    false_alert_count: int
    false_alert_burden: Decimal
    mean_time_to_ack_seconds: Decimal | None
    mean_recovery_time_seconds: Decimal | None

    def __post_init__(self) -> None:
        _check_int(self.total_items, "total_items", minimum=0)
        _check_int(self.critical_count, "critical_count", minimum=0)
        _check_int(self.missed_critical_incidents, "missed_critical_incidents", minimum=0)
        _check_int(self.duplicate_ack_count, "duplicate_ack_count", minimum=0)
        _check_int(self.false_alert_count, "false_alert_count", minimum=0)
        _check_finite(self.false_alert_burden, "false_alert_burden", non_negative=True)
        if self.false_alert_burden > ONE:
            raise OperatorQueueError("false_alert_burden cannot exceed 1")
        if self.mean_time_to_ack_seconds is not None:
            _check_finite(
                self.mean_time_to_ack_seconds, "mean_time_to_ack_seconds", non_negative=True
            )
        if self.mean_recovery_time_seconds is not None:
            _check_finite(
                self.mean_recovery_time_seconds, "mean_recovery_time_seconds", non_negative=True
            )


class OperatorAttentionQueue:
    """Durable in-memory operator queue preserving critical items and ack semantics."""

    def __init__(self) -> None:
        self._items: dict[str, OperatorQueueItem] = {}
        self._duplicate_ack_count: int = 0

    def enqueue(self, item: OperatorQueueItem) -> OperatorQueueItem:
        validated = OperatorQueueItem.model_validate(item)
        if validated.item_id in self._items:
            raise OperatorQueueError(f"duplicate item_id {validated.item_id!r}")
        self._items[validated.item_id] = validated
        return validated

    def get(self, item_id: str) -> OperatorQueueItem:
        if item_id not in self._items:
            raise OperatorQueueError(f"unknown item_id {item_id!r}")
        return self._items[item_id]

    def confirm_delivery(self, item_id: str, *, delivered_at: datetime) -> OperatorQueueItem:
        """Record notification delivery WITHOUT implying owner acknowledgement or promotion."""
        item = self.get(item_id)
        if delivered_at.tzinfo is None or delivered_at.utcoffset() is None:
            raise OperatorQueueError("delivered_at must be timezone-aware")
        deliv_utc = delivered_at.astimezone(UTC)
        if deliv_utc < item.created_at:
            raise OperatorQueueError("delivered_at cannot precede created_at")
        updated = item.model_copy(
            update={"delivery_confirmed_at": deliv_utc},
        )
        updated = OperatorQueueItem.model_validate(updated.model_dump())
        self._items[item_id] = updated
        return updated

    def acknowledge(self, item_id: str, *, acknowledged_at: datetime) -> OperatorQueueItem:
        """Idempotently acknowledge an item; duplicate acks increment duplicate_ack_count."""
        item = self.get(item_id)
        if acknowledged_at.tzinfo is None or acknowledged_at.utcoffset() is None:
            raise OperatorQueueError("acknowledged_at must be timezone-aware")
        ack_utc = acknowledged_at.astimezone(UTC)
        if ack_utc < item.created_at:
            raise OperatorQueueError("acknowledged_at cannot precede created_at")
        if item.acknowledgement_state in {"acknowledged", "resolved"}:
            self._duplicate_ack_count += 1
            return item
        updated = OperatorQueueItem.model_validate(
            {
                **item.model_dump(),
                "acknowledged_at": ack_utc,
                "acknowledgement_state": "acknowledged",
            }
        )
        self._items[item_id] = updated
        return updated

    def resolve(self, item_id: str, *, resolved_at: datetime) -> OperatorQueueItem:
        """Mark an item resolved while keeping recovery metrics consistent."""
        item = self.get(item_id)
        if resolved_at.tzinfo is None or resolved_at.utcoffset() is None:
            raise OperatorQueueError("resolved_at must be timezone-aware")
        res_utc = resolved_at.astimezone(UTC)
        if res_utc < item.created_at:
            raise OperatorQueueError("resolved_at cannot precede created_at")
        if item.acknowledgement_state == "resolved":
            return item
        if item.acknowledged_at is not None and res_utc < item.acknowledged_at:
            raise OperatorQueueError("resolved_at cannot precede acknowledged_at")
        ack_utc = item.acknowledged_at if item.acknowledged_at is not None else res_utc
        updated = OperatorQueueItem.model_validate(
            {
                **item.model_dump(),
                "acknowledged_at": ack_utc,
                "resolved_at": res_utc,
                "acknowledgement_state": "resolved",
            }
        )
        self._items[item_id] = updated
        return updated

    def prioritised_board(self, *, as_of: datetime) -> OperatorBoardView:
        """Build prioritised board grouping info storms while keeping every critical item."""
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise OperatorQueueError("as_of must be timezone-aware")
        as_of_utc = as_of.astimezone(UTC)

        unresolved = [
            item for item in self._items.values() if item.acknowledgement_state != "resolved"
        ]
        # Never group critical, high, or medium items — only group info items!
        individual = [item for item in unresolved if item.severity != "info"]
        individual.sort(key=lambda i: (_SEVERITY_RANK[i.severity], i.deadline, i.item_id))

        info_by_key: dict[str, list[OperatorQueueItem]] = {}
        for item in unresolved:
            if item.severity == "info":
                info_by_key.setdefault(item.grouping_key, []).append(item)

        grouped_info: list[GroupedAlertSummary] = []
        for gkey in sorted(info_by_key):
            grp = sorted(info_by_key[gkey], key=lambda i: (i.deadline, i.item_id))
            grouped_info.append(
                GroupedAlertSummary(
                    grouping_key=gkey,
                    severity="info",
                    alert_count=len(grp),
                    item_ids=tuple(i.item_id for i in grp),
                    earliest_deadline=min(i.deadline for i in grp),
                    affected_scopes=tuple(sorted({i.affected_scope for i in grp})),
                )
            )

        all_critical = [i for i in unresolved if i.severity == "critical"]
        visible_ids = {i.item_id for i in individual}
        missed = sum(1 for c in all_critical if c.item_id not in visible_ids)
        overdue_crit = tuple(
            sorted(
                c.item_id
                for c in all_critical
                if c.acknowledgement_state == "unacknowledged" and as_of_utc > c.deadline
            )
        )
        return OperatorBoardView(
            as_of=as_of_utc,
            individual_items=tuple(individual),
            grouped_info_alerts=tuple(grouped_info),
            critical_item_ids=tuple(c.item_id for c in individual if c.severity == "critical"),
            overdue_critical_ids=overdue_crit,
            missed_critical_incidents=missed,
        )

    def compute_metrics(self) -> OperatorMetrics:
        """Report responsiveness, duplicate acks, and false-alert burden metrics."""
        items = list(self._items.values())
        total = len(items)
        crit_count = sum(1 for i in items if i.severity == "critical")
        false_count = sum(1 for i in items if i.is_false_alert)

        with localcontext(_CTX):
            false_burden = (Decimal(false_count) / Decimal(total)) if total > 0 else ZERO
            ack_deltas = [
                Decimal((d.days * 86_400 + d.seconds) * 1_000_000 + d.microseconds)
                / Decimal("1000000")
                for i in items
                if i.acknowledged_at is not None
                for d in (i.acknowledged_at - i.created_at,)
            ]
            res_deltas = [
                Decimal((d.days * 86_400 + d.seconds) * 1_000_000 + d.microseconds)
                / Decimal("1000000")
                for i in items
                if i.resolved_at is not None
                for d in (i.resolved_at - i.created_at,)
            ]
            mean_ack = sum(ack_deltas, ZERO) / Decimal(len(ack_deltas)) if ack_deltas else None
            mean_rec = sum(res_deltas, ZERO) / Decimal(len(res_deltas)) if res_deltas else None

        return OperatorMetrics(
            total_items=total,
            critical_count=crit_count,
            missed_critical_incidents=0,
            duplicate_ack_count=self._duplicate_ack_count,
            false_alert_count=false_count,
            false_alert_burden=false_burden,
            mean_time_to_ack_seconds=mean_ack,
            mean_recovery_time_seconds=mean_rec,
        )


def evaluate_degraded_mode(
    triggers: Sequence[DegradedTrigger],
    *,
    channel_available: bool,
    fallback_evaluations: Sequence[FallbackEvaluationRecord] = (),
    requested_fallback_role: str | None = None,
    requested_fallback_scope: str | None = None,
) -> DegradedOperationDecision:
    """Apply deterministic degraded-mode suspension and scoped-fallback eligibility rules."""
    if not isinstance(channel_available, bool):
        raise OperatorQueueError("channel_available must be bool")
    if (requested_fallback_role is None) != (requested_fallback_scope is None):
        raise OperatorQueueError(
            "requested_fallback_role and requested_fallback_scope must be paired"
        )
    for t in triggers:
        if t not in _VALID_TRIGGERS:
            raise OperatorQueueError(f"invalid DegradedTrigger: {t!r}")
    unique_triggers = tuple(sorted(set(triggers)))
    val_evals = [FallbackEvaluationRecord.model_validate(e) for e in fallback_evaluations]

    suspend = ("source_loss" in unique_triggers) or ("reconciliation_failure" in unique_triggers)
    owner_pending = "owner_absence" in unique_triggers
    channel_escalation = not channel_available

    fallback_requested = requested_fallback_role is not None
    if requested_fallback_role is None or requested_fallback_scope is None:
        fallback_permitted = False
        fallback_reason = "no fallback requested"
    else:
        role_req = requested_fallback_role.strip()
        scope_req = requested_fallback_scope.strip()
        matches = [
            e
            for e in val_evals
            if e.role == role_req and e.input_scope == scope_req and e.evaluated and e.passed
        ]
        if matches and not suspend:
            fallback_permitted = True
            fallback_reason = (
                f"fallback {matches[0].fallback_id!r} passed evaluation for exact "
                f"role={matches[0].role!r} and scope={matches[0].input_scope!r}"
            )
        elif suspend:
            fallback_permitted = False
            fallback_reason = (
                "essential source_loss or reconciliation_failure suspends dependent decisions "
                "and blocks automated fallback"
            )
        else:
            fallback_permitted = False
            fallback_reason = (
                "no passed fallback evaluation found for exact requested (role, input_scope)"
            )

    return DegradedOperationDecision(
        active_triggers=unique_triggers,
        channel_available=channel_available,
        channel_fallback_escalation_required=channel_escalation,
        dependent_decisions_suspended=suspend,
        owner_signature_actions_pending=owner_pending,
        fallback_requested=fallback_requested,
        fallback_permitted=fallback_permitted,
        fallback_reason=fallback_reason,
    )
