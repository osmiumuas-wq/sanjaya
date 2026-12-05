"""Append-only, SHA-256 hash-chained audit log (Chapter 19.3 / T0.12 doctor check)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Any

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationError,
    field_validator,
    model_validator,
)

from sanjaya.ingest.exchange.eod import loads_strict_json

GENESIS_HASH = "0" * 64
AUDIT_FORMAT = "sanjaya-audit-log-v1"
MAX_AUDIT_BYTES = 20_000_000
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")


class AuditChainError(ValueError):
    """Audit-chain digest, ordering, linkage or JSON serialization failed."""


def _check_digest(value: str, label: str) -> str:
    if _DIGEST_RE.fullmatch(value) is None:
        raise ValueError(f"{label} must be a lowercase 64-character hex SHA-256 digest")
    return value


def _reject_floats(value: object) -> None:
    if isinstance(value, (float, Decimal)):
        raise ValueError("floats are forbidden in audit payloads; encode decimals as strings")
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("audit payload keys must be strings")
            _reject_floats(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _reject_floats(item)


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _compute_entry_hash(
    *,
    seq: int,
    at: datetime,
    actor: str,
    action: str,
    payload_json: str,
    prev_hash: str,
) -> str:
    material = _canonical_json(
        {
            "seq": seq,
            "at": at.astimezone(UTC).isoformat(),
            "actor": actor,
            "action": action,
            "payload_json": payload_json,
            "prev_hash": prev_hash,
        }
    ).encode("utf-8")
    return sha256(material).hexdigest()


class AuditEntry(BaseModel):
    """One immutable hash-chained record matching `ledger.audit_log`."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    seq: StrictInt = Field(ge=1)
    at: AwareDatetime
    actor: str = Field(min_length=1)
    action: str = Field(min_length=1)
    payload_json: str
    prev_hash: str
    hash: str

    @field_validator("actor", "action")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("must be printable non-blank text")
        return value

    @field_validator("prev_hash", "hash")
    @classmethod
    def _validate_hash(cls, value: str) -> str:
        return _check_digest(value, "digest")

    @field_validator("payload_json")
    @classmethod
    def _validate_payload_json(cls, value: str) -> str:
        parsed = loads_strict_json(value.encode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("payload_json must be a JSON object")
        _reject_floats(parsed)
        if _canonical_json(parsed) != value:
            raise ValueError("payload_json must be canonical sorted JSON object text")
        return value

    @model_validator(mode="after")
    def _verify_self_hash(self) -> AuditEntry:
        if self.seq == 1 and self.prev_hash != GENESIS_HASH:
            raise ValueError("sequence 1 must link to GENESIS_HASH")
        if self.prev_hash == self.hash:
            raise ValueError("entry hash cannot equal prev_hash")
        expected = _compute_entry_hash(
            seq=self.seq,
            at=self.at,
            actor=self.actor,
            action=self.action,
            payload_json=self.payload_json,
            prev_hash=self.prev_hash,
        )
        if self.hash != expected:
            raise ValueError("entry hash disagrees with hashed fields")
        return self


class AuditLog:
    """In-memory and serializable hash-chained audit sequence."""

    def __init__(self, entries: Iterable[AuditEntry] = ()) -> None:
        self._entries: list[AuditEntry] = list(entries)
        if self._entries:
            self.verify()

    @property
    def entries(self) -> tuple[AuditEntry, ...]:
        return tuple(self._entries)

    @property
    def tip_hash(self) -> str:
        return self._entries[-1].hash if self._entries else GENESIS_HASH

    def prepare(
        self,
        actor: str,
        action: str,
        payload: Mapping[str, Any],
        *,
        at: datetime | None = None,
    ) -> AuditEntry:
        """Build the next cryptographically linked entry without mutating the log."""
        if not isinstance(payload, Mapping):
            raise AuditChainError("audit payload must be a JSON object mapping")
        timestamp = datetime.now(UTC) if at is None else at
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise AuditChainError("audit timestamp must be timezone-aware")
        if self._entries and timestamp.astimezone(UTC) < self._entries[-1].at.astimezone(UTC):
            raise AuditChainError("audit timestamp cannot precede prior entry")
        try:
            plain = dict(payload)
            _reject_floats(plain)
            payload_json = _canonical_json(plain)
            loads_strict_json(payload_json.encode("utf-8"))
        except (TypeError, ValueError, ArithmeticError, RecursionError) as error:
            raise AuditChainError(f"invalid audit payload: {error}") from error

        seq = len(self._entries) + 1
        prev_hash = self.tip_hash
        digest = _compute_entry_hash(
            seq=seq,
            at=timestamp,
            actor=actor,
            action=action,
            payload_json=payload_json,
            prev_hash=prev_hash,
        )
        try:
            return AuditEntry(
                seq=seq,
                at=timestamp,
                actor=actor,
                action=action,
                payload_json=payload_json,
                prev_hash=prev_hash,
                hash=digest,
            )
        except (ValidationError, ValueError) as error:
            raise AuditChainError("invalid audit entry metadata") from error

    def commit_entry(self, entry: AuditEntry) -> AuditEntry:
        """Append a pre-built entry only if it extends the current chain tip cleanly."""
        expected_seq = len(self._entries) + 1
        if entry.seq != expected_seq or entry.prev_hash != self.tip_hash:
            raise AuditChainError("entry does not extend current audit tip")
        if self._entries and entry.at.astimezone(UTC) < self._entries[-1].at.astimezone(UTC):
            raise AuditChainError("audit timestamp cannot precede prior entry")
        self._entries.append(entry)
        return entry

    def append(
        self,
        actor: str,
        action: str,
        payload: Mapping[str, Any],
        *,
        at: datetime | None = None,
    ) -> AuditEntry:
        """Append one cryptographically linked audit record."""
        return self.commit_entry(self.prepare(actor, action, payload, at=at))

    def verify(self, *, require_nonempty: bool = False) -> int:
        """Verify every sequence number, timestamp ordering, prev_hash link and SHA-256."""
        if require_nonempty and not self._entries:
            raise AuditChainError("audit log is empty")
        expected_prev = GENESIS_HASH
        previous_at: datetime | None = None
        for index, entry in enumerate(self._entries, start=1):
            if entry.seq != index:
                raise AuditChainError(f"expected sequence {index}, got {entry.seq}")
            if entry.prev_hash != expected_prev:
                raise AuditChainError(f"broken prev_hash link at sequence {entry.seq}")
            if previous_at is not None and entry.at.astimezone(UTC) < previous_at.astimezone(UTC):
                raise AuditChainError(f"non-monotonic timestamp at sequence {entry.seq}")
            expected = _compute_entry_hash(
                seq=entry.seq,
                at=entry.at,
                actor=entry.actor,
                action=entry.action,
                payload_json=entry.payload_json,
                prev_hash=entry.prev_hash,
            )
            if entry.hash != expected:
                raise AuditChainError(f"digest mismatch at sequence {entry.seq}")
            expected_prev = entry.hash
            previous_at = entry.at
        return len(self._entries)

    def export_json(self) -> bytes:
        """Verify and serialize the chain as canonical UTF-8 JSON."""
        self.verify()
        payload = {
            "format": AUDIT_FORMAT,
            "entries": [entry.model_dump(mode="json") for entry in self._entries],
        }
        return _canonical_json(payload).encode("utf-8")

    @classmethod
    def from_json(cls, raw: bytes, *, require_nonempty: bool = False) -> AuditLog:
        """Load strictly verified entries from serialized UTF-8 JSON."""
        if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_AUDIT_BYTES:
            raise AuditChainError("invalid audit log payload size")
        try:
            text = raw.decode("utf-8-sig")
            data = loads_strict_json(text.encode("utf-8"))
        except (ValueError, ArithmeticError, UnicodeError, RecursionError) as error:
            raise AuditChainError(f"malformed audit log JSON: {type(error).__name__}") from error
        if not isinstance(data, dict) or set(data) != {"format", "entries"}:
            raise AuditChainError("unsupported audit log envelope")
        if data["format"] != AUDIT_FORMAT:
            raise AuditChainError("unsupported audit log format")
        raw_entries: Sequence[object] | object = data["entries"]
        if not isinstance(raw_entries, list):
            raise AuditChainError("audit entries must be a list")
        entries: list[AuditEntry] = []
        for index, item in enumerate(raw_entries, start=1):
            try:
                entries.append(AuditEntry.model_validate(item))
            except (ValidationError, ValueError, TypeError) as error:
                raise AuditChainError(
                    f"invalid audit entry at index {index}: {type(error).__name__}"
                ) from error
        log = cls(entries)
        log.verify(require_nonempty=require_nonempty)
        return log
