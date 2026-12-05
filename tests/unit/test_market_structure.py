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
        "block-windows": date(2025, 12, 7),
        "stt-fno": date(2026, 4, 1),
        "retail-algo": date(2026, 4, 1),
        "closing-auction-live": date(2026, 8, 3),
        "pre-open-revised": date(2026, 9, 7),
        "closing-auction-ten-minute": date(2026, 12, 7),
        "closing-auction-unexecuted": date(2027, 2, 8),
    }
    actual = {item.id: item.effective_from for item in registry.breaks}
    assert actual == expected


def test_no_shipped_claim_is_verified_without_a_primary_observation(
    registry: MarketStructure,
) -> None:
    for item in (*registry.breaks, *registry.costs, *registry.sessions):
        assert item.status in {"unresolved", "scheduled"}
        assert item.source.tier == "plan"
        assert item.source.observed_on is None
    assert registry.observed_on is None
    assert registry.notes


def test_a_scheduled_break_lies_after_the_plan_date(registry: MarketStructure) -> None:
    scheduled = [item for item in registry.breaks if item.status == "scheduled"]
    assert scheduled
    assert all(item.effective_from > PLAN_DATE for item in scheduled)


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


def test_an_unresolved_table_refuses_to_price(registry: MarketStructure) -> None:
    selected = registry.costs_on(PLAN_DATE)
    assert "stt-delivery" in {item.id for item in selected}
    with pytest.raises(UnverifiedCost, match="stt-delivery"):
        registry.priceable_on(PLAN_DATE)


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
