"""Tests for division limits, opportunity-first allocator, and Panic Protocol."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sanjaya.decision.divisions_and_panic import (
    AllocationOpportunity,
    DivisionAllocationError,
    PanicCandidate,
    PanicMarketState,
    allocate_evening_capital,
    evaluate_panic_protocol,
)


def test_panic_protocol_stages_daily_cap_and_candidate_filters() -> None:
    cands = (
        PanicCandidate(
            symbol="TCS",
            has_pre_fall_thesis_and_buy_below=True,
            price_at_or_below_buy_below=True,
            idiosyncratic_excess_drop_pct=Decimal("0.04"),
            unreviewed_negative_filing_5d=False,
        ),
        PanicCandidate(
            symbol="DROP_TOO_MUCH",
            has_pre_fall_thesis_and_buy_below=True,
            price_at_or_below_buy_below=True,
            idiosyncratic_excess_drop_pct=Decimal("0.14"),
        ),
        PanicCandidate(
            symbol="FILING_RISK",
            has_pre_fall_thesis_and_buy_below=True,
            price_at_or_below_buy_below=True,
            idiosyncratic_excess_drop_pct=Decimal("0.02"),
            unreviewed_negative_filing_5d=True,
        ),
    )

    stage0 = evaluate_panic_protocol(
        PanicMarketState(
            nifty500_tri_drawdown_pct=Decimal("0.05"),
            total_capital_inr=Decimal("1000000"),
            dry_powder_inr=Decimal("200000"),
        ),
        cands,
    )
    assert stage0.stage == 0
    assert stage0.deployable_inr == Decimal("0.00")
    assert stage0.eligible_symbols == ()

    stage1 = evaluate_panic_protocol(
        PanicMarketState(
            nifty500_tri_drawdown_pct=Decimal("0.12"),
            total_capital_inr=Decimal("1000000"),
            dry_powder_inr=Decimal("200000"),
        ),
        cands,
    )
    assert stage1.stage == 1
    assert stage1.max_dry_powder_deploy_fraction == Decimal("0.25")
    assert stage1.deployable_inr == Decimal("50000.00")
    assert stage1.daily_cap_inr == Decimal("50000.00")
    assert stage1.eligible_symbols == ("TCS",)
    assert "DROP_TOO_MUCH" in stage1.rejected_reasons
    assert "FILING_RISK" in stage1.rejected_reasons

    # Stage 2 via cheapest valuation quintile deploys 60%, capped by 5% daily cap (50,000)
    stage2 = evaluate_panic_protocol(
        PanicMarketState(
            nifty500_tri_drawdown_pct=Decimal("0.15"),
            market_valuation_cheapest_quintile=True,
            total_capital_inr=Decimal("1000000"),
            dry_powder_inr=Decimal("200000"),
        ),
        cands,
    )
    assert stage2.stage == 2
    assert stage2.deployable_inr == Decimal("120000.00")
    assert stage2.daily_cap_inr == Decimal("50000.00")

    stage3 = evaluate_panic_protocol(
        PanicMarketState(
            nifty500_tri_drawdown_pct=Decimal("0.32"),
            total_capital_inr=Decimal("1000000"),
            dry_powder_inr=Decimal("200000"),
            index_parking_inr=Decimal("100000"),
        ),
        cands,
    )
    assert stage3.stage == 3
    assert stage3.index_parking_deployable_inr == Decimal("100000.00")
    assert stage3.deployable_inr == Decimal("300000.00")
    assert stage3.daily_cap_inr == Decimal("50000.00")


def test_opportunity_first_allocator_honours_reserve_floor_and_division_caps() -> None:
    plan = allocate_evening_capital(
        total_capital_inr=Decimal("1000000"),
        available_cash_inr=Decimal("300000"),
        current_division_exposure_inr={
            "compounders": Decimal("650000"),
            "value": Decimal("50000"),
        },
        opportunities=(
            AllocationOpportunity(
                symbol="COMP_A",
                division="compounders",
                expected_after_tax_cagr=Decimal("0.18"),
                certainty_weight=Decimal("0.90"),  # score 0.162000
                requested_inr=Decimal("200000"),  # capped at 15% = 150,000
                odds_eligible=True,
            ),
            AllocationOpportunity(
                symbol="VAL_B",
                division="value",
                expected_after_tax_cagr=Decimal("0.20"),
                certainty_weight=Decimal("0.70"),  # score 0.140000
                requested_inr=Decimal("50000"),  # capped at 2% = 20,000
                odds_eligible=True,
            ),
            AllocationOpportunity(
                symbol="BAD_ODDS",
                division="compounders",
                expected_after_tax_cagr=Decimal("0.25"),
                certainty_weight=Decimal("1.0"),
                requested_inr=Decimal("50000"),
                odds_eligible=False,
            ),
        ),
    )
    # 5% reserve floor = 50,000 -> max deployable from 300,000 cash = 250,000
    assert plan.is_investment_advice is False
    assert plan.reserve_floor_inr == Decimal("50000.00")
    by_sym = {tranche.symbol: tranche for tranche in plan.allocations}
    assert by_sym["COMP_A"].allocated_inr == Decimal("150000.00")
    assert by_sym["COMP_A"].limiting_constraint == "capped_by_division_position_limit"
    assert by_sym["VAL_B"].allocated_inr == Decimal("20000.00")
    assert plan.total_allocated_inr == Decimal("170000.00")
    assert plan.remaining_cash_inr == Decimal("130000.00")
    assert plan.rejected["BAD_ODDS"] == "odds_ineligible"


def test_workout_gate_and_ranges_are_targets_not_obligations() -> None:
    plan = allocate_evening_capital(
        total_capital_inr=Decimal("1000000"),
        available_cash_inr=Decimal("400000"),
        current_division_exposure_inr={},
        opportunities=(
            AllocationOpportunity(
                symbol="RISKY_TENDER",
                division="workouts",
                expected_after_tax_cagr=Decimal("0.22"),
                certainty_weight=Decimal("0.8"),
                requested_inr=Decimal("40000"),
                odds_eligible=True,
                workout_failed_deal_loss_pct=Decimal("0.02"),  # exceeds 1% cap
            ),
            AllocationOpportunity(
                symbol="LOW_CAGR_ARB",
                division="workouts",
                expected_after_tax_cagr=Decimal("0.12"),  # below 15% CAGR
                certainty_weight=Decimal("0.9"),
                requested_inr=Decimal("40000"),
                odds_eligible=True,
                workout_failed_deal_loss_pct=Decimal("0.005"),
            ),
            AllocationOpportunity(
                symbol="CLEAN_BUYBACK",
                division="workouts",
                expected_after_tax_cagr=Decimal("0.18"),
                certainty_weight=Decimal("0.85"),
                requested_inr=Decimal("40000"),
                odds_eligible=True,
                workout_failed_deal_loss_pct=Decimal("0.008"),
            ),
        ),
    )
    assert len(plan.allocations) == 1
    assert plan.allocations[0].symbol == "CLEAN_BUYBACK"
    assert plan.allocations[0].allocated_inr == Decimal("40000.00")
    assert plan.rejected["RISKY_TENDER"] == "workout_failed_deal_loss_above_1pct"
    assert plan.rejected["LOW_CAGR_ARB"] == "workout_cagr_below_15pct"
    # Remaining cash stays safely idle in reserve
    assert plan.remaining_cash_inr == Decimal("360000.00")


def test_allocator_rejects_unknown_divisions_duplicate_symbols_and_floats() -> None:
    with pytest.raises(DivisionAllocationError, match="unknown division"):
        allocate_evening_capital(
            total_capital_inr=Decimal("1000000"),
            available_cash_inr=Decimal("300000"),
            current_division_exposure_inr={"rogue_div": Decimal("1000")},  # type: ignore[dict-item]
            opportunities=(),
        )

    with pytest.raises(DivisionAllocationError, match="duplicate opportunity"):
        allocate_evening_capital(
            total_capital_inr=Decimal("1000000"),
            available_cash_inr=Decimal("300000"),
            current_division_exposure_inr={},
            opportunities=(
                AllocationOpportunity(
                    symbol="TCS",
                    division="compounders",
                    expected_after_tax_cagr=Decimal("0.18"),
                    certainty_weight=Decimal("0.9"),
                    requested_inr=Decimal("20000"),
                    odds_eligible=True,
                ),
                AllocationOpportunity(
                    symbol="TCS",
                    division="value",
                    expected_after_tax_cagr=Decimal("0.19"),
                    certainty_weight=Decimal("0.8"),
                    requested_inr=Decimal("20000"),
                    odds_eligible=True,
                ),
            ),
        )

    with pytest.raises(DivisionAllocationError, match="total_capital_inr"):
        allocate_evening_capital(
            total_capital_inr=1000000.0,  # type: ignore[arg-type]
            available_cash_inr=Decimal("300000"),
            current_division_exposure_inr={},
            opportunities=(),
        )
