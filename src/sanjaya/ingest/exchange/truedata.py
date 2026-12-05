"""TrueData EOD request plan and provisional CSV decoder; see docs/vendor-eod-adapters.md."""

import csv
from datetime import UTC, datetime
from io import StringIO
from typing import Literal

from sanjaya.ingest.exchange.eod import (
    IST,
    AdapterError,
    EodBatch,
    EodQuery,
    RequestPlan,
    check_receipt,
    finish,
    make_bar,
)


def plan(query: EodQuery) -> RequestPlan:
    return RequestPlan(
        "truedata",
        "/getbars",
        (
            ("symbol", query.symbol),
            ("from", query.start.strftime("%y%m%dT00:00:00")),
            ("to", query.end.strftime("%y%m%dT23:59:59")),
            ("interval", "eod"),
            ("response", "csv"),
        ),
    )


def decode(
    payload: bytes,
    query: EodQuery,
    *,
    observed_at: datetime,
    timestamp_timezone: Literal["Asia/Kolkata", "UTC"],
) -> EodBatch:
    """Decode an uncompressed CSV response; caller must confirm the naive timestamp zone."""
    check_receipt(payload, query, observed_at)
    if timestamp_timezone not in ("Asia/Kolkata", "UTC"):
        raise AdapterError("unsupported timestamp timezone")
    try:
        rows = csv.reader(StringIO(payload.decode("utf-8-sig")), strict=True)
        header = [column.strip().lower() for column in next(rows)]
        required = {"timestamp", "open", "high", "low", "close", "volume"}
        if (
            len(header) != len(set(header))
            or not required <= set(header)
            or set(header) - required - {"oi", "openinterest"}
        ):
            raise ValueError("unsupported CSV schema")
        bars = []
        for row in rows:
            if len(row) != len(header):
                raise ValueError("invalid row width")
            values = dict(zip(header, row, strict=True))
            stamp = datetime.fromisoformat(values["timestamp"])
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=IST if timestamp_timezone == "Asia/Kolkata" else UTC)
            bars.append(
                make_bar(
                    "truedata",
                    query,
                    stamp.astimezone(IST).date(),
                    [values[field] for field in ("open", "high", "low", "close")],
                    values["volume"],
                )
            )
    except (ValueError, ArithmeticError, UnicodeError, StopIteration, csv.Error):
        raise AdapterError("invalid TrueData EOD CSV response") from None
    return finish("truedata", query, payload, observed_at, bars, "unknown", timestamp_timezone)
