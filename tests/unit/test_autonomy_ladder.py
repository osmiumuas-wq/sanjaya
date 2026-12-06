"""Tests for deterministic Autonomy Ladder R -> A0 -> A1 -> A2 -> A3 gate."""

from __future__ import annotations

from sanjaya.decision.autonomy_ladder import (
    AutonomyMetrics,
    evaluate_autonomy_transition,
)


def _clean(**overrides: object) -> AutonomyMetrics:
    payload: dict[str, object] = {
        "current_level": "R",
        "data_sla_clean_days": 20,
        "playbooks_passed_g0_g6": True,
        "clean_days_at_current_level": 20,
        "kernel_breaches": 0,
        "reconciliation_errors": 0,
        "unknown_order_states": 0,
        "unexplained_orders": 0,
        "undelivered_notices": 0,
    }
    payload.update(overrides)
    return AutonomyMetrics.model_validate(payload)


def test_r_to_a0_and_a0_to_a1_progression() -> None:
    r_hold = evaluate_autonomy_transition(_clean(current_level="R", data_sla_clean_days=19))
    assert r_hold.action == "hold"
    assert r_hold.recommended_level == "R"

    r_promote = evaluate_autonomy_transition(_clean(current_level="R", data_sla_clean_days=20))
    assert r_promote.action == "promote"
    assert r_promote.recommended_level == "A0"
    assert r_promote.requires_owner_signature is False

    a0_promote = evaluate_autonomy_transition(
        _clean(current_level="A0", clean_days_at_current_level=20)
    )
    assert a0_promote.action == "promote"
    assert a0_promote.recommended_level == "A1"


def test_a1_to_a2_and_a2_to_a3_signature_gates_and_no_a4() -> None:
    a1_needs_sig = evaluate_autonomy_transition(
        _clean(current_level="A1", clean_days_at_current_level=40, owner_signature_ref="   ")
    )
    assert a1_needs_sig.action == "hold"
    assert a1_needs_sig.recommended_level == "A1"
    assert a1_needs_sig.requires_owner_signature is True

    a1_promote = evaluate_autonomy_transition(
        _clean(
            current_level="A1",
            clean_days_at_current_level=40,
            owner_signature_ref="sig:owner:2026-12-06",
        )
    )
    assert a1_promote.action == "promote"
    assert a1_promote.recommended_level == "A2"

    a2_promote = evaluate_autonomy_transition(
        _clean(
            current_level="A2",
            clean_days_at_current_level=63,
            owner_signature_ref="sig:owner:2027-03-10",
        )
    )
    assert a2_promote.action == "promote"
    assert a2_promote.recommended_level == "A3"

    # A3 never promotes past A3
    a3_ceiling = evaluate_autonomy_transition(
        _clean(
            current_level="A3",
            clean_days_at_current_level=300,
            owner_signature_ref="sig:owner:forever",
        )
    )
    assert a3_ceiling.action == "hold"
    assert a3_ceiling.recommended_level == "A3"
    assert a3_ceiling.is_investment_advice is False


def test_automatic_demotions_override_promotion_readiness() -> None:
    a2_breach = evaluate_autonomy_transition(
        _clean(
            current_level="A2",
            clean_days_at_current_level=100,
            kernel_breaches=1,
            owner_signature_ref="sig:owner:ready",
        )
    )
    assert a2_breach.action == "demote"
    assert a2_breach.recommended_level == "A1"

    a3_fault = evaluate_autonomy_transition(
        _clean(current_level="A3", clean_days_at_current_level=100, system_fault=True)
    )
    assert a3_fault.action == "demote"
    assert a3_fault.recommended_level == "A0"

    a3_brake = evaluate_autonomy_transition(
        _clean(current_level="A3", clean_days_at_current_level=100, risk_brake_tripped=True)
    )
    assert a3_brake.action == "demote"
    assert a3_brake.recommended_level == "A2"

    a0_data_fail = evaluate_autonomy_transition(
        _clean(current_level="A0", clean_days_at_current_level=50, repeated_data_failures=True)
    )
    assert a0_data_fail.action == "demote"
    assert a0_data_fail.recommended_level == "R"

    a2_data_fail = evaluate_autonomy_transition(
        _clean(
            current_level="A2",
            clean_days_at_current_level=100,
            repeated_data_failures=True,
            owner_signature_ref="sig:owner:ready",
        )
    )
    assert a2_data_fail.action == "demote"
    assert a2_data_fail.recommended_level == "A1"
