"""Offline FYERS daily candle protocol for documented cash-equity series."""

import re
from datetime import UTC, datetime, timedelta

from sanjaya.ingest.exchange.eod import (
    IST,
    AdapterError,
    EodBatch,
    EodQuery,
    RequestPlan,
    candle_numbers,
    check_receipt,
    finish,
    loads_strict_json,
    make_bar,
)

_SERIES = {"NSE": {"EQ", "BE"}, "BSE": {"A", "T"}}
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _symbol(query: EodQuery) -> str:
    identifier = query.vendor_identifier
    if re.fullmatch(r"[A-Z0-9&._-]+", query.symbol) is None or identifier is None:
        raise AdapterError("FYERS requires a verified cash-equity symbol with series")
    prefix = f"{query.exchange}:{query.symbol}-"
    if (
        not identifier.startswith(prefix)
        or identifier[len(prefix) :] not in _SERIES[query.exchange]
    ):
        raise AdapterError("FYERS symbol must match the cash-equity venue, symbol and series")
    return identifier


def plan(query: EodQuery) -> RequestPlan:
    return RequestPlan(
        "fyers",
        "/data/history",
        (
            ("symbol", _symbol(query)),
            ("resolution", "1D"),
            ("date_format", "1"),
            ("range_from", query.start.isoformat()),
            ("range_to", query.end.isoformat()),
            ("cont_flag", "0"),
            ("oi_flag", "0"),
        ),
    )


def decode(payload: bytes, query: EodQuery, *, observed_at: datetime) -> EodBatch:
    _symbol(query)
    check_receipt(payload, query, observed_at)
    try:
        data = loads_strict_json(payload)
        if (
            not isinstance(data, dict)
            or not set(data) <= {"s", "code", "message", "candles"}
            or data.get("s") != "ok"
            or type(data.get("code")) is not int
            or data["code"] != 200
            or data.get("message", "") != ""
            or not isinstance(rows := data.get("candles"), list)
        ):
            raise ValueError("invalid response envelope")
        bars = []
        for row in rows:
            if not isinstance(row, list) or len(row) != 6 or type(row[0]) is not int:
                raise ValueError("invalid candle tuple")
            stamp = _EPOCH + timedelta(seconds=row[0])
            prices = candle_numbers(row[1:])
            bars.append(
                make_bar("fyers", query, stamp.astimezone(IST).date(), prices[:4], prices[4])
            )
    except (ValueError, ArithmeticError, TypeError, RecursionError):
        raise AdapterError("invalid FYERS EOD JSON response") from None
    return finish("fyers", query, payload, observed_at, bars, "unknown", "seconds")
