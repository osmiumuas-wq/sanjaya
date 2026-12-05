"""Offline XBRL results parser v0 for Indian equity filings (T1.2 / Chapter 30.4).

Uses Python's standard library XML parser with explicit DTD/entity rejection and pinned
local taxonomy definitions. Unadmitted dependencies such as Arelle remain excluded under T0.5.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Literal

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.filings import (
    AccountingBasis,
    ArchivedFiling,
    AuditStatus,
    FilingMetadata,
    accept_filing,
    archive_filing,
    detect_filing_discrepancy,
)
from sanjaya.quality import Issue
from sanjaya.secmaster import SecurityMaster
from sanjaya.time_machine import Snapshot, TimeMachine

XBRLI_NS = "http://www.xbrl.org/2003/instance"
XBRLDI_NS = "http://xbrl.org/2006/xbrldi"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
XML_NS = "http://www.w3.org/XML/1998/namespace"
LINK_NS = "http://www.xbrl.org/2003/linkbase"

TAXONOMY_PARSER_REVISION = "sanjaya-xbrl-v1"
MAX_XBRL_BYTES = 20_000_000

PeriodKind = Literal["instant", "duration"]
PeriodSpan = Literal["instant", "quarter", "half_year", "nine_months", "annual", "other"]

_BSE_NS = "http://www.bseindia.com/xbrl/indas/2025"
_NSE_NS = "http://www.nseindia.com/xbrl/indas/2025"

_DEFAULT_CONCEPTS: dict[str, str] = {
    f"{_BSE_NS}#RevenueFromOperations": "revenue_from_operations",
    f"{_BSE_NS}#OtherIncome": "other_income",
    f"{_BSE_NS}#TotalIncome": "total_income",
    f"{_BSE_NS}#ProfitLossForPeriod": "profit_for_period",
    f"{_BSE_NS}#BasicEarningsPerShare": "basic_eps",
    f"{_BSE_NS}#NatureOfReportStandaloneConsolidated": "reporting_basis",
    f"{_BSE_NS}#WhetherResultsAreAuditedOrUnaudited": "audit_status",
    f"{_NSE_NS}#RevenueFromOperations": "revenue_from_operations",
    f"{_NSE_NS}#OtherIncome": "other_income",
    f"{_NSE_NS}#TotalIncome": "total_income",
    f"{_NSE_NS}#ProfitLossForPeriod": "profit_for_period",
    f"{_NSE_NS}#BasicEarningsPerShare": "basic_eps",
    f"{_NSE_NS}#NatureOfReportStandaloneConsolidated": "reporting_basis",
    f"{_NSE_NS}#WhetherResultsAreAuditedOrUnaudited": "audit_status",
}


class XbrlError(ValueError):
    """XBRL syntax, entity/DTD safety, unit, context or taxonomy verification failed."""


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_bundle_sha256(
    bundle_id: str,
    version: str,
    allowed_namespaces: Sequence[str],
    concept_map: Mapping[str, str],
) -> str:
    """Compute a deterministic SHA-256 pin over taxonomy bundle definitions."""
    material = _canonical_json(
        {
            "bundle_id": bundle_id,
            "version": version,
            "allowed_namespaces": sorted(set(allowed_namespaces)),
            "concept_map": dict(sorted(concept_map.items())),
        }
    ).encode("utf-8")
    return sha256(material).hexdigest()


@dataclass(frozen=True)
class TaxonomyBundle:
    """Offline pinned taxonomy contract mapping expanded names to SANJAYA concepts."""

    bundle_id: str
    version: str
    allowed_namespaces: tuple[str, ...]
    concept_map: Mapping[str, str]
    schema_sha256: str

    def __post_init__(self) -> None:
        if not self.bundle_id.strip() or not self.version.strip():
            raise XbrlError("taxonomy bundle_id and version must be non-empty")
        expected = compute_bundle_sha256(
            self.bundle_id, self.version, self.allowed_namespaces, self.concept_map
        )
        if self.schema_sha256 != expected:
            raise XbrlError("taxonomy bundle schema_sha256 pin mismatch")


DEFAULT_IND_AS_BUNDLE = TaxonomyBundle(
    bundle_id="ind-as-cash-equity-v0",
    version="2025-04-01",
    allowed_namespaces=(
        "http://www.bseindia.com/xbrl/indas/2025",
        "http://www.nseindia.com/xbrl/indas/2025",
    ),
    concept_map=_DEFAULT_CONCEPTS,
    schema_sha256=compute_bundle_sha256(
        "ind-as-cash-equity-v0",
        "2025-04-01",
        (
            "http://www.bseindia.com/xbrl/indas/2025",
            "http://www.nseindia.com/xbrl/indas/2025",
        ),
        _DEFAULT_CONCEPTS,
    ),
)


@dataclass(frozen=True)
class XbrlDimension:
    """Explicit or typed dimension attached to an XBRL context."""

    kind: Literal["explicit", "typed"]
    axis: str
    value: str


@dataclass(frozen=True)
class XbrlContext:
    """Parsed XBRL context identifying entity, period span and sorted dimensions."""

    context_id: str
    entity_scheme: str
    entity_identifier: str
    period_kind: PeriodKind
    period_start: date
    period_end: date
    period_span: PeriodSpan
    dimensions: tuple[XbrlDimension, ...]


@dataclass(frozen=True)
class XbrlFact:
    """Normalized Chapter 30.4 XBRL fact preserving scale, decimals, nil and location."""

    source_locator: str
    concept: str
    expanded_concept: str
    context_id: str
    entity_scheme: str
    entity_identifier: str
    period_kind: PeriodKind
    period_start: date
    period_end: date
    period_span: PeriodSpan
    unit: str | None
    dimensions: tuple[XbrlDimension, ...]
    language: str | None
    raw_text: str | None
    numeric_value: Decimal | None
    scale: int
    decimals: int | Literal["INF"] | None
    is_nil: bool

    @property
    def identity_key(
        self,
    ) -> tuple[
        str,
        str,
        date,
        date,
        str | None,
        tuple[XbrlDimension, ...],
        str | None,
    ]:
        return (
            self.entity_identifier,
            self.expanded_concept,
            self.period_start,
            self.period_end,
            self.unit,
            self.dimensions,
            self.language,
        )


@dataclass(frozen=True)
class ParsedXbrlReport:
    """Complete parsed XBRL document with deduplication and duplicate-conflict quarantine."""

    bundle_id: str
    bundle_version: str
    schema_sha256: str
    basis: AccountingBasis
    audit_status: AuditStatus
    contexts: Mapping[str, XbrlContext]
    units: Mapping[str, str]
    clean_facts: tuple[XbrlFact, ...]
    quarantined_facts: tuple[XbrlFact, ...]
    issues: tuple[Issue, ...]


@dataclass(frozen=True)
class PdfAssertion:
    """Independently timestamped PDF extraction assertion for cross-format reconciliation."""

    filing_id: str
    concept: str
    period_start: date
    period_end: date
    basis: AccountingBasis
    audit_status: AuditStatus
    numeric_value: Decimal | None = None
    decimals: int | None = None
    page: int = 1


def _split_tag(tag: str) -> tuple[str, str]:
    if tag.startswith("{") and "}" in tag:
        ns, local = tag[1:].split("}", 1)
        return ns, local
    return "", tag


def _classify_duration(start: date, end: date) -> PeriodSpan:
    days = (end - start).days + 1
    if 80 <= days <= 100:
        return "quarter"
    if 170 <= days <= 195:
        return "half_year"
    if 260 <= days <= 285:
        return "nine_months"
    if 350 <= days <= 370:
        return "annual"
    return "other"


def _parse_safe_xml(payload: bytes) -> ET.Element:
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_XBRL_BYTES:
        raise XbrlError("XBRL payload must be non-empty bytes within size limit")
    head = payload[:65536].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
        raise XbrlError("DOCTYPE and ENTITY declarations are forbidden in XBRL documents")
    if re.search(rb"<!(?:DOCTYPE|ENTITY)\b", payload, re.IGNORECASE):
        raise XbrlError("DOCTYPE and ENTITY declarations are forbidden in XBRL documents")
    try:
        # DTD and ENTITY declarations were rejected above; no external entities can load.
        root = ET.fromstring(payload)  # noqa: S314
    except ET.ParseError as error:
        raise XbrlError(f"malformed XBRL XML: {error}") from error
    ns, local = _split_tag(root.tag)
    if ns != XBRLI_NS or local != "xbrl":
        raise XbrlError("root element must be xbrli:xbrl")
    return root


def _parse_dimensions(element: ET.Element) -> tuple[XbrlDimension, ...]:
    dims: list[XbrlDimension] = []
    for child in element:
        ns, local = _split_tag(child.tag)
        if ns != XBRLDI_NS:
            continue
        axis = child.attrib.get("dimension", "").strip()
        if not axis:
            raise XbrlError("dimension member lacks dimension attribute")
        if local == "explicitMember":
            val = (child.text or "").strip()
            if not val:
                raise XbrlError(f"explicitMember on {axis} is empty")
            dims.append(XbrlDimension(kind="explicit", axis=axis, value=val))
        elif local == "typedMember":
            val = "".join(ET.tostring(sub, encoding="unicode") for sub in child).strip()
            if not val:
                val = (child.text or "").strip()
            if not val:
                raise XbrlError(f"typedMember on {axis} is empty")
            dims.append(XbrlDimension(kind="typed", axis=axis, value=val))
    return tuple(sorted(dims, key=lambda item: (item.kind, item.axis, item.value)))


def _parse_context(element: ET.Element) -> XbrlContext:
    ctx_id = element.attrib.get("id", "").strip()
    if not ctx_id:
        raise XbrlError("context lacks id attribute")

    entity_el = element.find(f"{{{XBRLI_NS}}}entity")
    if entity_el is None:
        raise XbrlError(f"context {ctx_id} lacks entity")
    identifier_el = entity_el.find(f"{{{XBRLI_NS}}}identifier")
    if identifier_el is None or not (identifier_el.text or "").strip():
        raise XbrlError(f"context {ctx_id} lacks entity identifier")
    scheme = identifier_el.attrib.get("scheme", "").strip()
    identifier = (identifier_el.text or "").strip()

    dims: list[XbrlDimension] = []
    segment_el = entity_el.find(f"{{{XBRLI_NS}}}segment")
    if segment_el is not None:
        dims.extend(_parse_dimensions(segment_el))

    period_el = element.find(f"{{{XBRLI_NS}}}period")
    if period_el is None:
        raise XbrlError(f"context {ctx_id} lacks period")
    instant_el = period_el.find(f"{{{XBRLI_NS}}}instant")
    start_el = period_el.find(f"{{{XBRLI_NS}}}startDate")
    end_el = period_el.find(f"{{{XBRLI_NS}}}endDate")
    if instant_el is not None:
        day = date.fromisoformat((instant_el.text or "").strip())
        period_kind: PeriodKind = "instant"
        start_day = day
        end_day = day
        span: PeriodSpan = "instant"
    elif start_el is not None and end_el is not None:
        start_day = date.fromisoformat((start_el.text or "").strip())
        end_day = date.fromisoformat((end_el.text or "").strip())
        if end_day < start_day:
            raise XbrlError(f"context {ctx_id} has endDate before startDate")
        period_kind = "duration"
        span = _classify_duration(start_day, end_day)
    else:
        raise XbrlError(f"context {ctx_id} lacks valid instant or startDate/endDate")

    scenario_el = element.find(f"{{{XBRLI_NS}}}scenario")
    if scenario_el is not None:
        dims.extend(_parse_dimensions(scenario_el))

    return XbrlContext(
        context_id=ctx_id,
        entity_scheme=scheme,
        entity_identifier=identifier,
        period_kind=period_kind,
        period_start=start_day,
        period_end=end_day,
        period_span=span,
        dimensions=tuple(sorted(dims, key=lambda item: (item.kind, item.axis, item.value))),
    )


def _norm_measure(raw: str) -> str:
    cleaned = raw.strip()
    if ":" in cleaned:
        _, right = cleaned.split(":", 1)
        return right
    return cleaned


def _parse_unit(element: ET.Element) -> tuple[str, str]:
    unit_id = element.attrib.get("id", "").strip()
    if not unit_id:
        raise XbrlError("unit lacks id attribute")
    divide_el = element.find(f"{{{XBRLI_NS}}}divide")
    if divide_el is not None:
        num = divide_el.find(f"{{{XBRLI_NS}}}unitNumerator/{{{XBRLI_NS}}}measure")
        den = divide_el.find(f"{{{XBRLI_NS}}}unitDenominator/{{{XBRLI_NS}}}measure")
        if (
            num is None
            or den is None
            or not (num.text or "").strip()
            or not (den.text or "").strip()
        ):
            raise XbrlError(f"divide unit {unit_id} missing numerator/denominator")
        return unit_id, f"{_norm_measure(num.text or '')}/{_norm_measure(den.text or '')}"
    measures = [
        _norm_measure(m.text or "")
        for m in element.findall(f"{{{XBRLI_NS}}}measure")
        if (m.text or "").strip()
    ]
    if not measures:
        raise XbrlError(f"unit {unit_id} lacks measure")
    return unit_id, "*".join(measures)


def _parse_decimals(raw: str | None) -> int | Literal["INF"] | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if cleaned == "INF":
        return "INF"
    try:
        return int(cleaned)
    except ValueError as error:
        raise XbrlError(f"invalid decimals attribute: {raw}") from error


def _parse_scale(raw: str | None) -> int:
    if raw is None:
        return 0
    try:
        scale = int(raw.strip())
    except ValueError as error:
        raise XbrlError(f"invalid scale attribute: {raw}") from error
    if not -20 <= scale <= 20:
        raise XbrlError(f"scale out of supported bounds: {scale}")
    return scale


def parse_xbrl_results(
    payload: bytes,
    *,
    bundle: TaxonomyBundle = DEFAULT_IND_AS_BUNDLE,
    strict_taxonomy: bool = True,
) -> ParsedXbrlReport:
    """Parse XBRL financial results against a pinned taxonomy bundle with quarantine checks."""
    root = _parse_safe_xml(payload)
    contexts: dict[str, XbrlContext] = {}
    units: dict[str, str] = {}
    raw_facts: list[XbrlFact] = []

    for index, child in enumerate(root, start=1):
        ns, local = _split_tag(child.tag)
        if ns == LINK_NS and local == "schemaRef":
            continue
        if ns == XBRLI_NS and local == "context":
            ctx = _parse_context(child)
            if ctx.context_id in contexts:
                raise XbrlError(f"duplicate context id: {ctx.context_id}")
            contexts[ctx.context_id] = ctx
            continue
        if ns == XBRLI_NS and local == "unit":
            uid, label = _parse_unit(child)
            if uid in units:
                raise XbrlError(f"duplicate unit id: {uid}")
            units[uid] = label
            continue
        if strict_taxonomy and ns not in bundle.allowed_namespaces:
            raise XbrlError(f"unpinned taxonomy namespace: {ns or '(empty)'}")

        expanded = f"{ns}#{local}" if ns else local
        concept = bundle.concept_map.get(expanded)
        if concept is None:
            if strict_taxonomy:
                raise XbrlError(f"concept missing from pinned taxonomy: {expanded}")
            concept = local

        context_ref = child.attrib.get("contextRef", "").strip()
        if context_ref not in contexts:
            raise XbrlError(f"fact {expanded} references unknown context {context_ref!r}")
        ctx = contexts[context_ref]

        unit_ref = child.attrib.get("unitRef")
        unit_label: str | None = None
        if unit_ref is not None:
            uid = unit_ref.strip()
            if uid not in units:
                raise XbrlError(f"fact {expanded} references unknown unit {uid!r}")
            unit_label = units[uid]

        nil_attr = child.attrib.get(f"{{{XSI_NS}}}nil", "").strip().lower()
        is_nil = nil_attr in {"true", "1"}
        raw_text = child.text
        decimals = _parse_decimals(child.attrib.get("decimals"))
        scale = _parse_scale(child.attrib.get("scale"))
        language = child.attrib.get(f"{{{XML_NS}}}lang")
        if language is not None:
            language = language.strip() or None

        numeric_value: Decimal | None = None
        if is_nil:
            numeric_value = None
        elif unit_label is not None:
            text_val = (raw_text or "").strip().replace(",", "")
            if not text_val:
                raise XbrlError(f"non-nil numeric fact {expanded} has empty value")
            try:
                base = Decimal(text_val)
            except InvalidOperation as error:
                raise XbrlError(f"invalid numeric fact {expanded}: {text_val!r}") from error
            if not base.is_finite():
                raise XbrlError(f"non-finite numeric fact {expanded}")
            numeric_value = base * (Decimal(10) ** scale) if scale else base

        locator = child.attrib.get("id", "").strip() or f"fact-{index}"
        raw_facts.append(
            XbrlFact(
                source_locator=locator,
                concept=concept,
                expanded_concept=expanded,
                context_id=ctx.context_id,
                entity_scheme=ctx.entity_scheme,
                entity_identifier=ctx.entity_identifier,
                period_kind=ctx.period_kind,
                period_start=ctx.period_start,
                period_end=ctx.period_end,
                period_span=ctx.period_span,
                unit=unit_label,
                dimensions=ctx.dimensions,
                language=language,
                raw_text=raw_text,
                numeric_value=numeric_value,
                scale=scale,
                decimals=decimals,
                is_nil=is_nil,
            )
        )

    grouped: dict[object, list[XbrlFact]] = {}
    for fact in raw_facts:
        grouped.setdefault(fact.identity_key, []).append(fact)

    clean: list[XbrlFact] = []
    quarantined: list[XbrlFact] = []
    issues: list[Issue] = []

    for items in grouped.values():
        if len(items) == 1:
            clean.append(items[0])
            continue
        signatures = {
            (
                item.is_nil,
                str(item.numeric_value.normalize()) if item.numeric_value is not None else None,
                (item.raw_text or "").strip() if item.numeric_value is None else None,
            )
            for item in items
        }
        if len(signatures) == 1:
            clean.append(items[0])
        else:
            quarantined.extend(items)
            issues.append(
                Issue(
                    code="conflicting-duplicate-fact",
                    severity="error",
                    subject=f"{items[0].entity_identifier}:{items[0].concept}",
                    message=(
                        f"{len(items)} conflicting facts share context identity "
                        f"({items[0].period_start.isoformat()}..{items[0].period_end.isoformat()})"
                    ),
                )
            )

    basis: AccountingBasis = "unknown"
    audit_status: AuditStatus = "unknown"
    for fact in clean:
        val = (fact.raw_text or "").strip().lower()
        if fact.concept == "reporting_basis" and val in {"standalone", "consolidated"}:
            basis = val  # type: ignore[assignment]
        elif fact.concept == "audit_status" and val in {"audited", "unaudited"}:
            audit_status = val  # type: ignore[assignment]

    ordered_issues = tuple(
        sorted(issues, key=lambda item: (item.severity, item.code, item.subject))
    )
    return ParsedXbrlReport(
        bundle_id=bundle.bundle_id,
        bundle_version=bundle.version,
        schema_sha256=bundle.schema_sha256,
        basis=basis,
        audit_status=audit_status,
        contexts=contexts,
        units=units,
        clean_facts=tuple(clean),
        quarantined_facts=tuple(quarantined),
        issues=ordered_issues,
    )


def rounding_tolerance(decimals: int | Literal["INF"] | None) -> Decimal:
    """Maximum rounding margin permitted for two values reported with ``decimals``."""
    if decimals is None or decimals == "INF":
        return Decimal("0")
    return Decimal("0.5") * (Decimal(10) ** (-decimals))


def check_income_consistency(report: ParsedXbrlReport) -> tuple[Issue, ...]:
    """Verify RevenueFromOperations + OtherIncome == TotalIncome within reported rounding."""
    by_context: dict[str, dict[str, XbrlFact]] = {}
    for fact in report.clean_facts:
        if fact.is_nil or fact.numeric_value is None:
            continue
        by_context.setdefault(fact.context_id, {})[fact.concept] = fact

    issues: list[Issue] = []
    for ctx_id, facts in by_context.items():
        rev = facts.get("revenue_from_operations")
        other = facts.get("other_income")
        total = facts.get("total_income")
        if rev is None or other is None or total is None:
            continue
        if rev.numeric_value is None or other.numeric_value is None or total.numeric_value is None:
            continue
        expected = rev.numeric_value + other.numeric_value
        tol = (
            rounding_tolerance(rev.decimals)
            + rounding_tolerance(other.decimals)
            + rounding_tolerance(total.decimals)
        )
        diff = abs(total.numeric_value - expected)
        if diff > tol:
            issues.append(
                Issue(
                    code="rounding-inconsistent-total",
                    severity="error",
                    subject=f"{rev.entity_identifier}:{ctx_id}",
                    message=f"total_income differs from sum by {diff} (tolerance {tol})",
                )
            )
    return tuple(sorted(issues, key=lambda item: (item.severity, item.code, item.subject)))


def reconcile_xbrl_and_pdf_assertions(
    xbrl_meta: FilingMetadata,
    xbrl_report: ParsedXbrlReport,
    pdf_assertion: PdfAssertion,
) -> tuple[Issue, ...]:
    """Compare parsed XBRL report facts and status against an extracted PDF assertion."""
    issues: list[Issue] = list(xbrl_report.issues)
    synthetic_pdf_meta = FilingMetadata(
        filing_id=pdf_assertion.filing_id,
        exchange=xbrl_meta.exchange,
        isin=xbrl_meta.isin,
        category=xbrl_meta.category,
        filing_format="pdf",
        title=xbrl_meta.title,
        disseminated_at=xbrl_meta.disseminated_at,
        observed_at=xbrl_meta.observed_at,
        period_start=pdf_assertion.period_start,
        period_end=pdf_assertion.period_end,
        basis=pdf_assertion.basis,
        audit_status=pdf_assertion.audit_status,
        security_master_reference=xbrl_meta.security_master_reference,
    )
    xbrl_status = (
        xbrl_report.audit_status
        if xbrl_report.audit_status != "unknown"
        else xbrl_meta.audit_status
    )
    xbrl_basis = xbrl_report.basis if xbrl_report.basis != "unknown" else xbrl_meta.basis
    meta_conflict = detect_filing_discrepancy(
        xbrl_meta.model_copy(update={"audit_status": xbrl_status, "basis": xbrl_basis}),
        synthetic_pdf_meta,
    )
    if meta_conflict is not None:
        issues.append(
            Issue(
                code=meta_conflict.code,
                severity="error",
                subject=f"{xbrl_meta.isin}:{meta_conflict.first_filing_id}<>{meta_conflict.second_filing_id}",
                message=meta_conflict.message,
            )
        )

    if pdf_assertion.numeric_value is not None:
        match = next(
            (
                fact
                for fact in xbrl_report.clean_facts
                if fact.concept == pdf_assertion.concept
                and fact.period_start == pdf_assertion.period_start
                and fact.period_end == pdf_assertion.period_end
                and not fact.is_nil
                and fact.numeric_value is not None
            ),
            None,
        )
        if match is not None and match.numeric_value is not None:
            tol = rounding_tolerance(match.decimals) + rounding_tolerance(pdf_assertion.decimals)
            diff = abs(match.numeric_value - pdf_assertion.numeric_value)
            if diff > tol:
                issues.append(
                    Issue(
                        code="xbrl-pdf-numeric-mismatch",
                        severity="error",
                        subject=f"{xbrl_meta.isin}:{pdf_assertion.concept}",
                        message=(
                            f"XBRL={match.numeric_value} differs from PDF p.{pdf_assertion.page}="
                            f"{pdf_assertion.numeric_value} beyond rounding tolerance {tol}"
                        ),
                    )
                )
    return tuple(sorted(issues, key=lambda item: (item.severity, item.code, item.subject)))


def accept_xbrl_results(
    store: ObjectStore,
    machine: TimeMachine,
    payload: bytes,
    metadata: FilingMetadata,
    *,
    master: SecurityMaster,
    committed_at: datetime,
    bundle: TaxonomyBundle = DEFAULT_IND_AS_BUNDLE,
    strict_taxonomy: bool = True,
    pdf_assertion: PdfAssertion | None = None,
    revision_of_source_id: str | None = None,
) -> tuple[ArchivedFiling, ParsedXbrlReport, Snapshot]:
    """Parse XBRL, verify consistency/discrepancies, archive and commit to Time Machine."""
    parsed = parse_xbrl_results(payload, bundle=bundle, strict_taxonomy=strict_taxonomy)
    consistency_issues = check_income_consistency(parsed)
    cross_issues = (
        reconcile_xbrl_and_pdf_assertions(metadata, parsed, pdf_assertion)
        if pdf_assertion is not None
        else ()
    )
    all_issues = (*parsed.issues, *consistency_issues, *cross_issues)
    enriched_meta = metadata.model_copy(
        update={
            "basis": parsed.basis if metadata.basis == "unknown" else metadata.basis,
            "audit_status": (
                parsed.audit_status if metadata.audit_status == "unknown" else metadata.audit_status
            ),
        }
    )
    archived = archive_filing(store, payload, enriched_meta, master=master)
    quarantined = any(issue.severity == "error" for issue in all_issues)
    snapshot = accept_filing(
        store,
        machine,
        archived.receipt_ref.digest,
        master=master,
        committed_at=committed_at,
        quarantined=quarantined,
        revision_of_source_id=revision_of_source_id,
        configuration_reference=f"{bundle.bundle_id}@{bundle.version}:{bundle.schema_sha256[:12]}",
    )
    return archived, parsed, snapshot
