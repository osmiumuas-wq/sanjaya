"""Point-in-time resolution over the security master (engine E1).

The master refuses a contradictory set of records rather than choosing a winner: a
symbol held by two companies at once, a company with two symbols at once, or a symbol
outside its listing is a data-quality failure that must be fixed at the source.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path
from typing import Any

from sanjaya.secmaster.models import Exchange, Security, SymbolPeriod

MAX_DATE = date.max


class SecurityMasterError(ValueError):
    """Every contradiction found, not only the first, so a source can be corrected."""

    def __init__(self, problems: Iterable[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("; ".join(self.problems))


class UnknownSecurity(LookupError):
    """No record matches the ISIN, symbol, exchange or date asked for."""


class NotListed(LookupError):
    """The security exists but was not listed on that exchange on that date."""


@dataclass(frozen=True, slots=True)
class SecurityState:
    """What a security was on one date, as the master knows it."""

    isin: str
    name: str
    exchange: Exchange
    symbol: str
    series: str


def _period_end(period: SymbolPeriod) -> date:
    return period.valid_to if period.valid_to is not None else MAX_DATE


def _overlapping(pairs: list[tuple[date, date, str]]) -> list[tuple[str, str]]:
    """Return the labels of periods that overlap, after sorting by start date."""
    ordered = sorted(pairs)
    clashes: list[tuple[str, str]] = []
    previous_end: date | None = None
    previous_label = ""
    for start, end, label in ordered:
        if previous_end is not None and start <= previous_end:
            clashes.append((previous_label, label))
        if previous_end is None or end > previous_end:
            previous_end = end
            previous_label = label
    return clashes


def _lifecycle_problems(security: Security) -> list[str]:
    problems: list[str] = []
    by_exchange: dict[str, list[Any]] = {}
    for event in security.events:
        by_exchange.setdefault(event.exchange, []).append(event)
    for exchange, events in by_exchange.items():
        events.sort(key=lambda event: event.effective_on)
        listed = [event for event in events if event.kind == "listed"]
        if not listed:
            problems.append(f"{security.isin} has {exchange} symbols with no listed event")
            continue
        listed_on = listed[0].effective_on
        delisted = [event for event in events if event.kind == "delisted"]
        delisted_on = delisted[-1].effective_on if delisted else None
        if delisted_on is not None and delisted_on < listed_on:
            problems.append(f"{security.isin} is delisted before it is listed on {exchange}")
        for event in events:
            if (
                event.kind == "resumed"
                and delisted_on is not None
                and event.effective_on > delisted_on
            ):
                problems.append(f"{security.isin} resumes after delisting on {exchange}")
        for period in security.symbols:
            if period.exchange != exchange:
                continue
            if period.valid_from < listed_on:
                problems.append(
                    f"{security.isin} symbol {period.symbol} starts before listing on {exchange}"
                )
            if delisted_on is not None and _period_end(period) >= delisted_on:
                problems.append(
                    f"{security.isin} symbol {period.symbol} outlives the delisting on {exchange}"
                )
    symbol_exchanges = {period.exchange for period in security.symbols}
    for exchange in symbol_exchanges - set(by_exchange):
        problems.append(f"{security.isin} has {exchange} symbols with no lifecycle events")
    return problems


def _security_problems(security: Security) -> list[str]:
    problems: list[str] = []
    names = sorted(security.names, key=lambda period: period.valid_from)
    for previous, current in pairwise(names):
        if (previous.valid_to or MAX_DATE) >= current.valid_from:
            problems.append(f"{security.isin} name periods overlap")
    for exchange in {period.exchange for period in security.symbols}:
        periods = [period for period in security.symbols if period.exchange == exchange]
        pairs = [(period.valid_from, _period_end(period), period.symbol) for period in periods]
        for first, second in _overlapping(pairs):
            problems.append(
                f"{security.isin} {exchange} symbol periods overlap: {first} and {second}"
            )
    problems.extend(_lifecycle_problems(security))
    return problems


def _shared_symbol_problems(securities: Iterable[Security]) -> list[str]:
    problems: list[str] = []
    periods: dict[tuple[str, str], list[tuple[date, date, str]]] = {}
    for security in securities:
        for period in security.symbols:
            key = (period.exchange, period.symbol)
            periods.setdefault(key, []).append(
                (period.valid_from, _period_end(period), security.isin)
            )
    for (exchange, symbol), entries in periods.items():
        for first, second in _overlapping(entries):
            problems.append(
                f"symbol {symbol} on {exchange} is shared by {first} and {second} at once"
            )
    return problems


def _problems(securities: tuple[Security, ...]) -> tuple[str, ...]:
    problems: list[str] = []
    seen: set[str] = set()
    for security in securities:
        if security.isin in seen:
            problems.append(f"duplicate ISIN {security.isin}")
        seen.add(security.isin)
        problems.extend(_security_problems(security))
    problems.extend(_shared_symbol_problems(securities))
    return tuple(problems)


class SecurityMaster:
    """Immutable, validated records with dated lookups; no record is ever overwritten."""

    def __init__(self, securities: Iterable[Security]) -> None:
        self._securities = tuple(sorted(securities, key=lambda item: item.isin))
        problems = _problems(self._securities)
        if problems:
            raise SecurityMasterError(problems)
        self._by_isin = {security.isin: security for security in self._securities}

    @property
    def securities(self) -> tuple[Security, ...]:
        return self._securities

    @classmethod
    def from_json(cls, path: Path | str) -> SecurityMaster:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(Security.model_validate(item) for item in payload["securities"])

    def get(self, isin: str) -> Security:
        try:
            return self._by_isin[isin]
        except KeyError:
            raise UnknownSecurity(f"unknown ISIN: {isin}") from None

    def is_listed(self, isin: str, exchange: Exchange, on: date) -> bool:
        security = self.get(isin)
        listed = False
        events = sorted(
            (event for event in security.events if event.exchange == exchange),
            key=lambda event: event.effective_on,
        )
        for event in events:
            if event.effective_on > on:
                break
            if event.kind == "listed":
                listed = True
            elif event.kind == "delisted" or event.kind == "suspended":
                listed = False
            elif event.kind == "resumed":
                listed = True
        return listed

    def symbol_on(self, isin: str, exchange: Exchange, on: date) -> str:
        if not self.is_listed(isin, exchange, on):
            raise NotListed(f"{isin} is not listed on {exchange} on {on.isoformat()}")
        for period in self.get(isin).symbols:
            if period.exchange != exchange:
                continue
            if period.valid_from <= on <= _period_end(period):
                return period.symbol
        raise NotListed(f"{isin} has no {exchange} symbol on {on.isoformat()}")

    def name_on(self, isin: str, on: date) -> str:
        for period in self.get(isin).names:
            if period.valid_from <= on <= (period.valid_to or MAX_DATE):
                return period.name
        raise NotListed(f"{isin} has no name on {on.isoformat()}")

    def resolve(self, symbol: str, exchange: Exchange, on: date) -> str:
        for security in self._securities:
            for period in security.symbols:
                if (
                    period.exchange == exchange
                    and period.symbol == symbol
                    and period.valid_from <= on <= _period_end(period)
                ):
                    if self.is_listed(security.isin, exchange, on):
                        return security.isin
                    raise NotListed(f"{symbol} on {exchange} is not listed on {on.isoformat()}")
        raise UnknownSecurity(f"{symbol} on {exchange} is not in the master on {on.isoformat()}")

    def state(self, isin: str, exchange: Exchange, on: date) -> SecurityState | None:
        if not self.is_listed(isin, exchange, on):
            return None
        for period in self.get(isin).symbols:
            if period.exchange == exchange and period.valid_from <= on <= _period_end(period):
                return SecurityState(
                    isin=isin,
                    name=self.name_on(isin, on),
                    exchange=exchange,
                    symbol=period.symbol,
                    series=period.series,
                )
        return None
