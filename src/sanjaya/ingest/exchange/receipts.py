"""Immutable offline EOD receipts; no entitlement or Time Machine acceptance is implied."""

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sanjaya.core.object_store import ObjectRef, ObjectStore
from sanjaya.ingest.exchange import angelone, fyers, globaldatafeeds, truedata, upstox
from sanjaya.ingest.exchange.eod import EodBatch, EodQuery

# Bump this when a codec's interpretation changes. Old revisions must get an
# explicit migration/replay implementation, never silent reinterpretation.
PARSER_REVISION = "vendor-eod-v1"
MAX_RECEIPT_BYTES = 2_000_000


class ReceiptError(ValueError):
    """A receipt cannot reproduce its pinned response; payload values are omitted."""


class _Receipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    format: Literal["sanjaya-eod-receipt-v1"]
    parser_revision: str
    raw_size: int = Field(gt=0, strict=True)
    batch: EodBatch


def _decode(
    payload: bytes,
    provider: str,
    query: EodQuery,
    observed_at: datetime,
    timestamp_convention: str,
) -> EodBatch:
    if provider == "truedata" and timestamp_convention in ("Asia/Kolkata", "UTC"):
        return truedata.decode(
            payload, query, observed_at=observed_at, timestamp_timezone=timestamp_convention
        )
    if provider == "globaldatafeeds" and timestamp_convention in ("seconds", "milliseconds"):
        return globaldatafeeds.decode(
            payload, query, observed_at=observed_at, timestamp_unit=timestamp_convention
        )
    if provider == "upstox" and timestamp_convention in ("offset", "Asia/Kolkata", "UTC"):
        return upstox.decode(
            payload, query, observed_at=observed_at, timestamp_timezone=timestamp_convention
        )
    if provider == "angelone" and timestamp_convention == "offset":
        return angelone.decode(payload, query, observed_at=observed_at)
    if provider == "fyers" and timestamp_convention == "seconds":
        return fyers.decode(payload, query, observed_at=observed_at)
    raise ReceiptError("unsupported provider or timestamp convention")


def archive(
    store: ObjectStore,
    payload: bytes,
    *,
    provider: str,
    query: EodQuery,
    observed_at: datetime,
    timestamp_convention: str,
) -> ObjectRef:
    """Decode first, publish raw then receipt, returning the immutable receipt handle.

    A failed receipt publication may leave an unreferenced raw object. It never
    returns a success handle for a partial write. Exact retries converge.
    """
    batch = _decode(payload, provider, query, observed_at, timestamp_convention)
    receipt = _Receipt(
        format="sanjaya-eod-receipt-v1",
        parser_revision=PARSER_REVISION,
        raw_size=len(payload),
        batch=batch,
    )
    encoded = json.dumps(
        receipt.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    if len(encoded) > MAX_RECEIPT_BYTES:
        raise ReceiptError("receipt exceeds size limit")
    store.put([payload])
    return store.put([encoded])


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate receipt key")
        result[key] = value
    return result


def restore(store: ObjectStore, receipt_digest: str) -> EodBatch:
    """Verify receipt and raw checksums, then reproduce the recorded normalised batch.

    Absence/corruption remains an ObjectStore error. A checksum does not prove
    who wrote a receipt, entitlement, source identity or historical completeness.
    """
    encoded = store.get(receipt_digest)
    try:
        if len(encoded) > MAX_RECEIPT_BYTES:
            raise ValueError("receipt size limit")
        receipt = _Receipt.model_validate(json.loads(encoded, object_pairs_hook=_unique_object))
        if receipt.parser_revision != PARSER_REVISION:
            raise ValueError("unsupported parser revision")
    except (ValueError, TypeError, RecursionError):
        raise ReceiptError("invalid or unsupported EOD receipt") from None

    try:
        raw = store.get(receipt.batch.raw_sha256)
    except ValueError:
        raise ReceiptError("invalid raw object reference") from None
    if len(raw) != receipt.raw_size:
        raise ReceiptError("raw response size does not match receipt")
    try:
        batch = _decode(
            raw,
            receipt.batch.provider,
            receipt.batch.query,
            receipt.batch.observed_at,
            receipt.batch.timestamp_convention,
        )
        if batch != receipt.batch:
            raise ValueError("replay differs")
    except (ValueError, TypeError, OverflowError):
        raise ReceiptError("receipt does not reproduce the stored response") from None
    return batch
