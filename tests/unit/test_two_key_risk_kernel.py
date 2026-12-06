"""Unit tests for ADR-034 Two-Key Risk Kernel and TLA+ invariants."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType

import pytest

from sanjaya.risk.kernel_independent import evaluate_independent_kernel
from sanjaya.risk.models import (
    DecisionRecord,
    KernelConfig,
    KernelVerdict,
    OrderStateSnapshot,
    ProposedOrderTransition,
    TwoKeyDisagreementError,
    verify_tla_invariants,
)
from sanjaya.risk.two_key import TwoKeyRiskKernel

T0 = datetime(2026, 12, 6, 9, 30, tzinfo=UTC)


def _config() -> KernelConfig:
    return KernelConfig(
        mode="A1_paper",
        cap_value_inr=Decimal("100000"),
        max_standing_value_inr=Decimal("25000"),
    )


def _state(*, delivered: bool = True, cash: Decimal = Decimal("150000")) -> OrderStateSnapshot:
    return OrderStateSnapshot(
        as_of=T0,
        mode="A1_paper",
        cash_inr=cash,
        positions_inr=MappingProxyType({"RELIANCE": Decimal("20000")}),
        session_active=True,
        killed=False,
        decisions=MappingProxyType(
            {
                "dec-01": DecisionRecord(
                    decision_id="dec-01",
                    symbol="RELIANCE",
                    value_inr=Decimal("40000"),
                    status="cleared",
                    delivered=delivered,
                )
            }
        ),
    )


def test_two_key_kernel_permits_valid_execute_and_refuses_cap_or_notice_violations() -> None:
    """Key A and Key B agree on valid executions and shared refusals."""
    kernel = TwoKeyRiskKernel()
    cfg = _config()
    prop = ProposedOrderTransition(action="execute", decision_id="dec-01")

    ok = kernel.evaluate(_state(), cfg, prop)
    assert ok.permitted is True
    assert ok.reasons == ()

    # Missing delivery blocks execution on BOTH keys:
    undeliv = kernel.evaluate(_state(delivered=False), cfg, prop)
    assert undeliv.permitted is False
    assert any("NoOrderWithoutNotice" in r for r in undeliv.reasons)

    # Low cash blocks execution on BOTH keys:
    low_cash = kernel.evaluate(_state(cash=Decimal("10000")), cfg, prop)
    assert low_cash.permitted is False
    assert any("NoLeverage" in r for r in low_cash.reasons)

    # Near 2% price band blocks execution per Plan 16.2:
    band_block = kernel.evaluate(
        _state(),
        cfg,
        ProposedOrderTransition(
            action="execute", decision_id="dec-01", within_2pct_of_price_band=True
        ),
    )
    assert band_block.permitted is False
    assert "within_2pct_of_price_band" in band_block.reasons


def test_two_key_kernel_fails_closed_on_key_disagreement_and_verifies_independence() -> None:
    """Any disagreement between Key A and Key B raises TwoKeyDisagreementError immediately."""
    # Verify kernel_independent module does NOT import kernel_primary!
    import sanjaya.risk.kernel_independent as kb_mod

    assert "kernel_primary" not in kb_mod.__dict__

    def _faulty_key_a(
        _state: OrderStateSnapshot,
        _cfg: KernelConfig,
        _prop: ProposedOrderTransition,
    ) -> KernelVerdict:
        return KernelVerdict("primary_key_a", permitted=True, reasons=())

    disagreeing_kernel = TwoKeyRiskKernel(
        key_a_fn=_faulty_key_a,
        key_b_fn=evaluate_independent_kernel,
    )
    # Key B sees undelivered notice (permitted=False) while faulty Key A claims permitted=True!
    with pytest.raises(TwoKeyDisagreementError, match="key disagreement"):
        disagreeing_kernel.evaluate(
            _state(delivered=False),
            _config(),
            ProposedOrderTransition(action="execute", decision_id="dec-01"),
        )


def test_verify_tla_invariants_detects_all_six_safety_violations() -> None:
    """Explicit invariant checker detects negative cash, shorts, over-cap, notice, and kill."""
    cfg = _config()
    bad_state = OrderStateSnapshot(
        as_of=T0,
        mode="A1_paper",
        cash_inr=Decimal("-1"),
        positions_inr=MappingProxyType({"SHORT": Decimal("-50"), "OVERCAP": Decimal("150000")}),
        session_active=True,
        killed=True,
        decisions=MappingProxyType(
            {
                "d-filled-nomsg": DecisionRecord(
                    decision_id="d-filled-nomsg",
                    symbol="TCS",
                    value_inr=Decimal("1000"),
                    status="filled",
                    delivered=False,
                ),
                "d-still-cleared": DecisionRecord(
                    decision_id="d-still-cleared",
                    symbol="INFY",
                    value_inr=Decimal("1000"),
                    status="cleared",
                    delivered=True,
                ),
            }
        ),
        standing_active=MappingProxyType({"WIPRO": True}),
        standing_values_inr=MappingProxyType({"WIPRO": Decimal("50000")}),
    )
    rep = verify_tla_invariants(bad_state, cfg)
    assert rep.all_passed is False
    assert "NoLeverage:negative_cash" in rep.violated_invariants
    assert "NoShortPosition:SHORT" in rep.violated_invariants
    assert "NoPositionAboveCap:OVERCAP" in rep.violated_invariants
    assert "NoOrderWithoutNotice:d-filled-nomsg" in rep.violated_invariants
    assert "NoExecutableAfterKill:pending_decision:d-still-cleared" in rep.violated_invariants
    assert "NoExecutableAfterKill:standing_active:WIPRO" in rep.violated_invariants
    assert "StandingCap:WIPRO" in rep.violated_invariants

    conflict_state = OrderStateSnapshot(
        as_of=T0,
        mode="A1_paper",
        cash_inr=Decimal("100000"),
        standing_active=MappingProxyType({"TCS": True, "INFY": True}),
        standing_values_inr=MappingProxyType({"INFY": Decimal("10000")}),
        frozen_symbols=MappingProxyType({"INFY": True}),
    )
    conflict_rep = verify_tla_invariants(conflict_state, cfg)
    assert conflict_rep.all_passed is False
    assert "StandingValueInvalid:TCS" in conflict_rep.violated_invariants
    assert "FrozenAndActiveConflict:INFY" in conflict_rep.violated_invariants
