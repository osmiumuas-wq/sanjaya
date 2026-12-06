"""Unit tests for Chapter 32.3 incident learning and root-cause clustering (A83)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.autopilot.incident_learning import (
    ChangeImpactRemediationProposal,
    IncidentLearningError,
    OperationalIncident,
    analyse_operational_incidents,
    verify_remediation_proposal,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def test_a83_clusters_same_cause_with_different_messages_and_keeps_same_message_diff_causes() -> (
    None
):
    """Avoids premature collapse on matching text while grouping shared root causes cleanly."""
    # Case 1: Two DIFFERENT surface messages triggered by the SAME root cause -> ONE cluster!
    inc_a1 = OperationalIncident(
        incident_id="inc-a1",
        failure_family="xbrl_parsing",
        root_cause_signature="rc-tag-ns-2026-drift",
        surface_message="KeyError: 'indas:RevenueFromOps'",
        workload_units=Decimal("100"),
        recovery_cost_inr=Decimal("15"),
        recovery_succeeded=True,
        trace_id="tr-01",
        input_snapshot_id="snap-01",
        policy_decision_id="pol-01",
        fault_fixture_id="fix-ns-drift",
        occurred_at=T0,
    )
    inc_a2 = OperationalIncident(
        incident_id="inc-a2",
        failure_family="xbrl_parsing",
        root_cause_signature="rc-tag-ns-2026-drift",
        surface_message="Missing required context ref c_fy26_consol",
        workload_units=Decimal("100"),
        recovery_cost_inr=Decimal("25"),
        recovery_succeeded=False,
        trace_id="tr-02",
        input_snapshot_id="snap-02",
        policy_decision_id="pol-02",
        fault_fixture_id="fix-ns-drift",
        occurred_at=T0 + timedelta(hours=1),
    )

    # Case 2: Superficially IDENTICAL surface message ("Connection reset by peer") with TWO
    # distinct root causes (expired client cert vs firewall drop) -> MUST stay 2 separate clusters!
    inc_b1 = OperationalIncident(
        incident_id="inc-b1",
        failure_family="feed_transport",
        root_cause_signature="rc-tls-cert-expired",
        surface_message="Connection reset by peer",
        workload_units=Decimal("50"),
        recovery_cost_inr=Decimal("10"),
        recovery_succeeded=True,
        trace_id="tr-03",
        input_snapshot_id="snap-03",
        policy_decision_id="pol-03",
        fault_fixture_id="fix-tls-cert",
        occurred_at=T0 + timedelta(hours=2),
    )
    inc_b2 = OperationalIncident(
        incident_id="inc-b2",
        failure_family="feed_transport",
        root_cause_signature="rc-egress-firewall-drop",
        surface_message="Connection reset by peer",
        workload_units=Decimal("50"),
        recovery_cost_inr=Decimal("30"),
        recovery_succeeded=True,
        trace_id="tr-04",
        input_snapshot_id="snap-04",
        policy_decision_id="pol-04",
        fault_fixture_id="fix-firewall",
        occurred_at=T0 + timedelta(hours=3),
    )

    summary = analyse_operational_incidents(
        (inc_a1, inc_a2, inc_b1, inc_b2),
        total_workload_units=Decimal("200"),
    )
    assert summary.total_incidents == 4
    assert summary.cluster_count == 3
    assert summary.repeat_incidents_count == 1
    assert summary.repeat_incident_rate_per_workload_unit == Decimal("0.005")
    assert summary.total_recovery_cost_inr == Decimal("80")

    drift_pm = summary.post_mortems["rc-tag-ns-2026-drift"]
    assert len(drift_pm.incident_ids) == 2
    assert len(drift_pm.distinct_surface_messages) == 2
    assert drift_pm.cited_trace_ids == ("tr-01", "tr-02")
    assert drift_pm.recovery_success_rate == Decimal("0.5")

    # Separate clusters preserved despite identical message "Connection reset by peer"!
    assert "rc-tls-cert-expired" in summary.post_mortems
    assert "rc-egress-firewall-drop" in summary.post_mortems
    assert summary.family_metrics["feed_transport"].distinct_root_causes == 2
    assert summary.family_metrics["feed_transport"].recovery_success_rate == Decimal("1")

    # Remediation proposals retain uncertainty until verified via change-impact replay!
    prop = drift_pm.remediation_proposal
    assert prop.uncertainty_resolved is False
    assert prop.verification_status == "unverified_proposal"
    verified_prop = verify_remediation_proposal(prop, change_impact_gate_passed=True)
    assert verified_prop.uncertainty_resolved is True
    assert verified_prop.verification_status == "verified_passed"

    with pytest.raises(IncidentLearningError, match="retains uncertainty"):
        ChangeImpactRemediationProposal(
            proposal_id="bad",
            failure_family="x",
            root_cause_signature="y",
            change_impact_experiment_id="e",
            regression_fixture_id="f",
            uncertainty_resolved=True,
            verification_status="unverified_proposal",
            cited_incident_ids=("inc-a1",),
        )
