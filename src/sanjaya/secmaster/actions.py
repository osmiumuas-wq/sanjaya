"""Corporate actions and backward price adjustment (engine E1).

A split or bonus is a share-count change, so its price factor is intrinsic. A
dividend or rights issue needs the cum price of the observation before the ex-date,
which the caller supplies, so this module never invents a market price. Mergers and
demergers change the security itself and their cost-of-acquisition split belongs to
the tax ledger, so they are refused here rather than approximated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import pairwise

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sanjaya.secmaster.calendar import TradingCalendar
from sanjaya.secmaster.master import SecurityMaster, UnknownSecurity
from sanjaya.secmaster.models import Isin


class UnsupportedAction(ValueError):
    """The action changes identity or cost basis, which another part of the system owns."""


class CorporateAction(BaseModel):
    """Shared dates of a corporate action; the ratio or amount says what changed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    isin: Isin
    ex_date: date
    record_date: date | None = None
    announced_on: date | None = None

    @model_validator(mode="after")
    def _dates_are_coherent(self) -> CorporateAction:
        if self.record_date is not None and self.record_date < self.ex_date:
            raise ValueError("record_date is before ex_date")
        if self.announced_on is not None and self.announced_on > self.ex_date:
            raise ValueError("announced_on is after ex_date")
        return self

    @property
    def kind(self) -> str:
        """The action type, named by its class: split, bonus, dividend and so on."""
        return type(self).__name__.lower()

    def factor(self, cum_price: Decimal | None = None) -> Decimal:
        raise NotImplementedError


class Split(CorporateAction):
    """``new_shares`` for every ``old_shares`` held, for example 2:1 or 5:2."""

    new_shares: int = Field(gt=0)
    old_shares: int = Field(gt=0)

    def factor(self, cum_price: Decimal | None = None) -> Decimal:
        return Decimal(self.old_shares) / Decimal(self.new_shares)


class Bonus(CorporateAction):
    """``bonus_shares`` for every ``held_shares`` held, for example 1:1 or 1:2."""

    bonus_shares: int = Field(gt=0)
    held_shares: int = Field(gt=0)

    def factor(self, cum_price: Decimal | None = None) -> Decimal:
        return Decimal(self.held_shares) / Decimal(self.held_shares + self.bonus_shares)


class Dividend(CorporateAction):
    """A cash dividend per share; the price factor needs the cum price to scale it."""

    amount_per_share: Decimal = Field(gt=0)

    def factor(self, cum_price: Decimal | None = None) -> Decimal:
        if cum_price is None:
            raise ValueError("a dividend needs the cum price to compute its factor")
        if cum_price <= self.amount_per_share:
            raise ValueError("the dividend is not below the cum price")
        return (cum_price - self.amount_per_share) / cum_price


class Rights(CorporateAction):
    """A rights issue at ``subscription_price``, adjusted to its theoretical ex-rights price."""

    new_shares: int = Field(gt=0)
    held_shares: int = Field(gt=0)
    subscription_price: Decimal = Field(ge=0)

    def factor(self, cum_price: Decimal | None = None) -> Decimal:
        if cum_price is None:
            raise ValueError("a rights issue needs the cum price for its ex-rights price")
        held = Decimal(self.held_shares)
        new = Decimal(self.new_shares)
        terp = (cum_price * held + self.subscription_price * new) / (held + new)
        return terp / cum_price


class Merger(CorporateAction):
    """The successor absorbs the company; the price series does not continue unchanged."""

    successor_isin: Isin
    successor_shares_per_held: Decimal = Field(gt=0)

    def factor(self, cum_price: Decimal | None = None) -> Decimal:
        raise UnsupportedAction(
            "a merger changes the security; its cost split belongs to the tax ledger"
        )


class Demerger(CorporateAction):
    """A successor is spun out; the cost of the original holding must be allocated."""

    successor_isin: Isin
    successor_shares_per_held: Decimal = Field(gt=0)

    def factor(self, cum_price: Decimal | None = None) -> Decimal:
        raise UnsupportedAction(
            "a demerger changes the security; its cost split belongs to the tax ledger"
        )


@dataclass(frozen=True, slots=True)
class PricePoint:
    """One raw close on one trading date."""

    on: date
    close: Decimal

    def __post_init__(self) -> None:
        if self.close <= 0:
            raise ValueError("a close must be positive")


@dataclass(frozen=True, slots=True)
class AdjustedPoint:
    """A raw close, the backward factor applied to it, and the adjusted close."""

    point: PricePoint
    factor: Decimal
    adjusted_close: Decimal


def adjustment_factor(action: CorporateAction, cum_price: Decimal | None = None) -> Decimal:
    """The price multiplier for one action; split and bonus need no market price."""
    return action.factor(cum_price)


def _previous_close(points: tuple[PricePoint, ...], before: date) -> Decimal | None:
    for point in reversed(points):
        if point.on < before:
            return point.close
    return None


def adjust_series(
    points: tuple[PricePoint, ...] | list[PricePoint],
    actions: tuple[CorporateAction, ...] | list[CorporateAction],
    as_of: date | None = None,
) -> tuple[AdjustedPoint, ...]:
    """Scale each close by the actions that took effect after it, and not after ``as_of``.

    An action effective on or before the first observation changes no price. An action
    after ``as_of`` is not used, which is the point-in-time rule: a backtest on that
    date must not see a split that had not happened yet.
    """
    ordered = tuple(sorted(points, key=lambda point: point.on))
    if not ordered:
        return ()
    for previous, current in pairwise(ordered):
        if previous.on >= current.on:
            raise ValueError("price dates must be strictly increasing")
    cutoff = as_of if as_of is not None else ordered[-1].on
    scales: list[tuple[date, Decimal]] = []
    for action in actions:
        if action.ex_date <= ordered[0].on or action.ex_date > cutoff:
            continue
        cum = _previous_close(ordered, action.ex_date)
        if cum is None:
            continue
        scales.append((action.ex_date, adjustment_factor(action, cum)))
    adjusted: list[AdjustedPoint] = []
    for point in ordered:
        factor = Decimal(1)
        for ex_date, scale in scales:
            if point.on < ex_date:
                factor *= scale
        adjusted.append(AdjustedPoint(point, factor, point.close * factor))
    return tuple(adjusted)


def validate_actions(
    actions: tuple[CorporateAction, ...] | list[CorporateAction],
    master: SecurityMaster,
    calendar: TradingCalendar,
) -> tuple[str, ...]:
    """Return every problem the source must fix before the actions are used."""
    problems: list[str] = []
    seen: set[tuple[str, date, str]] = set()
    for action in actions:
        kind = action.kind
        key = (action.isin, action.ex_date, kind)
        if key in seen:
            problems.append(
                f"duplicate {kind} action for {action.isin} on {action.ex_date.isoformat()}"
            )
        seen.add(key)
        try:
            security = master.get(action.isin)
        except UnknownSecurity:
            problems.append(f"unknown ISIN in a {kind} action: {action.isin}")
            continue
        if not calendar.is_trading_day(action.ex_date):
            problems.append(
                f"{kind} for {action.isin} has an ex-date that is not a trading day: "
                f"{action.ex_date.isoformat()}"
            )
        listed = [event.effective_on for event in security.events if event.kind == "listed"]
        if listed and action.ex_date < min(listed):
            problems.append(
                f"{kind} for {action.isin} precedes the listing: {action.ex_date.isoformat()}"
            )
        if isinstance(action, (Merger, Demerger)):
            if action.successor_isin == action.isin:
                problems.append(f"{kind} for {action.isin} names itself as its successor")
            try:
                master.get(action.successor_isin)
            except UnknownSecurity:
                problems.append(
                    f"unknown successor ISIN in a {kind} action: {action.successor_isin}"
                )
    return tuple(problems)
