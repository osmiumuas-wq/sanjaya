"""Unit tests for Chapter 32.3 verified recovery catalogue (A78)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.autopilot.recovery_catalogue import (
    RecoveryActionSpec,
    VerifiedRecoveryCatalogue,
)


def _catalogue() -> VerifiedRecoveryCatalogue:
    restart_parser = RecoveryActionSpec(
        action_id="act-restart-parser",
        failure_class="stateless_worker_oom",
        installed=True,
        reviewed=True,
        required_diagnosis_evidence=("oom_exit_137", "worker_heartbeat_lost"),
        preconditions=("queue_lock_released",),
        effects_summary="Restart stateless parser worker from clean checkpoint",
        max_budget_inr=Decimal("10"),
        retry_limit=2,
        expected_recovery_signal="heartbeat_healthy_and_queue_draining",
        rollback_action="halt_worker_pool_and_drain",
        isolated_restore_first=True,
    )
    novel_patch = RecoveryActionSpec(
        action_id="act-novel-parser-hotfix",
        failure_class="regex_edge_case",
        installed=False,
        reviewed=False,
        is_novel_code_fix=True,
        required_diagnosis_evidence=("trace_mismatch",),
        preconditions=("branch_clean",),
        effects_summary="Patch regex parser rule",
        max_budget_inr=Decimal("0"),
        retry_limit=1,
        expected_recovery_signal="unit_tests_green",
        rollback_action="revert_commit",
        isolated_restore_first=True,
    )
    return VerifiedRecoveryCatalogue((restart_parser, novel_patch))


def test_a78_blocks_incorrect_diagnosis_worsened_health_rollback_and_retry_ceiling() -> None:
    """Covers wrong diagnosis refusal, health-regression rollback, and retry-limit suspend."""
    cat = _catalogue()

    # 1. Incorrect diagnosis: missing 'worker_heartbeat_lost' refuses recovery without executing!
    bad_diag = cat.attempt_recovery(
        "act-restart-parser",
        scope="xbrl_parser",
        observed_evidence=("oom_exit_137",),
        preconditions_satisfied=True,
        isolated_restore_verified=True,
        fenced_worker_active=True,
        health_before_score=Decimal("0.60"),
        health_after_score=Decimal("0.90"),
        expected_signal_observed=True,
    )
    assert bad_diag.executed is False
    assert bad_diag.outcome == "rejected_incorrect_diagnosis"

    # 2. Recovery worsens health (0.60 -> 0.25) -> triggers rollback, suspends scope, raises!
    worsened = cat.attempt_recovery(
        "act-restart-parser",
        scope="cache_rebuild",
        observed_evidence=("oom_exit_137", "worker_heartbeat_lost"),
        preconditions_satisfied=True,
        isolated_restore_verified=True,
        fenced_worker_active=True,
        health_before_score=Decimal("0.60"),
        health_after_score=Decimal("0.25"),
        expected_signal_observed=False,
    )
    assert worsened.outcome == "rolled_back_worsened_health"
    assert worsened.rollback_triggered is True
    assert worsened.rollback_action_used == "halt_worker_pool_and_drain"
    assert worsened.scope_suspended is True
    assert worsened.incident_raised is True

    # 3. Repeated failure hits retry_limit=2 -> suspends scope and raises incident!
    fail_1 = cat.attempt_recovery(
        "act-restart-parser",
        scope="replay_partition",
        observed_evidence=("oom_exit_137", "worker_heartbeat_lost"),
        preconditions_satisfied=True,
        isolated_restore_verified=True,
        fenced_worker_active=True,
        health_before_score=Decimal("0.50"),
        health_after_score=Decimal("0.50"),
        expected_signal_observed=False,
    )
    assert fail_1.outcome == "failed_retry_available"
    assert fail_1.scope_suspended is False

    fail_2 = cat.attempt_recovery(
        "act-restart-parser",
        scope="replay_partition",
        observed_evidence=("oom_exit_137", "worker_heartbeat_lost"),
        preconditions_satisfied=True,
        isolated_restore_verified=True,
        fenced_worker_active=True,
        health_before_score=Decimal("0.50"),
        health_after_score=Decimal("0.50"),
        expected_signal_observed=False,
    )
    assert fail_2.outcome == "failed_retry_ceiling_suspended"
    assert fail_2.scope_suspended is True
    assert fail_2.incident_raised is True
    assert "replay_partition" in cat.suspended_scopes


def test_a78_novel_fix_routed_to_release_and_blocks_order_recovery() -> None:
    """Routes novel fixes to versioned release proposals and rejects order-recovery specs."""
    cat = _catalogue()
    novel = cat.attempt_recovery(
        "act-novel-parser-hotfix",
        scope="xbrl_parser",
        observed_evidence=("trace_mismatch",),
        preconditions_satisfied=True,
        isolated_restore_verified=True,
        fenced_worker_active=True,
        health_before_score=Decimal("0.50"),
        health_after_score=Decimal("1.00"),
        expected_signal_observed=True,
    )
    assert novel.executed is False
    assert novel.release_proposal_created is True
    assert novel.outcome == "routed_to_versioned_release_proposal"

    with pytest.raises(ValidationError, match="execution service"):
        RecoveryActionSpec(
            action_id="bad-place_order-replay",
            failure_class="broker_glitch",
            installed=True,
            reviewed=True,
            required_diagnosis_evidence=("ev1",),
            preconditions=("p1",),
            effects_summary="Retry place_order directly",
            max_budget_inr=Decimal("1"),
            retry_limit=1,
            expected_recovery_signal="ok",
            rollback_action="cancel_order",
        )
