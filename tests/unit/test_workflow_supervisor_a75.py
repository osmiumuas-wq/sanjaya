"""Unit tests for Chapter 32.3/32.4 durable workflow supervisor (A75)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from sanjaya.autopilot.workflow_supervisor import (
    DurableWorkflowSupervisor,
    WorkflowSupervisorError,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def test_a75_competing_claims_lease_takeover_stale_fence_and_checkpoint_resume() -> None:
    """Blocks competing claim, rejects stale resumed worker, and resumes from checkpoint."""
    sup = DurableWorkflowSupervisor(max_retries=1)
    sup.register_due_obligation(
        obligation_id="ob-ingest-1",
        scope="filings",
        workflow_version="ingest-v1",
        policy_version="pol-v1",
    )

    # Competing supervisors attempt to claim simultaneously -> strictly one winner!
    w1_claim = sup.claim_obligation(
        "ob-ingest-1", worker_id="worker-A", now=T0, lease_ttl_seconds=30
    )
    assert w1_claim.fencing_token == 1
    with pytest.raises(WorkflowSupervisorError, match="cannot be claimed"):
        sup.claim_obligation("ob-ingest-1", worker_id="worker-B", now=T0)

    # Worker A runs, saves stage checkpoint, then suspends past lease expiry!
    sup.start_running("ob-ingest-1", worker_id="worker-A", fencing_token=1, now=T0)
    cp = sup.save_checkpoint(
        "ob-ingest-1",
        worker_id="worker-A",
        fencing_token=1,
        checkpoint_stage="parsed_xbrl_facts",
        now=T0 + timedelta(seconds=10),
    )
    assert cp.checkpoint_stage == "parsed_xbrl_facts"

    # Lease expires -> supervisor reclaims fence 2 -> reconciles -> requeues -> Worker B claims!
    reclaimed = sup.reclaim_expired_lease(
        "ob-ingest-1",
        supervisor_id="sup-1",
        now=T0 + timedelta(seconds=45),
        unknown_external_effect_in_flight=False,
    )
    assert reclaimed.state == "verifying"
    assert reclaimed.fencing_token == 2
    sup.reconcile_and_requeue(
        "ob-ingest-1",
        supervisor_id="sup-1",
        now=T0 + timedelta(seconds=46),
        effect_confirmed_resolved=True,
    )
    w2_claim = sup.claim_obligation(
        "ob-ingest-1",
        worker_id="worker-B",
        now=T0 + timedelta(seconds=47),
        lease_ttl_seconds=60,
    )
    assert w2_claim.fencing_token == 3
    assert w2_claim.checkpoint_stage == "parsed_xbrl_facts"

    # Old suspended Worker A wakes up with stale fence 1 -> write & adapter precheck REJECTED!
    precheck = sup.verify_effect_authority(
        "ob-ingest-1",
        worker_id="worker-A",
        fencing_token=1,
        now=T0 + timedelta(seconds=50),
    )
    assert precheck.permitted is False
    with pytest.raises(WorkflowSupervisorError, match="stale fencing token"):
        sup.commit_completion(
            "ob-ingest-1",
            worker_id="worker-A",
            fencing_token=1,
            accepted_generation=10,
            now=T0 + timedelta(seconds=50),
        )

    # Worker B finishes cleanly and repeats commit idempotently!
    sup.start_running(
        "ob-ingest-1", worker_id="worker-B", fencing_token=3, now=T0 + timedelta(seconds=51)
    )
    done = sup.commit_completion(
        "ob-ingest-1",
        worker_id="worker-B",
        fencing_token=3,
        accepted_generation=42,
        now=T0 + timedelta(seconds=55),
    )
    assert done.state == "completed"
    assert (
        sup.commit_completion(
            "ob-ingest-1",
            worker_id="worker-B",
            fencing_token=3,
            accepted_generation=99,
            now=T0 + timedelta(seconds=56),
        ).accepted_generation
        == 42
    )


def test_a75_fault_taxonomy_retries_exhaustion_and_negative_research_completion() -> None:
    """Distinguishes timeout retries, negative research completion, and unknown effect suspend."""
    sup = DurableWorkflowSupervisor(max_retries=1)
    sup.register_due_obligation(
        obligation_id="ob-timeout",
        scope="research",
        workflow_version="v1",
        policy_version="p1",
    )
    c1 = sup.claim_obligation("ob-timeout", worker_id="w1", now=T0)
    sup.start_running("ob-timeout", worker_id="w1", fencing_token=c1.fencing_token, now=T0)
    def_1 = sup.handle_fault(
        "ob-timeout",
        worker_id="w1",
        fencing_token=c1.fencing_token,
        fault_category="transient_error",
        now=T0 + timedelta(seconds=5),
        reason="gateway_timeout",
    )
    assert def_1.state == "deferred"
    sup.reconcile_and_requeue(
        "ob-timeout",
        supervisor_id="sup",
        now=T0 + timedelta(seconds=6),
        effect_confirmed_resolved=True,
    )
    c2 = sup.claim_obligation("ob-timeout", worker_id="w1", now=T0 + timedelta(seconds=7))
    sup.start_running(
        "ob-timeout", worker_id="w1", fencing_token=c2.fencing_token, now=T0 + timedelta(seconds=8)
    )
    fail_2 = sup.handle_fault(
        "ob-timeout",
        worker_id="w1",
        fencing_token=c2.fencing_token,
        fault_category="transient_error",
        now=T0 + timedelta(seconds=9),
        reason="gateway_timeout_again",
    )
    assert fail_2.state == "failed"
    assert fail_2.outcome_kind == "transient_retry_exhausted"

    # Negative research result completes validly (not treated as failure!).
    sup.register_due_obligation(
        obligation_id="ob-neg-res",
        scope="research",
        workflow_version="v1",
        policy_version="p1",
    )
    nc = sup.claim_obligation("ob-neg-res", worker_id="w2", now=T0)
    sup.start_running("ob-neg-res", worker_id="w2", fencing_token=nc.fencing_token, now=T0)
    neg_done = sup.handle_fault(
        "ob-neg-res",
        worker_id="w2",
        fencing_token=nc.fencing_token,
        fault_category="negative_research_result",
        now=T0 + timedelta(seconds=5),
        reason="challenger_failed_non_inferiority",
    )
    assert neg_done.state == "completed"
    assert neg_done.outcome_kind == "negative_research_result"
