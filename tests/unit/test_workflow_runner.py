"""Tests for deterministic WorkflowRunner and nightly-allocation pipeline."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from sanjaya.agents.committee import LensClaim, LensSubmission
from sanjaya.ledger.audit import AuditLog
from sanjaya.risk.models import (
    DecisionRecord,
    KernelConfig,
    OrderStateSnapshot,
    ProposedOrderTransition,
)
from sanjaya.tape.microstructure import DepthLevel, TapeSnapshot
from sanjaya.value.value_card import ValueCardInput
from sanjaya.workflow.runner import (
    WorkflowError,
    WorkflowRunner,
    WorkflowStepSpec,
    run_nightly_allocation_pipeline,
)

SNAP = "f" * 64


def _ts(hour: int = 12) -> datetime:
    return datetime(2026, 12, 4, hour, 0, tzinfo=UTC)


def _base_inputs(*, current_price: Decimal = Decimal("800.00"), circuit_locked: bool = False):
    as_of = _ts(12)
    vc_in = ValueCardInput(
        symbol="TCS",
        as_of=date(2026, 12, 4),
        sector="industrial",
        diluted_shares=Decimal("1000000"),
        current_price_inr=current_price,
        multiple_low=Decimal("10"),
        multiple_high=Decimal("12"),
        required_margin_of_safety=Decimal("0.20"),
        owner_earnings_low_inr=Decimal("110000000"),
        owner_earnings_high_inr=Decimal("130000000"),
        adr046_reported_value_inr=Decimal("1500000000"),
    )
    # raw_low = 1100M -> per_share_low = 1100.00 -> buy_below = 880.00
    claim = LensClaim(
        claim_id="C1",
        statement="Net cash balance sheet with >30% ROE",
        citation_ref="ar:2026:bs",
        falsifier="ROE drops below 15%",
    )
    submissions = (
        LensSubmission(
            lens="owner_buffett",
            symbol="TCS",
            as_of=as_of - timedelta(minutes=10),
            snapshot_digest=SNAP,
            stance="bull",
            confidence=Decimal("0.90"),
            claims=(claim,),
        ),
        LensSubmission(
            lens="inversion_munger",
            symbol="TCS",
            as_of=as_of - timedelta(minutes=10),
            snapshot_digest=SNAP,
            stance="neutral",
            confidence=Decimal("0.50"),
            claims=(claim,),
        ),
        LensSubmission(
            lens="red_team",
            symbol="TCS",
            as_of=as_of - timedelta(minutes=10),
            snapshot_digest=SNAP,
            stance="bull",
            confidence=Decimal("0.40"),
            claims=(claim,),
        ),
    )
    tape = TapeSnapshot(
        symbol="TCS",
        as_of=as_of,
        last_price_inr=Decimal("1000.00") if circuit_locked else current_price,
        vwap_inr=Decimal("805.00"),
        lower_band_inr=Decimal("600.00"),
        upper_band_inr=Decimal("1000.00"),
        bids=(DepthLevel(price_inr=Decimal("799.00"), quantity=200),),
        asks=() if circuit_locked else (DepthLevel(price_inr=Decimal("801.00"), quantity=200),),
        cumulative_volume=25000,
        expected_volume_to_time=Decimal("20000"),
        expected_full_day_volume=100000,
        proposed_order_quantity=2000,
    )
    risk_state = OrderStateSnapshot(
        as_of=as_of,
        mode="A1_paper",
        cash_inr=Decimal("200000"),
        positions_inr={},
        session_active=True,
        killed=False,
        decisions={
            "D1": DecisionRecord(
                decision_id="D1",
                symbol="TCS",
                value_inr=Decimal("50000"),
                status="cleared",
                delivered=True,
                thesis_card_present=True,
                eligible_company=True,
                within_buy_below_price=True,
            )
        },
    )
    config = KernelConfig(
        mode="A1_paper",
        cap_value_inr=Decimal("100000"),
        max_standing_value_inr=Decimal("50000"),
    )
    proposal = ProposedOrderTransition(action="execute", decision_id="D1", symbol="TCS")
    return as_of, vc_in, submissions, tape, risk_state, config, proposal


def test_nightly_allocation_happy_path_completes_with_verified_audit_chain() -> None:
    as_of, vc_in, submissions, tape, risk_state, config, proposal = _base_inputs()
    outcome = run_nightly_allocation_pipeline(
        as_of=as_of,
        value_card_input=vc_in,
        submissions=submissions,
        snapshot_digest=SNAP,
        tape_snapshot=tape,
        risk_state=risk_state,
        kernel_config=config,
        proposal=proposal,
    )
    assert outcome.report.status == "completed"
    assert outcome.report.is_investment_advice is False
    assert outcome.report.steps_skipped == ()
    assert [step.step_name for step in outcome.report.steps_executed] == [
        "valuation",
        "committee",
        "tape",
        "risk",
    ]
    assert outcome.value_card is not None and outcome.value_card.price_at_or_below_buy_below
    assert outcome.thesis_card is not None and outcome.thesis_card.has_red_team_and_inversion
    assert outcome.tape_analysis is not None and not outcome.tape_analysis.circuit_locked
    assert outcome.risk_decision is not None and outcome.risk_decision.permitted
    assert outcome.audit_log.verify(require_nonempty=True) == 4
    assert outcome.report.audit_tip_hash == outcome.audit_log.tip_hash


def test_nightly_allocation_halts_at_failed_gates_without_running_later_steps() -> None:
    # Price above buy_below blocks at step 1 (valuation) before committee/tape/risk run.
    as_of, vc_in, submissions, tape, risk_state, config, proposal = _base_inputs(
        current_price=Decimal("950.00")
    )
    high_price = run_nightly_allocation_pipeline(
        as_of=as_of,
        value_card_input=vc_in,
        submissions=submissions,
        snapshot_digest=SNAP,
        tape_snapshot=tape,
        risk_state=risk_state,
        kernel_config=config,
        proposal=proposal,
    )
    assert high_price.report.status == "stopped_at_gate"
    assert high_price.report.halted_at_step == "valuation"
    assert high_price.report.steps_skipped == ("committee", "tape", "risk")
    assert high_price.thesis_card is None
    assert high_price.risk_decision is None

    # Circuit-locked tape blocks at step 3 (tape) before Risk Kernel evaluates.
    as_of, vc_in, submissions, locked_tape, risk_state, config, proposal = _base_inputs(
        circuit_locked=True
    )
    locked_out = run_nightly_allocation_pipeline(
        as_of=as_of,
        value_card_input=vc_in,
        submissions=submissions,
        snapshot_digest=SNAP,
        tape_snapshot=locked_tape,
        risk_state=risk_state,
        kernel_config=config,
        proposal=proposal,
    )
    assert locked_out.report.status == "stopped_at_gate"
    assert locked_out.report.halted_at_step == "tape"
    assert locked_out.report.steps_skipped == ("risk",)
    assert locked_out.risk_decision is None


def test_skill_step_cannot_self_certify_code_evaluated_gate() -> None:
    log = AuditLog()
    after_ran = False

    def _forging_skill(_ctx: Mapping[str, Any]) -> dict[str, Any]:
        return {"gate_passed": True, "status": "passed", "score": 10}

    def _downstream_step(_ctx: Mapping[str, Any]) -> str:
        nonlocal after_ran
        after_ran = True
        return "should never execute"

    report = WorkflowRunner().run(
        "gate-test",
        _ts(),
        (
            WorkflowStepSpec(
                name="claim_step",
                skill_id="untrusted-skill",
                execute=_forging_skill,
                gate=lambda out: int(out["score"]) >= 90,
                gate_description="score must reach 90 in code",
            ),
            WorkflowStepSpec(
                name="downstream",
                skill_id="protected-step",
                execute=_downstream_step,
            ),
        ),
        audit_log=log,
    )
    assert report.status == "stopped_at_gate"
    assert report.halted_at_step == "claim_step"
    assert report.steps_executed[0].gate_passed is False
    assert report.steps_skipped == ("downstream",)
    assert after_ran is False
    assert log.verify(require_nonempty=True) == 1


def test_nightly_allocation_rejects_mismatched_symbols_future_inputs_and_red_flags() -> None:
    """Enforces cross-step symbol binding, no look-ahead timestamps, and red-flag blocking."""
    as_of, vc_in, submissions, tape, risk_state, config, proposal = _base_inputs()

    with pytest.raises(WorkflowError, match="tape_snapshot symbol"):
        run_nightly_allocation_pipeline(
            as_of=as_of,
            value_card_input=vc_in,
            submissions=submissions,
            snapshot_digest=SNAP,
            tape_snapshot=tape.model_copy(update={"symbol": "INFY"}),
            risk_state=risk_state,
            kernel_config=config,
            proposal=proposal,
        )

    with pytest.raises(WorkflowError, match="proposal symbol"):
        run_nightly_allocation_pipeline(
            as_of=as_of,
            value_card_input=vc_in,
            submissions=submissions,
            snapshot_digest=SNAP,
            tape_snapshot=tape,
            risk_state=risk_state,
            kernel_config=config,
            proposal=proposal.model_copy(update={"symbol": "INFY"}),
        )

    with pytest.raises(WorkflowError, match=r"tape_snapshot\.as_of"):
        run_nightly_allocation_pipeline(
            as_of=as_of,
            value_card_input=vc_in,
            submissions=submissions,
            snapshot_digest=SNAP,
            tape_snapshot=tape.model_copy(update={"as_of": as_of + timedelta(minutes=5)}),
            risk_state=risk_state,
            kernel_config=config,
            proposal=proposal,
        )

    flagged = (
        submissions[0],
        submissions[1],
        submissions[2].model_copy(update={"red_flags": ("Promoter pledge jump",)}),
    )
    halted = run_nightly_allocation_pipeline(
        as_of=as_of,
        value_card_input=vc_in,
        submissions=flagged,
        snapshot_digest=SNAP,
        tape_snapshot=tape,
        risk_state=risk_state,
        kernel_config=config,
        proposal=proposal,
    )
    assert halted.report.status == "stopped_at_gate"
    assert halted.report.halted_at_step == "committee"
    assert halted.report.steps_skipped == ("tape", "risk")
