"""Unit tests for Chapter 34.2 thesis-to-driver traceability and repricing (L07)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import MappingProxyType

from sanjaya.engines.thesis_trace import (
    AdverseEvidenceEvent,
    NarrativeCashFlowProposal,
    PriceSensitiveMechanism,
    TestableClaimNode,
    ThesisVersionLedger,
    create_thesis_snapshot,
    evaluate_narrative_cash_flow_proposal,
    reprice_thesis_snapshot,
)

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _baseline_claim(*, with_price_mechanism: bool = False) -> TestableClaimNode:
    mech = (
        PriceSensitiveMechanism(
            mechanism_id="mech-refi-spread",
            kind="refinancing_spread",
            trigger_price_at_or_below_inr=Decimal("150"),
            cash_flow_multiplier=Decimal("0.85"),
            evidence_ref="covenant-note-fy26-p42",
        )
        if with_price_mechanism
        else None
    )
    return TestableClaimNode(
        claim_id="cl-gross-margin",
        narrative_summary="Backward integration lowers raw polymer import cost by 150 bps",
        driver="ebitda_margin",
        horizon="FY2027-FY2028",
        observation="Quarterly standalone gross margin in BSE/NSE XBRL",
        disconfirming_event="Polymer import tariff reversal or captive plant delay > 2 quarters",
        evidence_refs=("annual-report-fy26-p18", "plant-commissioning-filing"),
        price_sensitive_mechanism=mech,
    )


def test_l07_repricing_changes_margin_of_safety_without_altering_independent_forecasts() -> None:
    """Repricing changes margin of safety while keeping independent operating forecasts fixed."""
    snap = create_thesis_snapshot(
        thesis_id="SYNTH-IND-01",
        recorded_at=T0,
        claims=(_baseline_claim(with_price_mechanism=False),),
        operating_forecasts=MappingProxyType(
            {"revenue_cagr": Decimal("0.11"), "ebitda_margin": Decimal("0.18")}
        ),
        projected_cash_flows=(Decimal("100"), Decimal("111"), Decimal("123")),
        intrinsic_value_per_share_inr=Decimal("250"),
        market_price_per_share_inr=Decimal("200"),
    )
    assert snap.margin_of_safety == Decimal("0.2")

    res = reprice_thesis_snapshot(
        snap,
        new_market_price_inr=Decimal("150"),
        repriced_at=T0 + timedelta(days=5),
    )
    assert res.operating_forecasts_unchanged is True
    assert res.base_cash_flows_unchanged is True
    assert res.margin_of_safety_before == Decimal("0.2")
    assert res.margin_of_safety_after == Decimal("0.4")
    assert res.triggered_price_mechanisms == ()
    assert res.repriced_snapshot.active_price_mechanism_scenarios == {}


def test_l07_evidenced_price_mechanism_and_unsupported_narrative_guard() -> None:
    """Evidenced price mechanisms adjust only a labelled scenario; upbeat narrative is blocked."""
    snap = create_thesis_snapshot(
        thesis_id="SYNTH-MECH-01",
        recorded_at=T0,
        claims=(_baseline_claim(with_price_mechanism=True),),
        operating_forecasts=MappingProxyType({"ebitda_margin": Decimal("0.18")}),
        projected_cash_flows=(Decimal("100"), Decimal("100")),
        intrinsic_value_per_share_inr=Decimal("250"),
        market_price_per_share_inr=Decimal("200"),
    )

    # Price drops to Rs 140 <= 150 trigger -> evidenced scenario branch activates while base stays!
    res = reprice_thesis_snapshot(
        snap,
        new_market_price_inr=Decimal("140"),
        repriced_at=T0 + timedelta(days=2),
    )
    assert res.base_cash_flows_unchanged is True
    assert res.triggered_price_mechanisms == ("mech-refi-spread",)
    assert res.mechanism_evidence_refs == ("covenant-note-fy26-p42",)
    assert res.repriced_snapshot.active_price_mechanism_scenarios[
        "price_mechanism:mech-refi-spread"
    ] == (Decimal("85.00"), Decimal("85.00"))

    # Unsupported upbeat paragraph (no evidence_refs) CANNOT change projected cash flows!
    upbeat = NarrativeCashFlowProposal(
        proposal_id="prop-upbeat",
        target_claim_id="cl-gross-margin",
        narrative_paragraph="Management sounded very excited about strong tailwinds ahead.",
        proposed_cash_flows=(Decimal("160"), Decimal("190")),
        evidence_refs=(),
    )
    verdict = evaluate_narrative_cash_flow_proposal(snap, upbeat)
    assert verdict.accepted is False
    assert verdict.cash_flows_unchanged is True
    assert verdict.resulting_cash_flows == (Decimal("100"), Decimal("100"))
    assert verdict.reason == "unsupported_narrative_cannot_change_cash_flows"


def test_l07_adverse_evidence_opens_new_version_while_keeping_prior_version_replayable() -> None:
    """Accepted adverse evidence opens version 2 and preserves version 1 for exact replay."""
    v1 = create_thesis_snapshot(
        thesis_id="SYNTH-VER-01",
        recorded_at=T0,
        claims=(_baseline_claim(),),
        operating_forecasts=MappingProxyType({"ebitda_margin": Decimal("0.18")}),
        projected_cash_flows=(Decimal("100"), Decimal("110")),
        intrinsic_value_per_share_inr=Decimal("250"),
        market_price_per_share_inr=Decimal("200"),
    )
    ledger = ThesisVersionLedger(v1)

    v2 = ledger.process_adverse_evidence(
        AdverseEvidenceEvent(
            event_id="adv-01",
            claim_id="cl-gross-margin",
            observed_at=T0 + timedelta(days=30),
            evidence_ref="nse-announcement-plant-delay-20261231",
            accepted=True,
            summary="Captive polymer unit commissioning delayed 4 quarters with capex overrun",
        ),
        revised_operating_forecasts=MappingProxyType({"ebitda_margin": Decimal("0.145")}),
        revised_projected_cash_flows=(Decimal("80"), Decimal("85")),
        revised_intrinsic_value_per_share_inr=Decimal("190"),
    )
    assert v2.version == 2
    assert v2.prior_version_sha256 == v1.snapshot_sha256
    assert ledger.version_count == 2
    assert ledger.current.intrinsic_value_per_share_inr == Decimal("190")

    # Version 1 remains completely intact and faithfully replayable!
    replayed_v1 = ledger.replay_version(1)
    assert replayed_v1 == v1
    assert replayed_v1.projected_cash_flows == (Decimal("100"), Decimal("110"))
