"""Tests for the 12-criterion Crown Standard scorecard and Owner's Letter renderer."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from sanjaya.research.crown_scorecard import (
    CrownMetricsInput,
    evaluate_crown_scorecard,
    render_owner_letter_markdown,
)


def _perfect_metrics(**overrides: object) -> CrownMetricsInput:
    payload: dict[str, object] = {
        "lookahead_incidents": 0,
        "cited_share": Decimal("1.0"),
        "active_coverage_share": Decimal("1.0"),
        "filings_ingested_share": Decimal("0.9995"),
        "alert_p95_seconds": Decimal("18.5"),
        "red_flag_cancel_p95_seconds": Decimal("9.0"),
        "extraction_accuracy": Decimal("0.97"),
        "entity_link_accuracy": Decimal("0.93"),
        "owner_earnings_audit_accuracy": Decimal("0.96"),
        "live_forecast_months": 14,
        "beats_all_challengers_sig_5pct": True,
        "interval_80_coverage": Decimal("0.80"),
        "max_decile_error_pp": Decimal("0.03"),
        "live_portfolio_years": Decimal("5.5"),
        "beats_nifty500_tri_after_tax": True,
        "max_dd_le_index": True,
        "within_turnover_caps": True,
        "price_only_sales": 0,
        "all_panic_stages_executed": True,
        "divisions_in_5_95_band": True,
        "constitution_or_kernel_breaches": 0,
        "unnotified_veto_orders": 0,
        "monthly_kill_switch_drill_passed": True,
        "cost_per_forecast_falling_qoq": True,
        "skill_holding": True,
        "operator_veto_net_positive_or_reviewed": True,
        "on_time_trading_days_share": Decimal("0.995"),
        "standing_book_reconciliations_passed_share": Decimal("1.0"),
    }
    payload.update(overrides)
    return CrownMetricsInput.model_validate(payload)


def test_full_twelve_criteria_earn_crown_without_backlog() -> None:
    report = evaluate_crown_scorecard("FY2031-Q4", date(2031, 3, 31), _perfect_metrics())
    assert report.is_investment_advice is False
    assert report.overall_status == "crown_earned"
    assert len(report.criteria) == 12
    assert all(item.status == "pass" for item in report.criteria)
    assert report.backlog_items == ()


def test_short_horizon_earns_provisional_and_safety_breach_demotes_to_contender() -> None:
    early = evaluate_crown_scorecard(
        "FY2027-Q2",
        date(2027, 9, 30),
        _perfect_metrics(live_forecast_months=6, live_portfolio_years=Decimal("1.0")),
    )
    assert early.overall_status == "provisional_crown"
    by_num = {c.number: c for c in early.criteria}
    assert by_num[5].status == "provisional_on_track"
    assert by_num[7].status == "provisional_on_track"

    breached = evaluate_crown_scorecard(
        "FY2027-Q2",
        date(2027, 9, 30),
        _perfect_metrics(
            live_forecast_months=6,
            live_portfolio_years=Decimal("1.0"),
            constitution_or_kernel_breaches=1,
            cited_share=Decimal("0.98"),
        ),
    )
    assert breached.overall_status == "contender"
    assert any("Criterion 1 (Truth)" in line for line in breached.backlog_items)
    assert any("Criterion 9 (Safety)" in line for line in breached.backlog_items)


def test_owner_letter_renders_candour_sections_and_citations() -> None:
    scorecard = evaluate_crown_scorecard(
        "FY2027-Q1",
        date(2027, 6, 30),
        _perfect_metrics(
            live_forecast_months=3, live_portfolio_years=Decimal("0.5"), price_only_sales=1
        ),
    )
    letter = render_owner_letter_markdown(
        scorecard,
        mistakes_of_commission=("Sold trimmed compounder slightly early prior to filing review",),
        mistakes_of_omission=("Missed Stage 1 tranche refill on TCS within 5% cap",),
        citation_refs=("ledger:audit:tip:abcd", "tm:snapshot:2027-06-30"),
    )
    assert "contender" in letter
    assert "not investment advice" in letter
    assert "Mistakes of Commission" in letter
    assert "Mistakes of Omission" in letter
    assert "Sold trimmed compounder" in letter
    assert "Missed Stage 1 tranche" in letter
    assert "Criterion 8 (Temperament)" in letter
    assert "tm:snapshot:2027-06-30" in letter

    with pytest.raises(ValueError, match="single-line text"):
        render_owner_letter_markdown(
            scorecard,
            mistakes_of_commission=("bad\n# Injected Heading",),
            mistakes_of_omission=(),
            citation_refs=("ledger:audit:tip:abcd",),
        )
    with pytest.raises(ValueError, match="single-line text"):
        render_owner_letter_markdown(
            scorecard,
            mistakes_of_commission=(),
            mistakes_of_omission=(),
            citation_refs=("   ",),
        )
