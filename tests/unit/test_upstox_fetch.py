from datetime import UTC, date, datetime, tzinfo
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import SecretStr

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange import upstox_fetch
from sanjaya.ingest.exchange.eod import MAX_PAYLOAD_BYTES, EodQuery
from sanjaya.ingest.exchange.receipts import restore

DAY = date(2026, 12, 4)
QUERY = EodQuery(
    isin="INE002A01018",
    exchange="BSE",
    symbol="FIXTURE",
    identity_reference="fixture-v1",
    start=DAY,
    end=DAY,
)
RAW = (
    b'{"status":"success","data":{"candles":[["2026-12-04T00:00:00+05:30",100,106,99,104,900,0]]}}'
)
OBSERVED = datetime(2026, 12, 5, 4, tzinfo=UTC)


@pytest.fixture
def connection(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return OBSERVED.astimezone(tz)

    monkeypatch.setattr(upstox_fetch, "datetime", FixedClock)
    constructor = MagicMock()
    monkeypatch.setattr(upstox_fetch, "HTTPSConnection", constructor)
    response = constructor.return_value.getresponse.return_value.__enter__.return_value
    response.status = 200
    response.length = len(RAW)
    response.headers.get_content_type.return_value = "application/json"
    response.getheader.return_value = None
    response.read.return_value = RAW
    return constructor


def test_owner_command_fetches_and_reopens_receipt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], connection: MagicMock
) -> None:
    config = tmp_path / ".env"
    config.write_text("UPSTOX_ANALYTICS_TOKEN=synthetic-token\n", encoding="utf-8")
    assert (
        upstox_fetch.main(
            [
                "--env-file",
                str(config),
                "--store",
                str(tmp_path),
                "--exchange",
                "BSE",
                "--isin",
                QUERY.isin,
                "--symbol",
                QUERY.symbol,
                "--identity-reference",
                QUERY.identity_reference,
                "--start",
                DAY.isoformat(),
                "--end",
                DAY.isoformat(),
            ]
        )
        == 0
    )
    receipt = restore(ObjectStore(tmp_path), capsys.readouterr().out.strip())
    assert receipt.query == QUERY
    assert receipt.bars[0].close == 104
    assert receipt.observed_at == OBSERVED
    assert connection.call_args.args == ("api.upstox.com",)
    request = connection.return_value.request
    request.assert_called_once()
    assert request.call_args.args == (
        "GET",
        "/v3/historical-candle/BSE_EQ%7CINE002A01018/days/1/2026-12-04/2026-12-04",
    )
    assert request.call_args.kwargs["headers"]["Authorization"] == "Bearer synthetic-token"
    connection.return_value.close.assert_called_once()


@pytest.mark.parametrize("fault", ["redirect", "wrong_type", "too_large", "truncated", "secret"])
def test_transport_rejects_invalid_responses_without_publication(
    tmp_path: Path, connection: MagicMock, fault: str
) -> None:
    response = connection.return_value.getresponse.return_value.__enter__.return_value
    if fault == "redirect":
        response.status = 302
        response.getheader.return_value = "https://unrelated.invalid/"
    elif fault == "wrong_type":
        response.headers.get_content_type.return_value = "text/html"
    elif fault == "too_large":
        response.length = None
        response.read.return_value = b"x" * (MAX_PAYLOAD_BYTES + 1)
    elif fault == "truncated":
        response.length = len(RAW) + 1
    else:
        connection.return_value.request.side_effect = OSError("synthetic-secret")
    with pytest.raises(upstox_fetch.FetchError) as error:
        upstox_fetch.fetch_receipt(ObjectStore(tmp_path), QUERY, SecretStr("synthetic-token"))
    assert "synthetic-secret" not in str(error.value)
    assert not list((tmp_path / "sha256").glob("*/*"))
    connection.assert_called_once()
    connection.return_value.close.assert_called_once()


def test_empty_or_malformed_credentials_stop_before_connecting(
    tmp_path: Path, connection: MagicMock
) -> None:
    store = ObjectStore(tmp_path)
    for token in ("", "synthetic\nvalue"):
        with pytest.raises(upstox_fetch.FetchError):
            upstox_fetch.fetch_receipt(store, QUERY, SecretStr(token))
    connection.assert_not_called()


def test_same_day_history_stops_before_connecting(tmp_path: Path, connection: MagicMock) -> None:
    open_window = EodQuery.model_validate({**QUERY.model_dump(), "end": date(2026, 12, 5)})
    with pytest.raises(upstox_fetch.FetchError, match="completed historical dates"):
        upstox_fetch.fetch_receipt(ObjectStore(tmp_path), open_window, SecretStr("synthetic-token"))
    connection.assert_not_called()


def test_tls_context_ignores_sslkeylogfile_and_rejects_ambiguous_framing(
    tmp_path: Path, connection: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "should_not_exist.keylog"))
    response = connection.return_value.getresponse.return_value.__enter__.return_value
    response.headers.get_all.side_effect = lambda key: (
        ["application/json", "text/html"] if key == "Content-Type" else []
    )
    with pytest.raises(upstox_fetch.FetchError, match="ambiguous Content-Type"):
        upstox_fetch.fetch_receipt(ObjectStore(tmp_path), QUERY, SecretStr("synthetic-token"))
    ctx = connection.call_args.kwargs["context"]
    assert getattr(ctx, "keylog_filename", None) is None
    assert not (tmp_path / "should_not_exist.keylog").exists()
