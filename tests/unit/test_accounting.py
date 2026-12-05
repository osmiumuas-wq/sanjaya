"""Issuer accounting reconciliation, owner earnings and L05 tests (M86, L02, L05)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.engines.accounting import (
    AccountingError,
    AccountingScopeMeta,
    check_earnings_vs_per_share_dilution,
    compute_owner_earnings,
    detect_cash_reclassification,
    reconcile_cash_bridge,
    reconcile_debt_bridge,
    reconcile_equity_bridge,
    reconcile_ppe_bridge,
    reconcile_retained_earnings_bridge,
)
from sanjaya.ingest.exchange.eod import IST


def _meta(**overrides: object) -> AccountingScopeMeta:
    values: dict[str, object] = {
        "issuer_id": "INE002A01018",
        "basis": "consolidated",
        "currency": "INR",
        "unit_scale": "crore",
        "period_start": date(2025, 4, 1),
        "period_end": date(2026, 3, 31),
        "known_at": datetime(2026, 5, 2, 10, 0, tzinfo=IST),
        "source_vintage": "annual-report-2026-v1",
        "framework": "Ind AS",
        "sector": "industrial",
        "rounding_tolerance": Decimal("0.01"),
    }
    values.update(overrides)
    return AccountingScopeMeta(**values)  # type: ignore[arg-type]


def test_scope_keeps_the_dissemination_time() -> None:
    scope = _meta()
    assert scope.known_at == datetime(2026, 5, 2, 10, 0, tzinfo=IST)


def test_scope_rejects_a_dissemination_time_before_period_end() -> None:
    with pytest.raises(ValidationError):
        _meta(known_at=datetime(2026, 3, 30, 10, 0, tzinfo=IST))


def test_scope_rejects_negative_or_nonfinite_rounding() -> None:
    with pytest.raises(ValidationError):
        _meta(rounding_tolerance=Decimal("-1"))
    with pytest.raises(ValidationError):
        _meta(rounding_tolerance=Decimal("NaN"))


def test_cash_bridge_reconciles_the_exchange_effect() -> None:
    scope = _meta()
    result = reconcile_cash_bridge(
        scope,
        opening_cash=Decimal("100"),
        operating_cash=Decimal("30"),
        investing_cash=Decimal("-18"),
        financing_cash=Decimal("-5"),
        fx_effect=Decimal("2"),
        closing_cash=Decimal("109"),
    )
    assert result.status == "reconciled"
    assert result.expected_closing == Decimal("109")
    assert result.residual == Decimal("0")
    assert dict(result.terms)["fx_effect"] == Decimal("2")
    assert result.scope is scope


def test_cash_bridge_exposes_an_omitted_exchange_effect_as_a_residual() -> None:
    result = reconcile_cash_bridge(
        _meta(),
        opening_cash=Decimal("100"),
        operating_cash=Decimal("30"),
        investing_cash=Decimal("-18"),
        financing_cash=Decimal("-5"),
        fx_effect=Decimal("0"),
        closing_cash=Decimal("109"),
    )
    assert result.status == "unexplained_residual"
    assert result.residual == Decimal("2")
    assert "2" in result.detail


def test_cash_bridge_missing_term_is_insufficient_evidence() -> None:
    result = reconcile_cash_bridge(
        _meta(),
        opening_cash=Decimal("100"),
        operating_cash=Decimal("30"),
        investing_cash=Decimal("-18"),
        financing_cash=Decimal("-5"),
        fx_effect=None,
        closing_cash=Decimal("109"),
    )
    assert result.status == "insufficient_evidence"
    assert result.missing_fields == ("fx_effect",)
    assert result.expected_closing is None
    assert result.residual is None


def test_cash_bridge_rejects_nonfinite_terms() -> None:
    with pytest.raises(AccountingError):
        reconcile_cash_bridge(
            _meta(),
            opening_cash=Decimal("100"),
            operating_cash=Decimal("Infinity"),
            investing_cash=Decimal("-18"),
            financing_cash=Decimal("-5"),
            fx_effect=Decimal("2"),
            closing_cash=Decimal("109"),
        )


def test_equity_bridge_reconciles_distributions() -> None:
    result = reconcile_equity_bridge(
        _meta(),
        opening_equity=Decimal("100"),
        earnings=Decimal("12"),
        distributions=Decimal("4"),
        closing_equity=Decimal("108"),
    )
    assert result.status == "reconciled"
    assert result.expected_closing == Decimal("108")


def test_equity_bridge_missing_closing_is_insufficient() -> None:
    result = reconcile_equity_bridge(
        _meta(),
        opening_equity=Decimal("100"),
        earnings=Decimal("12"),
        distributions=Decimal("4"),
    )
    assert result.status == "insufficient_evidence"
    assert result.missing_fields == ("closing",)


def test_debt_bridge_is_inapplicable_for_banks_and_insurers() -> None:
    for sector in ("bank", "insurer"):
        result = reconcile_debt_bridge(
            _meta(sector=sector),
            opening_debt=Decimal("50"),
            borrowings=Decimal("10"),
            repayments=Decimal("5"),
            closing_debt=Decimal("55"),
        )
        assert result.status == "inapplicable"
        assert result.expected_closing is None


def test_inapplicable_bridge_still_rejects_nonfinite_terms() -> None:
    with pytest.raises(AccountingError, match="opening_debt must be finite"):
        reconcile_debt_bridge(
            _meta(sector="bank"),
            opening_debt=Decimal("NaN"),
            borrowings=Decimal("10"),
            repayments=Decimal("5"),
            closing_debt=Decimal("55"),
        )


def test_debt_bridge_rolls_forward_for_an_nbfc() -> None:
    result = reconcile_debt_bridge(
        _meta(sector="nbfc"),
        opening_debt=Decimal("50"),
        borrowings=Decimal("10"),
        repayments=Decimal("5"),
        fx_and_other=Decimal("2"),
        closing_debt=Decimal("57"),
    )
    assert result.status == "reconciled"
    assert result.expected_closing == Decimal("57")


def test_owner_earnings_returns_the_documented_interval() -> None:
    scope = _meta()
    estimate = compute_owner_earnings(
        scope,
        reported_earnings=Decimal("100"),
        eligible_noncash_addbacks=Decimal("20"),
        maintenance_capex_low=Decimal("25"),
        maintenance_capex_high=Decimal("40"),
        required_working_capital_change=Decimal("5"),
    )
    assert estimate.status == "estimated"
    assert estimate.owner_earnings_low == Decimal("75")
    assert estimate.owner_earnings_high == Decimal("90")
    assert estimate.statutory_accounts_unchanged is True
    assert estimate.scope is scope


def test_owner_earnings_does_not_substitute_depreciation() -> None:
    estimate = compute_owner_earnings(
        _meta(),
        reported_earnings=Decimal("100"),
        eligible_noncash_addbacks=Decimal("20"),
        maintenance_capex_low=None,
        maintenance_capex_high=None,
        required_working_capital_change=Decimal("5"),
    )
    assert estimate.status == "insufficient_evidence"
    assert estimate.owner_earnings_low is None
    assert "depreciation" in estimate.detail


def test_owner_earnings_is_inapplicable_for_all_lenders() -> None:
    for sector in ("bank", "nbfc", "insurer"):
        estimate = compute_owner_earnings(
            _meta(sector=sector),
            reported_earnings=Decimal("100"),
            eligible_noncash_addbacks=Decimal("20"),
            maintenance_capex_low=Decimal("25"),
            maintenance_capex_high=Decimal("40"),
            required_working_capital_change=Decimal("5"),
        )
        assert estimate.status == "inapplicable"


def test_owner_earnings_rejects_an_invalid_capex_interval() -> None:
    with pytest.raises(AccountingError):
        compute_owner_earnings(
            _meta(),
            reported_earnings=Decimal("100"),
            eligible_noncash_addbacks=Decimal("20"),
            maintenance_capex_low=Decimal("-1"),
            maintenance_capex_high=Decimal("40"),
            required_working_capital_change=Decimal("5"),
        )


def test_dilution_detects_a_falling_eps_despite_higher_earnings() -> None:
    result = check_earnings_vs_per_share_dilution(
        prior_earnings=Decimal("100"),
        prior_diluted_shares=Decimal("100"),
        current_earnings=Decimal("110"),
        current_diluted_shares=Decimal("125"),
    )
    assert result.prior_eps == Decimal("1")
    assert result.current_eps == Decimal("0.88")
    assert result.earnings_change_ratio == Decimal("0.1")
    assert result.share_dilution_ratio == Decimal("0.25")
    assert result.eps_fell_despite_earnings_rise is True


def test_dilution_clean_control_has_no_false_alarm() -> None:
    result = check_earnings_vs_per_share_dilution(
        prior_earnings=Decimal("100"),
        prior_diluted_shares=Decimal("100"),
        current_earnings=Decimal("110"),
        current_diluted_shares=Decimal("110"),
    )
    assert result.prior_eps == result.current_eps == Decimal("1")
    assert result.eps_fell_despite_earnings_rise is False


def test_dilution_rejects_zero_diluted_shares() -> None:
    with pytest.raises(AccountingError):
        check_earnings_vs_per_share_dilution(
            prior_earnings=Decimal("100"),
            prior_diluted_shares=Decimal("0"),
            current_earnings=Decimal("110"),
            current_diluted_shares=Decimal("110"),
        )


def test_reclassification_flags_an_offsetting_ocf_to_icf_shift() -> None:
    result = detect_cash_reclassification(
        prior_ocf=Decimal("20"),
        prior_icf=Decimal("-12"),
        prior_fcf=Decimal("0"),
        restated_ocf=Decimal("8"),
        restated_icf=Decimal("0"),
        restated_fcf=Decimal("0"),
        classification_evidence="note 12: reclassified an outflow from operations to investing",
    )
    assert result.classification_shift_suspected is True
    assert result.review_required is True
    assert result.ocf_delta == Decimal("-12")
    assert result.icf_delta == Decimal("12")
    assert result.total_cash_flow_delta == Decimal("0")
    assert "note 12" in result.note


def test_reclassification_clean_control_has_no_false_alarm() -> None:
    result = detect_cash_reclassification(
        prior_ocf=Decimal("20"),
        prior_icf=Decimal("-12"),
        prior_fcf=Decimal("0"),
        restated_ocf=Decimal("20"),
        restated_icf=Decimal("-12"),
        restated_fcf=Decimal("0"),
    )
    assert result.classification_shift_suspected is False
    assert result.review_required is False
    assert result.classification_evidence is None


def test_reclassification_rejects_nonfinite_inputs() -> None:
    with pytest.raises(AccountingError):
        detect_cash_reclassification(
            prior_ocf=Decimal("20"),
            prior_icf=Decimal("-12"),
            prior_fcf=Decimal("0"),
            restated_ocf=Decimal("NaN"),
            restated_icf=Decimal("0"),
            restated_fcf=Decimal("0"),
        )


def test_equity_bridge_includes_oci_contributions_and_other_changes() -> None:
    result = reconcile_equity_bridge(
        _meta(),
        opening_equity=Decimal("100"),
        earnings=Decimal("12"),
        oci=Decimal("3"),
        owner_contributions=Decimal("5"),
        distributions=Decimal("4"),
        other_changes=Decimal("2"),
        closing_equity=Decimal("118"),
    )
    assert result.status == "reconciled"
    assert result.expected_closing == Decimal("118")


def test_cash_bridge_residual_at_tolerance_is_reconciled() -> None:
    result = reconcile_cash_bridge(
        _meta(rounding_tolerance=Decimal("0.01")),
        opening_cash=Decimal("100"),
        operating_cash=Decimal("30"),
        investing_cash=Decimal("-18"),
        financing_cash=Decimal("-5"),
        fx_effect=Decimal("0"),
        closing_cash=Decimal("107.01"),
    )
    assert result.residual == Decimal("0.01")
    assert result.status == "reconciled"


def test_owner_earnings_rejects_high_below_low_and_nonfinite_inputs() -> None:
    with pytest.raises(AccountingError):
        compute_owner_earnings(
            _meta(),
            reported_earnings=Decimal("100"),
            eligible_noncash_addbacks=Decimal("20"),
            maintenance_capex_low=Decimal("25"),
            maintenance_capex_high=Decimal("20"),
            required_working_capital_change=Decimal("5"),
        )
    with pytest.raises(AccountingError):
        compute_owner_earnings(
            _meta(),
            reported_earnings=Decimal("NaN"),
            eligible_noncash_addbacks=Decimal("20"),
            maintenance_capex_low=Decimal("25"),
            maintenance_capex_high=Decimal("40"),
            required_working_capital_change=Decimal("5"),
        )


def test_dilution_rejects_zero_prior_earnings() -> None:
    with pytest.raises(AccountingError):
        check_earnings_vs_per_share_dilution(
            prior_earnings=Decimal("0"),
            prior_diluted_shares=Decimal("100"),
            current_earnings=Decimal("10"),
            current_diluted_shares=Decimal("100"),
        )


def test_reclassification_respects_tolerance_and_states_missing_evidence() -> None:
    result = detect_cash_reclassification(
        prior_ocf=Decimal("20"),
        prior_icf=Decimal("-12"),
        prior_fcf=Decimal("0"),
        restated_ocf=Decimal("8"),
        restated_icf=Decimal("0"),
        restated_fcf=Decimal("0.01"),
        tolerance=Decimal("0.01"),
    )
    assert result.classification_shift_suspected is True
    assert result.classification_evidence is None
    assert "not supplied" in result.note


def test_retained_earnings_bridge_reconciles_a_prior_period_adjustment() -> None:
    result = reconcile_retained_earnings_bridge(
        _meta(),
        opening_retained_earnings=Decimal("100"),
        profit_for_period=Decimal("12"),
        dividends=Decimal("4"),
        prior_period_adjustments=Decimal("1"),
        closing_retained_earnings=Decimal("109"),
    )
    assert result.status == "reconciled"
    assert result.expected_closing == Decimal("109")


def test_retained_earnings_bridge_missing_dividends_is_insufficient() -> None:
    result = reconcile_retained_earnings_bridge(
        _meta(),
        opening_retained_earnings=Decimal("100"),
        profit_for_period=Decimal("12"),
        dividends=None,
        closing_retained_earnings=Decimal("108"),
    )
    assert result.status == "insufficient_evidence"
    assert result.missing_fields == ("dividends",)


def test_ppe_bridge_reconciles_additions_disposals_and_depreciation() -> None:
    result = reconcile_ppe_bridge(
        _meta(),
        opening_ppe=Decimal("100"),
        additions=Decimal("20"),
        acquisitions=Decimal("5"),
        disposals=Decimal("8"),
        depreciation=Decimal("10"),
        impairment=Decimal("2"),
        fx_and_other=Decimal("1"),
        closing_ppe=Decimal("106"),
    )
    assert result.status == "reconciled"
    assert result.expected_closing == Decimal("106")
    assert result.residual == Decimal("0")


def test_ppe_bridge_missing_depreciation_is_insufficient() -> None:
    result = reconcile_ppe_bridge(
        _meta(),
        opening_ppe=Decimal("100"),
        additions=Decimal("20"),
        acquisitions=Decimal("5"),
        disposals=Decimal("8"),
        depreciation=None,
        impairment=Decimal("2"),
        fx_and_other=Decimal("1"),
        closing_ppe=Decimal("106"),
    )
    assert result.status == "insufficient_evidence"
    assert result.missing_fields == ("depreciation",)


def test_accounting_hardening_loss_buyback_ocf_fcf_and_unsigned_charges() -> None:
    # Blank or control-character scope strings are rejected.
    with pytest.raises(ValidationError):
        _meta(issuer_id="   ")
    with pytest.raises(ValidationError):
        _meta(framework="Ind AS\nInject")

    # Unsigned charges reject negative values that would flip bridge signs.
    with pytest.raises(AccountingError, match="depreciation must be non-negative"):
        reconcile_ppe_bridge(
            _meta(),
            opening_ppe=Decimal("100"),
            additions=Decimal("20"),
            acquisitions=Decimal("0"),
            disposals=Decimal("0"),
            depreciation=Decimal("-5"),
            impairment=Decimal("0"),
            closing_ppe=Decimal("125"),
        )

    # Inverted maintenance_capex interval fails even for inapplicable lender sectors.
    with pytest.raises(AccountingError, match="0 <= low <= high"):
        compute_owner_earnings(
            _meta(sector="bank"),
            reported_earnings=Decimal("100"),
            eligible_noncash_addbacks=Decimal("10"),
            maintenance_capex_low=Decimal("30"),
            maintenance_capex_high=Decimal("10"),
            required_working_capital_change=None,
        )

    # Loss-regime share buyback does NOT trigger false dilution alarm.
    loss_buyback = check_earnings_vs_per_share_dilution(
        prior_earnings=Decimal("-100"),
        prior_diluted_shares=Decimal("100"),
        current_earnings=Decimal("-80"),
        current_diluted_shares=Decimal("50"),
    )
    assert loss_buyback.prior_eps == Decimal("-1")
    assert loss_buyback.current_eps == Decimal("-1.6")
    assert loss_buyback.eps_fell_despite_earnings_rise is False

    # Offsetting OCF <-> FCF shift with fixed ICF and net cash is flagged.
    fcf_shift = detect_cash_reclassification(
        prior_ocf=Decimal("40"),
        prior_icf=Decimal("-10"),
        prior_fcf=Decimal("-20"),
        restated_ocf=Decimal("55"),
        restated_icf=Decimal("-10"),
        restated_fcf=Decimal("-35"),
        classification_evidence="note 18: interest paid moved from OCF to FCF",
    )
    assert fcf_shift.classification_shift_suspected is True
    assert fcf_shift.review_required is True
    assert "FCF" in fcf_shift.note
