"""Identity, symbol, name and lifecycle records for the security master (engine E1).

The records carry valid time only: when a name, symbol or series applied in the market.
Knowledge time, when the system learned the fact, arrives with the Time Machine (T0.11),
which stores these records as facts; until then ``as_of`` is the market date.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

Exchange = Literal["NSE", "BSE"]
Series = Literal["EQ", "BE", "BZ", "SM", "A", "T"]
LifecycleKind = Literal["listed", "suspended", "resumed", "delisted"]


def isin_is_valid(isin: str) -> bool:
    """Check an ISO 6166 ISIN with its Luhn check digit over expanded letters."""
    if len(isin) != 12:
        return False
    body, check = isin[:11], isin[11]
    if not body[:2].isalpha() or not body[:2].isupper():
        return False
    if body[2:].upper() != body[2:]:
        return False
    if not check.isdigit():
        return False
    digits = "".join(str(ord(char) - 55) if char.isalpha() else char for char in body)
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 0:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return (10 - total % 10) % 10 == int(check)


def _check_isin(value: str) -> str:
    if not isin_is_valid(value):
        raise ValueError(f"invalid ISIN: {value}")
    return value


Isin = Annotated[str, AfterValidator(_check_isin)]


class _Record(BaseModel):
    """A frozen record: silently dropping or adding a field would corrupt identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class SymbolPeriod(_Record):
    """One symbol on one exchange, inclusive of both end dates."""

    symbol: str = Field(min_length=1, max_length=20, pattern=r"^[A-Z0-9&-]+$")
    exchange: Exchange
    series: Series = "EQ"
    valid_from: date
    valid_to: date | None = None

    @model_validator(mode="after")
    def _period_is_ordered(self) -> Self:
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to is before valid_from")
        if self.series in ("A", "T") and self.exchange != "BSE":
            raise ValueError("A and T are BSE equity groups")
        return self


class NamePeriod(_Record):
    """The registered name of the issuer, inclusive of both end dates."""

    name: str = Field(min_length=1, max_length=200)
    valid_from: date
    valid_to: date | None = None

    @model_validator(mode="after")
    def _period_is_ordered(self) -> Self:
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to is before valid_from")
        return self


class LifecycleEvent(_Record):
    """A listing, suspension, resumption or delisting, effective from a date."""

    kind: LifecycleKind
    exchange: Exchange
    effective_on: date


class Security(_Record):
    """One ISIN with its dated names, symbols and lifecycle, as the source states them."""

    isin: Isin
    names: tuple[NamePeriod, ...] = Field(min_length=1)
    symbols: tuple[SymbolPeriod, ...] = Field(min_length=1)
    events: tuple[LifecycleEvent, ...] = ()
