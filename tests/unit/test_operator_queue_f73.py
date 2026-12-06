"""Unit tests for Chapter 31.5 operator attention queue and degraded operation (F73)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.alerts.operator_queue import (
    FallbackEvaluationRecord,
    OperatorAttentionQueue,
    OperatorQueueError,
    OperatorQueueItem,
    evaluate_degraded_mode,
)

T0 = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)


def test_f73_alert_storm_delivery_vs_ack_and_duplicate_acknowledgements() -> None:
    """Compresses info storm, preserves every critical incident, and keeps ack semantics strict."""
    queue = OperatorAttentionQueue()

    # Enqueue 20 noisy informational alerts under one grouping_key (alert storm).
    for idx in range(20):
        queue.enqueue(
            OperatorQueueItem(
                item_id=f"info-storm-{idx:02d}",
                severity="info",
                affected_scope="price_feed",
                evidence_change="Minor latency blip",
                required_human_action="None unless persistent",
                created_at=T0 + timedelta(seconds=idx),
                deadline=T0 + timedelta(hours=24),
                grouping_key="feed-latency-info",
                is_false_alert=(idx < 5),
            )
        )

    # Enqueue 2 critical incidents sharing the same grouping_key -> BOTH must remain individual!
    for idx, name in enumerate(("crit-recon", "crit-risk"), start=1):
        queue.enqueue(
            OperatorQueueItem(
                item_id=name,
                severity="critical",
                affected_scope="reconciliation" if idx == 1 else "risk_kernel",
                evidence_change="Critical mismatch",
                required_human_action="Investigate before A1 session",
                created_at=T0,
                deadline=T0 + timedelta(hours=idx),
                grouping_key="shared-crit-key",
            )
        )

    board = queue.prioritised_board(as_of=T0 + timedelta(minutes=30))
    assert board.critical_item_ids == ("crit-recon", "crit-risk")
    assert board.missed_critical_incidents == 0
    assert len(board.grouped_info_alerts) == 1
    assert board.grouped_info_alerts[0].alert_count == 20

    # Delivery confirmation MUST NOT flip acknowledgement_state or imply promotion signature!
    delivered = queue.confirm_delivery("crit-recon", delivered_at=T0 + timedelta(minutes=2))
    assert delivered.delivery_confirmed_at is not None
    assert delivered.acknowledgement_state == "unacknowledged"
    assert delivered.acknowledged_at is None
    assert delivered.promotion_signed is False

    # First ack succeeds; duplicate ack is idempotent and increments duplicate_ack_count.
    ack_1 = queue.acknowledge("crit-recon", acknowledged_at=T0 + timedelta(minutes=5))
    ack_2 = queue.acknowledge("crit-recon", acknowledged_at=T0 + timedelta(minutes=8))
    assert ack_1.acknowledgement_state == "acknowledged"
    assert ack_2.acknowledged_at == T0 + timedelta(minutes=5)
    assert ack_2.promotion_signed is False

    queue.resolve("crit-recon", resolved_at=T0 + timedelta(minutes=15))
    metrics = queue.compute_metrics()
    assert metrics.duplicate_ack_count == 1
    assert metrics.missed_critical_incidents == 0
    assert metrics.false_alert_count == 5
    assert metrics.false_alert_burden == Decimal("5") / Decimal("22")


def test_f73_degraded_modes_channel_outage_and_exact_scoped_fallback() -> None:
    """Enforces suspension on essential failure, owner-absence pending, and scoped fallbacks."""
    scoped_eval = FallbackEvaluationRecord(
        fallback_id="fb-model-backup",
        role="narrative_summariser",
        input_scope="audited_xbrl",
        evaluated=True,
        passed=True,
    )

    # Under model_outage + owner_absence + unavailable notification channel:
    # - owner_signature_actions_pending=True, channel_fallback_escalation_required=True
    # - fallback permitted for exact (role="narrative_summariser", scope="audited_xbrl")
    ok_dec = evaluate_degraded_mode(
        ["model_outage", "owner_absence"],
        channel_available=False,
        fallback_evaluations=(scoped_eval,),
        requested_fallback_role="narrative_summariser",
        requested_fallback_scope="audited_xbrl",
    )
    assert ok_dec.channel_fallback_escalation_required is True
    assert ok_dec.owner_signature_actions_pending is True
    assert ok_dec.dependent_decisions_suspended is False
    assert ok_dec.fallback_permitted is True

    # Different scope (e.g. unverified OCR) is NOT eligible for that fallback!
    wrong_scope = evaluate_degraded_mode(
        ["model_outage"],
        channel_available=True,
        fallback_evaluations=(scoped_eval,),
        requested_fallback_role="narrative_summariser",
        requested_fallback_scope="unverified_ocr",
    )
    assert wrong_scope.fallback_permitted is False

    # Essential reconciliation_failure or source_loss suspends decisions + blocks fallback.
    crit_dec = evaluate_degraded_mode(
        ["reconciliation_failure"],
        channel_available=True,
        fallback_evaluations=(scoped_eval,),
        requested_fallback_role="narrative_summariser",
        requested_fallback_scope="audited_xbrl",
    )
    assert crit_dec.dependent_decisions_suspended is True
    assert crit_dec.fallback_permitted is False

    with pytest.raises(OperatorQueueError, match="paired"):
        evaluate_degraded_mode(
            [],
            channel_available=True,
            requested_fallback_role="narrative_summariser",
        )


def test_f73_resolve_idempotent_and_timestamp_order_enforced() -> None:
    """Resolve rejects timestamps earlier than ack and treats repeat resolves idempotently."""
    queue = OperatorAttentionQueue()
    queue.enqueue(
        OperatorQueueItem(
            item_id="crit-res",
            severity="critical",
            affected_scope="risk_kernel",
            evidence_change="Limit check fault",
            required_human_action="Clear fault",
            created_at=T0,
            deadline=T0 + timedelta(hours=1),
            grouping_key="crit-key",
        )
    )
    queue.acknowledge("crit-res", acknowledged_at=T0 + timedelta(minutes=10))
    with pytest.raises(OperatorQueueError, match="precede acknowledged_at"):
        queue.resolve("crit-res", resolved_at=T0 + timedelta(minutes=5))

    res_1 = queue.resolve("crit-res", resolved_at=T0 + timedelta(minutes=20))
    res_2 = queue.resolve("crit-res", resolved_at=T0 + timedelta(minutes=30))
    assert res_2.resolved_at == res_1.resolved_at == T0 + timedelta(minutes=20)
    metrics = queue.compute_metrics()
    assert metrics.mean_recovery_time_seconds == Decimal("1200")
