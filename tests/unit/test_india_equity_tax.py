"""Unit tests for Indian cash-equity FIFO tax engine and demerger split (16.4)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from sanjaya.tax.india_equity_tax import (
    EquityTaxLot,
    IndiaEquityTaxError,
    IndiaEquityTaxLedger,
    IndiaEquityTaxPolicy,
    apply_demerger_cost_split,
    indian_financial_year,
    is_long_term_holding,
)


def _policy() -> IndiaEquityTaxPolicy:
    return IndiaEquityTaxPolicy(
        policy_version="budget-2026-ita-2025",
        effective_from=date(2025, 4, 1),
        source_ref="finance-act-2026-16.4",
    )


def test_india_equity_tax_fifo_stcg_ltcg_12m_boundary_and_fy_exemption() -> None:
    """Verifies exact >12-month boundary, 20% STCG, 12.5% LTCG, and Rs 1.25L exemption."""
    # Exact 12-month boundary: held <= 12 months is STCG; > 12 months is LTCG!
    assert is_long_term_holding(date(2025, 4, 10), date(2026, 4, 10)) is False
    assert is_long_term_holding(date(2025, 4, 10), date(2026, 4, 11)) is True
    assert indian_financial_year(date(2026, 3, 31)) == "FY2025-26"
    assert indian_financial_year(date(2026, 4, 1)) == "FY2026-27"

    ledger = IndiaEquityTaxLedger(_policy())
    ledger.add_lot(
        EquityTaxLot(
            lot_id="lot-old",
            symbol="INFY",
            acquired_on=date(2025, 4, 5),
            quantity=100,
            total_cost_basis_inr=Decimal("100000"),
        )
    )
    ledger.add_lot(
        EquityTaxLot(
            lot_id="lot-recent",
            symbol="INFY",
            acquired_on=date(2026, 1, 10),
            quantity=50,
            total_cost_basis_inr=Decimal("100000"),
        )
    )

    # Preview FIFO sale of 125 shares @ 3000 on 2026-10-01:
    # - 100 from lot-old (LTCG > 12m): proceeds 300000 - cost 100000 = 200000 LTCG gain
    #   exemption 125000 -> taxable LTCG 75000 -> 12.5% = 9375.00
    # - 25 from lot-recent (STCG <= 12m): proceeds 75000 - cost 50000 = 25000 STCG gain
    #   tax = 20% = 5000.00
    preview = ledger.estimate_pre_sale_tax(
        symbol="INFY",
        quantity=125,
        sale_price_inr=Decimal("3000"),
        sold_on=date(2026, 10, 1),
        thesis_broken=True,
    )
    assert preview.financial_year == "FY2026-27"
    assert preview.ltcg_gain_or_loss_inr == Decimal("200000")
    assert preview.stcg_gain_or_loss_inr == Decimal("25000")
    assert preview.ltcg_exemption_used_inr == Decimal("125000")
    assert preview.remaining_fy_ltcg_exemption_after_inr == Decimal("0")
    assert preview.estimated_ltcg_tax_inr == Decimal("9375.00")
    assert preview.estimated_stcg_tax_inr == Decimal("5000.00")
    assert preview.estimated_total_tax_inr == Decimal("14375.00")
    assert preview.tax_blocks_broken_thesis_exit is False

    # Commit consumes the FIFO lots and exhausts FY2026-27 exemption:
    ledger.commit_sale(
        symbol="INFY",
        quantity=125,
        sale_price_inr=Decimal("3000"),
        sold_on=date(2026, 10, 1),
    )
    assert ledger.remaining_exemption_for_fy("FY2026-27") == Decimal("0")
    assert ledger.lots_for("INFY")[0].quantity == 25


def test_india_equity_tax_exemption_harvest_and_demerger_cost_split() -> None:
    """Evaluates LTCG exemption harvest vs round-trip charges and preserves demerger basis."""
    ledger = IndiaEquityTaxLedger(_policy())
    worth = ledger.evaluate_ltcg_exemption_harvest(
        as_of=date(2026, 3, 20),
        eligible_unrealised_ltcg_inr=Decimal("100000"),
        round_trip_charges_inr=Decimal("2500"),
    )
    # Tax saved = 100000 * 12.5% = 12500 > 2500 charges -> net benefit 10000 -> harvest!
    assert worth.future_tax_saved_inr == Decimal("12500.00")
    assert worth.net_benefit_inr == Decimal("10000.00")
    assert worth.worth_harvesting is True

    not_worth = ledger.evaluate_ltcg_exemption_harvest(
        as_of=date(2026, 3, 20),
        eligible_unrealised_ltcg_inr=Decimal("10000"),
        round_trip_charges_inr=Decimal("1500"),
    )
    assert not_worth.worth_harvesting is False

    # Demerger cost-basis split (70% parent / 30% resulting entity) preserves exact basis & date!
    orig = EquityTaxLot(
        lot_id="rel-lot-1",
        symbol="RELIANCE",
        acquired_on=date(2023, 7, 19),
        quantity=100,
        total_cost_basis_inr=Decimal("240000"),
    )
    split = apply_demerger_cost_split(
        orig,
        parent_cost_ratio=Decimal("0.70"),
        demerged_cost_ratio=Decimal("0.30"),
        demerged_symbol="JIOFIN",
        demerged_quantity=100,
        parent_lot_id="rel-post-1",
        demerged_lot_id="jiofin-1",
    )
    assert split.parent_lot.total_cost_basis_inr == Decimal("168000.00")
    assert split.demerged_lot.total_cost_basis_inr == Decimal("72000.00")
    assert split.demerged_lot.acquired_on == date(2023, 7, 19)
    assert split.total_split_cost_basis_inr == orig.total_cost_basis_inr


def test_tax_ledger_rejects_floats_blank_fy_and_pre_policy_sale() -> None:
    ledger = IndiaEquityTaxLedger(_policy())
    ledger.add_lot(
        EquityTaxLot(
            lot_id="l1",
            symbol="TCS",
            acquired_on=date(2025, 6, 1),
            quantity=10,
            total_cost_basis_inr=Decimal("30000"),
        )
    )
    with pytest.raises(IndiaEquityTaxError, match="non-negative Decimals"):
        ledger.evaluate_ltcg_exemption_harvest(
            as_of=date(2026, 3, 20),
            eligible_unrealised_ltcg_inr=10000.0,  # type: ignore[arg-type]
            round_trip_charges_inr=Decimal("100"),
        )
    with pytest.raises(IndiaEquityTaxError, match="fy must not be empty"):
        ledger.remaining_exemption_for_fy("   ")
    with pytest.raises(IndiaEquityTaxError, match="precedes policy effective_from"):
        ledger.estimate_pre_sale_tax(
            symbol="TCS",
            quantity=1,
            sale_price_inr=Decimal("3500"),
            sold_on=date(2025, 3, 1),
        )
