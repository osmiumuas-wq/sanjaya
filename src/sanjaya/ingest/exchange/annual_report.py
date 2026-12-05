"""Offline annual report segmentation, note extraction and YoY risk diff (T1.3 / E6 / 30.4).

Operates on normalized text pages (including OCR-flagged page inputs) so upstream
PDF/OCR engines such as docling remain unadmitted until their T0.5 disposition clears.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.filings import (
    ArchivedFiling,
    FilingMetadata,
    accept_filing,
    archive_filing,
)
from sanjaya.secmaster import SecurityMaster
from sanjaya.time_machine import Snapshot, TimeMachine

MAX_PAGE_NUMBER = 100_000

SectionKind = Literal[
    "management_discussion",
    "auditors_report",
    "related_party_schedule",
    "contingent_liabilities",
    "segment_reporting",
    "financial_statements",
    "risk_factors",
    "other",
]
AuditOpinion = Literal["unqualified", "qualified", "adverse", "disclaimer", "unknown"]
UnitScale = Literal["units", "thousands", "lakhs", "crores"]

_SCALE_MULTIPLIER: dict[UnitScale, Decimal] = {
    "units": Decimal("1"),
    "thousands": Decimal("1000"),
    "lakhs": Decimal("100000"),
    "crores": Decimal("10000000"),
}

_SECTION_PATTERNS: tuple[tuple[SectionKind, re.Pattern[str]], ...] = (
    ("auditors_report", re.compile(r"\bindependent\s+auditor'?s?\s+report\b", re.I)),
    ("management_discussion", re.compile(r"\bmanagement\s+discussion\s+and\s+analysis\b", re.I)),
    (
        "related_party_schedule",
        re.compile(r"\brelated\s+party\s+(?:transactions?|disclosures?)\b", re.I),
    ),
    ("contingent_liabilities", re.compile(r"\bcontingent\s+liabilities\b", re.I)),
    ("segment_reporting", re.compile(r"\bsegment\s+(?:reporting|information|revenue)\b", re.I)),
    ("risk_factors", re.compile(r"\brisks?\s+and\s+concerns\b|\brisk\s+factors\b", re.I)),
    ("financial_statements", re.compile(r"\bbalance\s+sheet\b|\bstatement\s+of\s+profit\b", re.I)),
)

_MONEY_RE = re.compile(r":\s*(?:INR|Rs\.?)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\b", re.I)
_NEGATED_TRUE_FAIR_RE = re.compile(
    r"\bdo(?:es)?\s+not\s+(?:give|present)\s+a?\s*true\s+and\s+fair\s+view\b"
    r"|\bnot\s+give\s+a\s+true\s+and\s+fair\s+view\b",
    re.I,
)


class AnnualReportError(ValueError):
    """Annual report input, unit scale or extraction invariant failed."""


class PageText(BaseModel):
    """One extracted page preserving provenance, scan status and unit scale."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    page: StrictInt = Field(ge=1, le=MAX_PAGE_NUMBER)
    text: str
    is_ocr_scan: bool = False
    unit_scale: UnitScale = "crores"


@dataclass(frozen=True)
class SectionSpan:
    """Contiguous page range localized for an E6 annual-report section."""

    kind: SectionKind
    start_page: int
    end_page: int
    text: str


@dataclass(frozen=True)
class DisclosedAmount:
    """One localized monetary note entry converted to canonical INR."""

    category: Literal["related_party", "contingent_liability"]
    label: str
    page: int
    raw_amount: Decimal
    unit_scale: UnitScale
    inr_amount: Decimal


@dataclass(frozen=True)
class RiskDiff:
    """Year-on-year comparison of risk clauses between two annual reports."""

    added: tuple[str, ...]
    removed: tuple[str, ...]
    unchanged: tuple[str, ...]


@dataclass(frozen=True)
class AnnotationScore:
    """Chapter 30.4 gold-set score across agreement, localisation, coverage and abstention."""

    expected_items: int
    matched_items: int
    localized_items: int
    abstained_items: int
    numeric_agreement: Decimal
    localisation_rate: Decimal
    coverage: Decimal


@dataclass(frozen=True)
class ParsedAnnualReport:
    """Structured E6 annual report extraction with provenance and CARO/audit signals."""

    filing_id: str
    provenance: str
    reuse_rights: str
    ocr_pages: int
    sections: tuple[SectionSpan, ...]
    audit_opinion: AuditOpinion
    emphasis_of_matter: bool
    caro_clauses: tuple[str, ...]
    disclosed_amounts: tuple[DisclosedAmount, ...]


def segment_annual_report(pages: Sequence[PageText]) -> tuple[SectionSpan, ...]:
    """Segment sequential report pages into typed section spans using observed page bounds."""
    if not pages:
        raise AnnualReportError("annual report must contain at least one page")
    expected_pages = [item.page for item in pages]
    if sorted(expected_pages) != expected_pages or len(set(expected_pages)) != len(expected_pages):
        raise AnnualReportError("page numbers must be strictly increasing")

    spans: list[SectionSpan] = []
    current_kind: SectionKind = "other"
    start_page = pages[0].page
    prev_page = pages[0].page
    buffer: list[str] = []

    for page in pages:
        detected: SectionKind | None = None
        for kind, pattern in _SECTION_PATTERNS:
            if pattern.search(page.text):
                detected = kind
                break
        if detected is not None and detected != current_kind:
            if buffer:
                spans.append(
                    SectionSpan(
                        kind=current_kind,
                        start_page=start_page,
                        end_page=prev_page,
                        text="\n".join(buffer).strip(),
                    )
                )
            current_kind = detected
            start_page = page.page
            buffer = [page.text]
        else:
            buffer.append(page.text)
        prev_page = page.page

    if buffer:
        spans.append(
            SectionSpan(
                kind=current_kind,
                start_page=start_page,
                end_page=prev_page,
                text="\n".join(buffer).strip(),
            )
        )
    return tuple(spans)


def _detect_audit_signals(
    spans: Sequence[SectionSpan],
) -> tuple[AuditOpinion, bool, tuple[str, ...]]:
    raw_text = "\n".join(span.text for span in spans if span.kind == "auditors_report")
    if not raw_text:
        return "unknown", False, ()
    collapsed = re.sub(r"\s+", " ", raw_text).lower()
    opinion: AuditOpinion = "unknown"
    if "adverse opinion" in collapsed or _NEGATED_TRUE_FAIR_RE.search(collapsed):
        opinion = "adverse"
    elif "disclaimer of opinion" in collapsed:
        opinion = "disclaimer"
    elif "qualified opinion" in collapsed or "except for the possible effects" in collapsed:
        opinion = "qualified"
    elif "true and fair view" in collapsed or "unmodified opinion" in collapsed:
        opinion = "unqualified"

    emphasis = "emphasis of matter" in collapsed
    caro: list[str] = []
    for line in raw_text.splitlines():
        cleaned = line.strip()
        if cleaned.lower().startswith("caro"):
            caro.append(cleaned)
    return opinion, emphasis, tuple(caro)


def _extract_amounts(
    pages: Sequence[PageText],
    spans: Sequence[SectionSpan],
) -> tuple[DisclosedAmount, ...]:
    results: list[DisclosedAmount] = []
    target_kinds: dict[SectionKind, Literal["related_party", "contingent_liability"]] = {
        "related_party_schedule": "related_party",
        "contingent_liabilities": "contingent_liability",
    }
    for span in spans:
        cat = target_kinds.get(span.kind)
        if cat is None:
            continue
        for page_obj in pages:
            if not span.start_page <= page_obj.page <= span.end_page:
                continue
            multiplier = _SCALE_MULTIPLIER[page_obj.unit_scale]
            for line in page_obj.text.splitlines():
                match = _MONEY_RE.search(line)
                if match is None:
                    continue
                label = line[: match.start()].strip(" -•\t")
                if not label:
                    continue
                try:
                    raw = Decimal(match.group(1).replace(",", ""))
                except InvalidOperation as error:
                    raise AnnualReportError(
                        f"malformed disclosed amount on page {page_obj.page}: {match.group(1)!r}"
                    ) from error
                results.append(
                    DisclosedAmount(
                        category=cat,
                        label=label,
                        page=page_obj.page,
                        raw_amount=raw,
                        unit_scale=page_obj.unit_scale,
                        inr_amount=raw * multiplier,
                    )
                )
    return tuple(results)


def parse_annual_report(
    filing_id: str,
    pages: Sequence[PageText],
    *,
    provenance: str,
    reuse_rights: str,
) -> ParsedAnnualReport:
    """Segment pages, extract audit/CARO flags and normalize note amounts to INR."""
    if not filing_id.strip():
        raise AnnualReportError("filing_id must be non-empty")
    if not provenance.strip() or not reuse_rights.strip():
        raise AnnualReportError("provenance and reuse_rights must be recorded explicitly")
    spans = segment_annual_report(pages)
    opinion, emphasis, caro = _detect_audit_signals(spans)
    amounts = _extract_amounts(pages, spans)
    ocr_pages = sum(1 for page in pages if page.is_ocr_scan)
    return ParsedAnnualReport(
        filing_id=filing_id.strip(),
        provenance=provenance.strip(),
        reuse_rights=reuse_rights.strip(),
        ocr_pages=ocr_pages,
        sections=spans,
        audit_opinion=opinion,
        emphasis_of_matter=emphasis,
        caro_clauses=caro,
        disclosed_amounts=amounts,
    )


def _risk_clauses(report: ParsedAnnualReport) -> tuple[str, ...]:
    lines: list[str] = []
    for span in report.sections:
        if span.kind != "risk_factors":
            continue
        for line in span.text.splitlines():
            cleaned = line.strip(" -•\t")
            if not cleaned:
                continue
            if re.search(r"\brisks?\b", cleaned, re.I) and len(cleaned.split()) <= 4:
                continue
            lines.append(cleaned)
    return tuple(dict.fromkeys(lines))


def diff_risk_sections(prior: ParsedAnnualReport, current: ParsedAnnualReport) -> RiskDiff:
    """Compute added, removed and unchanged risk-factor clauses across fiscal years."""
    prev = _risk_clauses(prior)
    curr = _risk_clauses(current)
    prev_set = set(prev)
    curr_set = set(curr)
    return RiskDiff(
        added=tuple(item for item in curr if item not in prev_set),
        removed=tuple(item for item in prev if item not in curr_set),
        unchanged=tuple(item for item in curr if item in prev_set),
    )


def score_gold_annotation(
    extracted: Sequence[DisclosedAmount],
    gold: Sequence[DisclosedAmount],
    *,
    abstained_labels: Sequence[str | tuple[str, str]] = (),
) -> AnnotationScore:
    """Score extracted amounts against a non-empty reviewed gold set cleanly."""
    if not gold:
        raise AnnualReportError("gold annotation set cannot be empty")
    gold_by_key: dict[tuple[str, str], DisclosedAmount] = {}
    for item in gold:
        key = (item.category, item.label)
        if key in gold_by_key:
            raise AnnualReportError(f"duplicate gold annotation key: {key}")
        gold_by_key[key] = item

    ext_by_key: dict[tuple[str, str], DisclosedAmount] = {}
    ambiguous_ext: set[tuple[str, str]] = set()
    for item in extracted:
        key = (item.category, item.label)
        if key in ext_by_key:
            ambiguous_ext.add(key)
        else:
            ext_by_key[key] = item

    abstained_pairs: set[tuple[str, str]] = {
        item for item in abstained_labels if isinstance(item, tuple)
    }
    abstained_plain: set[str] = {item for item in abstained_labels if isinstance(item, str)}

    expected = len(gold_by_key)
    matched = 0
    localized = 0
    covered = 0
    abstained_count = 0
    for key, ref in gold_by_key.items():
        if key in abstained_pairs or key[1] in abstained_plain:
            abstained_count += 1
            continue
        if key in ambiguous_ext:
            continue
        candidate = ext_by_key.get(key)
        if candidate is None:
            continue
        covered += 1
        if candidate.inr_amount == ref.inr_amount:
            matched += 1
        if candidate.page == ref.page:
            localized += 1

    return AnnotationScore(
        expected_items=expected,
        matched_items=matched,
        localized_items=localized,
        abstained_items=abstained_count,
        numeric_agreement=Decimal(matched) / Decimal(expected),
        localisation_rate=Decimal(localized) / Decimal(expected),
        coverage=Decimal(covered) / Decimal(expected),
    )


def accept_annual_report(
    store: ObjectStore,
    machine: TimeMachine,
    pages: Sequence[PageText],
    metadata: FilingMetadata,
    *,
    master: SecurityMaster,
    committed_at: datetime,
    provenance: str,
    reuse_rights: str,
) -> tuple[ArchivedFiling, ParsedAnnualReport, Snapshot]:
    """Parse an annual report, archive normalized pages, and commit to Time Machine."""
    parsed = parse_annual_report(
        metadata.filing_id,
        pages,
        provenance=provenance,
        reuse_rights=reuse_rights,
    )
    payload = json.dumps(
        {
            "filing_id": metadata.filing_id,
            "provenance": parsed.provenance,
            "reuse_rights": parsed.reuse_rights,
            "audit_opinion": parsed.audit_opinion,
            "pages": [page.model_dump(mode="json") for page in pages],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    quarantined = parsed.audit_opinion in {"adverse", "disclaimer"}
    archived = archive_filing(store, payload, metadata, master=master)
    snapshot = accept_filing(
        store,
        machine,
        archived.receipt_ref.digest,
        master=master,
        committed_at=committed_at,
        quarantined=quarantined,
        configuration_reference="annual-report-v0",
    )
    return archived, parsed, snapshot
