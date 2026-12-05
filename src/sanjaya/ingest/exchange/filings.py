"""Point-in-time corporate filings archive, triage and quarantine pipeline (T1.1 / Chapter 30.4)."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from hashlib import sha256
from typing import Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from sanjaya.core.object_store import ObjectRef, ObjectStore
from sanjaya.ingest.exchange.eod import IST, loads_strict_json
from sanjaya.quality import Issue
from sanjaya.secmaster import Exchange, SecurityMaster, UnknownSecurity, isin_is_valid
from sanjaya.time_machine import (
    HistoryError,
    Quality,
    Snapshot,
    SnapshotManifest,
    SourceVersion,
    TimeMachine,
)

FILING_RECEIPT_FORMAT = "sanjaya-filing-receipt-v1"
FILING_FACT_FORMAT = "sanjaya-filing-fact-v1"
FILING_PARSER_REVISION = "sanjaya-filings-v1"
MAX_FILING_BYTES = 50_000_000
MAX_FILING_RECEIPT_BYTES = 1_000_000

FilingFormat = Literal["xbrl", "pdf", "html", "xml", "text"]
FilingCategory = Literal[
    "financial_results",
    "annual_report",
    "shareholding",
    "insider_pit",
    "sast",
    "pledge",
    "board_outcome",
    "investor_presentation",
    "transcript",
    "auditor_change",
    "credit_rating",
    "regulatory_order",
    "corporate_announcement",
]
AuditStatus = Literal["audited", "unaudited", "unknown"]
AccountingBasis = Literal["standalone", "consolidated", "unknown"]

_RED_FLAG_CATEGORIES: frozenset[FilingCategory] = frozenset(
    {"auditor_change", "regulatory_order", "pledge", "credit_rating"}
)
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_FILING_ID_RE = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")


class FilingError(ValueError):
    """Corporate filing validation, storage, identity or temporal invariant failed."""


def _clean_text(value: str, label: str) -> str:
    stripped = value.strip()
    if not stripped or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{label} must be non-empty printable text")
    return stripped


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _check_digest(digest: str, label: str) -> str:
    if _DIGEST_RE.fullmatch(digest) is None:
        raise ValueError(f"{label} must be a lowercase 64-character hex SHA-256 digest")
    return digest


class FilingMetadata(BaseModel):
    """Typed exchange disclosure header bound to ISIN, venue and dissemination time."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    filing_id: str = Field(min_length=1, max_length=200)
    exchange: Exchange
    isin: str
    category: FilingCategory
    filing_format: FilingFormat
    title: str = Field(min_length=1, max_length=500)
    disseminated_at: AwareDatetime
    observed_at: AwareDatetime
    period_start: date | None = None
    period_end: date | None = None
    basis: AccountingBasis = "unknown"
    audit_status: AuditStatus = "unknown"
    source_url: str | None = Field(default=None, max_length=2000)
    supersedes_filing_id: str | None = Field(default=None, max_length=200)
    security_master_reference: str = Field(min_length=1, max_length=200)

    @field_validator("isin")
    @classmethod
    def _validate_isin(cls, value: str) -> str:
        if not isin_is_valid(value):
            raise ValueError("invalid ISIN")
        return value

    @field_validator("filing_id")
    @classmethod
    def _validate_filing_id(cls, value: str) -> str:
        cleaned = _clean_text(value, "filing_id")
        if _SAFE_FILING_ID_RE.fullmatch(cleaned) is None:
            raise ValueError("filing_id contains forbidden delimiter characters")
        return cleaned

    @field_validator("title", "security_master_reference")
    @classmethod
    def _validate_required_text(cls, value: str) -> str:
        return _clean_text(value, "metadata field")

    @field_validator("source_url")
    @classmethod
    def _validate_source_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, "source_url")

    @field_validator("supersedes_filing_id")
    @classmethod
    def _validate_supersedes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = _clean_text(value, "supersedes_filing_id")
        if _SAFE_FILING_ID_RE.fullmatch(cleaned) is None:
            raise ValueError("supersedes_filing_id contains forbidden delimiter characters")
        return cleaned

    @model_validator(mode="after")
    def _check_dates(self) -> Self:
        if self.period_start is not None and self.period_end is None:
            raise ValueError("period_start requires period_end")
        if self.period_end is not None and self.period_start is None:
            raise ValueError("period_end requires period_start")
        if (
            self.period_start is not None
            and self.period_end is not None
            and self.period_end < self.period_start
        ):
            raise ValueError("period_end cannot precede period_start")
        if self.observed_at.astimezone(UTC) < self.disseminated_at.astimezone(UTC):
            raise ValueError("observed_at cannot precede disseminated_at")
        if self.supersedes_filing_id == self.filing_id:
            raise ValueError("a filing cannot supersede itself")
        return self


class _FilingReceiptRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    format: Literal["sanjaya-filing-receipt-v1"]
    parser_revision: str
    raw_sha256: str
    raw_size: int = Field(ge=1)
    filing: FilingMetadata

    @field_validator("raw_sha256")
    @classmethod
    def _check_raw_sha(cls, value: str) -> str:
        return _check_digest(value, "raw_sha256")


@dataclass(frozen=True)
class ArchivedFiling:
    """Content-addressed handles produced after validating raw bytes and security identity."""

    filing: FilingMetadata
    raw_ref: ObjectRef
    receipt_ref: ObjectRef
    red_flag_triage: bool


@dataclass(frozen=True)
class FilingDiscrepancy:
    """Cross-format conflict detected between two filings for the same period and basis."""

    code: str
    message: str
    first_filing_id: str
    second_filing_id: str


def is_red_flag_category(category: FilingCategory) -> bool:
    """Return True when the disclosure category belongs to priority forensic/governance triage."""
    return category in _RED_FLAG_CATEGORIES


def _verify_security_identity(master: SecurityMaster, metadata: FilingMetadata) -> None:
    try:
        security = master.get(metadata.isin)
    except UnknownSecurity as error:
        raise FilingError(f"unknown ISIN in filing metadata: {metadata.isin}") from error
    has_exchange = any(period.exchange == metadata.exchange for period in security.symbols) or any(
        event.exchange == metadata.exchange for event in security.events
    )
    if not has_exchange:
        raise FilingError(f"{metadata.isin} has no master history on exchange {metadata.exchange}")


def archive_filing(
    store: ObjectStore,
    payload: bytes,
    metadata: FilingMetadata,
    *,
    master: SecurityMaster,
) -> ArchivedFiling:
    """Bind filing identity to SecurityMaster and publish immutable raw + receipt objects."""
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_FILING_BYTES:
        raise FilingError("filing payload must be non-empty bytes within size limit")
    _verify_security_identity(master, metadata)

    raw_digest = sha256(payload).hexdigest()
    record = _FilingReceiptRecord(
        format=FILING_RECEIPT_FORMAT,
        parser_revision=FILING_PARSER_REVISION,
        raw_sha256=raw_digest,
        raw_size=len(payload),
        filing=metadata,
    )
    encoded_receipt = _canonical_json(record.model_dump(mode="json")).encode("utf-8")
    if len(encoded_receipt) > MAX_FILING_RECEIPT_BYTES:
        raise FilingError("filing receipt exceeds maximum size limit")

    # Raw filing bytes are durably published before the immutable receipt record.
    raw_ref = store.put([payload])
    receipt_ref = store.put([encoded_receipt])
    return ArchivedFiling(
        filing=metadata,
        raw_ref=raw_ref,
        receipt_ref=receipt_ref,
        red_flag_triage=is_red_flag_category(metadata.category),
    )


def restore_filing(store: ObjectStore, receipt_digest: str) -> tuple[FilingMetadata, bytes, str]:
    """Verify filing receipt and raw object checksums/lengths cleanly."""
    try:
        _check_digest(receipt_digest, "receipt_digest")
        encoded = store.get(receipt_digest)
    except ValueError as error:
        raise FilingError(f"invalid receipt digest: {error}") from error
    if len(encoded) > MAX_FILING_RECEIPT_BYTES:
        raise FilingError("filing receipt exceeds maximum size limit")
    try:
        parsed = loads_strict_json(encoded)
        record = _FilingReceiptRecord.model_validate(parsed)
    except (ValueError, ArithmeticError, UnicodeError, RecursionError) as error:
        raise FilingError(f"invalid or corrupted filing receipt: {type(error).__name__}") from error
    if record.parser_revision != FILING_PARSER_REVISION:
        raise FilingError(f"unsupported filing parser revision: {record.parser_revision}")

    raw_bytes = store.get(record.raw_sha256)
    if len(raw_bytes) != record.raw_size:
        raise FilingError("raw filing byte length does not match receipt")
    return record.filing, raw_bytes, record.raw_sha256


def detect_filing_discrepancy(
    first: FilingMetadata,
    second: FilingMetadata,
) -> FilingDiscrepancy | None:
    """Detect conflicting audited/unaudited assertions across same-period disclosures.

    Implements the Chapter 30.4 Carraro India fixture check: when independently
    published formats (for example XBRL and PDF) report the same period with
    contradictory audit status and neither validly supersedes the other later in time,
    raise a structured discrepancy for quarantine.
    """
    if first.isin != second.isin or first.category != second.category:
        return None
    if (
        first.period_start is None
        or first.period_end is None
        or first.period_start != second.period_start
        or first.period_end != second.period_end
    ):
        return None
    if first.basis != "unknown" and second.basis != "unknown" and first.basis != second.basis:
        return None
    if (
        second.supersedes_filing_id == first.filing_id
        and second.disseminated_at.astimezone(UTC) >= first.disseminated_at.astimezone(UTC)
    ) or (
        first.supersedes_filing_id == second.filing_id
        and first.disseminated_at.astimezone(UTC) >= second.disseminated_at.astimezone(UTC)
    ):
        return None
    if (
        first.audit_status != "unknown"
        and second.audit_status != "unknown"
        and first.audit_status != second.audit_status
    ):
        return FilingDiscrepancy(
            code="audit-status-conflict",
            message=(
                f"{first.filing_format} reports {first.audit_status} while "
                f"{second.filing_format} reports {second.audit_status} "
                f"for {first.period_start.isoformat()}..{first.period_end.isoformat()}"
            ),
            first_filing_id=first.filing_id,
            second_filing_id=second.filing_id,
        )
    return None


def check_filing_discrepancies(
    filings: Sequence[FilingMetadata],
) -> tuple[Issue, ...]:
    """Compare a sequence of filing metadata headers and return deterministic conflict issues."""
    issues: list[Issue] = []
    ordered = list(filings)
    for index, left in enumerate(ordered):
        for right in ordered[index + 1 :]:
            conflict = detect_filing_discrepancy(left, right)
            if conflict is not None:
                issues.append(
                    Issue(
                        code=conflict.code,
                        severity="error",
                        subject=(
                            f"{left.isin}:{conflict.first_filing_id}<>{conflict.second_filing_id}"
                        ),
                        message=conflict.message,
                    )
                )
    return tuple(sorted(issues, key=lambda item: (item.severity, item.code, item.subject)))


def _filing_fact_id(metadata: FilingMetadata) -> str:
    start = metadata.period_start.isoformat() if metadata.period_start else "event"
    end = (
        metadata.period_end.isoformat()
        if metadata.period_end
        else metadata.disseminated_at.astimezone(IST).date().isoformat()
    )
    return (
        f"filing:{metadata.exchange}:{metadata.isin}:{metadata.category}:"
        f"{metadata.basis}:{metadata.filing_format}:{start}:{end}"
    )


def _filing_source_id(metadata: FilingMetadata, receipt_digest: str) -> str:
    return f"{_filing_fact_id(metadata)}:{metadata.filing_id}:{receipt_digest}"


def _validate_commit_preconditions(
    machine: TimeMachine,
    *,
    committed_at: datetime,
    observed_at: datetime,
    fact_id: str,
    source_id: str,
    revision_of_source_id: str | None,
) -> None:
    if committed_at.tzinfo is None or committed_at.utcoffset() is None:
        raise FilingError("committed_at must be timezone-aware")
    if committed_at.astimezone(UTC) < observed_at.astimezone(UTC):
        raise FilingError("committed_at cannot precede filing observed_at")
    if machine.snapshots and committed_at.astimezone(UTC) < (
        machine.snapshots[-1].committed_at.astimezone(UTC)
    ):
        raise FilingError("committed_at cannot precede latest snapshot commit time")
    if machine.registered(source_id):
        raise FilingError(f"filing source_id already registered: {source_id}")
    if revision_of_source_id is not None:
        try:
            machine.acceptance(revision_of_source_id)
        except HistoryError as error:
            raise FilingError(
                "revision_of_source_id is not a committed snapshot version: "
                f"{revision_of_source_id}"
            ) from error
        parent = machine.registered(revision_of_source_id)
        if parent is None or parent.fact_id != fact_id:
            raise FilingError("revision_of_source_id does not belong to the same filing fact_id")


def accept_filing(
    store: ObjectStore,
    machine: TimeMachine,
    receipt_digest: str,
    *,
    master: SecurityMaster,
    committed_at: AwareDatetime,
    quality: Quality = "exact",
    quarantined: bool = False,
    revision_of_source_id: str | None = None,
    configuration_reference: str = "filings-pipeline-v0",
) -> Snapshot:
    """Verify a stored filing receipt and commit its metadata fact atomically into Time Machine."""
    metadata, _, raw_sha256 = restore_filing(store, receipt_digest)
    _verify_security_identity(master, metadata)

    try:
        cfg_ref = _clean_text(configuration_reference, "configuration_reference")
    except ValueError as error:
        raise FilingError(str(error)) from error

    effective_quality: Quality = "ambiguous" if quarantined else quality
    effective_known_at = None if effective_quality == "ambiguous" else metadata.disseminated_at

    valid_from = (
        metadata.period_start
        if metadata.period_start is not None
        else metadata.disseminated_at.astimezone(IST).date()
    )
    valid_to = metadata.period_end if metadata.period_end is not None else valid_from
    fact_id = _filing_fact_id(metadata)
    source_id = _filing_source_id(metadata, receipt_digest)

    _validate_commit_preconditions(
        machine,
        committed_at=committed_at,
        observed_at=metadata.observed_at,
        fact_id=fact_id,
        source_id=source_id,
        revision_of_source_id=revision_of_source_id,
    )

    fact_payload = {
        "format": FILING_FACT_FORMAT,
        "filing_id": metadata.filing_id,
        "exchange": metadata.exchange,
        "isin": metadata.isin,
        "category": metadata.category,
        "filing_format": metadata.filing_format,
        "basis": metadata.basis,
        "audit_status": metadata.audit_status,
        "title": metadata.title,
        "disseminated_at": metadata.disseminated_at.astimezone(UTC).isoformat(),
        "receipt_digest": receipt_digest,
        "raw_sha256": raw_sha256,
        "red_flag_triage": is_red_flag_category(metadata.category),
        "quarantined": quarantined,
    }
    fact_text = _canonical_json(fact_payload)
    fact_bytes = fact_text.encode("utf-8")
    fact_digest = sha256(fact_bytes).hexdigest()

    # Construct and validate all Pydantic models BEFORE writing to ObjectStore or TimeMachine.
    try:
        version = SourceVersion(
            source_id=source_id,
            fact_id=fact_id,
            valid_from=valid_from,
            valid_to=valid_to,
            known_at=effective_known_at,
            received_at=metadata.observed_at,
            content_digest=fact_digest,
            provenance=(
                f"exchange={metadata.exchange};filing={metadata.filing_id};"
                f"receipt={receipt_digest};raw={raw_sha256}"
            ),
            value=fact_text,
            quality=effective_quality,
            revision_of=revision_of_source_id,
        )
        manifest = SnapshotManifest(
            parser=FILING_PARSER_REVISION,
            taxonomy=f"disclosure:{metadata.category}",
            schema_version=FILING_RECEIPT_FORMAT,
            transformations=tuple(sorted((f"receipt:{receipt_digest}", f"raw:{raw_sha256}"))),
            source_objects=(fact_digest,),
            configuration=cfg_ref,
            universe=metadata.security_master_reference,
            calendar="unverified",
            cost_schedule="unverified",
        )
        snapshot = Snapshot(
            sequence=len(machine.snapshots) + 1,
            committed_at=committed_at,
            manifest=manifest,
            accepted=(version,),
        )
    except (ValidationError, ValueError) as error:
        raise FilingError(f"invalid filing snapshot: {error}") from error

    store.put([fact_bytes])
    try:
        machine.register(version)
        machine.commit(snapshot)
    except HistoryError as error:
        raise FilingError(str(error)) from error
    return snapshot
