from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange import angelone, fyers
from sanjaya.ingest.exchange.eod import AdapterError, EodQuery
from sanjaya.ingest.exchange.receipts import archive, restore

OBSERVED = datetime(2026, 12, 5, 4, tzinfo=UTC)
DAY = date(2026, 12, 4)
ANGEL = (
    b'{"status":true,"message":"SUCCESS","errorcode":"","data":'
    b'[["2026-12-04T00:00:00+05:30",100.05,106,99,104.01,900]]}'
)
FYERS = b'{"s":"ok","code":200,"message":"","candles":[[1796322600,100.05,106,99,104.01,900]]}'


def query(identifier: str, exchange: str = "NSE") -> EodQuery:
    return EodQuery.model_validate(
        {
            "isin": "INE002A01018",
            "exchange": exchange,
            "symbol": "FIXTURE",
            "identity_reference": "synthetic-dated-binding",
            "vendor_identifier": identifier,
            "start": DAY,
            "end": DAY,
        }
    )


def test_daily_wire_formats_use_distinct_vendor_identifiers() -> None:
    angel = angelone.plan(query("321"))
    assert angel.method == "POST"
    assert angel.path == "/rest/secure/angelbroking/historical/v1/getCandleData"
    assert dict(angel.json_body) == {
        "exchange": "NSE",
        "symboltoken": "321",
        "interval": "ONE_DAY",
        "fromdate": "2026-12-04 00:00",
        "todate": "2026-12-04 23:59",
    }
    history = fyers.plan(query("BSE:FIXTURE-A", "BSE"))
    assert history.method == "GET"
    assert history.path == "/data/history"
    assert dict(history.parameters) == {
        "symbol": "BSE:FIXTURE-A",
        "resolution": "1D",
        "date_format": "1",
        "range_from": "2026-12-04",
        "range_to": "2026-12-04",
        "cont_flag": "0",
        "oi_flag": "0",
    }


@pytest.mark.parametrize("value", ["BSE:FIXTURE-A", "NSE:OTHER-EQ", "NSE:FIXTURE-INDEX", "FIXTURE"])
def test_fyers_refuses_wrong_exchange_symbol_or_segment(value: str) -> None:
    with pytest.raises(AdapterError):
        fyers.plan(query(value))


def test_angel_requires_numeric_token() -> None:
    with pytest.raises(AdapterError):
        angelone.plan(query("FIXTURE"))


@pytest.mark.parametrize(
    ("provider", "convention", "identifier", "payload"),
    [("angelone", "offset", "321", ANGEL), ("fyers", "seconds", "NSE:FIXTURE-EQ", FYERS)],
)
def test_receipts_pin_provider_identifier_and_local_session(
    tmp_path: Path, provider: str, convention: str, identifier: str, payload: bytes
) -> None:
    result = archive(
        ObjectStore(tmp_path),
        payload,
        provider=provider,
        query=query(identifier),
        observed_at=OBSERVED,
        timestamp_convention=convention,
    )
    batch = restore(ObjectStore(tmp_path), result.digest)
    assert batch.query.vendor_identifier == identifier
    assert batch.bars[0].on == DAY
    assert batch.bars[0].close == Decimal("104.01")
    assert batch.adjustment == "unknown"


def test_refuse_false_success_and_naive_timestamp() -> None:
    for payload in (
        ANGEL.replace(b'"errorcode":""', b'"errorcode":"denied"'),
        ANGEL.replace(b"+05:30", b""),
    ):
        with pytest.raises(AdapterError):
            angelone.decode(payload, query("321"), observed_at=OBSERVED)
    for payload in (
        FYERS.replace(b'"code":200', b'"code":400'),
        FYERS.replace(b'"code":200', b'"code":200.0'),
        FYERS.replace(b'"message":""', b'"message":"partial"'),
        FYERS.replace(b'"message":""', b'"message":"","nextTime":1796409000'),
        FYERS.replace(b"1796322600", b"1796322600000"),
        FYERS.replace(b"104.01", b'"104.01"'),
    ):
        with pytest.raises(AdapterError):
            fyers.decode(payload, query("NSE:FIXTURE-EQ"), observed_at=OBSERVED)
    for payload in (
        ANGEL.replace(b'"message":"SUCCESS"', b'"message":"FAILED"'),
        ANGEL.replace(b'"errorcode":""', b'"errorcode":"","truncated":true'),
    ):
        with pytest.raises(AdapterError):
            angelone.decode(payload, query("321"), observed_at=OBSERVED)
