"""Synthetic protocol fixtures; no vendor data, accounts or network access."""

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from urllib.parse import parse_qs

import pytest
from pydantic import ValidationError

from sanjaya.ingest.exchange import globaldatafeeds as gd
from sanjaya.ingest.exchange import truedata as td
from sanjaya.ingest.exchange import upstox as up
from sanjaya.ingest.exchange.eod import AdapterError, EodQuery
from sanjaya.reconciliation import reconcile

RECEIVED = datetime(2026, 12, 5, 3, tzinfo=UTC)
CSV = b"timestamp,open,high,low,close,volume,oi\n2026-12-04T15:30:00,100,105,99,104,1000,0\n"
# 4 December 2026 15:30 IST, represented as UTC epoch milliseconds.
STAMP = int(datetime(2026, 12, 4, 10, tzinfo=UTC).timestamp()) * 1000


def query(**overrides: object) -> EodQuery:
    return EodQuery.model_validate(
        {
            "isin": "INE002A01018",
            "exchange": "NSE",
            "symbol": "FIXTURE&M",
            "identity_reference": "synthetic-mapping-v1",
            "start": "2026-12-01",
            "end": "2026-12-04",
            **overrides,
        }
    )


def payload(**overrides: object) -> bytes:
    return json.dumps(
        {
            "USERTAG": None,
            "OHLC": [
                {
                    "LASTTRADETIME": STAMP,
                    "OPEN": "100",
                    "HIGH": "105",
                    "LOW": "99",
                    "CLOSE": "104",
                    "TRADEDQTY": 1000,
                    "QUOTATIONLOT": 1,
                    "OPENINTEREST": 0,
                    **overrides,
                }
            ],
        }
    ).encode()


def test_eod_request_plans_are_explicit_and_credential_free() -> None:
    first = td.plan(query())
    assert first.path == "/getbars"
    assert parse_qs(first.query_string) == {
        "symbol": ["FIXTURE&M"],
        "interval": ["eod"],
        "response": ["csv"],
        "from": ["261201T00:00:00"],
        "to": ["261204T23:59:59"],
    }
    second = gd.plan(query())
    values = parse_qs(second.query_string)
    assert second.path == "/GetHistory/"
    assert values["instrumentIdentifier"] == ["FIXTURE&M"]
    assert values["periodicity"] == ["DAY"]
    assert values["period"] == ["1"]
    assert values["AdjustSplits"] == ["false"]
    assert values["from"] == [str(int(datetime(2026, 11, 30, 18, 30, tzinfo=UTC).timestamp()))]
    assert values["to"] == [str(int(datetime(2026, 12, 4, 18, 29, 59, tzinfo=UTC).timestamp()))]
    assert "accessKey" not in values
    assert first.method == second.method == "GET"


@pytest.mark.parametrize(
    "values",
    [
        {"isin": "bad"},
        {"exchange": "NFO"},
        {"asset_class": "future"},
        {"identity_reference": ""},
        {"symbol": "bad\nheader"},
        {"start": "2026-12-05"},
        {"start": "2024-01-01"},
    ],
)
def test_invalid_request_context_is_refused(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        query(**values)


def test_both_codecs_produce_comparable_bars_with_receipt_provenance() -> None:
    first = td.decode(CSV, query(), observed_at=RECEIVED, timestamp_timezone="Asia/Kolkata")
    raw = payload()
    second = gd.decode(raw, query(), observed_at=RECEIVED, timestamp_unit="milliseconds")
    assert first.bars[0].on == second.bars[0].on == date(2026, 12, 4)
    assert first.bars[0].close == second.bars[0].close == Decimal("104")
    assert first.bars[0].volume == second.bars[0].volume == 1000
    assert first.observed_at == second.observed_at == RECEIVED
    assert first.raw_sha256 == hashlib.sha256(CSV).hexdigest()
    assert second.raw_sha256 == hashlib.sha256(raw).hexdigest()
    assert first.adjustment == "unknown"
    assert second.adjustment == "unadjusted_requested"
    assert first.query == second.query == query()
    result = reconcile(first.bars, second.bars, as_of=date(2026, 12, 4))
    assert result.coverage == 1 and result.issues == ()


def test_explicit_epoch_units_and_timezone_conversion() -> None:
    seconds = gd.decode(
        payload(LASTTRADETIME=STAMP // 1000),
        query(),
        observed_at=RECEIVED,
        timestamp_unit="seconds",
    )
    assert seconds.bars[0].on == date(2026, 12, 4)
    with pytest.raises(AdapterError):
        gd.decode(payload(), query(), observed_at=RECEIVED, timestamp_unit="seconds")
    midnight = CSV.replace(b"2026-12-04T15:30:00", b"2026-12-03T20:00:00")
    result = td.decode(midnight, query(), observed_at=RECEIVED, timestamp_timezone="UTC")
    assert result.bars[0].on == date(2026, 12, 4)


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"permission denied: synthetic-secret",
        b"timestamp,open,high,low,close,volume\n",
        CSV.replace(b",1000,", b",1.5,"),
        CSV.replace(b",104,", b",NaN,"),
        CSV.replace(b",105,", b",101,"),
        CSV.replace(b"2026-12-04", b"2026-11-30"),
        CSV + CSV.split(b"\n")[1] + b"\n",
        CSV.replace(b"volume,oi", b"volume,volume"),
        CSV.replace(b",1000,0", b",1000,0,extra"),
    ],
)
def test_truedata_rejects_malformed_or_unusable_batches(raw: bytes) -> None:
    with pytest.raises(AdapterError) as caught:
        td.decode(raw, query(), observed_at=RECEIVED, timestamp_timezone="Asia/Kolkata")
    assert "synthetic-secret" not in str(caught.value)


@pytest.mark.parametrize(
    "raw",
    [
        b"{}",
        b'{"OHLC":[]}',
        b'{"Error":"synthetic-secret"}',
        b'{"OHLC":[],"OHLC":[]}',
        b'{"USERTAG":NaN,"OHLC":[{"OPEN":100,"HIGH":105,"LOW":99,"CLOSE":104,"TRADEDQTY":1000,"LASTTRADETIME":1796378400000}]}',
        payload(TRADEDQTY=1.5),
        payload(TRADEDQTY=True),
        payload(CLOSE="Infinity"),
        payload(LOW="106"),
        payload(LASTTRADETIME=0),
        payload(LASTTRADETIME=True),
        payload(LASTTRADETIME=STAMP + 86400000),
    ],
)
def test_globaldatafeeds_rejects_malformed_or_unusable_batches(raw: bytes) -> None:
    with pytest.raises(AdapterError) as caught:
        gd.decode(raw, query(), observed_at=RECEIVED, timestamp_unit="milliseconds")
    assert "synthetic-secret" not in str(caught.value)


@pytest.mark.parametrize("received", [datetime(2026, 12, 5), datetime(2026, 12, 4, tzinfo=UTC)])
def test_receipt_requires_timezone_and_completed_historical_dates(received: datetime) -> None:
    with pytest.raises(AdapterError):
        td.decode(CSV, query(), observed_at=received, timestamp_timezone="Asia/Kolkata")


def test_globaldatafeeds_duplicates_and_schema_errors_fail_whole_batch() -> None:
    data = json.loads(payload())
    data["OHLC"].append(data["OHLC"][0])
    with pytest.raises(AdapterError):
        gd.decode(
            json.dumps(data).encode(), query(), observed_at=RECEIVED, timestamp_unit="milliseconds"
        )
    data["OHLC"] = [{"LASTTRADETIME": STAMP}]
    with pytest.raises(AdapterError):
        gd.decode(
            json.dumps(data).encode(), query(), observed_at=RECEIVED, timestamp_unit="milliseconds"
        )


@pytest.mark.parametrize(
    "raw", [payload(TRADEDQTY="9223372036854775808"), payload(TRADEDQTY="1e100")]
)
def test_volume_outside_signed_64_bit_range_is_refused_before_integer_conversion(
    raw: bytes,
) -> None:
    with pytest.raises(AdapterError):
        gd.decode(raw, query(), observed_at=RECEIVED, timestamp_unit="milliseconds")


def test_oversized_payloads_are_refused_before_parsing() -> None:
    raw = b"x" * 2_000_001
    with pytest.raises(AdapterError, match="payload size"):
        td.decode(raw, query(), observed_at=RECEIVED, timestamp_timezone="Asia/Kolkata")
    with pytest.raises(AdapterError, match="payload size"):
        gd.decode(raw, query(), observed_at=RECEIVED, timestamp_unit="milliseconds")
    with pytest.raises(AdapterError, match="payload size"):
        up.decode(raw, query(), observed_at=RECEIVED)


def upstox_payload(
    *,
    candles: list[list[object]] | None = None,
    status: str = "success",
) -> bytes:
    if candles is None:
        candles = [["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]
    return json.dumps({"status": status, "data": {"candles": candles}}).encode()


def test_upstox_request_plan_uses_isin_key_and_reverse_date_order() -> None:
    nse = up.plan(query())
    assert nse.provider == "upstox"
    assert nse.method == "GET"
    assert nse.path == "/v3/historical-candle/NSE_EQ%7CINE002A01018/days/1/2026-12-04/2026-12-01"
    assert nse.parameters == ()
    assert nse.query_string == ""

    bse = up.plan(query(exchange="BSE"))
    assert bse.path == "/v3/historical-candle/BSE_EQ%7CINE002A01018/days/1/2026-12-04/2026-12-01"


def test_upstox_decode_produces_exact_decimals_and_reconciles_across_vendors() -> None:
    raw = json.dumps(
        {
            "status": "success",
            "data": {
                "candles": [
                    ["2026-12-04T00:00:00+05:30", 100.25, 105.5, 99.1, 104.75, 1000, 0],
                    ["2026-12-02T18:30:00+00:00", 98, 101, 97, 100, 900, 0],
                ]
            },
        }
    ).encode()
    batch = up.decode(raw, query(), observed_at=RECEIVED)
    assert batch.provider == "upstox"
    assert batch.adjustment == "unknown"
    assert batch.timestamp_convention == "offset"
    assert batch.observed_at == RECEIVED
    assert batch.raw_sha256 == hashlib.sha256(raw).hexdigest()
    assert [bar.on for bar in batch.bars] == [date(2026, 12, 3), date(2026, 12, 4)]
    assert batch.bars[1].open == Decimal("100.25")
    assert batch.bars[1].close == Decimal("104.75")
    assert batch.bars[1].volume == 1000

    td_batch = td.decode(CSV, query(), observed_at=RECEIVED, timestamp_timezone="Asia/Kolkata")
    up_single = up.decode(upstox_payload(), query(), observed_at=RECEIVED)
    result = reconcile(td_batch.bars, up_single.bars, as_of=date(2026, 12, 4))
    assert result.coverage == 1 and result.issues == ()


def test_upstox_timezone_handling_rejects_naive_when_offset_required() -> None:
    naive = upstox_payload(candles=[["2026-12-04T00:00:00", 100, 105, 99, 104, 1000, 0]])
    with pytest.raises(AdapterError):
        up.decode(naive, query(), observed_at=RECEIVED)
    with pytest.raises(AdapterError):
        up.decode(
            upstox_payload(candles=[["2026-12-04", 100, 105, 99, 104, 1000, 0]]),
            query(),
            observed_at=RECEIVED,
            timestamp_timezone="Asia/Kolkata",
        )
    with pytest.raises(AdapterError):
        up.decode(naive, query(), observed_at=RECEIVED, timestamp_timezone="PST")  # type: ignore[arg-type]
    zulu = upstox_payload(candles=[["2026-12-03t20:00:00Z", 100, 105, 99, 104, 1000, 0]])
    assert up.decode(zulu, query(), observed_at=RECEIVED).bars[0].on == date(2026, 12, 4)
    zulu_fallback = up.decode(
        zulu, query(), observed_at=RECEIVED, timestamp_timezone="Asia/Kolkata"
    )
    assert zulu_fallback.bars[0].on == date(2026, 12, 4)
    ist_batch = up.decode(naive, query(), observed_at=RECEIVED, timestamp_timezone="Asia/Kolkata")
    assert ist_batch.bars[0].on == date(2026, 12, 4)
    utc_midnight = upstox_payload(candles=[["2026-12-03T20:00:00", 100, 105, 99, 104, 1000, 0]])
    utc_batch = up.decode(utc_midnight, query(), observed_at=RECEIVED, timestamp_timezone="UTC")
    assert utc_batch.bars[0].on == date(2026, 12, 4)


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b'{"status":"error","errors":[{"error_code":"UDAPI100050","message":"synthetic-secret"}]}',
        b'{"status":"success","data":{"candles":[]}}',
        b'{"status":"partial","data":{"candles":[["2026-12-04T00:00:00+05:30",100,105,99,104,1000,0]]}}',
        b'{"status":"success","data":{"candles":[["2026-12-04T00:00:00+05:30",100,105,99,104,1000,0]],"extra":"synthetic-secret"}}',
        b'{"status":"success","status":"success","data":{"candles":[["2026-12-04T00:00:00+05:30",100,105,99,104,1000,0]]}}',
        b'{"status":"success","data":{"candles":[["2026-12-04T00:00:00+05:30",NaN,105,99,104,1000,0]]}}',
        upstox_payload(candles=[["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000]]),
        upstox_payload(candles=[["2026-12-04T00:00:00+05:30", "100", 105, 99, 104, 1000, 0]]),
        upstox_payload(candles=[["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, True, 0]]),
        upstox_payload(candles=[["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1.5, 0]]),
        upstox_payload(
            candles=[["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 9223372036854775808, 0]]
        ),
        upstox_payload(candles=[["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, -1]]),
        upstox_payload(candles=[["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, True]]),
        upstox_payload(candles=[["2026-12-04T00:00:00+05:30", 100, 105, 106, 104, 1000, 0]]),
        upstox_payload(candles=[["2026-11-30T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]),
        upstox_payload(
            candles=[
                ["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0],
                ["2026-12-04T15:30:00+05:30", 100, 105, 99, 104, 1000, 0],
            ]
        ),
    ],
)
def test_upstox_rejects_malformed_or_unusable_batches(raw: bytes) -> None:
    with pytest.raises(AdapterError) as caught:
        up.decode(raw, query(), observed_at=RECEIVED)
    assert "synthetic-secret" not in str(caught.value)
    assert "UDAPI100050" not in str(caught.value)
