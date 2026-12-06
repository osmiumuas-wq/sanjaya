"""Offline cash-equity EOD protocol types; no network or credential capability."""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from typing import Literal, Self
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sanjaya.quality import Bar
from sanjaya.secmaster import isin_is_valid

IST = timezone(timedelta(hours=5, minutes=30))
MAX_PAYLOAD_BYTES = 2_000_000
Provider = Literal["truedata", "globaldatafeeds", "upstox", "angelone", "fyers"]


class AdapterError(ValueError):
    """A value-free error; never includes a vendor payload or credentials."""


class EodQuery(BaseModel):
    """An asserted historical cash-equity mapping, not proof of that mapping."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    isin: str
    exchange: Literal["NSE", "BSE"]
    asset_class: Literal["cash_equity"] = "cash_equity"
    symbol: str = Field(min_length=1, max_length=100)
    identity_reference: str = Field(min_length=1, max_length=200)
    start: date
    end: date
    vendor_identifier: str | None = Field(
        default=None, min_length=1, max_length=100, exclude_if=lambda value: value is None
    )

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        if not isin_is_valid(self.isin):
            raise ValueError("invalid ISIN")
        for value in (self.symbol, self.identity_reference, self.vendor_identifier):
            if value is None:
                continue
            if not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
                raise ValueError("invalid identity context")
        if not 2000 <= self.start.year <= self.end.year <= 2099:
            raise ValueError("unsupported date range")
        if not 0 <= (self.end - self.start).days < 366:
            raise ValueError("date window must contain 1 to 366 calendar days")
        return self


@dataclass(frozen=True)
class RequestPlan:
    """Non-secret request description; authentication and transport are unimplemented."""

    provider: Provider
    path: str
    parameters: tuple[tuple[str, str], ...]
    method: Literal["GET", "POST"] = "GET"
    json_body: tuple[tuple[str, str], ...] = ()

    @property
    def query_string(self) -> str:
        return urlencode(self.parameters)


@dataclass(frozen=True)
class EodBatch:
    """Receipt metadata stays beside bars; there is no public-availability claim."""

    provider: Provider
    query: EodQuery
    bars: tuple[Bar, ...]
    observed_at: datetime
    raw_sha256: str
    adjustment: Literal["unknown", "unadjusted_requested"]
    timestamp_convention: str


def check_receipt(payload: bytes, query: EodQuery, observed_at: datetime) -> None:
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_PAYLOAD_BYTES:
        raise AdapterError("invalid payload size")
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise AdapterError("receipt timestamp must be timezone-aware")
    if query.end >= observed_at.astimezone(IST).date():
        raise AdapterError("only completed historical dates are supported")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(token: str) -> object:
    raise ValueError(f"unsupported JSON constant: {token}")


def loads_strict_json(payload: bytes) -> object:
    """Decode JSON with Decimal floats, duplicate-key rejection and no non-finite constants."""
    return json.loads(
        payload,
        parse_float=Decimal,
        parse_constant=_reject_constant,
        object_pairs_hook=_unique_object,
    )


def number(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError("invalid number")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("non-finite number")
    return result


def candle_numbers(values: list[object]) -> list[object]:
    """Require actual JSON numbers in a positional candle response."""
    if any(type(value) not in (int, Decimal) for value in values):
        raise ValueError("expected JSON candle numbers")
    return values


def make_bar(
    provider: Provider, query: EodQuery, on: date, prices: list[object], volume: object
) -> Bar:
    opening, high, low, close = (number(value) for value in prices)
    quantity = number(volume)
    if min(opening, high, low, close) <= 0 or not low <= min(opening, close):
        raise ValueError("invalid prices")
    if (
        high < max(opening, close)
        or not 0 <= quantity <= 9_223_372_036_854_775_807
        or quantity != quantity.to_integral_value()
    ):
        raise ValueError("invalid prices or volume")
    if not query.start <= on <= query.end:
        raise ValueError("bar outside request window")
    return Bar(
        isin=query.isin,
        on=on,
        open=opening,
        high=high,
        low=low,
        close=close,
        volume=int(quantity),
        source=provider,
    )


def finish(
    provider: Provider,
    query: EodQuery,
    payload: bytes,
    observed_at: datetime,
    bars: list[Bar],
    adjustment: Literal["unknown", "unadjusted_requested"],
    timestamp_convention: str,
) -> EodBatch:
    if not bars:
        raise AdapterError("empty history cannot establish coverage")
    if len({bar.on for bar in bars}) != len(bars):
        raise AdapterError("duplicate session in history")
    return EodBatch(
        provider,
        query,
        tuple(sorted(bars, key=lambda bar: bar.on)),
        observed_at.astimezone(UTC),
        sha256(payload).hexdigest(),
        adjustment,
        timestamp_convention,
    )
