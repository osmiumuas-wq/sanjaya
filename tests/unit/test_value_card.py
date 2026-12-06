"""Tests for the deterministic Buffett Owner-Value Card (ADR-046 + E12)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from sanjaya.engines.accounting import AccountingScopeMeta, compute_owner_earnings
from sanjaya.engines.scenario_intangibles import (
    StatutoryAccountsInput,
    evaluate_scenario_intangibles,
)
from sanjaya.value.value_card import ValueCardError, ValueCardInput, build_value_card


def _scope(sector: str = "industrial", issuer_id: str = "HINDUNILVR") -> AccountingScopeMeta:
    return AccountingScopeMeta(
        issuer_id=issuer_id,
        basis="consolidated",
        sector=sector,  # type: ignore[arg-type]
        currency="INR",
        unit_scale="inr",
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
        known_at=datetime(2026, 5, 10, 12, 0, tzinfo=UTC),
        source_vintage="bse:123456",
        framework="IND_AS",
    )


def test_value_card_computes_buy_below_and_never_lifts_with_intangibles() -> None:
    oe = compute_owner_earnings(
        _scope("industrial"),
        reported_earnings=Decimal("1000000000"),
        eligible_noncash_addbacks=Decimal("200000000"),
        maintenance_capex_low=Decimal("150000000"),
        maintenance_capex_high=Decimal("250000000"),
        required_working_capital_change=Decimal("50000000"),
    )
    # oe_low = 900M, oe_high = 1000M; multiples 12x..15x -> raw equity [10800M, 15000M]
    # diluted_shares = 10M -> raw per-share [1080.00, 1500.00]
    statutory = StatutoryAccountsInput(
        entity_id="HINDUNILVR",
        period="FY2025-26",
        reported_ebit_inr_cr=Decimal("1200"),
        reported_net_income_inr_cr=Decimal("900"),
        reported_operating_cash_flow_inr_cr=Decimal("1050"),
        reported_ending_cash_inr_cr=Decimal("400"),
        reported_equity_book_value_inr_cr=Decimal("5000"),
        reported_going_concern_value_inr_cr=Decimal("1400"),  # 14,000M INR
        liquidation_recovery_value_inr_cr=Decimal("3500"),
        research_spend_disclosed=True,
        expensed_research_spend_inr_cr=Decimal("200"),
        useful_life_years=4,
        valuation_multiple_on_ebit=Decimal("10"),
        assumption_source_ref="annual_report_note_24",
    )
    scenario_higher = evaluate_scenario_intangibles(
        statutory,
        adjusted_valuation_inr_cr=Decimal("1750"),  # analytical uplift ignored by ADR-046
    )
    scenario_no_intangible = evaluate_scenario_intangibles(
        statutory.model_copy(
            update={
                "research_spend_disclosed": False,
                "expensed_research_spend_inr_cr": None,
                "useful_life_years": None,
                "assumption_source_ref": None,
            }
        )
    )

    base_input = ValueCardInput(
        symbol="HINDUNILVR",
        as_of=date(2026, 5, 15),
        sector="industrial",
        diluted_shares=Decimal("10000000"),
        current_price_inr=Decimal("800.00"),
        multiple_low=Decimal("12"),
        multiple_high=Decimal("15"),
        required_margin_of_safety=Decimal("0.25"),
    )
    card_higher = build_value_card(
        base_input,
        owner_earnings=oe,
        scenario_report=scenario_higher,
    )
    card_baseline = build_value_card(
        base_input,
        owner_earnings=oe,
        scenario_report=scenario_no_intangible,
    )

    assert card_higher.status == "computed"
    assert card_higher.is_investment_advice is False
    assert card_higher.valuation_raised_by_intangible_adjustment is False
    assert card_higher.intrinsic_value_low_per_share_inr == Decimal("1080.00")
    assert card_higher.intrinsic_value_high_per_share_inr == Decimal("1400.00")
    assert card_higher.intrinsic_value_mid_per_share_inr == Decimal("1240.00")
    # buy_below = 1080.00 * (1 - 0.25) = 810.00; current_price 800 <= 810
    assert card_higher.buy_below_price_inr == Decimal("810.00")
    assert card_higher.price_at_or_below_buy_below is True
    # Identical valuation bounds despite upward intangible scenario
    assert (
        card_higher.intrinsic_value_low_per_share_inr
        == card_baseline.intrinsic_value_low_per_share_inr
    )
    assert (
        card_higher.intrinsic_value_high_per_share_inr
        == card_baseline.intrinsic_value_high_per_share_inr
    )
    assert card_higher.buy_below_price_inr == card_baseline.buy_below_price_inr

    # Downward intangible adjustment strictly lowers the conservative cap & buy-below
    scenario_lower = evaluate_scenario_intangibles(
        statutory,
        adjusted_valuation_inr_cr=Decimal("900"),  # 9,000M < 10,800M raw low
    )
    card_haircut = build_value_card(
        base_input,
        owner_earnings=oe,
        scenario_report=scenario_lower,
    )
    assert card_haircut.intrinsic_value_low_per_share_inr == Decimal("900.00")
    assert card_haircut.intrinsic_value_high_per_share_inr == Decimal("900.00")
    assert card_haircut.buy_below_price_inr == Decimal("675.00")
    assert card_haircut.price_at_or_below_buy_below is False


def test_value_card_handles_insufficient_evidence_and_inapplicable_sectors() -> None:
    missing_oe = compute_owner_earnings(
        _scope("industrial", issuer_id="TATASTEEL"),
        reported_earnings=Decimal("500000000"),
        eligible_noncash_addbacks=Decimal("0"),
        maintenance_capex_low=None,
        maintenance_capex_high=None,
        required_working_capital_change=Decimal("0"),
    )
    base_input = ValueCardInput(
        symbol="TATASTEEL",
        as_of=date(2026, 5, 15),
        sector="industrial",
        diluted_shares=Decimal("10000000"),
        current_price_inr=Decimal("150.00"),
        multiple_low=Decimal("8"),
        multiple_high=Decimal("12"),
        required_margin_of_safety=Decimal("0.30"),
        adr046_reported_value_inr=Decimal("2000000000"),
    )
    card_missing = build_value_card(base_input, owner_earnings=missing_oe)
    assert card_missing.status == "insufficient_evidence"
    assert card_missing.buy_below_price_inr is None
    assert card_missing.price_at_or_below_buy_below is False

    # Missing ADR-046 reported value also yields insufficient_evidence
    no_adr046 = build_value_card(
        ValueCardInput(
            symbol="TATASTEEL",
            as_of=date(2026, 5, 15),
            sector="industrial",
            diluted_shares=Decimal("10000000"),
            current_price_inr=Decimal("150.00"),
            multiple_low=Decimal("8"),
            multiple_high=Decimal("12"),
            required_margin_of_safety=Decimal("0.30"),
            owner_earnings_low_inr=Decimal("100000000"),
            owner_earnings_high_inr=Decimal("120000000"),
        )
    )
    assert no_adr046.status == "insufficient_evidence"
    assert no_adr046.buy_below_price_inr is None

    # Financials are inapplicable for industrial owner-earnings multiples
    bank_card = build_value_card(
        ValueCardInput(
            symbol="HDFCBANK",
            as_of=date(2026, 5, 15),
            sector="bank",
            diluted_shares=Decimal("10000000"),
            current_price_inr=Decimal("1600.00"),
            multiple_low=Decimal("10"),
            multiple_high=Decimal("14"),
            required_margin_of_safety=Decimal("0.25"),
            adr046_reported_value_inr=Decimal("15000000000"),
        )
    )
    assert bank_card.status == "inapplicable"
    assert bank_card.buy_below_price_inr is None
    assert bank_card.price_at_or_below_buy_below is False

    # Conflicting inputs raise ValueCardError rather than silently overriding
    with pytest.raises(ValueCardError):
        build_value_card(
            ValueCardInput(
                symbol="TATASTEEL",
                as_of=date(2026, 5, 15),
                sector="industrial",
                diluted_shares=Decimal("10000000"),
                current_price_inr=Decimal("150.00"),
                multiple_low=Decimal("8"),
                multiple_high=Decimal("12"),
                required_margin_of_safety=Decimal("0.30"),
                owner_earnings_low_inr=Decimal("100000000"),
                owner_earnings_high_inr=Decimal("120000000"),
                adr046_reported_value_inr=Decimal("2000000000"),
            ),
            owner_earnings=missing_oe,
        )


def test_value_card_rejects_entity_mismatch_on_owner_earnings_or_scenario() -> None:
    oe_hul = compute_owner_earnings(
        _scope("industrial", issuer_id="HINDUNILVR"),
        reported_earnings=Decimal("500000000"),
        eligible_noncash_addbacks=Decimal("0"),
        maintenance_capex_low=Decimal("50000000"),
        maintenance_capex_high=Decimal("60000000"),
        required_working_capital_change=Decimal("0"),
    )
    infy_input = ValueCardInput(
        symbol="INFY",
        as_of=date(2026, 5, 15),
        sector="industrial",
        diluted_shares=Decimal("10000000"),
        current_price_inr=Decimal("1500.00"),
        multiple_low=Decimal("10"),
        multiple_high=Decimal("12"),
        required_margin_of_safety=Decimal("0.25"),
        adr046_reported_value_inr=Decimal("5000000000"),
    )
    with pytest.raises(ValueCardError, match="entity mismatch"):
        build_value_card(infy_input, owner_earnings=oe_hul)

    scen_hul = evaluate_scenario_intangibles(
        StatutoryAccountsInput(
            entity_id="HINDUNILVR",
            period="FY2025-26",
            reported_ebit_inr_cr=Decimal("1000"),
            reported_net_income_inr_cr=Decimal("800"),
            reported_operating_cash_flow_inr_cr=Decimal("900"),
            reported_ending_cash_inr_cr=Decimal("300"),
            reported_equity_book_value_inr_cr=Decimal("4000"),
            reported_going_concern_value_inr_cr=Decimal("1200"),
            liquidation_recovery_value_inr_cr=Decimal("2500"),
            research_spend_disclosed=False,
        )
    )
    infy_no_adr = ValueCardInput(
        symbol="INFY",
        as_of=date(2026, 5, 15),
        sector="industrial",
        diluted_shares=Decimal("10000000"),
        current_price_inr=Decimal("1500.00"),
        multiple_low=Decimal("10"),
        multiple_high=Decimal("12"),
        required_margin_of_safety=Decimal("0.25"),
        owner_earnings_low_inr=Decimal("400000000"),
        owner_earnings_high_inr=Decimal("450000000"),
    )
    with pytest.raises(ValueCardError, match="entity mismatch"):
        build_value_card(infy_no_adr, scenario_report=scen_hul)
