"""Tests for Engine E6 citation-anchored filing chunker and fact grounding."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.docs.citations import (
    CitationError,
    bind_fact_to_citation,
    chunk_document,
    create_document_record,
    verify_citation_span,
)


def _ts(hour: int) -> datetime:
    return datetime(2026, 5, 10, hour, 0, tzinfo=UTC)


def test_chunk_document_preserves_full_coverage_and_verified_spans() -> None:
    text = (
        "Note 14: Maintenance capital expenditure for FY2026 stood at INR 412 crore, "
        "excluding brownfield smelter expansion of INR 980 crore disclosed in Note 15. "
        "Net cash and liquid investments closed at INR 1,850 crore."
    )
    doc = create_document_record(
        doc_id="AR2026-EXAM",
        symbol="EXAMPLE",
        filing_type="annual_report",
        published_at=_ts(9),
        known_at=_ts(10),
        raw_text=text,
    )
    chunks = chunk_document(doc, max_chars=80, overlap_chars=20)
    assert len(chunks) >= 3
    assert chunks[0].start_offset == 0
    assert chunks[-1].end_offset == len(text)
    for chunk in chunks:
        assert verify_citation_span(doc, chunk) is True


def test_bind_fact_to_citation_grounds_metric_verbatim() -> None:
    text = "Revenue from operations increased to INR 24,510 crore in FY2026 across India."
    doc = create_document_record(
        doc_id="Q4-TCS",
        symbol="TCS",
        filing_type="quarterly_result",
        published_at=_ts(15),
        known_at=_ts(16),
        raw_text=text,
    )
    (chunk,) = chunk_document(doc, max_chars=500, overlap_chars=50)
    fact = bind_fact_to_citation(
        doc,
        chunk,
        fact_id="F1",
        metric_name="revenue_inr_cr",
        value=Decimal("24510"),
        unit="inr_cr",
        period_label="FY2026",
        quote_excerpt="Revenue from operations increased to INR 24,510 crore",
    )
    assert fact.span_digest == chunk.span_digest
    assert fact.value == Decimal("24510")


def test_tamper_ungrounded_excerpt_and_pre_publication_known_at_rejected() -> None:
    with pytest.raises((CitationError, ValidationError)):
        create_document_record(
            doc_id="BAD-TIME",
            symbol="TCS",
            filing_type="annual_report",
            published_at=_ts(12),
            known_at=_ts(11),
            raw_text="Some valid filing content.",
        )

    doc = create_document_record(
        doc_id="DOC-1",
        symbol="INFY",
        filing_type="annual_report",
        published_at=_ts(10),
        known_at=_ts(11),
        raw_text="Operating cash flow was INR 12,340 crore in FY2026.",
    )
    (chunk,) = chunk_document(doc, max_chars=200, overlap_chars=20)

    # Wrong quote rejected cleanly
    with pytest.raises((CitationError, ValidationError)):
        bind_fact_to_citation(
            doc,
            chunk,
            fact_id="F_BAD",
            metric_name="ocf_inr_cr",
            value=Decimal("99999"),
            unit="inr_cr",
            period_label="FY2026",
            quote_excerpt="INR 99,999 crore",
        )

    # Altered doc no longer validates existing chunk
    other_doc = create_document_record(
        doc_id="DOC-1",
        symbol="INFY",
        filing_type="annual_report",
        published_at=_ts(10),
        known_at=_ts(11),
        raw_text="Operating cash flow was INR 11,000 crore in FY2026.",
    )
    assert verify_citation_span(other_doc, chunk) is False

    with pytest.raises(CitationError, match="max_chars"):
        chunk_document(doc, max_chars=True)

    with pytest.raises(CitationError, match="never float or bool"):
        bind_fact_to_citation(
            doc,
            chunk,
            fact_id="F_FLOAT",
            metric_name="ocf_inr_cr",
            value=12340.5,  # type: ignore[arg-type]
            unit="inr_cr",
            period_label="FY2026",
            quote_excerpt="INR 12,340 crore",
        )
