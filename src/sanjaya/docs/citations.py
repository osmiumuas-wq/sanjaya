"""Engine E6: deterministic citation-anchored filing chunker and fact grounding."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Digest64 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]


class CitationError(ValueError):
    """Raised when document digests, publication ordering, or citation spans fail checks."""


class DocumentRecord(BaseModel):
    """Point-in-time immutable filing text verified against its SHA-256 content digest."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: CleanStr
    symbol: CleanStr
    filing_type: CleanStr
    published_at: Clock
    known_at: Clock
    raw_text: str = Field(min_length=1)
    content_digest: Digest64

    @model_validator(mode="after")
    def _validate_document(self) -> Self:
        if not self.raw_text.strip():
            raise CitationError("raw_text must contain non-whitespace text")
        if self.known_at < self.published_at:
            raise CitationError("known_at cannot precede published_at")
        expected = sha256(self.raw_text.encode("utf-8")).hexdigest()
        if self.content_digest != expected:
            raise CitationError("content_digest does not match raw_text SHA-256")
        return self


class CitationChunk(BaseModel):
    """Exact character-offset slice of a verified DocumentRecord."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    chunk_id: CleanStr
    doc_id: CleanStr
    chunk_index: StrictInt = Field(ge=0)
    start_offset: StrictInt = Field(ge=0)
    end_offset: StrictInt = Field(gt=0)
    text: str = Field(min_length=1)
    span_digest: Digest64

    @model_validator(mode="after")
    def _validate_chunk(self) -> Self:
        if self.end_offset <= self.start_offset:
            raise CitationError("end_offset must exceed start_offset")
        if len(self.text) != (self.end_offset - self.start_offset):
            raise CitationError("chunk text length does not match offset span")
        expected = sha256(self.text.encode("utf-8")).hexdigest()
        if self.span_digest != expected:
            raise CitationError("span_digest does not match chunk text SHA-256")
        return self


class FiledFactRecord(BaseModel):
    """Extracted metric strictly anchored to an exact quote within a verified chunk."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fact_id: CleanStr
    doc_id: CleanStr
    chunk_id: CleanStr
    metric_name: CleanStr
    value: FiniteDecimal
    unit: CleanStr
    period_label: CleanStr
    quote_excerpt: str = Field(min_length=1, max_length=500)
    span_digest: Digest64


def create_document_record(
    *,
    doc_id: str,
    symbol: str,
    filing_type: str,
    published_at: datetime,
    known_at: datetime,
    raw_text: str,
) -> DocumentRecord:
    """Create a digest-verified DocumentRecord from raw filing text."""
    digest = sha256(raw_text.encode("utf-8")).hexdigest()
    return DocumentRecord(
        doc_id=doc_id,
        symbol=symbol,
        filing_type=filing_type,
        published_at=published_at,
        known_at=known_at,
        raw_text=raw_text,
        content_digest=digest,
    )


def chunk_document(
    doc: DocumentRecord,
    *,
    max_chars: int = 800,
    overlap_chars: int = 100,
) -> tuple[CitationChunk, ...]:
    """Deterministically slice ``doc.raw_text`` into overlapping citation-anchored chunks."""
    doc = DocumentRecord.model_validate(doc)
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise CitationError("max_chars must be integer >= 1")
    if (
        isinstance(overlap_chars, bool)
        or not isinstance(overlap_chars, int)
        or overlap_chars < 0
        or overlap_chars >= max_chars
    ):
        raise CitationError("overlap_chars must satisfy 0 <= overlap_chars < max_chars")

    step = max_chars - overlap_chars
    chunks: list[CitationChunk] = []
    start = 0
    idx = 0
    total_len = len(doc.raw_text)

    while start < total_len:
        end = min(start + max_chars, total_len)
        slice_text = doc.raw_text[start:end]
        chunks.append(
            CitationChunk(
                chunk_id=f"{doc.doc_id}:c{idx:04d}",
                doc_id=doc.doc_id,
                chunk_index=idx,
                start_offset=start,
                end_offset=end,
                text=slice_text,
                span_digest=sha256(slice_text.encode("utf-8")).hexdigest(),
            )
        )
        if end == total_len:
            break
        start += step
        idx += 1

    return tuple(chunks)


def verify_citation_span(doc: DocumentRecord, chunk: CitationChunk) -> bool:
    """Verify that ``chunk`` reproduces an untampered byte-for-byte span inside ``doc``."""
    try:
        doc = DocumentRecord.model_validate(doc)
        chunk = CitationChunk.model_validate(chunk)
    except ValueError:
        return False

    if chunk.doc_id != doc.doc_id:
        return False
    if chunk.end_offset > len(doc.raw_text):
        return False
    exact_slice = doc.raw_text[chunk.start_offset : chunk.end_offset]
    if exact_slice != chunk.text:
        return False
    return sha256(exact_slice.encode("utf-8")).hexdigest() == chunk.span_digest


def bind_fact_to_citation(
    doc: DocumentRecord,
    chunk: CitationChunk,
    *,
    fact_id: str,
    metric_name: str,
    value: Decimal,
    unit: str,
    period_label: str,
    quote_excerpt: str,
) -> FiledFactRecord:
    """Bind a numeric metric strictly to a verified citation span and verbatim excerpt."""
    if not verify_citation_span(doc, chunk):
        raise CitationError("chunk failed citation span verification against DocumentRecord")
    if not isinstance(value, Decimal) or not value.is_finite():
        raise CitationError("fact value must be a finite Decimal, never float or bool")
    if not quote_excerpt.strip() or quote_excerpt not in chunk.text:
        raise CitationError("quote_excerpt must appear verbatim inside verified chunk text")

    return FiledFactRecord(
        fact_id=fact_id,
        doc_id=doc.doc_id,
        chunk_id=chunk.chunk_id,
        metric_name=metric_name,
        value=value,
        unit=unit,
        period_label=period_label,
        quote_excerpt=quote_excerpt,
        span_digest=chunk.span_digest,
    )
