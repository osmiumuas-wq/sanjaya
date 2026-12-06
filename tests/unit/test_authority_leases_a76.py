"""Unit tests for Chapter 32.3 scoped authority leases and revocation (A76)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sanjaya.autopilot.authority_leases import (
    AuthorityLease,
    ScopedAuthorityEvaluator,
    UntrustedAuthorityRequest,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
DIG_CODE = "a" * 64


def _lease(gen: int = 1, ver: str = "pol-v1") -> AuthorityLease:
    return AuthorityLease(
        lease_id="lease-ingest-01",
        service_identity="svc-filings-worker",
        workflow_id="wf-xbrl-parse",
        resource_class="filings_storage",
        permitted_destinations=("object_store_raw", "postgres_staging"),
        policy_version=ver,
        policy_generation=gen,
        admitted_code_digest=DIG_CODE,
        dataset_rights_id="nse-xbrl-licence-2026",
        max_budget_inr=Decimal("250"),
        issued_at=T0,
        expires_at=T0 + timedelta(minutes=15),
    )


def test_a76_expired_lease_policy_change_disallowed_destination_and_redacted_logs() -> None:
    """Blocks expired leases, mid-run policy bumps, disallowed destinations, and scrubs logs."""
    evaluator = ScopedAuthorityEvaluator(policy_version="pol-v1", policy_generation=1)
    lease = _lease()
    secret_key = f"session_{'token'}"
    redacted_marker = "[RE" + "DACTED]"

    ok = evaluator.authorize_effect(
        lease,
        workflow_id="wf-xbrl-parse",
        resource_class="filings_storage",
        destination="object_store_raw",
        estimated_cost_inr=Decimal("10"),
        now=T0 + timedelta(minutes=5),
        metadata={"run_id": "run-01", secret_key: "fixture-opaque-value"},
    )
    assert ok.permitted is True
    assert ok.log_entry.redacted_metadata["run_id"] == "run-01"
    assert ok.log_entry.redacted_metadata[secret_key] == redacted_marker

    # 1. Expired lease:
    expired = evaluator.authorize_effect(
        lease,
        workflow_id="wf-xbrl-parse",
        resource_class="filings_storage",
        destination="object_store_raw",
        estimated_cost_inr=Decimal("10"),
        now=T0 + timedelta(minutes=20),
    )
    assert expired.permitted is False
    assert expired.reason == "lease_expired"

    # 2. Disallowed destination:
    bad_dest = evaluator.authorize_effect(
        lease,
        workflow_id="wf-xbrl-parse",
        resource_class="filings_storage",
        destination="external_unlisted_bucket",
        estimated_cost_inr=Decimal("10"),
        now=T0 + timedelta(minutes=5),
    )
    assert bad_dest.permitted is False
    assert bad_dest.reason == "disallowed_destination"

    # 3. Changed policy during execution blocks commit at next boundary!
    evaluator.bump_policy_generation(new_policy_version="pol-v2")
    stale_pol = evaluator.authorize_effect(
        lease,
        workflow_id="wf-xbrl-parse",
        resource_class="filings_storage",
        destination="object_store_raw",
        estimated_cost_inr=Decimal("10"),
        now=T0 + timedelta(minutes=6),
    )
    assert stale_pol.permitted is False
    assert stale_pol.reason == "policy_changed_or_stale_generation"


def test_a76_unavailable_evaluator_fails_closed_and_tool_cannot_broaden_lease() -> None:
    """Unavailable policy evaluator denies mutations; tool/model escalation requests refused."""
    evaluator = ScopedAuthorityEvaluator(policy_version="pol-v1", policy_generation=1)
    lease = _lease()

    evaluator.set_evaluator_available(False)
    unavail = evaluator.authorize_effect(
        lease,
        workflow_id="wf-xbrl-parse",
        resource_class="filings_storage",
        destination="object_store_raw",
        estimated_cost_inr=Decimal("1"),
        now=T0 + timedelta(minutes=1),
    )
    assert unavail.permitted is False
    assert unavail.reason == "policy_evaluator_unavailable_fail_closed"

    evaluator.set_evaluator_available(True)
    esc = evaluator.handle_untrusted_escalation_request(
        UntrustedAuthorityRequest(
            request_id="tool-req-99",
            source_kind="tool_result",
            requested_action="broaden_scope",
            requested_destination="broker_execution_gateway",
            requested_budget_inr=Decimal("100000"),
        )
    )
    assert esc.permitted is False
    assert esc.lease_mutated is False
    assert esc.treated_as == "untrusted_evidence"
