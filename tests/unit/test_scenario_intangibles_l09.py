"""Unit tests for Chapter 34.2 statutory vs intangible and liquidation scenarios (L09)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sanjaya.engines.scenario_intangibles import (
    ScenarioIntangibleError,
    StatutoryAccountsInput,
    evaluate_scenario_intangibles,
    select_exclusive_valuation_scenario,
)


def test_l09_capitalising_expensed_research_12_keeps_cash_and_filed_facts_fixed() -> None:
    """Capitalising 12 research spend changes only a labelled scenario under ADR-046."""
    rep = evaluate_scenario_intangibles(
        StatutoryAccountsInput(
            entity_id="SYNTH-RD-01",
            period="FY2026",
            reported_ebit_inr_cr=Decimal("100"),
            reported_net_income_inr_cr=Decimal("72"),
            reported_operating_cash_flow_inr_cr=Decimal("88"),
            reported_ending_cash_inr_cr=Decimal("45"),
            reported_equity_book_value_inr_cr=Decimal("320"),
            reported_going_concern_value_inr_cr=Decimal("1000"),
            liquidation_recovery_value_inr_cr=Decimal("260"),
            valuation_multiple_on_ebit=Decimal("10"),
            research_spend_disclosed=True,
            expensed_research_spend_inr_cr=Decimal("12"),
            useful_life_years=3,
            assumption_source_ref="ar-fy26-note-28-rnd",
        )
    )
    # Statutory figures and cash remain strictly untouched!
    assert rep.statutory_filed_figures["reported_ebit_inr_cr"] == Decimal("100")
    assert rep.statutory_filed_figures["reported_operating_cash_flow_inr_cr"] == Decimal("88")
    assert rep.statutory_filed_figures["reported_ending_cash_inr_cr"] == Decimal("45")
    assert rep.statutory_cash_and_filings_unchanged is True

    # Labelled analytical scenario reflects 12 capitalised over 3y (amort=4 -> EBIT +8 -> 108)
    scen = rep.intangible_scenario
    assert scen.status == "available"
    assert scen.scenario_label == "analytical_intangible_capitalisation"
    assert scen.expensed_research_spend_inr_cr == Decimal("12")
    assert scen.capitalisation_amortisation_inr_cr == Decimal("4")
    assert scen.analytical_intangible_asset_inr_cr == Decimal("8")
    assert scen.adjusted_ebit_inr_cr == Decimal("108")
    assert scen.adjusted_operating_cash_flow_inr_cr == Decimal("88")
    assert scen.adjusted_ending_cash_inr_cr == Decimal("45")
    assert scen.analytical_intangible_is_saleable_asset is False

    # ADR-046 conservative rule: higher adjusted scenario (1080) CANNOT raise valuation!
    assert scen.adjusted_going_concern_value_inr_cr == Decimal("1080")
    assert rep.exclusive_scenarios.conservative_going_concern_basis_inr_cr == Decimal("1000")
    assert rep.valuation_raised_by_intangible_adjustment is False

    # When analytical adjustment lowers value below reported, ADR-046 adopts the lower basis!
    lower_rep = evaluate_scenario_intangibles(
        StatutoryAccountsInput(
            entity_id="SYNTH-RD-02",
            period="FY2026",
            reported_ebit_inr_cr=Decimal("100"),
            reported_net_income_inr_cr=Decimal("72"),
            reported_operating_cash_flow_inr_cr=Decimal("88"),
            reported_ending_cash_inr_cr=Decimal("45"),
            reported_equity_book_value_inr_cr=Decimal("320"),
            reported_going_concern_value_inr_cr=Decimal("1000"),
            liquidation_recovery_value_inr_cr=Decimal("260"),
            research_spend_disclosed=True,
            expensed_research_spend_inr_cr=Decimal("12"),
            useful_life_years=3,
            prior_research_amortisation_inr_cr=Decimal("18"),
            assumption_source_ref="ar-fy26-note-28-rnd",
        )
    )
    assert lower_rep.exclusive_scenarios.conservative_going_concern_basis_inr_cr == Decimal("940")


def test_l09_undisclosed_research_is_unavailable_and_liquidation_is_never_additive() -> None:
    """Undisclosed R&D returns unavailable; going-concern & liquidation cannot be added."""
    rep = evaluate_scenario_intangibles(
        StatutoryAccountsInput(
            entity_id="SYNTH-NODISC-01",
            period="FY2026",
            reported_ebit_inr_cr=Decimal("50"),
            reported_net_income_inr_cr=Decimal("36"),
            reported_operating_cash_flow_inr_cr=Decimal("44"),
            reported_ending_cash_inr_cr=Decimal("20"),
            reported_equity_book_value_inr_cr=Decimal("180"),
            reported_going_concern_value_inr_cr=Decimal("500"),
            liquidation_recovery_value_inr_cr=Decimal("140"),
            research_spend_disclosed=False,
        )
    )
    assert rep.intangible_scenario.status == "unavailable"
    assert rep.intangible_scenario.adjusted_ebit_inr_cr is None
    assert rep.exclusive_scenarios.analytical_intangible_is_saleable_asset is False

    # Alternative scenarios can be inspected individually, NEVER added together!
    assert select_exclusive_valuation_scenario(rep, mode="going_concern") == Decimal("500")
    assert select_exclusive_valuation_scenario(rep, mode="liquidation_recovery") == Decimal("140")
    with pytest.raises(ScenarioIntangibleError, match="mutually exclusive"):
        select_exclusive_valuation_scenario(
            rep, mode="going_concern", attempt_additive_proceeds=True
        )
