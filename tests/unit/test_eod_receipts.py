"""Durable receipts tested using synthetic payloads and the real local object store."""

import json
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest

from sanjaya.core.object_store import IntegrityError, ObjectRef, ObjectStore
from sanjaya.ingest.exchange.eod import AdapterError, EodQuery
from sanjaya.ingest.exchange.receipts import ReceiptError, archive, restore

CSV = b"timestamp,open,high,low,close,volume\n2026-12-04T15:30:00,100,105,99,104,1000\n"
OBSERVED = datetime(2026, 12, 5, 3, tzinfo=UTC)
QUERY = EodQuery(
    isin="INE002A01018",
    exchange="NSE",
    symbol="FIXTURE",
    identity_reference="synthetic-v1",
    start=date(2026, 12, 1),
    end=date(2026, 12, 4),
)


def save(store: ObjectStore, observed_at: datetime = OBSERVED) -> ObjectRef:
    return archive(
        store,
        CSV,
        provider="truedata",
        query=QUERY,
        observed_at=observed_at,
        timestamp_convention="Asia/Kolkata",
    )


@pytest.mark.parametrize("provider", ["truedata", "globaldatafeeds", "upstox"])
def test_receipt_survives_reopening_and_reproduces_original_batch(
    tmp_path: Path, provider: str
) -> None:
    raw = CSV
    convention = "Asia/Kolkata"
    if provider == "globaldatafeeds":
        raw = json.dumps(
            {
                "OHLC": [
                    {
                        "OPEN": 100,
                        "HIGH": 105,
                        "LOW": 99,
                        "CLOSE": 104,
                        "TRADEDQTY": 1000,
                        "LASTTRADETIME": int(datetime(2026, 12, 4, 10, tzinfo=UTC).timestamp())
                        * 1000,
                    }
                ]
            }
        ).encode()
        convention = "milliseconds"
    elif provider == "upstox":
        raw = json.dumps(
            {
                "status": "success",
                "data": {"candles": [["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]},
            }
        ).encode()
        convention = "offset"
    reference = archive(
        ObjectStore(tmp_path),
        raw,
        provider=provider,
        query=QUERY,
        observed_at=OBSERVED,
        timestamp_convention=convention,
    )
    reopened = ObjectStore(tmp_path)
    result = restore(reopened, reference.digest)
    assert result.provider == provider
    assert result.query == QUERY
    assert result.bars[0].close == 104 and result.bars[0].volume == 1000
    assert result.observed_at == OBSERVED
    assert result.raw_sha256 == sha256(raw).hexdigest()
    assert reopened.get(result.raw_sha256) == raw
    assert len(list((tmp_path / "sha256").glob("*/*"))) == 2


def test_exact_retry_is_idempotent_and_later_receipt_preserves_context(tmp_path: Path) -> None:
    store = ObjectStore(tmp_path)
    original = save(store)
    assert save(store) == original
    later = save(store, OBSERVED + timedelta(hours=1))
    assert later.digest != original.digest
    assert restore(store, original.digest).observed_at == OBSERVED
    assert restore(store, later.digest).observed_at == OBSERVED + timedelta(hours=1)
    assert len(list((tmp_path / "sha256").glob("*/*"))) == 3


def test_invalid_payload_publishes_nothing(tmp_path: Path) -> None:
    store = ObjectStore(tmp_path)
    with pytest.raises(AdapterError):
        archive(
            store,
            b"bad response",
            provider="truedata",
            query=QUERY,
            observed_at=OBSERVED,
            timestamp_convention="UTC",
        )
    assert not list((tmp_path / "sha256").glob("*/*"))


@pytest.mark.parametrize(
    "provider, convention",
    [
        ("unknown", "UTC"),
        ("truedata", "milliseconds"),
        ("globaldatafeeds", "UTC"),
        ("upstox", "milliseconds"),
    ],
)
def test_invalid_dispatch_publishes_nothing(tmp_path: Path, provider: str, convention: str) -> None:
    store = ObjectStore(tmp_path)
    with pytest.raises(ReceiptError):
        archive(
            store,
            CSV,
            provider=provider,
            query=QUERY,
            observed_at=OBSERVED,
            timestamp_convention=convention,
        )
    assert not list((tmp_path / "sha256").glob("*/*"))


@pytest.mark.parametrize("convention", ["Asia/Kolkata", "UTC"])
def test_upstox_fallback_timestamp_conventions_roundtrip_via_receipts(
    tmp_path: Path, convention: str
) -> None:
    raw = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2026-12-04T00:00:00", 100, 105, 99, 104, 1000, 0]]},
        }
    ).encode()
    store = ObjectStore(tmp_path)
    ref = archive(
        store,
        raw,
        provider="upstox",
        query=QUERY,
        observed_at=OBSERVED,
        timestamp_convention=convention,
    )
    restored = restore(store, ref.digest)
    assert restored.timestamp_convention == convention
    assert restored.bars[0].on == date(2026, 12, 4)


def test_failed_receipt_publication_leaves_only_a_verified_raw_orphan(tmp_path: Path) -> None:
    class FailSecondPut(ObjectStore):
        def put(self, chunks: Iterable[bytes]) -> ObjectRef:
            content = b"".join(chunks)
            if content != CSV:
                raise OSError("synthetic publication interruption")
            return super().put([content])

    with pytest.raises(OSError, match="interruption"):
        save(FailSecondPut(tmp_path))
    store = ObjectStore(tmp_path)
    assert store.get(sha256(CSV).hexdigest()) == CSV
    assert len(list((tmp_path / "sha256").glob("*/*"))) == 1
    assert restore(store, save(store).digest).bars[0].close == 104


@pytest.mark.parametrize("target", ["raw", "receipt"])
def test_corruption_is_detected_on_restore(tmp_path: Path, target: str) -> None:
    store = ObjectStore(tmp_path)
    ref = save(store)
    digest = ref.digest if target == "receipt" else sha256(CSV).hexdigest()
    (tmp_path / "sha256" / digest[:2] / digest).write_bytes(b"corrupted")
    with pytest.raises(IntegrityError):
        restore(store, ref.digest)


def test_missing_raw_object_is_not_treated_as_empty_history(tmp_path: Path) -> None:
    store = ObjectStore(tmp_path)
    ref = save(store)
    digest = sha256(CSV).hexdigest()
    (tmp_path / "sha256" / digest[:2] / digest).unlink()
    with pytest.raises(FileNotFoundError):
        restore(store, ref.digest)


@pytest.mark.parametrize("field", ["format", "parser_revision", "raw_size", "bar", "adjustment"])
def test_checksum_valid_but_inconsistent_receipts_fail_closed(tmp_path: Path, field: str) -> None:
    store = ObjectStore(tmp_path)
    data = json.loads(store.get(save(store).digest))
    if field == "bar":
        data["batch"]["bars"][0]["close"] = "103"
    elif field == "adjustment":
        data["batch"]["adjustment"] = "unadjusted_requested"
    elif field == "raw_size":
        data[field] += 1
    else:
        data[field] = "unsupported"
    forged = store.put([json.dumps(data).encode()])
    with pytest.raises(ReceiptError):
        restore(store, forged.digest)


def test_duplicate_receipt_keys_and_malformed_content_are_refused(tmp_path: Path) -> None:
    store = ObjectStore(tmp_path)
    for raw in (b'{"format":"x","format":"y"}', b"synthetic-secret"):
        ref = store.put([raw])
        with pytest.raises(ReceiptError) as caught:
            restore(store, ref.digest)
        assert "synthetic-secret" not in str(caught.value)


@pytest.mark.parametrize("field", ["format", "parser_revision"])
def test_missing_persisted_version_fields_are_not_defaulted(tmp_path: Path, field: str) -> None:
    store = ObjectStore(tmp_path)
    data = json.loads(store.get(save(store).digest))
    del data[field]
    incomplete = store.put([json.dumps(data).encode()])
    with pytest.raises(ReceiptError):
        restore(store, incomplete.digest)
