"""Unit tests for Chapter 32.3 state explanation and owner handover (A85)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.autopilot.state_handover import (
    OwnerControlCommand,
    OwnerHandoverController,
    StateHandoverError,
    replay_state_from_journal,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def test_a85_pause_during_publication_stale_interface_and_owner_absence_pending_sigs() -> None:
    """Blocks post-pause effects, reconciles running publication, rejects stale UI, keeps report."""
    ctrl = OwnerHandoverController()
    ctrl.append_event(
        record_id="rec-perm-1",
        record_kind="permission_set",
        scope="dossier_publish",
        target_id="perm-dossier",
        detail="Delegated operational publishing permitted",
        occurred_at=T0,
    )
    ctrl.append_event(
        record_id="rec-sig-1",
        record_kind="signature_queued",
        scope="a1_promotion",
        target_id="sig-promote-a1",
        detail="Owner signature required for A1 capital increase",
        occurred_at=T0,
        owner_absent=True,
    )
    ctrl.append_event(
        record_id="rec-pub-run",
        record_kind="task_running",
        scope="dossier_publish",
        target_id="job-publish-42",
        detail="Publishing accepted generation 42 dossier",
        occurred_at=T0 + timedelta(seconds=5),
        spent_delta_inr=Decimal("12"),
        reserved_delta_inr=Decimal("8"),
    )

    # Unauthenticated or stale-interface controls are blocked!
    with pytest.raises(StateHandoverError, match="unauthenticated"):
        ctrl.apply_owner_control(
            OwnerControlCommand(
                command_id="cmd-unauth",
                action="pause_scope",
                scope="dossier_publish",
                owner_authenticated=False,
                expected_interface_generation=1,
                reason="fake",
                issued_at=T0 + timedelta(seconds=6),
            )
        )

    # Authenticated pause during active publication -> records generation 2, marks job reconciling!
    pause_ev = ctrl.apply_owner_control(
        OwnerControlCommand(
            command_id="cmd-pause-1",
            action="pause_scope",
            scope="dossier_publish",
            owner_authenticated=True,
            expected_interface_generation=1,
            reason="Owner requested pause during publication audit",
            issued_at=T0 + timedelta(seconds=10),
        )
    )
    assert pause_ev.generation == 2

    # Old interface holding generation 1 is now STALE and refused!
    with pytest.raises(StateHandoverError, match="stale interface generation"):
        ctrl.apply_owner_control(
            OwnerControlCommand(
                command_id="cmd-stale-ui",
                action="revoke_delegation",
                scope="dossier_publish",
                owner_authenticated=True,
                expected_interface_generation=1,
                reason="Stale tab submit",
                issued_at=T0 + timedelta(seconds=11),
            )
        )

    # New dependent work on paused scope is blocked while in-flight publication reconciles!
    with pytest.raises(StateHandoverError, match="paused"):
        ctrl.append_event(
            record_id="rec-new-blocked",
            record_kind="task_running",
            scope="dossier_publish",
            target_id="job-publish-43",
            detail="New post-pause job",
            occurred_at=T0 + timedelta(seconds=12),
        )
    # Resume blocked until in-flight publication reconciles!
    with pytest.raises(StateHandoverError, match="in-flight"):
        ctrl.apply_owner_control(
            OwnerControlCommand(
                command_id="cmd-early-resume",
                action="resume_scope",
                scope="dossier_publish",
                owner_authenticated=True,
                expected_interface_generation=2,
                prerequisites_verified=True,
                reason="Too early",
                issued_at=T0 + timedelta(seconds=13),
            )
        )

    ctrl.append_event(
        record_id="rec-pub-done",
        record_kind="in_flight_reconciled",
        scope="dossier_publish",
        target_id="job-publish-42",
        detail="Reconciled generation 42 manifest",
        occurred_at=T0 + timedelta(seconds=15),
    )
    rep = ctrl.explain_state()
    assert rep.money_spent_inr == Decimal("12")
    assert rep.money_reserved_inr == Decimal("8")
    assert rep.pending_signatures[0].durable_record_id == "rec-sig-1"
    assert rep.completed_items[0].durable_record_id == "rec-pub-done"


def test_a85_restart_during_handover_agrees_exactly_with_journal_replay() -> None:
    """Restarting mid-handover produces a state report identical to durable journal replay."""
    ctrl = OwnerHandoverController()
    ctrl.append_event(
        record_id="rec-next-1",
        record_kind="scheduled_next",
        scope="eod_batch",
        target_id="job-eod-next",
        detail="Scheduled 16:00 IST NSE EOD ingest",
        occurred_at=T0,
    )
    ctrl.apply_owner_control(
        OwnerControlCommand(
            command_id="cmd-handover-start",
            action="request_handover",
            scope="eod_batch",
            owner_authenticated=True,
            expected_interface_generation=1,
            reason="Operator handover requested before maintenance",
            issued_at=T0 + timedelta(minutes=1),
        )
    )
    live_report = ctrl.explain_state()
    assert live_report.handover_status == "in_progress"
    assert live_report.next_scheduled_actions[0].durable_record_id == "rec-next-1"

    # Simulated fresh process replaying persisted journal records:
    replayed_report = replay_state_from_journal(ctrl.journal)
    assert replayed_report == live_report
