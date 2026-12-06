"""Unit tests for Chapter 34.3 comparable net outcomes and Carino attribution (L16)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.backtest.net_outcomes import (
    NetOutcomePeriod,
    evaluate_comparable_net_outcomes,
)


def test_l16_toy_fee_100_to_110_minus_1_equals_109_and_identical_twin_zero_active() -> None:
    """Capital 100 growing to 110 minus fee 1 yields 109; zero-cost twin has 0 active."""
    toy_fee = NetOutcomePeriod(
        period_id="p-toy",
        valuation_date=date(2026, 3, 31),
        benchmark_valuation_date=date(2026, 3, 31),
        currency="INR",
        benchmark_currency="INR",
        portfolio_start_capital=Decimal("100"),
        portfolio_gross_end_capital=Decimal("110"),
        portfolio_external_flow=Decimal("0"),
        fees_and_costs=Decimal("1"),
        taxes=Decimal("0"),
        benchmark_start_capital=Decimal("100"),
        benchmark_gross_end_capital=Decimal("110"),
        benchmark_external_flow=Decimal("0"),
        inflation_rate=Decimal("0.04"),
        inflation_series_licensed_verified=True,
        inflation_source_ref="cpi-mospi-2026",
        tax_policy_dated_verified=True,
        tax_policy_ref="finance-act-2026",
    )
    rep_fee = evaluate_comparable_net_outcomes((toy_fee,))
    bd = rep_fee.period_breakdowns[0]
    assert bd.net_end_capital == Decimal("109")
    assert bd.gross_return == Decimal("0.10")
    assert bd.cost_drag == Decimal("0.01")
    assert bd.net_return == Decimal("0.09")
    assert bd.active_return == Decimal("-0.01")
    assert bd.real_net_return == (Decimal("1.09") / Decimal("1.04")) - Decimal("1")

    # Portfolio identical to its benchmark with zero costs and zero taxes yields active_return == 0!
    twin_zero = toy_fee.model_copy(update={"fees_and_costs": Decimal("0")})
    rep_twin = evaluate_comparable_net_outcomes((twin_zero,))
    assert rep_twin.cumulative_active_return == Decimal("0")
    assert rep_twin.attribution_reconciled is True


def test_l16_multi_period_carino_reconciliation_twin_guards_and_impairment_separation() -> None:
    """Reconciles multi-period Carino linking, separates lag vs impairment, blocks mismatches."""
    p1 = NetOutcomePeriod(
        period_id="yr-1",
        valuation_date=date(2025, 3, 31),
        benchmark_valuation_date=date(2025, 3, 31),
        currency="INR",
        benchmark_currency="INR",
        portfolio_start_capital=Decimal("100"),
        portfolio_gross_end_capital=Decimal("118"),
        portfolio_external_flow=Decimal("0"),
        fees_and_costs=Decimal("1.5"),
        taxes=Decimal("1.5"),
        benchmark_start_capital=Decimal("100"),
        benchmark_gross_end_capital=Decimal("110"),
        benchmark_external_flow=Decimal("0"),
        inflation_rate=Decimal("0.05"),
        inflation_series_licensed_verified=True,
        inflation_source_ref="cpi-2025",
        tax_policy_dated_verified=True,
        tax_policy_ref="ltcg-2025",
    )
    p2 = NetOutcomePeriod(
        period_id="yr-2",
        valuation_date=date(2026, 3, 31),
        benchmark_valuation_date=date(2026, 3, 31),
        currency="INR",
        benchmark_currency="INR",
        portfolio_start_capital=Decimal("115"),
        portfolio_gross_end_capital=Decimal("124.20"),
        portfolio_external_flow=Decimal("0"),
        fees_and_costs=Decimal("1.15"),
        taxes=Decimal("2.30"),
        benchmark_start_capital=Decimal("110"),
        benchmark_gross_end_capital=Decimal("126.50"),
        benchmark_external_flow=Decimal("0"),
        inflation_rate=Decimal("0.04"),
        inflation_series_licensed_verified=True,
        inflation_source_ref="cpi-2026",
        tax_policy_dated_verified=True,
        tax_policy_ref="ltcg-2026",
    )
    rep = evaluate_comparable_net_outcomes(
        (p1, p2),
        benchmark_lag_labelled=True,
        business_impairment_labelled=False,
        formal_demotion_triggered=True,
    )
    assert rep.attribution_reconciled is True
    assert rep.reconciliation_residual < Decimal("1e-20")
    assert rep.benchmark_lag_labelled is True
    assert rep.business_impairment_labelled is False
    assert rep.formal_demotion_triggered is True
    assert rep.formal_demotion_rules_binding is True

    # Mismatched twin flows or unverified inflation policy fail closed immediately.
    with pytest.raises(ValidationError, match="external_flow"):
        NetOutcomePeriod.model_validate(
            {**p1.model_dump(), "benchmark_external_flow": Decimal("10")}
        )
    with pytest.raises(ValidationError, match="licensed and verified"):
        NetOutcomePeriod.model_validate(
            {**p1.model_dump(), "inflation_series_licensed_verified": False}
        )
