"""Unit tests for Chapter 34.2 source/incentive dependence and UPSI controls (L08)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from sanjaya.research.evidence_incentives import (
    EvidenceSubmission,
    evaluate_evidence_independence,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def test_l08_two_dealers_repeating_one_distributor_count_as_one_origin() -> None:
    """Two dealer reports relaying the same distributor count strictly as 1 distinct origin."""
    dealer_a = EvidenceSubmission(
        submission_id="sub-dealer-north",
        claim_ref="cl-inventory-destock",
        reported_by="Dealer North Motors",
        role="dealer",
        original_source="distributor-west-hub-01",
        transmission_chain=("distributor-west-hub-01", "Dealer North Motors"),
        economic_incentives=("supply_agreement",),
        incentive_cluster_id="dist-west-network",
        collection_authorised=True,
        collection_basis_ref="authorised_public_trade_survey",
        observed_at=T0,
        fact_payload="Channel stock stands at 42 days",
    )
    dealer_b = EvidenceSubmission(
        submission_id="sub-dealer-south",
        claim_ref="cl-inventory-destock",
        reported_by="Dealer South Wheels",
        role="dealer",
        original_source="distributor-west-hub-01",
        transmission_chain=(
            "distributor-west-hub-01",
            "trade-newsletter-digest",
            "Dealer South Wheels",
        ),
        economic_incentives=("supply_agreement",),
        incentive_cluster_id="dist-west-network",
        collection_authorised=True,
        collection_basis_ref="authorised_public_trade_survey",
        observed_at=T0,
        fact_payload="Channel inventory near 6 weeks",
    )
    rep = evaluate_evidence_independence((dealer_a, dealer_b))
    assert rep.effective_origin_count == 1
    assert rep.distinct_origins == ("distributor-west-hub-01",)
    assert rep.independent_confirmation_count == 1
    assert rep.independence_cluster_members == {
        "cluster-01": ("sub-dealer-north", "sub-dealer-south")
    }


def test_l08_executive_and_incentive_linked_adviser_count_as_one_without_misconduct() -> None:
    """Executive and paid adviser sharing an incentive link never supply 2 independent votes."""
    exec_stmt = EvidenceSubmission(
        submission_id="sub-exec",
        claim_ref="cl-capex-payback",
        reported_by="CFO Conference Call",
        role="executive",
        original_source="management-q2-deck",
        transmission_chain=("management-q2-deck", "CFO Conference Call"),
        economic_incentives=("equity_compensation", "employment_link"),
        incentive_cluster_id="issuer-aligned-cluster",
        collection_authorised=True,
        collection_basis_ref="exchange_transcript",
        observed_at=T0,
        fact_payload="Plant payback under 3 years",
    )
    adviser_note = EvidenceSubmission(
        submission_id="sub-adviser",
        claim_ref="cl-capex-payback",
        reported_by="Retained Corporate Adviser",
        role="adviser",
        original_source="adviser-syndicated-note",
        transmission_chain=("adviser-syndicated-note", "Retained Corporate Adviser"),
        economic_incentives=("advisory_fee",),
        incentive_cluster_id="issuer-aligned-cluster",
        collection_authorised=True,
        collection_basis_ref="public_broker_note",
        observed_at=T0,
        fact_payload="Plant payback below 36 months",
    )
    rep = evaluate_evidence_independence((exec_stmt, adviser_note))
    assert rep.independent_confirmation_count == 1
    assert rep.misconduct_inferred is False
    assert (
        "economic_incentive_relationship_clustered_without_inferring_misconduct"
        in rep.compliance_reasons
    )


def test_l08_unauthorised_collection_excluded_and_upsi_hold_blocks_publication() -> None:
    """Rejects/excludes unauthorised collection and activates immediate UPSI publication hold."""
    clean = EvidenceSubmission(
        submission_id="sub-clean-filing",
        claim_ref="cl-orderbook",
        reported_by="Exchange Filing",
        role="audited_filing",
        original_source="nse-disclosure-20261206",
        transmission_chain=("nse-disclosure-20261206", "Exchange Filing"),
        collection_authorised=True,
        collection_basis_ref="nse_official_feed",
        observed_at=T0,
        fact_payload="Confirmed order win Rs 250 cr",
    )
    unauth = EvidenceSubmission(
        submission_id="sub-unauth-scrape",
        claim_ref="cl-orderbook",
        reported_by="Unauthorised Field Vendor",
        role="research_analyst",
        original_source="private-gate-log",
        transmission_chain=("private-gate-log", "Unauthorised Field Vendor"),
        collection_authorised=False,
        collection_basis_ref="unauthorised_missing_consent",
        observed_at=T0,
        fact_payload="Truck dispatch count",
    )
    rep_unauth = evaluate_evidence_independence((clean, unauth))
    assert rep_unauth.unauthorised_evidence_blocked is True
    assert rep_unauth.excluded_unauthorised_ids == ("sub-unauth-scrape",)
    assert rep_unauth.authorised_count == 1
    assert rep_unauth.publication_blocked is False

    # Any UPSI-flagged submission immediately places the claim on UPSI hold!
    upsi = EvidenceSubmission(
        submission_id="sub-upsi-tip",
        claim_ref="cl-orderbook",
        reported_by="Restricted Room Leak",
        role="dealer",
        original_source="unpublished-board-draft",
        transmission_chain=("unpublished-board-draft", "Restricted Room Leak"),
        collection_authorised=True,
        collection_basis_ref="compliance_escalation",
        upsi_flagged=True,
        upsi_ref="UPSI-HOLD-2026-09",
        observed_at=T0,
        fact_payload="Unannounced merger ratio",
    )
    rep_upsi = evaluate_evidence_independence((clean, upsi))
    assert rep_upsi.upsi_hold_active is True
    assert rep_upsi.publication_blocked is True
    assert rep_upsi.upsi_flagged_submission_ids == ("sub-upsi-tip",)
    assert rep_upsi.independent_confirmation_count == 0
    assert rep_upsi.misconduct_inferred is False


def test_l08_rejects_mismatched_chain_origin_or_missing_upsi_ref() -> None:
    """Enforces transmission_chain[0] == original_source and explicit UPSI/incentive metadata."""
    with pytest.raises(ValidationError, match="original_source"):
        EvidenceSubmission(
            submission_id="bad-chain",
            claim_ref="cl-1",
            reported_by="Dealer",
            role="dealer",
            original_source="origin-A",
            transmission_chain=("origin-B", "Dealer"),
            collection_basis_ref="survey",
            observed_at=T0,
            fact_payload="claim",
        )
    with pytest.raises(ValidationError, match="upsi_ref"):
        EvidenceSubmission(
            submission_id="bad-upsi",
            claim_ref="cl-1",
            reported_by="Analyst",
            role="research_analyst",
            original_source="origin-A",
            transmission_chain=("origin-A", "Analyst"),
            collection_basis_ref="escalation",
            upsi_flagged=True,
            observed_at=T0,
            fact_payload="claim",
        )
