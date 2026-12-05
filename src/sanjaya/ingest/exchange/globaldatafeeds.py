"""Global Datafeeds EOD request plan and JSON decoder; no live endpoint is assumed."""

import json
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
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
    start = datetime.combine(query.start, time.min, tzinfo=IST)
    end = datetime.combine(query.end, time(23, 59, 59), tzinfo=IST)
    return RequestPlan(
        "globaldatafeeds",
        "/GetHistory/",
        (
            ("exchange", query.exchange),
            ("instrumentIdentifier", query.symbol),
            ("periodicity", "DAY"),
            ("period", "1"),
            ("from", str(int(start.timestamp()))),
            ("to", str(int(end.timestamp()))),
            ("max", "0"),
            ("AdjustSplits", "false"),
        ),
    )


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def decode(
    payload: bytes,
    query: EodQuery,
    *,
    observed_at: datetime,
    timestamp_unit: Literal["seconds", "milliseconds"],
) -> EodBatch:
    """Require an explicit epoch unit: vendor prose and examples disagree."""
    check_receipt(payload, query, observed_at)
    if timestamp_unit not in ("seconds", "milliseconds"):
        raise AdapterError("unsupported timestamp unit")
    try:
        data = json.loads(payload, parse_float=Decimal, object_pairs_hook=_object)
        if not isinstance(data, dict) or set(data) - {"OHLC", "USERTAG"}:
            raise ValueError("unsupported response envelope")
        rows = data["OHLC"]
        if not isinstance(rows, list):
            raise ValueError("invalid history rows")
        bars = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("invalid history row")
            epoch = row["LASTTRADETIME"]
            if type(epoch) is not int:
                raise ValueError("invalid epoch")
            delta = (
                timedelta(milliseconds=epoch)
                if timestamp_unit == "milliseconds"
                else timedelta(seconds=epoch)
            )
            stamp = datetime(1970, 1, 1, tzinfo=UTC) + delta
            bars.append(
                make_bar(
                    "globaldatafeeds",
                    query,
                    stamp.astimezone(IST).date(),
                    [row[field] for field in ("OPEN", "HIGH", "LOW", "CLOSE")],
                    row["TRADEDQTY"],
                )
            )
    except (ValueError, ArithmeticError, UnicodeError, KeyError, TypeError, RecursionError):
        raise AdapterError("invalid Global Datafeeds EOD JSON response") from None
    return finish(
        "globaldatafeeds", query, payload, observed_at, bars, "unadjusted_requested", timestamp_unit
    )
