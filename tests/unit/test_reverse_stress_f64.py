"""Unit tests for Chapter 31.3 reverse stress search (F64)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest

from sanjaya.backtest.reverse_stress import (
    ReverseStressContract,
    ScenarioEvidence,
    ShockFactorBound,
    SignedLimitRule,
    run_reverse_stress_search,
)


def test_f64_recovers_exact_two_factor_failure_threshold_independently() -> None:
    """Recovers analytical minimum-L2 breach for 0.6*demand_drop + 0.8*margin_drop >= 0.25."""
    # Analytical solution for min ||(x, y)||_2 s.t. 0.6*x + 0.8*y >= 0.25:
    # ||(0.6, 0.8)||_2 = 1.0 -> min distance = 0.25 at x* = 0.15, y* = 0.20!
    contract = ReverseStressContract(
        search_id="rev-stress-2f",
        distance_metric="weighted_l2",
        factor_bounds=(
            ShockFactorBound(
                factor_name="demand_drop",
                category="demand",
                baseline=Decimal("0"),
                min_value=Decimal("0"),
                max_value=Decimal("0.60"),
                scale=Decimal("1"),
            ),
            ShockFactorBound(
                factor_name="margin_drop",
                category="margin",
                baseline=Decimal("0"),
                min_value=Decimal("0"),
                max_value=Decimal("0.60"),
                scale=Decimal("1"),
            ),
        ),
        limits=(
            SignedLimitRule(
                limit_id="permanent-loss-25pct",
                metric_name="portfolio_permanent_loss",
                breach_direction="above_ceiling",
                threshold=Decimal("0.25"),
                signed_mandate_ref="mandate-v1-sec-4.1",
            ),
        ),
        scenario_constraints=("demand_drop in [0, 0.60]", "margin_drop in [0, 0.60]"),
        assumptions=("Linear two-factor permanent-loss approximation over 3-year stress horizon",),
        tolerance=Decimal("0.002"),
        grid_points_per_factor=25,
    )

    def _portfolio_loss(pt: Mapping[str, Decimal]) -> Mapping[str, Decimal]:
        loss = Decimal("0.6") * pt["demand_drop"] + Decimal("0.8") * pt["margin_drop"]
        return {"portfolio_permanent_loss": loss}

    evidence = ScenarioEvidence(
        plausibility_tier="structurally_plausible",
        plausibility_evidence="Comparable to 2008-09 Indian industrial contraction cycle",
        event_probability=None,
        probability_evidence="unestimated: joint tail probability not calibrated",
    )

    report = run_reverse_stress_search(contract, _portfolio_loss, scenario_evidence=evidence)
    assert report.status == "breach_found"
    assert report.binding_limit_id == "permanent-loss-25pct"
    assert report.min_distance is not None
    assert report.breaching_point is not None
    assert abs(report.min_distance - Decimal("0.25")) <= contract.tolerance
    assert abs(report.breaching_point["demand_drop"] - Decimal("0.15")) <= Decimal("0.01")
    assert abs(report.breaching_point["margin_drop"] - Decimal("0.20")) <= Decimal("0.01")
    # Scenario plausibility and event probability stay strictly separated.
    assert report.scenario_evidence.plausibility_tier == "structurally_plausible"
    assert report.scenario_evidence.event_probability is None

    # Breaching point mapping is immutable.
    with pytest.raises(TypeError):
        report.breaching_point["demand_drop"] = Decimal("0")  # type: ignore[index]


def test_f64_evaluator_failure_produces_inconclusive_result() -> None:
    """Any evaluator failure during search yields an explicit inconclusive status."""
    contract = ReverseStressContract(
        search_id="rev-stress-fail",
        distance_metric="weighted_l2",
        factor_bounds=(
            ShockFactorBound(
                factor_name="funding_spread_bps",
                category="funding_availability",
                baseline=Decimal("0"),
                min_value=Decimal("0"),
                max_value=Decimal("500"),
                scale=Decimal("100"),
            ),
        ),
        limits=(
            SignedLimitRule(
                limit_id="dscr-floor",
                metric_name="dscr",
                breach_direction="below_floor",
                threshold=Decimal("1.0"),
                signed_mandate_ref="mandate-v1",
            ),
        ),
        scenario_constraints=("funding_spread_bps in [0, 500]",),
        assumptions=("Debt-service coverage stress model",),
    )

    def _broken_eval(_pt: Mapping[str, Decimal]) -> Mapping[str, Decimal]:
        raise RuntimeError("solver diverged")

    evidence = ScenarioEvidence(
        plausibility_tier="unassessed",
        plausibility_evidence="Search aborted before evaluation",
        event_probability=None,
        probability_evidence="unestimated",
    )
    rep = run_reverse_stress_search(contract, _broken_eval, scenario_evidence=evidence)
    assert rep.status == "inconclusive"
    assert rep.binding_limit_id is None
    assert rep.breaching_point is None
    assert "solver diverged" in rep.detail
