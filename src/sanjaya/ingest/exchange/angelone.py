"""Offline SmartAPI daily candle protocol."""

import re
from datetime import datetime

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


def _symbol_token(query: EodQuery) -> str:
    token = query.vendor_identifier
    if token is None or re.fullmatch(r"[0-9]{1,16}", token) is None:
        raise AdapterError("Angel One requires a verified cash-equity symbol token")
    return token


def plan(query: EodQuery) -> RequestPlan:
    return RequestPlan(
        "angelone",
        "/rest/secure/angelbroking/historical/v1/getCandleData",
        (),
        method="POST",
        json_body=(
            ("exchange", query.exchange),
            ("symboltoken", _symbol_token(query)),
            ("interval", "ONE_DAY"),
            ("fromdate", f"{query.start.isoformat()} 00:00"),
            ("todate", f"{query.end.isoformat()} 23:59"),
        ),
    )


def decode(payload: bytes, query: EodQuery, *, observed_at: datetime) -> EodBatch:
    _symbol_token(query)
    check_receipt(payload, query, observed_at)
    try:
        data = loads_strict_json(payload)
        if (
            not isinstance(data, dict)
            or not set(data) <= {"status", "message", "errorcode", "data"}
            or data.get("status") is not True
            or data.get("message", "SUCCESS") != "SUCCESS"
            or data.get("errorcode") != ""
            or not isinstance(rows := data.get("data"), list)
        ):
            raise ValueError("invalid response envelope")
        bars = []
        for row in rows:
            if not isinstance(row, list) or len(row) != 6 or not isinstance(row[0], str):
                raise ValueError("invalid candle tuple")
            stamp = datetime.fromisoformat(row[0])
            if stamp.utcoffset() is None:
                raise ValueError("candle timestamp requires an offset")
            prices = candle_numbers(row[1:])
            bars.append(
                make_bar("angelone", query, stamp.astimezone(IST).date(), prices[:4], prices[4])
            )
    except (ValueError, ArithmeticError, TypeError, RecursionError):
        raise AdapterError("invalid Angel One EOD JSON response") from None
    return finish("angelone", query, payload, observed_at, bars, "unknown", "offset")
