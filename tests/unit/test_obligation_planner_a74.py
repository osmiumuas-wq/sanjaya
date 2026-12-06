"""Unit tests for Chapter 32.3 autonomous obligation planner (A74)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sanjaya.autopilot.obligation_planner import (
    AutonomousObligationPlanner,
    CalendarSessionRule,
    SourceTriggerEvent,
    compute_business_run_key,
)

T0 = datetime(2026, 12, 4, 9, 15, tzinfo=UTC)


def test_a74_weekend_holiday_changed_deadline_duplicate_event_and_supersession() -> None:
    """Covers weekend/holiday skip, deadline update, event deduplication, and generation bump."""
    planner = AutonomousObligationPlanner()
    cal = {
        date(2026, 12, 5): CalendarSessionRule(
            session_date=date(2026, 12, 5), is_trading_day=False, holiday_name="Saturday"
        ),
        date(2026, 12, 7): CalendarSessionRule(
            session_date=date(2026, 12, 7),
            is_trading_day=False,
            is_holiday=True,
            holiday_name="Exchange Holiday",
        ),
        date(2026, 12, 8): CalendarSessionRule(session_date=date(2026, 12, 8), is_trading_day=True),
    }

    # Weekend & declared holiday suppress trading-session polling cleanly!
    wknd = planner.schedule_trigger(
        SourceTriggerEvent(
            event_id="ev-sat",
            obligation_kind="trading_session_poll",
            scope="nse_eod",
            source_event_id="tick-20261205",
            event_date=date(2026, 12, 5),
            due_start=T0 + timedelta(days=1),
            due_end=T0 + timedelta(days=1, hours=6),
            input_generation=1,
            workflow_version="eod-v1",
            policy_version="pol-v1",
            completion_predicate="manifest_committed",
        ),
        calendar=cal,
    )
    hol = planner.schedule_trigger(
        SourceTriggerEvent(
            event_id="ev-hol",
            obligation_kind="trading_session_poll",
            scope="nse_eod",
            source_event_id="tick-20261207",
            event_date=date(2026, 12, 7),
            due_start=T0 + timedelta(days=3),
            due_end=T0 + timedelta(days=3, hours=6),
            input_generation=1,
            workflow_version="eod-v1",
            policy_version="pol-v1",
            completion_predicate="manifest_committed",
        ),
        calendar=cal,
    )
    assert wknd is None
    assert hol is None

    # Filing trigger duplicated twice collapses to ONE obligation with stable run_key!
    filing_trigger = SourceTriggerEvent(
        event_id="ev-xbrl-1",
        obligation_kind="filing_ingestion",
        scope="issuer_rel",
        source_event_id="bse-xbrl-999",
        event_date=date(2026, 12, 8),
        due_start=T0 + timedelta(days=4),
        due_end=T0 + timedelta(days=4, hours=2),
        input_generation=1,
        workflow_version="parse-v1",
        policy_version="pol-v1",
        completion_predicate="accepted_fact_generation",
    )
    ob_g1 = planner.schedule_trigger(filing_trigger, calendar=cal)
    ob_dup = planner.schedule_trigger(
        filing_trigger.model_copy(update={"event_id": "ev-xbrl-1-retry"}),
        calendar=cal,
    )
    assert ob_g1 is not None and ob_dup is not None
    assert ob_dup.obligation_id == ob_g1.obligation_id
    assert ob_dup.attempt_count == 2
    assert ob_g1.business_run_key == compute_business_run_key(
        obligation_id=ob_g1.obligation_id,
        input_generation=1,
        workflow_version="parse-v1",
    )

    # Changed filing deadline extends due_end explicitly; new generation supersedes old!
    extended = planner.update_filing_deadline(
        ob_g1.obligation_id,
        new_due_end=T0 + timedelta(days=5),
        reason="SEBI extension circular 2026-12-08",
    )
    assert extended.due_end == T0 + timedelta(days=5)

    ob_g2 = planner.schedule_trigger(
        filing_trigger.model_copy(update={"event_id": "ev-xbrl-g2", "input_generation": 2}),
        calendar=cal,
        supersedes_obligation_id=ob_g1.obligation_id,
    )
    assert ob_g2 is not None
    assert ob_g2.business_run_key != ob_g1.business_run_key
    assert planner.obligations[ob_g1.obligation_id].disposition == "superseded"


def test_a74_discovers_three_missed_scheduler_ticks_and_escalates() -> None:
    """Reconciles expected ticks against completed ticks to uncover three missed ticks."""
    planner = AutonomousObligationPlanner()
    cal = {
        date(2026, 12, d): CalendarSessionRule(session_date=date(2026, 12, d), is_trading_day=True)
        for d in (1, 2, 3, 4)
    }
    expected = ("tick-1", "tick-2", "tick-3", "tick-4")
    for idx, tick in enumerate(expected, start=1):
        planner.schedule_trigger(
            SourceTriggerEvent(
                event_id=f"ev-{tick}",
                obligation_kind="trading_session_poll",
                scope="nse_eod",
                source_event_id=tick,
                event_date=date(2026, 12, idx),
                due_start=T0,
                due_end=T0 + timedelta(hours=1),
                input_generation=1,
                workflow_version="eod-v1",
                policy_version="pol-v1",
                completion_predicate="manifest_committed",
            ),
            calendar=cal,
        )
    planner.set_disposition("ob:nse_eod:tick-1:g1", disposition="completed", reason="ok")

    rep = planner.reconcile_expected_ticks(
        expected_tick_event_ids=expected,
        completed_tick_event_ids=("tick-1",),
        escalate_missed=True,
    )
    assert rep.missed_tick_ids == ("tick-2", "tick-3", "tick-4")
    assert len(rep.escalated_missed_obligation_ids) == 3
    assert rep.unaccounted_obligations_count == 0
    for miss_id in rep.escalated_missed_obligation_ids:
        assert planner.obligations[miss_id].disposition == "escalated"
