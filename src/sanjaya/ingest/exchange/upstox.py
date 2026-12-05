"""Upstox V3 daily cash-equity request plan and JSON decoder; no transport or token."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from urllib.parse import quote

from sanjaya.ingest.exchange.eod import (
    IST,
    AdapterError,
    EodBatch,
    EodQuery,
    RequestPlan,
    check_receipt,
    finish,
    loads_strict_json,
    make_bar,
    number,
)

UpstoxTimestampConvention = Literal["offset", "Asia/Kolkata", "UTC"]


def instrument_key(query: EodQuery) -> str:
    """Build the Upstox equity instrument key from the verified cash-equity context."""
    return f"{query.exchange}_EQ|{query.isin}"


def plan(query: EodQuery) -> RequestPlan:
    """Plan a V3 daily historical-candle GET request; contains no credentials."""
    encoded = quote(instrument_key(query), safe="")
    end = query.end.isoformat()
    start = query.start.isoformat()
    path = f"/v3/historical-candle/{encoded}/days/1/{end}/{start}"
    return RequestPlan("upstox", path, ())


def _json_number(value: object) -> int | Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        raise ValueError("expected JSON number")
    return value


def _parse_candle_stamp(raw: object, convention: UpstoxTimestampConvention) -> datetime:
    if not isinstance(raw, str) or ("t" not in raw.lower() and " " not in raw):
        raise ValueError("invalid candle timestamp")
    stamp = datetime.fromisoformat(raw)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        if convention == "offset":
            raise ValueError("candle timestamp requires timezone offset")
        zone = IST if convention == "Asia/Kolkata" else UTC
        stamp = stamp.replace(tzinfo=zone)
    return stamp


def decode(
    payload: bytes,
    query: EodQuery,
    *,
    observed_at: datetime,
    timestamp_timezone: UpstoxTimestampConvention = "offset",
) -> EodBatch:
    """Decode an Upstox V3 historical-candle JSON response.

    Official V3 candle documentation leaves split/bonus/dividend adjustment unspecified,
    so the batch retains ``adjustment="unknown"`` until verified against an entitled sample.
    """
    check_receipt(payload, query, observed_at)
    if timestamp_timezone not in ("offset", "Asia/Kolkata", "UTC"):
        raise AdapterError("unsupported timestamp convention")
    try:
        data = loads_strict_json(payload)
        if not isinstance(data, dict) or set(data) != {"status", "data"}:
            raise ValueError("unsupported response envelope")
        if data["status"] != "success":
            raise ValueError("non-success response status")
        inner = data["data"]
        if not isinstance(inner, dict) or set(inner) != {"candles"}:
            raise ValueError("unsupported data envelope")
        candles = inner["candles"]
        if not isinstance(candles, list):
            raise ValueError("invalid candles collection")
        bars = []
        for row in candles:
            if not isinstance(row, list) or len(row) != 7:
                raise ValueError("invalid candle tuple")
            stamp = _parse_candle_stamp(row[0], timestamp_timezone)
            prices: list[object] = [_json_number(cell) for cell in row[1:5]]
            volume = _json_number(row[5])
            open_interest = number(_json_number(row[6]))
            if (
                not 0 <= open_interest <= 9_223_372_036_854_775_807
                or open_interest != open_interest.to_integral_value()
            ):
                raise ValueError("invalid open interest")
            bars.append(
                make_bar(
                    "upstox",
                    query,
                    stamp.astimezone(IST).date(),
                    prices,
                    volume,
                )
            )
    except (ValueError, ArithmeticError, UnicodeError, KeyError, TypeError, RecursionError):
        raise AdapterError("invalid Upstox EOD JSON response") from None
    return finish("upstox", query, payload, observed_at, bars, "unknown", timestamp_timezone)
