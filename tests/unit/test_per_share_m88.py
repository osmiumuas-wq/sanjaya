from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, Inexact, localcontext

import pytest

from sanjaya.engines.accounting import AccountingScopeMeta
from sanjaya.engines.per_share import (
    CapitalChange,
    EarningsVintage,
    PotentialShareEffect,
    ShareInterval,
    earnings_per_share,
)

START = date(2025, 1, 1)
CHANGE = date(2025, 1, 6)
END = date(2025, 1, 10)
FIRST_FILING = datetime(2025, 2, 1, 6, tzinfo=UTC)
RESTATED = datetime(2025, 5, 1, 6, tzinfo=UTC)


def interval(start: date, end: date, issued: int, treasury: int = 0) -> ShareInterval:
    return ShareInterval(
        start=start,
        end=end,
        issued=issued,
        treasury=treasury,
        source_ref=f"shares:{start}",
        known_at=FIRST_FILING,
    )


def vintage(**overrides: object) -> EarningsVintage:
    scope = AccountingScopeMeta(
        issuer_id="fixture",
        basis="consolidated",
        currency="INR",
        unit_scale="units",
        period_start=START,
        period_end=END,
        known_at=FIRST_FILING,
        source_vintage="original",
        framework="Ind AS",
    )
    return EarningsVintage.model_validate(
        {
            "scope": scope,
            "attributable_profit": Decimal(220),
            "continuing_profit": Decimal(220),
            "share_intervals": (
                interval(START, CHANGE - timedelta(days=1), 100),
                interval(CHANGE, END, 120),
            ),
            "money_multiplier": Decimal(1),
            "share_basis_ref": "issued-and-treasury-ledger",
            "dilution_review_ref": "reviewed-disclosed-effects",
            "dilution_review_at": FIRST_FILING,
            **overrides,
        }
    )


def effect(key: str, shares: str, adjustment: str, **overrides: object) -> PotentialShareEffect:
    return PotentialShareEffect.model_validate(
        {
            "effect_id": key,
            "weighted_shares": Decimal(shares),
            "profit_adjustment": Decimal(adjustment),
            "continuing_adjustment": Decimal(adjustment),
            "source_ref": f"fixture:{key}",
            "known_at": FIRST_FILING,
            "basis_ref": "issued-and-treasury-ledger",
            **overrides,
        }
    )


def test_equal_share_periods_produce_110_weighted_shares_and_eps_2() -> None:
    result = earnings_per_share((vintage(),), as_of=FIRST_FILING)
    assert (result.status, result.weighted_shares, result.basic_eps) == ("computed", 110, 2)
    assert result.diluted_eps == 2


def test_unequal_issue_dates_and_treasury_shares_are_weighted_by_days() -> None:
    later = date(2025, 1, 9)
    result = earnings_per_share(
        (
            vintage(
                share_intervals=(
                    interval(START, later - timedelta(days=1), 100),
                    interval(later, END, 130, 10),
                ),
                attributable_profit=208,
                continuing_profit=208,
            ),
        ),
        as_of=FIRST_FILING,
    )
    assert result.weighted_shares == 104
    assert result.basic_eps == 2


def test_split_within_period_and_later_bonus_preserve_original_vintage() -> None:
    original = vintage()
    new_scope = original.scope.model_copy(
        update={"known_at": RESTATED, "source_vintage": "restated"}
    )
    bonus = CapitalChange(
        change_id="bonus-1",
        kind="bonus",
        effective_on=date(2025, 4, 10),
        post_shares=2,
        pre_shares=1,
        source_ref="fixture:bonus",
        known_at=RESTATED,
    )
    restated = vintage(scope=new_scope, capital_changes=(bonus,))
    assert earnings_per_share((restated, original), as_of=FIRST_FILING).basic_eps == 2
    adjusted = earnings_per_share((original, restated), as_of=RESTATED)
    assert (adjusted.source_vintage, adjusted.weighted_shares, adjusted.basic_eps) == (
        "restated",
        220,
        1,
    )
    split = CapitalChange(
        change_id="split-1",
        kind="split",
        effective_on=CHANGE,
        post_shares=2,
        pre_shares=1,
        source_ref="fixture:split",
        known_at=FIRST_FILING,
    )
    result = earnings_per_share(
        (
            vintage(
                capital_changes=(split,),
                share_intervals=(
                    interval(START, CHANGE - timedelta(days=1), 100),
                    interval(CHANGE, END, 200),
                ),
                attributable_profit=200,
                continuing_profit=200,
            ),
        ),
        as_of=FIRST_FILING,
    )
    assert (result.weighted_shares, result.basic_eps) == (200, 1)


def test_dilution_tests_both_numerator_and_denominator_sequentially() -> None:
    # A changes EPS from 2.0 to 1.75. B would dilute basic EPS by itself,
    # but its 1.9 incremental EPS increases the revised EPS once A is included.
    result = earnings_per_share(
        (
            vintage(
                effects=(effect("B", "10", "19"), effect("A", "30", "25")),
            ),
        ),
        as_of=FIRST_FILING,
    )
    assert result.included_effects == ("A",)
    assert result.excluded_effects == ("B",)
    assert {item.effect_id: item.profit_adjustment for item in result.disclosed_effects} == {
        "A": Decimal(25),
        "B": Decimal(19),
    }
    assert (result.diluted_earnings, result.diluted_shares, result.diluted_eps) == (
        245,
        140,
        Decimal("1.75"),
    )


def test_loss_and_continuing_operations_rule() -> None:
    share_effect = effect("additional-shares", "10", "0")
    lost = earnings_per_share(
        (
            vintage(
                effects=(share_effect,),
                attributable_profit=-220,
                continuing_profit=-220,
            ),
        ),
        as_of=FIRST_FILING,
    )
    assert (lost.basic_eps, lost.diluted_eps, lost.excluded_effects) == (
        -2,
        -2,
        ("additional-shares",),
    )
    ongoing = earnings_per_share(
        (
            vintage(
                effects=(share_effect,),
                attributable_profit=-220,
                continuing_profit=120,
            ),
        ),
        as_of=FIRST_FILING,
    )
    assert ongoing.included_effects == ("additional-shares",)
    assert ongoing.diluted_continuing_eps == 1


def test_missing_days_or_unreviewed_or_future_effects_fail_closed() -> None:
    incomplete = vintage(share_intervals=(interval(START, CHANGE, 100),))
    assert earnings_per_share((incomplete,), as_of=FIRST_FILING).basic_eps is None
    no_review = earnings_per_share((vintage(dilution_review_ref=None),), as_of=FIRST_FILING)
    assert no_review.basic_eps == 2 and no_review.diluted_eps is None
    future = earnings_per_share(
        (
            vintage(
                effects=(effect("future", "10", "0", known_at=RESTATED),),
            ),
        ),
        as_of=RESTATED,
    )
    assert future.basic_eps == 2 and future.diluted_eps is None
    unsupported = vintage(effects=(effect("wrong-basis", "10", "0", basis_ref="wrong"),))
    assert earnings_per_share((unsupported,), as_of=FIRST_FILING).diluted_eps is None
    with pytest.raises(ValueError, match="ambiguous"):
        earnings_per_share((vintage(), vintage(attributable_profit=120)), as_of=FIRST_FILING)


def test_restated_dilution_requires_same_capital_change_basis() -> None:
    original = vintage()
    change = CapitalChange(
        change_id="bonus",
        kind="bonus",
        effective_on=date(2025, 4, 10),
        post_shares=2,
        pre_shares=1,
        source_ref="fixture:bonus",
        known_at=RESTATED,
    )
    newer = original.scope.model_copy(update={"known_at": RESTATED, "source_vintage": "bonus"})
    restated = vintage(
        scope=newer, capital_changes=(change,), effects=(effect("known-old", "10", "0"),)
    )
    assert earnings_per_share((restated,), as_of=RESTATED).diluted_eps is None
    revised = vintage(
        scope=newer,
        capital_changes=(change,),
        effects=(effect("known-new", "20", "0", capital_change_ids=("bonus",)),),
    )
    result = earnings_per_share((revised,), as_of=RESTATED)
    assert result.diluted_shares == 240


def test_published_vintage_identity_cannot_be_reused_for_distinct_results() -> None:
    original = vintage()
    revised = vintage(
        scope=original.scope.model_copy(update={"known_at": RESTATED}),
        attributable_profit=110,
    )
    assert earnings_per_share((revised, original), as_of=FIRST_FILING).basic_eps == 2
    with pytest.raises(ValueError, match="reused source vintage"):
        earnings_per_share((revised, original), as_of=RESTATED)


def test_eps_rounding_is_independent_of_caller_decimal_context() -> None:
    item = vintage(attributable_profit=1)
    usual = earnings_per_share((item,), as_of=FIRST_FILING)
    with localcontext() as context:
        context.prec = 5
        context.traps[Inexact] = True
        assert earnings_per_share((item,), as_of=FIRST_FILING) == usual


def test_duplicate_or_inverted_bonus_cannot_gloss_over_share_count() -> None:
    change = CapitalChange(
        change_id="bonus",
        kind="bonus",
        effective_on=date(2025, 1, 20),
        post_shares=2,
        pre_shares=1,
        source_ref="same-filing-line",
        known_at=FIRST_FILING,
    )
    alias = change.model_copy(update={"change_id": "different-id"})
    reverse = change.model_copy(update={"post_shares": 1, "pre_shares": 2})
    for changes in ((change, alias), (reverse,)):
        assert (
            earnings_per_share((vintage(capital_changes=changes),), as_of=FIRST_FILING).basic_eps
            is None
        )


def test_later_dilution_review_cannot_certify_older_filing() -> None:
    result = earnings_per_share((vintage(dilution_review_at=RESTATED),), as_of=RESTATED)
    assert result.basic_eps == 2
    assert result.diluted_eps is None and result.known_at == FIRST_FILING


def test_duplicate_bonus_across_distinct_sources_and_naive_vintage_are_rejected() -> None:
    b1 = CapitalChange(
        change_id="b1",
        kind="bonus",
        effective_on=date(2025, 1, 20),
        post_shares=2,
        pre_shares=1,
        source_ref="nse-notice",
        known_at=FIRST_FILING,
    )
    b2 = b1.model_copy(update={"change_id": "b2", "source_ref": "annual-report"})
    assert (
        earnings_per_share((vintage(capital_changes=(b1, b2)),), as_of=FIRST_FILING).basic_eps
        is None
    )

    # Naive scope.known_at on an unchecked copy fails validation instead of using host timezone.
    base = vintage()
    naive_scope = base.scope.model_copy(update={"known_at": datetime(2025, 3, 1, 10, 0)})
    bad_vintage = base.model_copy(update={"scope": naive_scope})
    with pytest.raises(ValueError):
        earnings_per_share((bad_vintage,), as_of=FIRST_FILING)
