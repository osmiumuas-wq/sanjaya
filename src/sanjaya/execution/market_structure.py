"""Dated market-structure facts: session rules, cost components and known breaks (T0.9).

Plan 30.7 requires every operational claim to carry a primary source, an observation
date, an effective date, a review date and a status. This module makes that contract
executable: a claim cannot be marked verified without a primary source and the date it
was read, and a cost table refuses to price a trade while any selected market component
is unverified. Contractual charges (brokerage, depository) are a separate kind: they are
never priced as market facts and must be supplied by the caller from the broker's tariff.
"""

from __future__ import annotations

import json
from datetime import date, time
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Status = Literal["verified", "secondary", "unresolved", "contractual"]
Tier = Literal["primary", "secondary", "plan"]
Area = Literal["settlement", "block", "tax", "algo", "auction", "pre_open"]
Product = Literal["delivery", "intraday", "both"]
Side = Literal["buy", "sell", "both"]
Basis = Literal["turnover_fraction", "per_order", "per_sell_day", "on_charges"]
CostKind = Literal["market", "contractual"]


class UnverifiedCost(ValueError):
    """A cost component was selected whose rate or amount is not verified."""

    def __init__(self, components: tuple[str, ...]) -> None:
        self.components = components
        super().__init__(f"unverified cost components: {', '.join(components)}")


class Source(BaseModel):
    """Where a claim came from, and when the system read it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1)
    url: str | None = None
    tier: Tier
    observed_on: date | None = None


class Claim(BaseModel):
    """The metadata every dated fact must carry before it may be used operationally."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Status
    source: Source
    review_by: date

    @model_validator(mode="after")
    def _verified_claim_needs_a_primary_observation(self) -> Self:
        if self.status == "verified" and (
            self.source.tier != "primary" or self.source.observed_on is None
        ):
            raise ValueError("a verified claim needs a primary source and an observation date")
        if self.status == "secondary" and self.source.tier == "plan":
            raise ValueError("a secondary claim needs more than the plan")
        return self


class Break(Claim):
    """A dated change in settlement, session, tax or trading rules from plan 6.7."""

    id: str = Field(min_length=1)
    effective_from: date
    area: Area
    summary: str = Field(min_length=1)
    session_effect: bool


class CostComponent(Claim):
    """One effective-dated charge; a percentage, or a per-order or per-day range."""

    id: str = Field(min_length=1)
    charge: str = Field(min_length=1)
    product: Product
    side: Side
    kind: CostKind = "market"
    basis: Basis
    value: Decimal | None = None
    value_min: Decimal | None = None
    value_max: Decimal | None = None
    effective_from: date
    effective_to: date | None = None
    note: str = ""

    @model_validator(mode="after")
    def _kind_and_status_agree(self) -> Self:
        if self.kind == "contractual" and self.status != "contractual":
            raise ValueError("a contractual cost needs status contractual")
        if self.kind == "market" and self.status == "contractual":
            raise ValueError("a contractual status needs kind contractual")
        return self

    @model_validator(mode="after")
    def _amount_matches_its_basis(self) -> Self:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to is before effective_from")
        if self.basis in ("turnover_fraction", "on_charges"):
            if self.value is None or self.value_min is not None or self.value_max is not None:
                raise ValueError("a percentage component needs value and no minimum or maximum")
        else:
            if self.value is not None or self.value_min is None or self.value_max is None:
                raise ValueError("a fixed charge needs value_min and value_max and no value")
            if self.value_min > self.value_max:
                raise ValueError("value_min is above value_max")
        return self


class SessionWindow(BaseModel):
    """An intraday window; the exchange sets its times, this class only orders them."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = ""
    opens: time
    closes: time

    @model_validator(mode="after")
    def _opens_before_closes(self) -> Self:
        if self.opens >= self.closes:
            raise ValueError("a window must open before it closes")
        return self


class SessionRegime(Claim):
    """The intraday rules in force from a date; empty windows mean unverified."""

    id: str = Field(min_length=1)
    effective_from: date
    label: str = Field(min_length=1)
    windows: tuple[SessionWindow, ...] = ()
    block_windows: tuple[SessionWindow, ...] = ()
    changes: tuple[str, ...] = ()


class MarketStructure(BaseModel):
    """The whole registry, validated as one set so its dates and identifiers agree."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_version: int = Field(alias="schema", ge=1)
    observed_on: date | None = None
    review_by: date
    notes: tuple[str, ...] = ()
    breaks: tuple[Break, ...]
    costs: tuple[CostComponent, ...]
    sessions: tuple[SessionRegime, ...]

    @model_validator(mode="after")
    def _registry_is_coherent(self) -> Self:
        for items in (self.breaks, self.costs, self.sessions):
            identifiers: set[str] = set()
            for item in items:
                if item.id in identifiers:
                    raise ValueError(f"duplicate id: {item.id}")
                identifiers.add(item.id)
        dates = [regime.effective_from for regime in self.sessions]
        if len(set(dates)) != len(dates):
            raise ValueError("two session regimes start on the same date")
        if dates != sorted(dates):
            raise ValueError("session regimes are not in date order")
        for break_item in self.breaks:
            if break_item.session_effect and break_item.effective_from not in dates:
                raise ValueError(f"break {break_item.id} changes the session but has no regime")
        for charge_group in self._by_charge():
            ordered = sorted(charge_group, key=lambda item: item.effective_from)
            for previous, current in pairwise(ordered):
                end = previous.effective_to or date.max
                if current.effective_from <= end:
                    raise ValueError(
                        f"cost versions overlap for {previous.charge}: "
                        f"{previous.id} and {current.id}"
                    )
        return self

    def _by_charge(self) -> list[list[CostComponent]]:
        groups: dict[tuple[str, str, str], list[CostComponent]] = {}
        for item in self.costs:
            groups.setdefault((item.charge, item.product, item.side), []).append(item)
        return list(groups.values())

    def breaks_on(self, on: date) -> tuple[Break, ...]:
        """Every registered break already in force on ``on``, in date order."""
        return tuple(item for item in self.breaks if item.effective_from <= on)

    def regime_on(self, on: date) -> SessionRegime | None:
        """The latest session regime that started on or before ``on``."""
        chosen: SessionRegime | None = None
        for regime in self.sessions:
            if regime.effective_from <= on:
                chosen = regime
        return chosen

    def costs_on(
        self, on: date, *, product: Product = "delivery", side: Side = "buy"
    ) -> tuple[CostComponent, ...]:
        """Components in force on ``on`` for one product and side, verified or not."""
        return tuple(
            item
            for item in self.costs
            if item.effective_from <= on
            and (item.effective_to is None or on <= item.effective_to)
            and item.product in ("both", product)
            and item.side in ("both", side)
        )

    def contractual_costs_on(
        self, on: date, *, product: Product = "delivery", side: Side = "buy"
    ) -> tuple[CostComponent, ...]:
        """Broker or depository charges; the caller must supply them, not the market."""
        return tuple(
            item
            for item in self.costs_on(on, product=product, side=side)
            if item.kind == "contractual"
        )

    def priceable_on(
        self, on: date, *, product: Product = "delivery", side: Side = "buy"
    ) -> tuple[CostComponent, ...]:
        """Market components in force, refusing while any market component is unverified."""
        selected = self.costs_on(on, product=product, side=side)
        blocked = tuple(
            item.id for item in selected if item.kind == "market" and item.status != "verified"
        )
        if blocked:
            raise UnverifiedCost(blocked)
        return tuple(item for item in selected if item.kind == "market")


def load_market_structure(path: Path | str) -> MarketStructure:
    """Load and validate the versioned registry; a bad claim fails the whole file."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return MarketStructure.model_validate(payload)
