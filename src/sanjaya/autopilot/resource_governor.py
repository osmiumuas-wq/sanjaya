"""A79 concurrent resource governor, protected control lanes, fair queues, and breakers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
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
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]

WorkLane = Literal["control", "recovery", "optional_research"]
ReservationStatus = Literal["reserved", "settled", "uncertain_charge_held"]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ResourceGovernorError(ValueError):
    """Illegal reservation transition, unknown provider, or malformed usage report."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class ResourceVector(_Record):
    """Multi-dimensional compute, financial, and source quota vector."""

    money_inr: NonNegativeDecimal = ZERO
    tokens: StrictInt = Field(default=0, ge=0)
    cpu_seconds: NonNegativeDecimal = ZERO
    memory_mb: NonNegativeDecimal = ZERO
    storage_mb: NonNegativeDecimal = ZERO
    source_quota_calls: StrictInt = Field(default=0, ge=0)

    def add(self, other: ResourceVector) -> ResourceVector:
        with localcontext(_CTX):
            return ResourceVector(
                money_inr=self.money_inr + other.money_inr,
                tokens=self.tokens + other.tokens,
                cpu_seconds=self.cpu_seconds + other.cpu_seconds,
                memory_mb=self.memory_mb + other.memory_mb,
                storage_mb=self.storage_mb + other.storage_mb,
                source_quota_calls=self.source_quota_calls + other.source_quota_calls,
            )

    def fits_within(self, limit: ResourceVector) -> bool:
        return (
            self.money_inr <= limit.money_inr
            and self.tokens <= limit.tokens
            and self.cpu_seconds <= limit.cpu_seconds
            and self.memory_mb <= limit.memory_mb
            and self.storage_mb <= limit.storage_mb
            and self.source_quota_calls <= limit.source_quota_calls
        )


class GovernorPoolLimits(_Record):
    """Strict isolation between protected control/recovery capacity and optional research."""

    control_recovery_reserve: ResourceVector
    optional_research_ceiling: ResourceVector
    global_max_fanout: StrictInt = Field(ge=1)
    per_workflow_max_fanout: StrictInt = Field(ge=1)
    max_queue_wait_age_seconds: NonNegativeDecimal = Decimal("120")


class ResourceReservationRequest(_Record):
    """Conservative worst-case resource reservation request prior to task execution."""

    reservation_id: Ref
    workflow_id: Ref
    lane: WorkLane
    provider_id: Ref
    conservative_max: ResourceVector


class QueuedWorkItem(_Record):
    """Fair-queue entry carrying lane weight and enqueue timestamp for starvation prevention."""

    item_id: Ref
    lane: WorkLane
    weight: PositiveDecimal = Decimal("1")
    enqueued_at: Clock


@dataclass(frozen=True)
class ReservationDecision:
    """Result of atomic resource reservation or visible deferral reason."""

    reservation_id: str
    granted: bool
    lane: WorkLane
    status: Literal["reserved", "deferred"]
    deferred_reason: str | None


@dataclass(frozen=True)
class SettlementReport:
    """Outcome of settling measured usage, holding timeout charges, or tripping breakers."""

    reservation_id: str
    status: ReservationStatus
    held_amount: ResourceVector
    measured_amount: ResourceVector | None
    circuit_breaker_tripped: bool
    reconciliation_triggered: bool
    reason: str


def select_next_from_fair_queue(
    queue: Sequence[QueuedWorkItem],
    *,
    now: datetime,
    max_wait_age_seconds: Decimal,
    active_counts_by_lane: Mapping[WorkLane, int] = MappingProxyType({}),
) -> QueuedWorkItem:
    """Select next queued item via weighted fair queueing bounded by starvation age limit."""
    if not queue:
        raise ResourceGovernorError("queue cannot be empty")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ResourceGovernorError("now must be timezone-aware")
    now_utc = now.astimezone(UTC)
    val_q = [QueuedWorkItem.model_validate(item) for item in queue]

    def _age_seconds(item: QueuedWorkItem) -> Decimal:
        delta = now_utc - item.enqueued_at
        micros = (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds
        with localcontext(_CTX):
            return max(ZERO, Decimal(micros) / Decimal("1000000"))

    starving = [it for it in val_q if _age_seconds(it) >= max_wait_age_seconds]
    if starving:
        # Anti-starvation override picks the oldest overdue item deterministically.
        return min(starving, key=lambda it: (it.enqueued_at, it.item_id))

    with localcontext(_CTX):
        return max(
            val_q,
            key=lambda it: (
                it.weight / Decimal(1 + active_counts_by_lane.get(it.lane, 0)),
                _age_seconds(it),
                it.item_id,
            ),
        )


class ConcurrentResourceGovernor:
    """Atomic multi-resource allocator with protected lanes, uncertainty holds, and breakers."""

    def __init__(
        self,
        limits: GovernorPoolLimits,
        *,
        provider_declared_bounds: Mapping[str, ResourceVector] = MappingProxyType({}),
    ) -> None:
        self.limits = GovernorPoolLimits.model_validate(limits)
        self._provider_bounds = {
            k.strip(): ResourceVector.model_validate(v) for k, v in provider_declared_bounds.items()
        }
        self._reservations: dict[
            str, tuple[ResourceReservationRequest, ReservationStatus, ResourceVector]
        ] = {}
        self._circuit_tripped: set[str] = set()
        self._reconciliations: list[str] = []

    @property
    def tripped_providers(self) -> frozenset[str]:
        return frozenset(self._circuit_tripped)

    @property
    def reconciliation_triggers(self) -> tuple[str, ...]:
        return tuple(self._reconciliations)

    def lane_committed_usage(self, *, control_group: bool) -> ResourceVector:
        """Total spent + actively reserved + uncertain-held usage for protected vs optional pool."""
        total = ResourceVector()
        for req, _status, held in self._reservations.values():
            is_ctrl = req.lane in {"control", "recovery"}
            if is_ctrl == control_group:
                total = total.add(held)
        return total

    def active_fanout_counts(self, workflow_id: str) -> tuple[int, int]:
        """Return (global_active_count, workflow_active_count) excluding settled reservations."""
        g_cnt = sum(1 for _req, status, _h in self._reservations.values() if status == "reserved")
        w_cnt = sum(
            1
            for req, status, _h in self._reservations.values()
            if status == "reserved" and req.workflow_id == workflow_id
        )
        return g_cnt, w_cnt

    def try_reserve(self, request: ResourceReservationRequest) -> ReservationDecision:
        """Atomically reserve conservative maximum within lane capacity and fan-out limits."""
        req = ResourceReservationRequest.model_validate(request)
        if req.reservation_id in self._reservations:
            raise ResourceGovernorError(f"duplicate reservation_id {req.reservation_id!r}")

        if req.provider_id in self._circuit_tripped:
            return ReservationDecision(
                reservation_id=req.reservation_id,
                granted=False,
                lane=req.lane,
                status="deferred",
                deferred_reason=f"provider_circuit_breaker_open:{req.provider_id}",
            )

        g_active, w_active = self.active_fanout_counts(req.workflow_id)
        if g_active >= self.limits.global_max_fanout:
            return ReservationDecision(
                reservation_id=req.reservation_id,
                granted=False,
                lane=req.lane,
                status="deferred",
                deferred_reason="global_fanout_limit_reached",
            )
        if w_active >= self.limits.per_workflow_max_fanout:
            return ReservationDecision(
                reservation_id=req.reservation_id,
                granted=False,
                lane=req.lane,
                status="deferred",
                deferred_reason=f"workflow_fanout_limit_reached:{req.workflow_id}",
            )

        is_ctrl = req.lane in {"control", "recovery"}
        current_used = self.lane_committed_usage(control_group=is_ctrl)
        ceiling = (
            self.limits.control_recovery_reserve
            if is_ctrl
            else self.limits.optional_research_ceiling
        )
        candidate = current_used.add(req.conservative_max)
        if not candidate.fits_within(ceiling):
            reason = (
                "control_recovery_capacity_exhausted"
                if is_ctrl
                else "optional_research_budget_exhausted"
            )
            return ReservationDecision(
                reservation_id=req.reservation_id,
                granted=False,
                lane=req.lane,
                status="deferred",
                deferred_reason=reason,
            )

        self._reservations[req.reservation_id] = (req, "reserved", req.conservative_max)
        return ReservationDecision(
            reservation_id=req.reservation_id,
            granted=True,
            lane=req.lane,
            status="reserved",
            deferred_reason=None,
        )

    def settle_reservation(
        self,
        reservation_id: str,
        *,
        measured_usage: ResourceVector,
        timed_out_uncertain: bool = False,
    ) -> SettlementReport:
        """Settle confirmed usage, hold uncertain timeout charges, or trip circuit breakers."""
        if reservation_id not in self._reservations:
            raise ResourceGovernorError(f"unknown reservation_id {reservation_id!r}")
        measured = ResourceVector.model_validate(measured_usage)
        req, status, prev_held = self._reservations[reservation_id]
        if status == "settled":
            raise ResourceGovernorError(f"reservation {reservation_id!r} already settled")

        bound = self._provider_bounds.get(req.provider_id)
        exceeds_bound = bound is not None and not measured.fits_within(bound)

        if timed_out_uncertain and not exceeds_bound:
            # Keep full conservative reservation (or higher observed bill) held until reconciled!
            held = ResourceVector(
                money_inr=max(prev_held.money_inr, measured.money_inr),
                tokens=max(prev_held.tokens, measured.tokens),
                cpu_seconds=max(prev_held.cpu_seconds, measured.cpu_seconds),
                memory_mb=max(prev_held.memory_mb, measured.memory_mb),
                storage_mb=max(prev_held.storage_mb, measured.storage_mb),
                source_quota_calls=max(prev_held.source_quota_calls, measured.source_quota_calls),
            )
            self._reservations[reservation_id] = (req, "uncertain_charge_held", held)
            return SettlementReport(
                reservation_id=reservation_id,
                status="uncertain_charge_held",
                held_amount=held,
                measured_amount=measured,
                circuit_breaker_tripped=False,
                reconciliation_triggered=True,
                reason="provider_timeout_uncertain_charge_retained_pending_reconciliation",
            )

        if exceeds_bound:
            self._circuit_tripped.add(req.provider_id)
            self._reconciliations.append(reservation_id)
            held = ResourceVector(
                money_inr=max(prev_held.money_inr, measured.money_inr),
                tokens=max(prev_held.tokens, measured.tokens),
                cpu_seconds=max(prev_held.cpu_seconds, measured.cpu_seconds),
                memory_mb=max(prev_held.memory_mb, measured.memory_mb),
                storage_mb=max(prev_held.storage_mb, measured.storage_mb),
                source_quota_calls=max(prev_held.source_quota_calls, measured.source_quota_calls),
            )
            self._reservations[reservation_id] = (req, "uncertain_charge_held", held)
            return SettlementReport(
                reservation_id=reservation_id,
                status="uncertain_charge_held",
                held_amount=held,
                measured_amount=measured,
                circuit_breaker_tripped=True,
                reconciliation_triggered=True,
                reason=f"provider_exceeded_declared_bound:{req.provider_id}",
            )

        self._reservations[reservation_id] = (req, "settled", measured)
        return SettlementReport(
            reservation_id=reservation_id,
            status="settled",
            held_amount=measured,
            measured_amount=measured,
            circuit_breaker_tripped=False,
            reconciliation_triggered=False,
            reason="settled_within_bounds",
        )
