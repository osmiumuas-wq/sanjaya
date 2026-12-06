"""Unit tests for Chapter 32.3 concurrent resource governor (A79)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import MappingProxyType

from sanjaya.autopilot.resource_governor import (
    ConcurrentResourceGovernor,
    GovernorPoolLimits,
    QueuedWorkItem,
    ResourceReservationRequest,
    ResourceVector,
    select_next_from_fair_queue,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def test_a79_competing_final_unit_timeout_charge_large_doc_and_protected_control_lane() -> None:
    """Isolates optional exhaustion, keeps uncertain charges held, and trips bound breakers."""
    gov = ConcurrentResourceGovernor(
        GovernorPoolLimits(
            control_recovery_reserve=ResourceVector(
                money_inr=Decimal("100"),
                tokens=10000,
                cpu_seconds=Decimal("600"),
                memory_mb=Decimal("2048"),
                storage_mb=Decimal("1024"),
                source_quota_calls=50,
            ),
            optional_research_ceiling=ResourceVector(
                money_inr=Decimal("50"),
                tokens=5000,
                cpu_seconds=Decimal("120"),
                memory_mb=Decimal("512"),
                storage_mb=Decimal("200"),
                source_quota_calls=10,
            ),
            global_max_fanout=3,
            per_workflow_max_fanout=2,
        ),
        provider_declared_bounds=MappingProxyType(
            {
                "llm-provider-A": ResourceVector(
                    money_inr=Decimal("40"),
                    tokens=4000,
                    cpu_seconds=Decimal("60"),
                    memory_mb=Decimal("256"),
                    storage_mb=Decimal("100"),
                    source_quota_calls=5,
                ),
            }
        ),
    )

    # 1. Two workers compete for final 50 INR optional budget -> first wins, second defers!
    r1 = gov.try_reserve(
        ResourceReservationRequest(
            reservation_id="res-opt-1",
            workflow_id="wf-research-1",
            lane="optional_research",
            provider_id="llm-provider-A",
            conservative_max=ResourceVector(money_inr=Decimal("30"), memory_mb=Decimal("200")),
        )
    )
    r2 = gov.try_reserve(
        ResourceReservationRequest(
            reservation_id="res-opt-2",
            workflow_id="wf-research-2",
            lane="optional_research",
            provider_id="llm-provider-A",
            conservative_max=ResourceVector(money_inr=Decimal("30"), memory_mb=Decimal("200")),
        )
    )
    assert r1.granted is True
    assert r2.granted is False
    assert r2.deferred_reason == "optional_research_budget_exhausted"

    # Even while optional research saturates budget, control/recovery lane reserves cleanly!
    ctrl_res = gov.try_reserve(
        ResourceReservationRequest(
            reservation_id="res-ctrl-1",
            workflow_id="wf-reconcile",
            lane="control",
            provider_id="internal-ledger",
            conservative_max=ResourceVector(money_inr=Decimal("25"), memory_mb=Decimal("256")),
        )
    )
    assert ctrl_res.granted is True

    # 2. Provider times out after charging -> reservation remains HELD so remaining optional pool
    # still sees 30 INR tied up (no double spend)!
    t_settle = gov.settle_reservation(
        "res-opt-1",
        measured_usage=ResourceVector(money_inr=Decimal("15"), memory_mb=Decimal("100")),
        timed_out_uncertain=True,
    )
    assert t_settle.status == "uncertain_charge_held"
    assert gov.lane_committed_usage(control_group=False).money_inr == Decimal("30")

    # 3. Large doc exceeds declared memory_mb bound (500 > 256) -> trips circuit breaker &
    # blocks next reserve on that provider!
    r3 = gov.try_reserve(
        ResourceReservationRequest(
            reservation_id="res-opt-large",
            workflow_id="wf-research-3",
            lane="optional_research",
            provider_id="llm-provider-A",
            conservative_max=ResourceVector(money_inr=Decimal("20"), memory_mb=Decimal("200")),
        )
    )
    assert r3.granted is True
    large_settle = gov.settle_reservation(
        "res-opt-large",
        measured_usage=ResourceVector(money_inr=Decimal("18"), memory_mb=Decimal("500")),
    )
    assert large_settle.circuit_breaker_tripped is True
    assert large_settle.reconciliation_triggered is True
    assert "llm-provider-A" in gov.tripped_providers

    blocked_after = gov.try_reserve(
        ResourceReservationRequest(
            reservation_id="res-opt-4",
            workflow_id="wf-research-4",
            lane="optional_research",
            provider_id="llm-provider-A",
            conservative_max=ResourceVector(money_inr=Decimal("5")),
        )
    )
    assert blocked_after.granted is False
    assert blocked_after.deferred_reason == "provider_circuit_breaker_open:llm-provider-A"


def test_a79_weighted_fair_queue_prevents_starvation_via_age_limit() -> None:
    """Age limit promotes starved low-weight tasks over newly arriving high-weight tasks."""
    starving = QueuedWorkItem(
        item_id="old-optional",
        lane="optional_research",
        weight=Decimal("1"),
        enqueued_at=T0 - timedelta(seconds=180),
    )
    heavy_fresh = QueuedWorkItem(
        item_id="fresh-heavy",
        lane="control",
        weight=Decimal("10"),
        enqueued_at=T0 - timedelta(seconds=5),
    )
    chosen = select_next_from_fair_queue(
        (heavy_fresh, starving),
        now=T0,
        max_wait_age_seconds=Decimal("120"),
    )
    assert chosen.item_id == "old-optional"
