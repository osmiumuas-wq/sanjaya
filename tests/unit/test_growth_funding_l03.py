from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.engines.growth_funding import GrowthFundingCase, reconcile_growth_funding

NOW = datetime(2026, 12, 6, 4, tzinfo=UTC)


def case(**changes: object) -> GrowthFundingCase:
    return GrowthFundingCase.model_validate(
        {
            "issuer_ref": "fixture",
            "scenario_ref": "annual-steady-state",
            "sector": "industrial",
            "timing": "steady_state_annual_end",
            "base_period_end": date(2026, 3, 31),
            "known_at": NOW,
            "source_ref": "synthetic-assumption-sheet",
            "currency": "INR",
            "unit_scale": "millions",
            "nopat": 100,
            "growth_rate": "0.04",
            "incremental_return": "0.10",
            "stated_reinvestment": 40,
            "cash_available": 100,
            **changes,
        }
    )


def test_industrial_growth_funding_reference_and_false_zero_reinvestment() -> None:
    reference = reconcile_growth_funding(case(), as_of=NOW)
    assert reference.status == "reconciled"
    assert reference.implied_reinvestment == 40
    assert reference.steady_state_fcf == 60
    assert reference.cash_after_required_reinvestment == 60
    falsely_funded = reconcile_growth_funding(case(stated_reinvestment=0), as_of=NOW)
    assert falsely_funded.status == "inconsistent"
    assert falsely_funded.reinvestment_residual == -40


def test_funding_gap_is_distinct_from_accrual_earnings() -> None:
    result = reconcile_growth_funding(case(cash_available=30), as_of=NOW)
    assert result.status == "reconciled"
    assert result.steady_state_fcf == 60
    assert result.cash_after_required_reinvestment == -10
    assert result.additional_funding_needed == 10
    absent = reconcile_growth_funding(case(cash_available=None), as_of=NOW)
    assert absent.status == "insufficient_evidence"
    assert absent.additional_funding_needed is None


@pytest.mark.parametrize(
    "changes",
    [
        {"sector": "bank"},
        {"timing": "finite_transition"},
        {"incremental_return": Decimal("-0.1")},
        {"growth_rate": Decimal("-0.04")},
        {"nopat": 0},
    ],
)
def test_unsupported_assumptions_do_not_produce_steady_state_cash(
    changes: dict[str, object],
) -> None:
    result = reconcile_growth_funding(case(**changes), as_of=NOW)
    assert result.status == "inapplicable"
    assert result.steady_state_fcf is None


def test_newer_assumptions_are_unavailable_and_tolerance_uses_reported_units() -> None:
    future = case(known_at=NOW + timedelta(days=1))
    assert reconcile_growth_funding(future, as_of=NOW).implied_reinvestment is None
    close = case(stated_reinvestment="39.99", tolerance="0.01")
    assert reconcile_growth_funding(close, as_of=NOW).status == "reconciled"
