"""Offline XBRL results parser v0 for Indian equity filings (T1.2 / Chapter 30.4).

Uses Python's Expat parser with hard callbacks rejecting DTDs/entities across every
character encoding (UTF-8, UTF-16, UTF-32) and strict depth/element limits, without
admitting external XML libraries or Arelle under T0.5.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Literal
from xml.parsers import expat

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
MAX_XML_DEPTH = 64
MAX_XML_ELEMENTS = 100_000
MAX_XML_ATTRS = 64
MAX_DECIMALS_ABS = 12
MAX_SCALE_ABS = 20
MAX_DECIMAL_EXPONENT = 30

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

_NUMERIC_CONCEPTS: frozenset[str] = frozenset(
    {
        "revenue_from_operations",
        "other_income",
        "total_income",
        "profit_for_period",
        "basic_eps",
    }
)


class XbrlError(ValueError):
    """XBRL syntax, entity/DTD safety, unit, context or taxonomy verification failed."""


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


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
    allowed_namespaces=(_BSE_NS, _NSE_NS),
    concept_map=_DEFAULT_CONCEPTS,
    schema_sha256=compute_bundle_sha256(
        "ind-as-cash-equity-v0",
        "2025-04-01",
        (_BSE_NS, _NSE_NS),
        _DEFAULT_CONCEPTS,
    ),
)


@dataclass
class _XmlNode:
    ns: str
    local: str
    attrs: dict[tuple[str, str], str]
    children: list[_XmlNode] = field(default_factory=list)
    text_parts: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(self.text_parts)

    def attr(self, ns: str, local: str) -> str | None:
        return self.attrs.get((ns, local))

    def find(self, ns: str, local: str) -> _XmlNode | None:
        for child in self.children:
            if child.ns == ns and child.local == local:
                return child
        return None

    def findall(self, ns: str, local: str) -> list[_XmlNode]:
        return [child for child in self.children if child.ns == ns and child.local == local]


def _split_expat_name(name: str) -> tuple[str, str]:
    if " " in name:
        ns, local = name.rsplit(" ", 1)
        return ns, local
    return "", name


def _serialize_node_iter(node: _XmlNode) -> str:
    """Iterative deterministic serialization of a typedMember subtree (no recursion)."""
    out: list[str] = []
    stack: list[tuple[_XmlNode, bool]] = [(node, False)]
    while stack:
        curr, closing = stack.pop()
        tag = f"{{{curr.ns}}}{curr.local}" if curr.ns else curr.local
        if closing:
            out.append(f"</{tag}>")
            continue
        out.append(f"<{tag}>")
        if curr.text:
            out.append(curr.text)
        stack.append((curr, True))
        for child in reversed(curr.children):
            stack.append((child, False))
    return "".join(out)


def _parse_safe_xml(payload: bytes) -> _XmlNode:
    """Parse XML via Expat while blocking all DTDs/entities across every encoding."""
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_XBRL_BYTES:
        raise XbrlError("XBRL payload must be non-empty bytes within size limit")

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True

    root: _XmlNode | None = None
    stack: list[_XmlNode] = []
    element_count = 0

    def _forbid_dtd(*_args: object) -> None:
        raise XbrlError("DOCTYPE and ENTITY declarations are forbidden in XBRL documents")

    def _forbid_external_entity(*_args: object) -> int:
        raise XbrlError("external entities are forbidden in XBRL documents")

    def _start_element(name: str, raw_attrs: dict[str, str]) -> None:
        nonlocal root, element_count
        element_count += 1
        if element_count > MAX_XML_ELEMENTS:
            raise XbrlError("XBRL document exceeds maximum element count")
        if len(stack) >= MAX_XML_DEPTH:
            raise XbrlError("XBRL document exceeds maximum XML nesting depth")
        if len(raw_attrs) > MAX_XML_ATTRS:
            raise XbrlError("XML element exceeds maximum attribute count")
        ns, local = _split_expat_name(name)
        attrs = {_split_expat_name(k): v for k, v in raw_attrs.items()}
        node = _XmlNode(ns=ns, local=local, attrs=attrs)
        if stack:
            stack[-1].children.append(node)
        else:
            root = node
        stack.append(node)

    def _end_element(_name: str) -> None:
        if stack:
            stack.pop()

    def _char_data(data: str) -> None:
        if stack:
            stack[-1].text_parts.append(data)

    parser.StartDoctypeDeclHandler = _forbid_dtd
    parser.EntityDeclHandler = _forbid_dtd
    parser.UnparsedEntityDeclHandler = _forbid_dtd
    parser.NotationDeclHandler = _forbid_dtd
    parser.ExternalEntityRefHandler = _forbid_external_entity
    parser.StartElementHandler = _start_element
    parser.EndElementHandler = _end_element
    parser.CharacterDataHandler = _char_data

    try:
        parser.Parse(payload, True)
    except XbrlError:
        raise
    except (expat.ExpatError, ValueError, UnicodeError) as error:
        raise XbrlError(f"malformed XBRL XML: {error}") from error

    if root is None or root.ns != XBRLI_NS or root.local != "xbrl":
        raise XbrlError("root element must be xbrli:xbrl")
    return root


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
    unit: str | None = None
    page: int = 1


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


def _parse_iso_date(raw: str, label: str) -> date:
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as error:
        raise XbrlError(f"invalid ISO date in {label}: {raw!r}") from error


def _parse_dimensions(element: _XmlNode) -> tuple[XbrlDimension, ...]:
    dims: list[XbrlDimension] = []
    for child in element.children:
        if child.ns != XBRLDI_NS:
            continue
        axis = (child.attr("", "dimension") or "").strip()
        if not axis:
            raise XbrlError("dimension member lacks dimension attribute")
        if child.local == "explicitMember":
            val = child.text.strip()
            if not val:
                raise XbrlError(f"explicitMember on {axis} is empty")
            dims.append(XbrlDimension(kind="explicit", axis=axis, value=val))
        elif child.local == "typedMember":
            if child.children:
                val = "".join(_serialize_node_iter(sub) for sub in child.children).strip()
            else:
                val = child.text.strip()
            if not val:
                raise XbrlError(f"typedMember on {axis} is empty")
            dims.append(XbrlDimension(kind="typed", axis=axis, value=val))
    return tuple(sorted(dims, key=lambda item: (item.kind, item.axis, item.value)))


def _parse_context(element: _XmlNode) -> XbrlContext:
    ctx_id = (element.attr("", "id") or "").strip()
    if not ctx_id:
        raise XbrlError("context lacks id attribute")

    entity_el = element.find(XBRLI_NS, "entity")
    if entity_el is None:
        raise XbrlError(f"context {ctx_id} lacks entity")
    identifier_el = entity_el.find(XBRLI_NS, "identifier")
    if identifier_el is None or not identifier_el.text.strip():
        raise XbrlError(f"context {ctx_id} lacks entity identifier")
    scheme = (identifier_el.attr("", "scheme") or "").strip()
    identifier = identifier_el.text.strip()

    dims: list[XbrlDimension] = []
    segment_el = entity_el.find(XBRLI_NS, "segment")
    if segment_el is not None:
        dims.extend(_parse_dimensions(segment_el))

    period_el = element.find(XBRLI_NS, "period")
    if period_el is None:
        raise XbrlError(f"context {ctx_id} lacks period")
    instant_el = period_el.find(XBRLI_NS, "instant")
    start_el = period_el.find(XBRLI_NS, "startDate")
    end_el = period_el.find(XBRLI_NS, "endDate")
    if instant_el is not None and (start_el is not None or end_el is not None):
        raise XbrlError(f"context {ctx_id} cannot specify both instant and startDate/endDate")
    if instant_el is not None:
        day = _parse_iso_date(instant_el.text, f"context {ctx_id} instant")
        period_kind: PeriodKind = "instant"
        start_day = day
        end_day = day
        span: PeriodSpan = "instant"
    elif start_el is not None and end_el is not None:
        start_day = _parse_iso_date(start_el.text, f"context {ctx_id} startDate")
        end_day = _parse_iso_date(end_el.text, f"context {ctx_id} endDate")
        if end_day < start_day:
            raise XbrlError(f"context {ctx_id} has endDate before startDate")
        period_kind = "duration"
        span = _classify_duration(start_day, end_day)
    else:
        raise XbrlError(f"context {ctx_id} lacks valid instant or startDate/endDate")

    scenario_el = element.find(XBRLI_NS, "scenario")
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


def _parse_unit(element: _XmlNode) -> tuple[str, str]:
    unit_id = (element.attr("", "id") or "").strip()
    if not unit_id:
        raise XbrlError("unit lacks id attribute")
    divide_el = element.find(XBRLI_NS, "divide")
    if divide_el is not None:
        num_el = divide_el.find(XBRLI_NS, "unitNumerator")
        den_el = divide_el.find(XBRLI_NS, "unitDenominator")
        if num_el is None or den_el is None:
            raise XbrlError(f"divide unit {unit_id} missing numerator/denominator")
        nums = [
            _norm_measure(m.text) for m in num_el.findall(XBRLI_NS, "measure") if m.text.strip()
        ]
        dens = [
            _norm_measure(m.text) for m in den_el.findall(XBRLI_NS, "measure") if m.text.strip()
        ]
        if not nums or not dens:
            raise XbrlError(f"divide unit {unit_id} missing measure values")
        return unit_id, f"{'*'.join(nums)}/{'*'.join(dens)}"
    measures = [
        _norm_measure(m.text) for m in element.findall(XBRLI_NS, "measure") if m.text.strip()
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
        dec = int(cleaned)
    except ValueError as error:
        raise XbrlError(f"invalid decimals attribute: {raw}") from error
    if not -MAX_DECIMALS_ABS <= dec <= MAX_DECIMALS_ABS:
        raise XbrlError(f"decimals out of supported bounds: {dec}")
    return dec


def _parse_scale(raw: str | None) -> int:
    if raw is None:
        return 0
    try:
        scale = int(raw.strip())
    except ValueError as error:
        raise XbrlError(f"invalid scale attribute: {raw}") from error
    if not -MAX_SCALE_ABS <= scale <= MAX_SCALE_ABS:
        raise XbrlError(f"scale out of supported bounds: {scale}")
    return scale


def _parse_xsi_nil(raw: str | None) -> bool:
    if raw is None:
        return False
    cleaned = raw.strip().lower()
    if cleaned in {"true", "1"}:
        return True
    if cleaned in {"false", "0", ""}:
        return False
    raise XbrlError(f"invalid xsi:nil attribute: {raw!r}")


def _canonical_decimal_key(value: Decimal) -> str:
    if value == 0:
        return "0"
    return str(value.normalize())


def _decimals_precision_rank(decimals: int | Literal["INF"] | None) -> tuple[int, int]:
    if decimals == "INF":
        return (2, 0)
    if isinstance(decimals, int):
        return (1, decimals)
    return (0, 0)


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

    for index, child in enumerate(root.children, start=1):
        if child.ns == LINK_NS and child.local == "schemaRef":
            continue
        if child.ns == XBRLI_NS and child.local == "context":
            ctx = _parse_context(child)
            if ctx.context_id in contexts:
                raise XbrlError(f"duplicate context id: {ctx.context_id}")
            contexts[ctx.context_id] = ctx
            continue
        if child.ns == XBRLI_NS and child.local == "unit":
            uid, label = _parse_unit(child)
            if uid in units:
                raise XbrlError(f"duplicate unit id: {uid}")
            units[uid] = label
            continue
        if strict_taxonomy and child.ns not in bundle.allowed_namespaces:
            raise XbrlError(f"unpinned taxonomy namespace: {child.ns or '(empty)'}")

        expanded = f"{child.ns}#{child.local}" if child.ns else child.local
        concept = bundle.concept_map.get(expanded)
        if concept is None:
            if strict_taxonomy:
                raise XbrlError(f"concept missing from pinned taxonomy: {expanded}")
            concept = child.local

        context_ref = (child.attr("", "contextRef") or "").strip()
        if context_ref not in contexts:
            raise XbrlError(f"fact {expanded} references unknown context {context_ref!r}")
        ctx = contexts[context_ref]

        unit_ref = child.attr("", "unitRef")
        unit_label: str | None = None
        if unit_ref is not None:
            uid = unit_ref.strip()
            if uid not in units:
                raise XbrlError(f"fact {expanded} references unknown unit {uid!r}")
            unit_label = units[uid]

        is_nil = _parse_xsi_nil(child.attr(XSI_NS, "nil"))
        raw_text = child.text if child.text_parts else None
        decimals = _parse_decimals(child.attr("", "decimals"))
        scale = _parse_scale(child.attr("", "scale"))
        language = child.attr(XML_NS, "lang")
        if language is not None:
            language = language.strip() or None

        if is_nil and ((raw_text and raw_text.strip()) or child.children):
            raise XbrlError(f"xsi:nil fact {expanded} cannot contain text or child elements")
        if not is_nil and concept in _NUMERIC_CONCEPTS and unit_label is None:
            raise XbrlError(f"numeric fact {expanded} requires a unitRef")

        numeric_value: Decimal | None = None
        if is_nil:
            numeric_value = None
        elif unit_label is not None:
            text_val = (raw_text or "").strip().replace(",", "")
            if not text_val:
                raise XbrlError(f"non-nil numeric fact {expanded} has empty value")
            try:
                base = Decimal(text_val)
            except (InvalidOperation, ArithmeticError) as error:
                raise XbrlError(f"invalid numeric fact {expanded}: {text_val!r}") from error
            if not base.is_finite():
                raise XbrlError(f"non-finite numeric fact {expanded}")
            if base != 0 and abs(base.adjusted()) > MAX_DECIMAL_EXPONENT:
                raise XbrlError(f"numeric exponent out of bounds in {expanded}")
            try:
                numeric_value = base * (Decimal(10) ** scale) if scale else base
            except ArithmeticError as error:
                raise XbrlError(f"numeric scale overflow in {expanded}") from error
            if numeric_value == 0:
                numeric_value = Decimal("0")

        locator = (child.attr("", "id") or "").strip() or f"fact-{index}"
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
                _canonical_decimal_key(item.numeric_value)
                if item.numeric_value is not None
                else None,
                (item.raw_text or "").strip() if item.numeric_value is None else None,
            )
            for item in items
        }
        if len(signatures) == 1:
            best = max(items, key=lambda item: _decimals_precision_rank(item.decimals))
            clean.append(best)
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

    seen_bases: set[AccountingBasis] = set()
    seen_statuses: set[AuditStatus] = set()
    for fact in clean:
        if fact.is_nil:
            continue
        val = (fact.raw_text or "").strip().lower()
        if fact.concept == "reporting_basis" and val in {"standalone", "consolidated"}:
            seen_bases.add(val)  # type: ignore[arg-type]
        elif fact.concept == "audit_status" and val in {"audited", "unaudited"}:
            seen_statuses.add(val)  # type: ignore[arg-type]

    if len(seen_bases) == 1:
        basis: AccountingBasis = next(iter(seen_bases))
    else:
        basis = "unknown"
        if len(seen_bases) > 1:
            issues.append(
                Issue(
                    code="conflicting-filing-attribute",
                    severity="error",
                    subject="reporting_basis",
                    message=f"conflicting reporting_basis values in XBRL: {sorted(seen_bases)}",
                )
            )

    if len(seen_statuses) == 1:
        audit_status: AuditStatus = next(iter(seen_statuses))
    else:
        audit_status = "unknown"
        if len(seen_statuses) > 1:
            issues.append(
                Issue(
                    code="conflicting-filing-attribute",
                    severity="error",
                    subject="audit_status",
                    message=f"conflicting audit_status values in XBRL: {sorted(seen_statuses)}",
                )
            )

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
    """Maximum rounding margin permitted for values reported with bounded ``decimals``."""
    if decimals is None or decimals == "INF":
        return Decimal("0")
    if not -MAX_DECIMALS_ABS <= decimals <= MAX_DECIMALS_ABS:
        raise XbrlError(f"decimals out of supported bounds: {decimals}")
    return Decimal("0.5") * (Decimal(10) ** (-decimals))


def check_income_consistency(report: ParsedXbrlReport) -> tuple[Issue, ...]:
    """Verify RevenueFromOperations + OtherIncome == TotalIncome per logical context & unit."""
    by_logical_ctx: dict[
        tuple[str, date, date, tuple[XbrlDimension, ...]],
        dict[str, list[XbrlFact]],
    ] = {}
    for fact in report.clean_facts:
        if fact.is_nil or fact.numeric_value is None:
            continue
        if fact.concept not in {"revenue_from_operations", "other_income", "total_income"}:
            continue
        lkey = (fact.entity_identifier, fact.period_start, fact.period_end, fact.dimensions)
        by_logical_ctx.setdefault(lkey, {}).setdefault(fact.concept, []).append(fact)

    issues: list[Issue] = []
    for (entity, p_start, p_end, _dims), concept_map in by_logical_ctx.items():
        subject = f"{entity}:{p_start.isoformat()}..{p_end.isoformat()}"
        rev_list = concept_map.get("revenue_from_operations")
        oth_list = concept_map.get("other_income")
        tot_list = concept_map.get("total_income")
        if not rev_list or not oth_list or not tot_list:
            continue

        all_units = {f.unit for grp in (rev_list, oth_list, tot_list) for f in grp}
        if len(all_units) > 1:
            issues.append(
                Issue(
                    code="unit-mismatch",
                    severity="error",
                    subject=subject,
                    message=f"income concepts use mixed units: {sorted(str(u) for u in all_units)}",
                )
            )
            continue

        rev, other, total = rev_list[0], oth_list[0], tot_list[0]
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
                    subject=subject,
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
    issues: list[Issue] = []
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
    xbrl_period_start = xbrl_meta.period_start or pdf_assertion.period_start
    xbrl_period_end = xbrl_meta.period_end or pdf_assertion.period_end
    meta_conflict = detect_filing_discrepancy(
        xbrl_meta.model_copy(
            update={
                "audit_status": xbrl_status,
                "basis": xbrl_basis,
                "period_start": xbrl_period_start,
                "period_end": xbrl_period_end,
            }
        ),
        synthetic_pdf_meta,
    )
    if meta_conflict is not None:
        issues.append(
            Issue(
                code=meta_conflict.code,
                severity="error",
                subject=(
                    f"{xbrl_meta.isin}:{meta_conflict.first_filing_id}"
                    f"<>{meta_conflict.second_filing_id}"
                ),
                message=meta_conflict.message,
            )
        )

    if pdf_assertion.numeric_value is not None:
        candidates = [
            fact
            for fact in xbrl_report.clean_facts
            if fact.concept == pdf_assertion.concept
            and fact.period_start == pdf_assertion.period_start
            and fact.period_end == pdf_assertion.period_end
            and not fact.dimensions
            and not fact.is_nil
            and fact.numeric_value is not None
            and (pdf_assertion.unit is None or fact.unit == pdf_assertion.unit)
        ]
        if not candidates:
            issues.append(
                Issue(
                    code="missing-xbrl-fact",
                    severity="error",
                    subject=f"{xbrl_meta.isin}:{pdf_assertion.concept}",
                    message=(
                        f"no matching undimensional XBRL fact for PDF p.{pdf_assertion.page} "
                        f"({pdf_assertion.period_start.isoformat()}.."
                        f"{pdf_assertion.period_end.isoformat()})"
                    ),
                )
            )
        else:
            match = candidates[0]
            if match.numeric_value is not None:
                tol = rounding_tolerance(match.decimals) + rounding_tolerance(
                    pdf_assertion.decimals
                )
                diff = abs(match.numeric_value - pdf_assertion.numeric_value)
                if diff > tol:
                    issues.append(
                        Issue(
                            code="xbrl-pdf-numeric-mismatch",
                            severity="error",
                            subject=f"{xbrl_meta.isin}:{pdf_assertion.concept}",
                            message=(
                                f"XBRL={match.numeric_value} differs from PDF "
                                f"p.{pdf_assertion.page}={pdf_assertion.numeric_value} "
                                f"beyond rounding tolerance {tol}"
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
    if committed_at.tzinfo is None or committed_at.utcoffset() is None:
        raise XbrlError("committed_at must be timezone-aware")
    parsed = parse_xbrl_results(payload, bundle=bundle, strict_taxonomy=strict_taxonomy)
    consistency_issues = check_income_consistency(parsed)
    cross_issues = (
        reconcile_xbrl_and_pdf_assertions(metadata, parsed, pdf_assertion)
        if pdf_assertion is not None
        else ()
    )
    meta_issues: list[Issue] = []
    if (
        metadata.audit_status != "unknown"
        and parsed.audit_status != "unknown"
        and metadata.audit_status != parsed.audit_status
    ):
        meta_issues.append(
            Issue(
                code="metadata-xbrl-conflict",
                severity="error",
                subject=f"{metadata.isin}:audit_status",
                message=(
                    f"header audit_status={metadata.audit_status} contradicts "
                    f"XBRL={parsed.audit_status}"
                ),
            )
        )
    if metadata.basis != "unknown" and parsed.basis != "unknown" and metadata.basis != parsed.basis:
        meta_issues.append(
            Issue(
                code="metadata-xbrl-conflict",
                severity="error",
                subject=f"{metadata.isin}:basis",
                message=f"header basis={metadata.basis} contradicts XBRL={parsed.basis}",
            )
        )

    all_issues = (*parsed.issues, *consistency_issues, *cross_issues, *meta_issues)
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
