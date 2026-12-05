"""Corporate actions and backward price adjustment (engine E1)."""

from datetime import date
from decimal import Decimal
from random import Random

import pytest

from sanjaya.secmaster import (
    Bonus,
    Dividend,
    LifecycleEvent,
    Merger,
    NamePeriod,
    PricePoint,
    Rights,
    Security,
    SecurityMaster,
    Split,
    SymbolPeriod,
    TradingCalendar,
    UnsupportedAction,
    adjust_series,
    adjustment_factor,
    validate_actions,
)
from sanjaya.secmaster.models import isin_is_valid

RELIANCE = "INE002A01018"
SUCCESSOR = "INE009A01021"


def make_isin(body: str) -> str:
    """A valid ISIN that is absent from the test master unless it is RELIANCE."""
    for check in "0123456789":
        candidate = body + check
        if isin_is_valid(candidate):
            return candidate
    raise AssertionError(body)


EX_DATE = date(2024, 6, 3)  # a Monday


def master() -> SecurityMaster:
    return SecurityMaster(
        [
            Security(
                isin=RELIANCE,
                names=(NamePeriod(name="Synthetic Energy Ltd", valid_from=date(2000, 1, 1)),),
                symbols=(
                    SymbolPeriod(
                        symbol="SYNENG",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2000, 1, 1),
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2000, 1, 1)),
                ),
            )
        ]
    )


def split(new_shares: int = 2, old_shares: int = 1, ex_date: date = EX_DATE) -> Split:
    return Split(
        isin=RELIANCE,
        ex_date=ex_date,
        new_shares=new_shares,
        old_shares=old_shares,
    )


def test_a_split_divides_the_price_by_its_ratio() -> None:
    assert adjustment_factor(split()) == Decimal("0.5")
    assert adjustment_factor(split(5, 2)) == Decimal("0.4")


def test_a_bonus_divides_the_price_by_the_enlarged_share_count() -> None:
    bonus = Bonus(isin=RELIANCE, ex_date=EX_DATE, bonus_shares=1, held_shares=1)
    assert adjustment_factor(bonus) == Decimal("0.5")
    second = Bonus(isin=RELIANCE, ex_date=EX_DATE, bonus_shares=1, held_shares=2)
    assert adjustment_factor(second) == Decimal(2) / Decimal(3)


def test_a_dividend_lowers_the_cum_price_by_the_amount_paid() -> None:
    dividend = Dividend(isin=RELIANCE, ex_date=EX_DATE, amount_per_share=Decimal("5"))
    assert adjustment_factor(dividend, Decimal("100")) == Decimal("0.95")
    with pytest.raises(ValueError, match="cum"):
        adjustment_factor(dividend)


def test_a_rights_issue_is_adjusted_to_its_theoretical_ex_rights_price() -> None:
    rights = Rights(
        isin=RELIANCE,
        ex_date=EX_DATE,
        new_shares=1,
        held_shares=4,
        subscription_price=Decimal("50"),
    )
    # TERP = (4 x 100 + 1 x 50) / 5 = 90, so historical prices scale by 0.9.
    assert adjustment_factor(rights, Decimal("100")) == Decimal("0.9")


def test_adjustment_scales_only_the_prices_before_the_ex_date() -> None:
    points = (
        PricePoint(date(2024, 5, 31), Decimal("100")),
        PricePoint(date(2024, 6, 3), Decimal("50")),
        PricePoint(date(2024, 6, 4), Decimal("51")),
    )
    adjusted = adjust_series(points, [split()], as_of=date(2024, 6, 30))
    assert [point.adjusted_close for point in adjusted] == [
        Decimal("50"),
        Decimal("50"),
        Decimal("51"),
    ]
    assert [point.factor for point in adjusted] == [Decimal("0.5"), Decimal("1"), Decimal("1")]


def test_an_action_after_the_as_of_date_is_not_used() -> None:
    points = (PricePoint(date(2024, 5, 31), Decimal("100")),)
    adjusted = adjust_series(points, [split()], as_of=date(2024, 5, 31))
    assert adjusted[0].adjusted_close == Decimal("100")
    assert adjusted[0].factor == Decimal("1")


def test_an_effective_action_still_adjusts_a_series_that_ends_before_it() -> None:
    points = (PricePoint(date(2024, 5, 31), Decimal("100")),)
    adjusted = adjust_series(points, [split()], as_of=date(2024, 6, 10))
    assert adjusted[0].adjusted_close == Decimal("50")


def test_an_action_on_the_first_price_leaves_the_series_alone() -> None:
    points = (PricePoint(EX_DATE, Decimal("50")),)
    adjusted = adjust_series(points, [split()], as_of=date(2024, 6, 10))
    assert adjusted[0].adjusted_close == Decimal("50")


def test_a_merger_is_refused_because_its_cost_split_belongs_to_the_tax_ledger() -> None:
    merger = Merger(
        isin=RELIANCE,
        ex_date=EX_DATE,
        successor_isin=SUCCESSOR,
        successor_shares_per_held=Decimal("1"),
    )
    with pytest.raises(UnsupportedAction, match="tax"):
        adjustment_factor(merger)


def test_two_actions_compose_into_the_product_of_their_factors() -> None:
    bonus = Bonus(isin=RELIANCE, ex_date=EX_DATE, bonus_shares=1, held_shares=1)
    points = (PricePoint(date(2024, 5, 31), Decimal("100")),)
    adjusted = adjust_series(points, [split(), bonus], as_of=date(2024, 6, 10))
    assert adjusted[0].factor == Decimal("0.25")
    assert adjusted[0].adjusted_close == Decimal("25")


def test_validation_reports_unknown_isins_holidays_duplicates_and_successors() -> None:
    calendar = TradingCalendar()
    problems = validate_actions(
        [
            Split(isin=make_isin("INE00000001"), ex_date=EX_DATE, new_shares=2, old_shares=1),
            Split(isin=RELIANCE, ex_date=date(2024, 6, 2), new_shares=2, old_shares=1),
            split(),
            split(),
            Merger(
                isin=RELIANCE,
                ex_date=EX_DATE,
                successor_isin=make_isin("INE11111111"),
                successor_shares_per_held=Decimal("1"),
            ),
        ],
        master(),
        calendar,
    )
    text = "\n".join(problems)
    assert "unknown ISIN" in text
    assert "not a trading day" in text
    assert "duplicate" in text
    assert "successor" in text


def test_a_valid_action_list_has_no_problems() -> None:
    assert validate_actions([split()], master(), TradingCalendar()) == ()


def test_property_ratios_and_composition_hold_for_seeded_random_cases() -> None:
    rng = Random(20261205)  # noqa: S311 - a fixed seed for reproducibility, not a secret
    for _ in range(100):
        new_shares = rng.randint(2, 10)
        old_shares = rng.randint(1, new_shares - 1)
        action = split(new_shares, old_shares)
        points = (PricePoint(date(2024, 5, 31), Decimal("100")),)
        adjusted = adjust_series(points, [action], as_of=date(2024, 6, 10))
        assert adjusted[0].factor == Decimal(old_shares) / Decimal(new_shares)
        assert adjusted[0].adjusted_close == Decimal("100") * adjusted[0].factor
