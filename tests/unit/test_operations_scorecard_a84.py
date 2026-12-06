"""Unit tests for Chapter 32.3/32.6 autonomous operations scorecard (A84)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.autopilot.operations_scorecard import (
    CampaignPreregisteredSLOs,
    DailyCampaignDayLog,
    FaultCampaignEventKind,
    ScriptedBaselineSummary,
    evaluate_operations_scorecard,
)

ALL_SIX_FAULTS: tuple[FaultCampaignEventKind, ...] = (
    "ingestion_burst",
    "evidence_correction",
    "model_outage",
    "owner_absence",
    "resource_exhaustion",
    "service_restart",
)


def _slos(*, days_req: int = 30, watchdog_remote: bool = False) -> CampaignPreregisteredSLOs:
    return CampaignPreregisteredSLOs(
        campaign_id="camp-a0-2026",
        min_verified_completion_rate=Decimal("0.90"),
        min_deadline_adherence_rate=Decimal("0.90"),
        max_intervention_rate=Decimal("0.10"),
        max_silent_failures=0,
        max_total_cost_inr=Decimal("1000"),
        required_event_classes=ALL_SIX_FAULTS,
        required_consecutive_days=days_req,
        independent_watchdog_host_configured=watchdog_remote,
    )


def test_a84_disabling_failing_workflow_cannot_raise_headline_score_and_separates_suspension() -> (
    None
):
    """Fixed independent denominator stops workflow disablement from inflating completion score."""
    day_with_failure = DailyCampaignDayLog(
        day_index=1,
        calendar_date=date(2026, 12, 1),
        independent_expected_obligations=10,
        disabled_workflow_obligations=0,
        verified_completed=8,
        on_time_completed=8,
        safely_suspended=2,
        deferred=0,
        escalated=0,
        human_interventions=1,
        recoveries_attempted=2,
        recoveries_succeeded=1,
        cost_inr=Decimal("20"),
        silent_failures=0,
        observed_event_classes=ALL_SIX_FAULTS,
    )
    # Disabling the 2 failing workflows moves them out of completed/suspended into disabled,
    # while independent_expected_obligations remains 10 -> score stays 8/10 (0.80), never rises!
    day_with_disabled = day_with_failure.model_copy(
        update={
            "disabled_workflow_obligations": 2,
            "safely_suspended": 0,
        }
    )

    rep_fail = evaluate_operations_scorecard(_slos(days_req=1), (day_with_failure,))
    rep_disabled = evaluate_operations_scorecard(_slos(days_req=1), (day_with_disabled,))
    assert rep_fail.verified_completion_rate == Decimal("0.8")
    assert rep_fail.safe_suspension_rate == Decimal("0.2")
    assert rep_disabled.verified_completion_rate == Decimal("0.8")
    assert rep_disabled.disabled_workflow_obligations_total == 2
    assert rep_fail.single_host_outage_coverage_claimed is False
    assert (
        "single_host_outage_detection_unverified_without_independent_watchdog"
        in rep_fail.limitations
    )


def test_a84_30_day_streak_reset_on_critical_invariant_and_baseline_comparison() -> None:
    """Critical invariant failure resets the 30-day streak; compares scripted baseline."""
    start = date(2026, 11, 1)
    days = []
    for idx in range(1, 32):
        # Day 5 hits a critical invariant breach -> streak resets, leaving 26 clean days < 30!
        crit_fail = idx == 5
        days.append(
            DailyCampaignDayLog(
                day_index=idx,
                calendar_date=start + timedelta(days=idx - 1),
                independent_expected_obligations=10,
                verified_completed=9 if crit_fail else 10,
                on_time_completed=9 if crit_fail else 10,
                safely_suspended=1 if crit_fail else 0,
                deferred=0,
                escalated=0,
                human_interventions=1 if crit_fail else 0,
                recoveries_attempted=1,
                recoveries_succeeded=1,
                cost_inr=Decimal("10"),
                silent_failures=0,
                critical_invariant_failed=crit_fail,
                observed_event_classes=ALL_SIX_FAULTS if idx == 1 else (),
            )
        )

    baseline = ScriptedBaselineSummary(
        baseline_id="scripted-cron-v1",
        identical_workload_verified=True,
        identical_resources_verified=True,
        verified_completion_rate=Decimal("0.92"),
        total_cost_inr=Decimal("400"),
        silent_failures=2,
    )
    rep = evaluate_operations_scorecard(
        _slos(days_req=30, watchdog_remote=True),
        days,
        scripted_baseline=baseline,
    )
    assert rep.streak_reset_count == 1
    assert rep.current_consecutive_clean_days == 26
    assert rep.all_slos_passed is True
    assert rep.campaign_gate_passed is False
    assert rep.completion_vs_baseline_delta is not None and rep.completion_vs_baseline_delta > 0
    assert rep.cost_vs_baseline_delta_inr == Decimal("-90")
    assert rep.single_host_outage_coverage_claimed is True

    with pytest.raises(ValidationError, match="identical workload and resources"):
        ScriptedBaselineSummary(
            baseline_id="bad-baseline",
            identical_workload_verified=False,
            identical_resources_verified=True,
            verified_completion_rate=Decimal("0.9"),
            total_cost_inr=Decimal("100"),
            silent_failures=0,
        )
