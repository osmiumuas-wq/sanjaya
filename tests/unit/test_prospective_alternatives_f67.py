"""Unit tests for Chapter 31.4 prospective decision alternatives (F67)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.backtest.prospective_alternatives import (
    MaturedAlternativeOutcome,
    PolicyCandidate,
    ProspectiveAlternativeError,
    build_isolated_ledgers,
    compare_matured_alternatives,
    freeze_prospective_alternatives,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def test_f67_deduplication_zero_one_eligible_and_isolated_cash_ledgers() -> None:
    """Deduplicates identical policies, accepts 0/1 eligible sets, and isolates ledger cash."""
    selected = PolicyCandidate(
        policy_id="pol-buy-a1",
        mode="A1_paper",
        action="paper_buy",
        symbol="RELIANCE",
        target_notional_inr=Decimal("70000"),
        cost_bps=Decimal("15"),
        execution_rule="vwap_close_band",
    )
    duplicate_buy = PolicyCandidate(
        policy_id="pol-buy-a1-dup",
        mode="A1_paper",
        action="paper_buy",
        symbol="RELIANCE",
        target_notional_inr=Decimal("70000"),
        cost_bps=Decimal("15"),
        execution_rule="vwap_close_band",
    )
    defer_alt = PolicyCandidate(
        policy_id="pol-defer",
        mode="A1_paper",
        action="defer",
        target_notional_inr=Decimal("0"),
        cost_bps=Decimal("0"),
        execution_rule="defer_until_q3",
    )
    blocked = PolicyCandidate(
        policy_id="pol-restricted",
        mode="A1_paper",
        action="paper_buy",
        symbol="RESTRICTEDCO",
        target_notional_inr=Decimal("50000"),
        cost_bps=Decimal("15"),
        execution_rule="vwap_close_band",
        eligible=False,
        ineligibility_reason="Issuer on ADR-045 restricted list",
    )

    frozen = freeze_prospective_alternatives(
        decision_id="dec-001",
        snapshot_id="snap-20261206",
        frozen_at=T0,
        initial_cash_inr=Decimal("100000"),
        candidates=(duplicate_buy, selected, defer_alt, blocked),
        selected_policy_id="pol-buy-a1",
    )
    # Identical duplicate policy is deduplicated while preserving selected_policy_id!
    assert [p.policy_id for p in frozen.eligible_policies] == ["pol-buy-a1", "pol-defer"]
    assert frozen.deduplicated_policy_ids == ("pol-buy-a1-dup",)

    # Mutually exclusive alternatives hold strictly independent cash ledgers (never shared).
    ledgers = build_isolated_ledgers(frozen)
    ledgers["pol-buy-a1"].execute_buy(
        traded_at=T0 + timedelta(minutes=5),
        symbol="RELIANCE",
        quantity=10,
        price_inr=Decimal("7000"),
        cost_bps=Decimal("15"),
    )
    assert ledgers["pol-buy-a1"].cash_inr < Decimal("30000")
    assert ledgers["pol-defer"].cash_inr == Decimal("100000")

    # Single ledger cannot exceed its own available cash (unlevered).
    with pytest.raises(ProspectiveAlternativeError, match="insufficient isolated cash"):
        ledgers["pol-buy-a1"].execute_buy(
            traded_at=T0 + timedelta(minutes=10),
            symbol="TCS",
            quantity=10,
            price_inr=Decimal("5000"),
            cost_bps=Decimal("15"),
        )

    # Zero-eligible action set is valid when reason is recorded (never manufactures alternatives).
    zero_frozen = freeze_prospective_alternatives(
        decision_id="dec-002",
        snapshot_id="snap-20261206",
        frozen_at=T0,
        initial_cash_inr=Decimal("100000"),
        candidates=(blocked,),
        sparse_set_reason="Only candidate sits on ADR-045 restricted list",
    )
    assert zero_frozen.eligible_policies == ()
    assert zero_frozen.sparse_set_reason is not None


def test_f67_blocks_retrospective_alternative_and_computes_opportunity_cost() -> None:
    """Blocks retrospectively invented alternatives and compares matured outcomes honestly."""
    pol_a = PolicyCandidate(
        policy_id="pol-selected",
        mode="A1_paper",
        action="paper_buy",
        symbol="INFY",
        target_notional_inr=Decimal("50000"),
        cost_bps=Decimal("10"),
        execution_rule="close_auction",
    )
    pol_b = PolicyCandidate(
        policy_id="pol-defer",
        mode="A1_paper",
        action="defer",
        target_notional_inr=Decimal("0"),
        cost_bps=Decimal("0"),
        execution_rule="hold_cash",
    )
    frozen = freeze_prospective_alternatives(
        decision_id="dec-003",
        snapshot_id="snap-003",
        frozen_at=T0,
        initial_cash_inr=Decimal("100000"),
        candidates=(pol_a, pol_b),
        selected_policy_id="pol-selected",
    )

    # Retrospectively invented winning alternative CANNOT enter prospective comparison.
    with pytest.raises(ProspectiveAlternativeError, match="retrospectively invented"):
        compare_matured_alternatives(
            frozen,
            (
                MaturedAlternativeOutcome(
                    policy_id="pol-retrospective-winner",
                    outcome_visible_at=T0 + timedelta(days=90),
                    realised_return=Decimal("0.45"),
                    uncertainty_low=Decimal("0.35"),
                    uncertainty_high=Decimal("0.55"),
                ),
                MaturedAlternativeOutcome(
                    policy_id="pol-defer",
                    outcome_visible_at=T0 + timedelta(days=90),
                    realised_return=Decimal("0.015"),
                    uncertainty_low=Decimal("0.01"),
                    uncertainty_high=Decimal("0.02"),
                ),
            ),
        )

    rep = compare_matured_alternatives(
        frozen,
        (
            MaturedAlternativeOutcome(
                policy_id="pol-selected",
                outcome_visible_at=T0 + timedelta(days=90),
                realised_return=Decimal("-0.04"),
                uncertainty_low=Decimal("-0.08"),
                uncertainty_high=Decimal("0.06"),
            ),
            MaturedAlternativeOutcome(
                policy_id="pol-defer",
                outcome_visible_at=T0 + timedelta(days=90),
                realised_return=Decimal("0.015"),
                uncertainty_low=Decimal("0.010"),
                uncertainty_high=Decimal("0.020"),
            ),
        ),
    )
    assert rep.best_eligible_policy_id == "pol-defer"
    assert rep.selected_regret == Decimal("0.055")
    assert all(r.is_model_dependent_estimate is True for r in rep.rows)


def test_f67_invalid_symbol_leaves_ledger_cash_unchanged() -> None:
    """Validation failure on symbol must happen BEFORE mutating ledger cash or holdings."""
    from pydantic import ValidationError

    pol_a = PolicyCandidate(
        policy_id="pol-a1",
        mode="A1_paper",
        action="paper_buy",
        symbol="RELIANCE",
        target_notional_inr=Decimal("50000"),
        cost_bps=Decimal("10"),
        execution_rule="close_auction",
    )
    frozen = freeze_prospective_alternatives(
        decision_id="dec-atomic",
        snapshot_id="snap-atomic",
        frozen_at=T0,
        initial_cash_inr=Decimal("100000"),
        candidates=(pol_a,),
        selected_policy_id="pol-a1",
        sparse_set_reason="Single eligible candidate for atomic ledger test",
    )
    ledger = build_isolated_ledgers(frozen)["pol-a1"]
    with pytest.raises(ValidationError):
        ledger.execute_buy(
            traded_at=T0 + timedelta(minutes=1),
            symbol="   ",
            quantity=1,
            price_inr=Decimal("1000"),
            cost_bps=Decimal("10"),
        )
    assert ledger.cash_inr == Decimal("100000")
    assert ledger.total_costs_paid_inr == Decimal("0")
    assert ledger.positions == {}
