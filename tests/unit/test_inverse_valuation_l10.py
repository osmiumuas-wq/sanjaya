"""Unit tests for Chapter 34.2 inverse valuation feasible sets & provenance (L10)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from sanjaya.engines.inverse_valuation import (
    InverseValuationConstraints,
    InverseValuationError,
    InverseValuationReport,
    LicensedConsensusRecord,
    MarginGrowthHypothesis,
    SanjayaForecastRecord,
    compute_implied_equity_price,
    solve_inverse_valuation_feasible_set,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def _constraints() -> InverseValuationConstraints:
    return InverseValuationConstraints(
        entity_id="SYNTH-INV-01",
        base_revenue_per_share_inr=Decimal("100"),
        target_market_price_inr=Decimal("220"),
        price_tolerance_inr=Decimal("0.01"),
        horizon_years=1,
        discount_rate=Decimal("0.10"),
        fcf_conversion_of_ebit=Decimal("1.0"),
        terminal_multiple_on_final_fcf=Decimal("10"),
        net_debt_per_share_inr=Decimal("0"),
        basis_ref="l04-enterprise-nominal-inr",
    )


def test_l10_two_distinct_margin_growth_paths_matching_price_are_both_retained() -> None:
    """Two distinct `(margin, growth)` paths matching target price stay feasible with evidence."""
    c = _constraints()
    # Both paths satisfy (1 + growth) * margin = 0.22 -> implied price == 220 exactly!
    high_margin_low_growth = MarginGrowthHypothesis(
        hypothesis_id="path-margin-led",
        operating_margin=Decimal("0.20"),
        annual_revenue_growth=Decimal("0.10"),
        label="Margin expansion to 20% with modest 10% growth",
    )
    low_margin_high_growth = MarginGrowthHypothesis(
        hypothesis_id="path-growth-led",
        operating_margin=Decimal("0.16"),
        annual_revenue_growth=Decimal("0.375"),
        label="Rapid 37.5% volume compounding at 16% margin",
    )
    infeasible_bull = MarginGrowthHypothesis(
        hypothesis_id="path-infeasible-bull",
        operating_margin=Decimal("0.25"),
        annual_revenue_growth=Decimal("0.20"),
        label="Unmatched 300 INR valuation path",
    )
    assert compute_implied_equity_price(c, high_margin_low_growth) == Decimal("220")
    assert compute_implied_equity_price(c, low_margin_high_growth) == Decimal("220")

    # Absent consensus stays strictly 'unknown' while SANJAYA's independent forecast stays distinct.
    sanjaya = SanjayaForecastRecord(
        forecast_id="fc-sanjaya-conservative",
        operating_margin=Decimal("0.17"),
        annual_revenue_growth=Decimal("0.09"),
        evidence_ref="sector-margin-median-fy26",
    )
    rep = solve_inverse_valuation_feasible_set(
        c,
        (high_margin_low_growth, low_margin_high_growth, infeasible_bull),
        licensed_observed_consensus=None,
        sanjaya_independent_forecast=sanjaya,
    )
    assert rep.fit_status == "multiple_feasible_paths"
    assert len(rep.feasible_paths) == 2
    assert {p.hypothesis_id for p in rep.feasible_paths} == {
        "path-margin-led",
        "path-growth-led",
    }
    assert rep.multiple_explanations_exist is True
    assert rep.unique_market_belief_claimed is False
    assert rep.inverse_fit_proves_forecasting_skill is False
    assert len(rep.separating_evidence_needed) >= 2
    assert rep.consensus_status == "unknown"
    assert rep.licensed_observed_consensus is None
    assert rep.sanjaya_independent_forecast == sanjaya


def test_l10_distinguishes_licensed_consensus_from_implied_and_blocks_fake_skill_claim() -> None:
    """Separates licensed consensus from implied assumptions and forbids uniqueness/skill claims."""
    c = _constraints()
    path = MarginGrowthHypothesis(
        hypothesis_id="path-margin-led",
        operating_margin=Decimal("0.20"),
        annual_revenue_growth=Decimal("0.10"),
        label="20% margin / 10% growth",
    )
    consensus = LicensedConsensusRecord(
        source_licence_id="licensed-consensus-feed-01",
        provider_name="Verified Domestic Estimates",
        as_of=T0,
        consensus_operating_margin=Decimal("0.18"),
        consensus_revenue_growth=Decimal("0.12"),
        analyst_count=14,
    )
    sanjaya = SanjayaForecastRecord(
        forecast_id="fc-sanjaya",
        operating_margin=Decimal("0.15"),
        annual_revenue_growth=Decimal("0.08"),
        evidence_ref="audited-5y-roce-history",
    )
    rep = solve_inverse_valuation_feasible_set(
        c,
        (path,),
        licensed_observed_consensus=consensus,
        sanjaya_independent_forecast=sanjaya,
    )
    assert rep.consensus_status == "observed_licensed"
    assert rep.licensed_observed_consensus is not None
    assert rep.licensed_observed_consensus.consensus_operating_margin == Decimal("0.18")
    assert rep.mechanically_implied_summary == (
        ("path-margin-led", Decimal("0.20"), Decimal("0.10")),
    )
    assert rep.sanjaya_independent_forecast is not None
    assert rep.sanjaya_independent_forecast.operating_margin == Decimal("0.15")
    assert rep.fit_status == "single_constrained_match_not_unique_belief"

    with pytest.raises(InverseValuationError, match="forecasting skill"):
        InverseValuationReport(
            entity_id="SYNTH",
            target_market_price_inr=Decimal("220"),
            fit_status="single_constrained_match_not_unique_belief",
            feasible_paths=(),
            candidate_evaluations=(),
            multiple_explanations_exist=False,
            unique_market_belief_claimed=False,
            separating_evidence_needed=(),
            consensus_status="unknown",
            licensed_observed_consensus=None,
            mechanically_implied_summary=(),
            sanjaya_independent_forecast=None,
            inverse_fit_proves_forecasting_skill=True,
            provenance_notes=("bad",),
        )
