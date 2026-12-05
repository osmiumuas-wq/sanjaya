"""Tests for the dated market-structure registry (T0.9)."""

from datetime import date, time
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanjaya.execution.market_structure import (
    Break,
    CostComponent,
    MarketStructure,
    SessionWindow,
    Source,
    UnverifiedCost,
    load_market_structure,
)

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "config" / "market_structure.json"
PLAN_DATE = date(2026, 12, 5)
REVIEW = date(2026, 12, 31)


@pytest.fixture(scope="module")
def registry() -> MarketStructure:
    return load_market_structure(REGISTRY)


def primary() -> Source:
    return Source(title="synthetic primary", tier="primary", observed_on=date(2026, 1, 1))


def percentage(
    identifier: str = "stt",
    value: str = "0.001",
    start: date = date(2026, 1, 1),
    end: date | None = None,
    *,
    side: str = "both",
    product: str = "delivery",
) -> CostComponent:
    return CostComponent(
        id=identifier,
        charge="stt",
        product=product,  # type: ignore[arg-type]
        side=side,  # type: ignore[arg-type]
        basis="turnover_fraction",
        value=Decimal(value),
        effective_from=start,
        effective_to=end,
        status="verified",
        source=primary(),
        review_by=REVIEW,
    )


def structure(
    *, costs: tuple[CostComponent, ...] = (), breaks: tuple[Break, ...] = ()
) -> MarketStructure:
    return MarketStructure.model_validate(
        {
            "schema": 1,
            "review_by": REVIEW,
            "breaks": breaks,
            "costs": costs,
            "sessions": (),
        }
    )


def test_every_change_in_plan_6_7_is_registered(registry: MarketStructure) -> None:
    expected = {
        "t1-settlement": date(2023, 1, 27),
        "t0-settlement": date(2024, 3, 28),
        "block-windows": date(2025, 12, 8),
        "stt-fno": date(2026, 4, 1),
        "retail-algo": date(2026, 4, 1),
        "closing-auction-live": date(2026, 8, 3),
        "pre-open-revised": date(2026, 9, 7),
        "closing-auction-ten-minute": date(2026, 12, 7),
        "closing-auction-unexecuted": date(2027, 2, 8),
    }
    actual = {item.id: item.effective_from for item in registry.breaks}
    assert actual == expected


def test_every_verified_claim_has_a_primary_observation(
    registry: MarketStructure,
) -> None:
    verified = [
        item
        for item in (*registry.breaks, *registry.costs, *registry.sessions)
        if item.status == "verified"
    ]
    assert verified
    for item in verified:
        assert item.source.tier == "primary"
        assert item.source.observed_on is not None
        assert item.source.url
    assert registry.notes


def test_every_break_is_verified(registry: MarketStructure) -> None:
    expected = {
        "t1-settlement",
        "t0-settlement",
        "block-windows",
        "stt-fno",
        "retail-algo",
        "closing-auction-live",
        "pre-open-revised",
        "closing-auction-ten-minute",
        "closing-auction-unexecuted",
    }
    assert {item.id for item in registry.breaks if item.status == "verified"} == expected
    assert not [item for item in registry.breaks if item.status == "unresolved"]


def test_market_costs_are_verified_and_contractual_costs_are_explicit(
    registry: MarketStructure,
) -> None:
    market = {item.id for item in registry.costs if item.kind == "market"}
    assert market == {
        "stt-delivery",
        "stt-intraday-sell",
        "stamp-delivery-buy",
        "stamp-intraday-buy",
        "exchange-turnover",
        "sebi-turnover",
        "gst",
    }
    assert all(item.status == "verified" for item in registry.costs if item.kind == "market")
    contractual = {item.id for item in registry.costs if item.kind == "contractual"}
    assert contractual == {"brokerage", "depository"}
    assert all(
        item.status == "contractual" for item in registry.costs if item.kind == "contractual"
    )


def test_priceable_on_returns_market_costs_only(registry: MarketStructure) -> None:
    priced = registry.priceable_on(PLAN_DATE)
    assert {item.id for item in priced} == {
        "stt-delivery",
        "stamp-delivery-buy",
        "exchange-turnover",
        "sebi-turnover",
        "gst",
    }
    contractual = registry.contractual_costs_on(PLAN_DATE, side="sell")
    assert {item.id for item in contractual} == {"brokerage", "depository"}


def test_a_market_cost_without_verification_refuses_to_price() -> None:
    unknown = CostComponent(
        id="unknown",
        charge="stt",
        product="delivery",
        side="both",
        basis="turnover_fraction",
        value=Decimal("0.001"),
        effective_from=PLAN_DATE,
        status="unresolved",
        source=Source(title="the plan", tier="plan"),
        review_by=REVIEW,
    )
    table = structure(costs=(unknown,))
    with pytest.raises(UnverifiedCost, match="unknown"):
        table.priceable_on(PLAN_DATE)


def test_a_contractual_cost_cannot_claim_market_verification() -> None:
    with pytest.raises(ValidationError, match="contractual"):
        CostComponent(
            id="broker",
            charge="brokerage",
            product="both",
            side="both",
            kind="contractual",
            basis="per_order",
            value_min=Decimal("0"),
            value_max=Decimal("20"),
            effective_from=PLAN_DATE,
            status="verified",
            source=primary(),
            review_by=REVIEW,
        )


def test_block_windows_and_their_date_come_from_the_circular(
    registry: MarketStructure,
) -> None:
    regime = registry.regime_on(date(2025, 12, 8))
    assert regime is not None
    assert regime.id == "block-windows"
    assert [(window.name, window.opens, window.closes) for window in regime.block_windows] == [
        ("morning", time(8, 45), time(9, 0)),
        ("afternoon", time(14, 5), time(14, 20)),
    ]


def test_the_pre_open_session_has_its_timetable(
    registry: MarketStructure,
) -> None:
    regime = registry.regime_on(date(2026, 9, 7))
    assert regime is not None
    assert regime.id == "pre-open-revised"
    assert [(window.name, window.opens, window.closes) for window in regime.windows] == [
        ("pre-open", time(9, 0), time(9, 15)),
    ]


def test_the_ten_minute_auction_has_its_timetable(
    registry: MarketStructure,
) -> None:
    regime = registry.regime_on(date(2026, 12, 7))
    assert regime is not None
    assert regime.id == "closing-auction-ten-minute"
    assert [(window.name, window.opens, window.closes) for window in regime.windows] == [
        ("closing auction", time(15, 30), time(15, 40)),
        ("post close", time(15, 50), time(16, 0)),
    ]


def test_a_future_break_is_still_dated_after_the_plan_date(
    registry: MarketStructure,
) -> None:
    future = [item for item in registry.breaks if item.effective_from > PLAN_DATE]
    assert future
    assert all(item.status == "verified" for item in future)


def test_every_claim_names_a_review_date_and_a_source(
    registry: MarketStructure,
) -> None:
    for item in (*registry.breaks, *registry.costs, *registry.sessions):
        assert item.review_by >= PLAN_DATE
        assert item.source.title


def test_a_verified_claim_requires_a_primary_observation() -> None:
    with pytest.raises(ValidationError, match="primary source"):
        Break(
            id="x",
            effective_from=PLAN_DATE,
            area="block",
            summary="synthetic",
            session_effect=False,
            status="verified",
            source=Source(title="the plan", tier="plan"),
            review_by=REVIEW,
        )


def test_cost_selection_uses_the_version_in_force() -> None:
    table = structure(
        costs=(
            percentage("old", "0.001", date(2026, 1, 1), date(2026, 6, 30)),
            percentage("new", "0.0005", date(2026, 7, 1)),
            percentage("intraday-sell", "0.00025", side="sell", product="intraday"),
        )
    )
    assert [item.id for item in table.costs_on(date(2026, 6, 30))] == ["old"]
    assert [item.id for item in table.costs_on(date(2026, 7, 1))] == ["new"]
    assert [item.id for item in table.costs_on(date(2026, 7, 1), side="sell")] == ["new"]


def test_overlapping_cost_versions_are_refused() -> None:
    with pytest.raises(ValidationError, match="overlap"):
        structure(
            costs=(
                percentage("old", start=date(2026, 1, 1), end=date(2026, 7, 1)),
                percentage("new", start=date(2026, 7, 1)),
            )
        )


def test_session_regimes_change_on_the_day_of_the_break(
    registry: MarketStructure,
) -> None:
    assert registry.regime_on(date(2026, 8, 2)).id == "block-windows"  # type: ignore[union-attr]
    assert registry.regime_on(date(2026, 8, 3)).id == "closing-auction-live"  # type: ignore[union-attr]
    assert registry.regime_on(date(2026, 12, 6)).id == "pre-open-revised"  # type: ignore[union-attr]
    assert registry.regime_on(date(2026, 12, 7)).id == "closing-auction-ten-minute"  # type: ignore[union-attr]


def test_every_session_break_has_a_regime_on_its_date(
    registry: MarketStructure,
) -> None:
    for item in registry.breaks:
        if item.session_effect:
            regime = registry.regime_on(item.effective_from)
            assert regime is not None
            assert regime.effective_from == item.effective_from


def test_a_window_must_open_before_it_closes() -> None:
    with pytest.raises(ValidationError, match="open before"):
        SessionWindow(opens=time(15, 0), closes=time(9, 0))


def test_duplicate_identifiers_are_refused() -> None:
    def item(identifier: str) -> Break:
        return Break(
            id=identifier,
            effective_from=PLAN_DATE,
            area="block",
            summary="synthetic",
            session_effect=False,
            status="unresolved",
            source=Source(title="the plan", tier="plan"),
            review_by=REVIEW,
        )

    with pytest.raises(ValidationError, match="duplicate id"):
        structure(breaks=(item("same"), item("same")))


def test_a_session_break_without_a_regime_is_refused() -> None:
    item = Break(
        id="block",
        effective_from=PLAN_DATE,
        area="block",
        summary="synthetic",
        session_effect=True,
        status="unresolved",
        source=Source(title="the plan", tier="plan"),
        review_by=REVIEW,
    )
    with pytest.raises(ValidationError, match="no regime"):
        structure(breaks=(item,))
