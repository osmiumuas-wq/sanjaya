"""Unit tests for Chapter 31.3 research budget allocation (F69)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.research.research_budget import (
    RegisteredActionOutcome,
    ResearchActionProposal,
    ResearchBudgetError,
    ResearchBudgetLimits,
    allocate_research_budget,
    update_action_yield_from_registered_outcomes,
)


def test_f69_low_cost_decisive_fact_provider_timeout_and_budget_exhaustion() -> None:
    """Prioritises decisive low-cost check, handles timeout without fake credit, stops on budget."""
    budget = ResearchBudgetLimits(
        max_money_inr=Decimal("100"),
        max_wall_seconds=Decimal("60"),
        max_attention_minutes=Decimal("20"),
        min_value_per_inr=Decimal("0.002"),
    )
    proposals = (
        ResearchActionProposal(
            action_id="act-costly-challenger",
            question_id="q-tail",
            kind="run_challenger_model",
            read_only_interface="sanjaya_challenger_eval_ro",
            estimated_money_inr=Decimal("90"),
            estimated_wall_seconds=Decimal("20"),
            estimated_attention_minutes=Decimal("10"),
            expected_uncertainty_reduction=Decimal("0.20"),
            resolves_decisive_uncertainty=False,
        ),
        ResearchActionProposal(
            action_id="act-low-cost-fact",
            question_id="q-lease-note",
            kind="obtain_missing_fact",
            read_only_interface="sanjaya_filings_reader_ro",
            estimated_money_inr=Decimal("15"),
            estimated_wall_seconds=Decimal("5"),
            estimated_attention_minutes=Decimal("2"),
            expected_uncertainty_reduction=Decimal("0.60"),
            resolves_decisive_uncertainty=True,
        ),
        ResearchActionProposal(
            action_id="act-provider-timeout",
            question_id="q-dispute",
            kind="check_disputed_calculation",
            read_only_interface="sanjaya_accounting_ro",
            estimated_money_inr=Decimal("20"),
            estimated_wall_seconds=Decimal("10"),
            estimated_attention_minutes=Decimal("3"),
            expected_uncertainty_reduction=Decimal("0.30"),
            resolves_decisive_uncertainty=False,
        ),
    )

    def _exec(prop: ResearchActionProposal) -> RegisteredActionOutcome:
        if prop.action_id == "act-provider-timeout":
            return RegisteredActionOutcome(
                action_id=prop.action_id,
                question_id=prop.question_id,
                outcome_registered=True,
                status="timeout",
                actual_money_inr=Decimal("10"),
                actual_wall_seconds=Decimal("10"),
                actual_attention_minutes=Decimal("1"),
                realised_uncertainty_reduction=Decimal("0"),
                question_resolved=False,
                claim_supported=False,
            )
        return RegisteredActionOutcome(
            action_id=prop.action_id,
            question_id=prop.question_id,
            outcome_registered=True,
            status="completed",
            actual_money_inr=prop.estimated_money_inr,
            actual_wall_seconds=prop.estimated_wall_seconds,
            actual_attention_minutes=prop.estimated_attention_minutes,
            realised_uncertainty_reduction=prop.expected_uncertainty_reduction,
            question_resolved=True,
            claim_supported=True,
        )

    rep = allocate_research_budget(
        proposals,
        budget,
        executor_fn=_exec,
        fixed_baseline_resolved_value=Decimal("0.40"),
    )
    # Decisive low-cost fact runs FIRST, then timeout check consumes 10 INR, leaving 75 INR < 90 INR
    # so the expensive challenger is skipped -> stop_reason="budget_exhausted"!
    assert rep.executed_action_ids == ("act-low-cost-fact", "act-provider-timeout")
    assert rep.skipped_action_ids == ("act-costly-challenger",)
    assert rep.stop_reason == "budget_exhausted"
    assert rep.spent_money_inr == Decimal("25")
    assert rep.spent_wall_seconds == Decimal("15")
    assert rep.resolved_question_count == 1
    assert rep.cost_per_resolved_question == Decimal("25")
    assert rep.realised_total_uncertainty_reduction == Decimal("0.60")
    assert rep.regret_vs_baseline == Decimal("-0.20")

    # Learn strictly from registered outcomes.
    yields = update_action_yield_from_registered_outcomes(proposals, rep.outcomes)
    assert yields["obtain_missing_fact"] == Decimal("0.60")
    assert yields["check_disputed_calculation"] == Decimal("0")


def test_f69_refuses_order_verbs_insufficient_marginal_value_and_unregistered_learning() -> None:
    """Blocks non-read-only tool interfaces, low-value actions, and unregistered outcomes."""
    with pytest.raises(ValidationError, match="non-read-only verb"):
        ResearchActionProposal(
            action_id="bad-order",
            question_id="q1",
            kind="obtain_missing_fact",
            read_only_interface="broker_place_order_tool",
            estimated_money_inr=Decimal("1"),
            estimated_wall_seconds=Decimal("1"),
            estimated_attention_minutes=Decimal("1"),
            expected_uncertainty_reduction=Decimal("0.5"),
        )

    low_val = ResearchActionProposal(
        action_id="low-val",
        question_id="q2",
        kind="run_challenger_model",
        read_only_interface="challenger_ro",
        estimated_money_inr=Decimal("100"),
        estimated_wall_seconds=Decimal("10"),
        estimated_attention_minutes=Decimal("5"),
        expected_uncertainty_reduction=Decimal("0.01"),
    )
    rep = allocate_research_budget(
        (low_val,),
        ResearchBudgetLimits(
            max_money_inr=Decimal("500"),
            max_wall_seconds=Decimal("100"),
            max_attention_minutes=Decimal("30"),
            min_value_per_inr=Decimal("0.01"),  # 0.01 / 100 = 0.0001 < 0.01
        ),
        executor_fn=lambda p: RegisteredActionOutcome(
            action_id=p.action_id,
            question_id=p.question_id,
            outcome_registered=True,
            status="completed",
            actual_money_inr=Decimal("0"),
            actual_wall_seconds=Decimal("0"),
            actual_attention_minutes=Decimal("0"),
            realised_uncertainty_reduction=Decimal("0"),
            question_resolved=False,
            claim_supported=False,
        ),
        fixed_baseline_resolved_value=Decimal("0"),
    )
    assert rep.stop_reason == "insufficient_marginal_value"
    assert rep.executed_action_ids == ()

    unreg = RegisteredActionOutcome(
        action_id="low-val",
        question_id="q2",
        outcome_registered=False,
        status="completed",
        actual_money_inr=Decimal("10"),
        actual_wall_seconds=Decimal("1"),
        actual_attention_minutes=Decimal("1"),
        realised_uncertainty_reduction=Decimal("0.5"),
        question_resolved=True,
        claim_supported=True,
    )
    with pytest.raises(ResearchBudgetError, match="unregistered outcome"):
        update_action_yield_from_registered_outcomes((low_val,), (unreg,))


def test_f69_blocks_homoglyph_zero_width_bypass_and_duplicate_outcomes() -> None:
    """Normalises confusables/zero-width chars before blocking forbidden verbs & duplicates."""
    # Cyrillic confusables (U+0440, U+0430, U+043E, U+0435) + zero-width space injected!
    cyrillic_bypass = "broker_\u0440l\u0430ce\u200b_\u043erd\u0435r"
    with pytest.raises(ValidationError, match="non-read-only verb"):
        ResearchActionProposal(
            action_id="bad-homoglyph",
            question_id="q1",
            kind="obtain_missing_fact",
            read_only_interface=cyrillic_bypass,
            estimated_money_inr=Decimal("1"),
            estimated_wall_seconds=Decimal("1"),
            estimated_attention_minutes=Decimal("1"),
            expected_uncertainty_reduction=Decimal("0.5"),
        )

    prop = ResearchActionProposal(
        action_id="ok-act",
        question_id="q1",
        kind="obtain_missing_fact",
        read_only_interface="filings_ro",
        estimated_money_inr=Decimal("10"),
        estimated_wall_seconds=Decimal("5"),
        estimated_attention_minutes=Decimal("1"),
        expected_uncertainty_reduction=Decimal("0.5"),
    )
    out = RegisteredActionOutcome(
        action_id="ok-act",
        question_id="q1",
        outcome_registered=True,
        status="completed",
        actual_money_inr=Decimal("10"),
        actual_wall_seconds=Decimal("5"),
        actual_attention_minutes=Decimal("1"),
        realised_uncertainty_reduction=Decimal("0.5"),
        question_resolved=True,
        claim_supported=True,
    )
    with pytest.raises(ResearchBudgetError, match="duplicate action_id"):
        update_action_yield_from_registered_outcomes((prop,), (out, out))
