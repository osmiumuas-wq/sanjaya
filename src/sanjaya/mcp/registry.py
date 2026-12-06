"""Read-only MCP tool registry and Chapter 13.3 skill state-contract verification (T1.5)."""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from sanjaya.ingest.exchange.eod import loads_strict_json

MAX_ENVELOPE_BYTES = 10 * 1024 * 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024

_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")

_FORBIDDEN_TOOL_TOKENS = (
    "order",
    "place",
    "modify",
    "cancel",
    "trade",
    "buy",
    "sell",
    "execute",
    "submit",
    "dispatch",
    "liquidate",
    "squareoff",
    "short",
    "margin",
    "leverage",
    "futures",
    "options",
    "derivative",
    "intraday",
    "swing",
    "brokerlogin",
    "totp",
    "otp",
    "2fa",
    "twofactor",
    "mfa",
    "password",
    "authenticator",
    "secret",
    "recommend",
    "advisory",
)

_CONFUSABLES_MAP = str.maketrans(
    {
        "\u0430": "a",
        "\u0435": "e",
        "\u043e": "o",
        "\u0440": "p",
        "\u0441": "c",
        "\u0443": "y",
        "\u0445": "x",
        "\u0456": "i",
        "\u03b1": "a",
        "\u03b5": "e",
        "\u03bf": "o",
        "\u03c1": "p",
    }
)


class ForbiddenToolError(PermissionError):
    """Raised when any tool tries to cross AGENTS.md / Chapter 8.6 order or auth boundaries."""


class StateContractError(ValueError):
    """Raised when a skill state envelope fails schema, hash, snapshot or freshness checks."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


def _fold_security_text(value: str) -> str:
    stripped = "".join(
        ch for ch in unicodedata.normalize("NFKC", value) if unicodedata.category(ch) != "Cf"
    )
    return stripped.casefold().translate(_CONFUSABLES_MAP)


def _normalize_security_text(value: str) -> tuple[str, str]:
    """Return both whitespace-tokenized lowercase and separator-stripped lowercase forms."""
    folded = _fold_security_text(value)
    collapsed_spaces = re.sub(r"[^a-z0-9]+", " ", folded).strip()
    compact = re.sub(r"[^a-z0-9]+", "", folded)
    return collapsed_spaces, compact


_SPLIT_SHORT_RE = re.compile(
    r"(?<![a-z0-9])(?:b[\W_]+u[\W_]+y|o[\W_]+t[\W_]+p|2[\W_]+f[\W_]+a|m[\W_]+f[\W_]+a)(?![a-z0-9])"
)
_OTP_COMPOUND_RE = re.compile(
    r"(?:^otp|otp$|(?:get|fetch|read|send|enter|submit|verify|auth|sms|email|bypass|login|code|token)otp|"
    r"otp(?:code|token|auth|verify|bypass|login))"
)


def _check_forbidden_tokens(label: str, text: str) -> None:
    folded = _fold_security_text(text)
    spaced, compact = _normalize_security_text(text)
    words = set(spaced.split())
    for token in _FORBIDDEN_TOOL_TOKENS:
        if token in words or (
            (len(token) >= 4 or token in {"buy", "2fa", "mfa"}) and token in compact
        ):
            raise ForbiddenToolError(f"forbidden {label} token {token!r}")
    if _SPLIT_SHORT_RE.search(folded) or _OTP_COMPOUND_RE.search(compact):
        raise ForbiddenToolError(f"forbidden {label} obfuscated token")


def _canonical_json(value: object) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _compute_envelope_digest(
    *,
    schema_name: str,
    schema_version: str,
    as_of: datetime,
    snapshot_id: str | None,
    skill_name: str,
    skill_version: str,
    input_hashes: Sequence[str],
    ledger_ids: Sequence[str],
    payload: Mapping[str, Any],
) -> str:
    body = _canonical_json(
        {
            "schema_name": schema_name,
            "schema_version": schema_version,
            "as_of": as_of.astimezone(UTC).isoformat(),
            "snapshot_id": snapshot_id,
            "skill_name": skill_name,
            "skill_version": skill_version,
            "input_hashes": list(input_hashes),
            "ledger_ids": list(ledger_ids),
            "payload": dict(payload),
        }
    ).encode("utf-8")
    return sha256(body).hexdigest()


class SkillStateEnvelope(BaseModel):
    """Chapter 13.3 content-addressed skill state envelope exchanged under sanjaya/state/."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    schema_name: str = Field(min_length=1)
    schema_version: str = Field(min_length=1)
    as_of: AwareDatetime
    snapshot_id: str | None = None
    skill_name: str = Field(min_length=1)
    skill_version: str = Field(min_length=1)
    input_hashes: tuple[str, ...] = ()
    ledger_ids: tuple[str, ...] = ()
    payload: dict[str, Any]
    document_sha256: str

    @field_validator("schema_name", "schema_version", "skill_name", "skill_version")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @field_validator("snapshot_id")
    @classmethod
    def _clean_snapshot_id(cls, value: str | None) -> str | None:
        return None if value is None else _clean_text("snapshot_id", value)

    @field_validator("input_hashes", "ledger_ids")
    @classmethod
    def _validate_ref_tuples(cls, values: tuple[str, ...], info: object) -> tuple[str, ...]:
        field_name = str(getattr(info, "field_name", "field"))
        cleaned = tuple(_clean_text(field_name, item) for item in values)
        if tuple(sorted(set(cleaned))) != cleaned:
            raise ValueError(f"{field_name} must be sorted and unique")
        return cleaned

    @field_validator("document_sha256")
    @classmethod
    def _validate_digest(cls, value: str) -> str:
        if _DIGEST_RE.fullmatch(value) is None:
            raise ValueError("document_sha256 must be a lowercase 64-character hex SHA-256")
        return value

    def compute_digest(self) -> str:
        """Recompute the canonical SHA-256 digest over the current envelope contents."""
        return _compute_envelope_digest(
            schema_name=self.schema_name,
            schema_version=self.schema_version,
            as_of=self.as_of,
            snapshot_id=self.snapshot_id,
            skill_name=self.skill_name,
            skill_version=self.skill_version,
            input_hashes=self.input_hashes,
            ledger_ids=self.ledger_ids,
            payload=self.payload,
        )

    @model_validator(mode="after")
    def _verify_hash(self) -> Self:
        expected = self.compute_digest()
        if self.document_sha256 != expected:
            raise ValueError("state document hash mismatch")
        return self

    @classmethod
    def build(
        cls,
        *,
        schema_name: str,
        schema_version: str,
        as_of: datetime,
        snapshot_id: str | None,
        skill_name: str,
        skill_version: str,
        payload: Mapping[str, Any],
        input_hashes: Sequence[str] = (),
        ledger_ids: Sequence[str] = (),
    ) -> SkillStateEnvelope:
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise StateContractError("as_of must be timezone-aware")
        canonical_payload = loads_strict_json(
            _canonical_json(copy.deepcopy(dict(payload))).encode("utf-8")
        )
        if not isinstance(canonical_payload, dict):
            raise StateContractError("payload must serialise as a JSON object")
        sorted_inputs = tuple(sorted({_clean_text("input_hashes", h) for h in input_hashes}))
        sorted_ledgers = tuple(sorted({_clean_text("ledger_ids", lid) for lid in ledger_ids}))
        digest = _compute_envelope_digest(
            schema_name=schema_name.strip(),
            schema_version=schema_version.strip(),
            as_of=as_of,
            snapshot_id=None if snapshot_id is None else snapshot_id.strip(),
            skill_name=skill_name.strip(),
            skill_version=skill_version.strip(),
            input_hashes=sorted_inputs,
            ledger_ids=sorted_ledgers,
            payload=canonical_payload,
        )
        return cls(
            schema_name=schema_name,
            schema_version=schema_version,
            as_of=as_of,
            snapshot_id=snapshot_id,
            skill_name=skill_name,
            skill_version=skill_version,
            input_hashes=sorted_inputs,
            ledger_ids=sorted_ledgers,
            payload=canonical_payload,
            document_sha256=digest,
        )


def _require_aware_contract_dt(name: str, value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise StateContractError(f"{name} must be timezone-aware")
    return value


def verify_state_envelope(
    raw: bytes | SkillStateEnvelope,
    *,
    expected_schema: str,
    expected_version: str,
    now: datetime | None = None,
    max_age: timedelta | None = None,
    latest_filing_at: datetime | None = None,
) -> SkillStateEnvelope:
    """Validate hash integrity, expected schema version and Chapter 13.3 staleness rules."""
    if now is not None:
        _require_aware_contract_dt("now", now)
    if latest_filing_at is not None:
        _require_aware_contract_dt("latest_filing_at", latest_filing_at)
    if max_age is not None and max_age < timedelta(0):
        raise StateContractError("max_age cannot be negative")

    try:
        if isinstance(raw, SkillStateEnvelope):
            envelope = raw
            # Re-verify hash in case mutable nested payload dict was altered in memory.
            if envelope.document_sha256 != envelope.compute_digest():
                raise StateContractError("state document hash mismatch")
        else:
            if len(raw) > MAX_ENVELOPE_BYTES:
                raise StateContractError(
                    f"state envelope exceeds size limit ({MAX_ENVELOPE_BYTES} bytes)"
                )
            parsed = loads_strict_json(raw)
            envelope = SkillStateEnvelope.model_validate(parsed)
    except StateContractError:
        raise
    except (ValueError, TypeError, UnicodeError, RecursionError, ArithmeticError) as error:
        raise StateContractError(f"invalid state envelope: {error}") from error

    if envelope.schema_name != expected_schema or envelope.schema_version != expected_version:
        raise StateContractError(
            f"unexpected schema {envelope.schema_name}@{envelope.schema_version}"
        )
    if now is not None or max_age is not None:
        reference_now = datetime.now(UTC) if now is None else now.astimezone(UTC)
        as_of_utc = envelope.as_of.astimezone(UTC)
        if as_of_utc > reference_now:
            raise StateContractError("state document as_of lies in the future relative to now")
        if max_age is not None and reference_now - as_of_utc > max_age:
            raise StateContractError("state document exceeds consumer age limit")
    if latest_filing_at is not None and envelope.as_of.astimezone(UTC) < (
        latest_filing_at.astimezone(UTC)
    ):
        raise StateContractError("state document precedes latest material filing")
    return envelope


@dataclass(frozen=True)
class RegisteredTool:
    """Metadata and read-only handler for one SANJAYA MCP tool."""

    name: str
    description: str
    read_only: bool
    handler: Callable[..., Any]

    def __post_init__(self) -> None:
        if self.read_only is not True:
            raise ForbiddenToolError("SANJAYA MCP tools must declare read_only=True")
        if _TOOL_NAME_RE.fullmatch(self.name) is None:
            raise ValueError(f"invalid MCP tool name: {self.name!r}")
        if not self.description.strip():
            raise ValueError("tool description must be non-empty")


class ReadOnlyMcpRegistry:
    """Registry that exposes read-only tools and hard-blocks order or login actions."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(
        self,
        name: str,
        *,
        description: str,
        handler: Callable[..., Any],
        read_only: bool = True,
    ) -> RegisteredTool:
        if not isinstance(read_only, bool) or read_only is not True:
            raise ForbiddenToolError("SANJAYA MCP registry permits read-only tools only")
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("tool name must be non-empty")
        _check_forbidden_tokens("tool name", cleaned)
        if _TOOL_NAME_RE.fullmatch(cleaned) is None:
            raise ValueError(f"tool name must match ^[a-z][a-z0-9_]{{1,63}}$: {cleaned!r}")
        cleaned_desc = _clean_text("description", description)
        _check_forbidden_tokens("tool description", cleaned_desc)
        if cleaned in self._tools:
            raise ValueError(f"tool already registered: {cleaned}")
        tool = RegisteredTool(
            name=cleaned,
            description=cleaned_desc,
            read_only=True,
            handler=handler,
        )
        self._tools[cleaned] = tool
        return tool

    @property
    def tools(self) -> tuple[str, ...]:
        return tuple(sorted(self._tools))

    def call(self, name: str, **kwargs: Any) -> Any:
        try:
            tool = self._tools[name]
        except KeyError as error:
            raise KeyError(f"unknown MCP tool: {name}") from error
        return tool.handler(**kwargs)


def load_plugin_manifest(skills_root: Path | None = None) -> dict[str, Any]:
    """Load and validate the repository plugin manifest from ``skills/plugin.json``."""
    root = (
        (Path(__file__).resolve().parents[3] / "skills") if skills_root is None else skills_root
    ).resolve()
    manifest_path = root / "plugin.json"
    raw = manifest_path.read_bytes()
    if len(raw) > MAX_MANIFEST_BYTES:
        raise StateContractError("plugin manifest exceeds size limit")
    manifest = loads_strict_json(raw)
    if not isinstance(manifest, dict) or manifest.get("read_only") is not True:
        raise ForbiddenToolError("plugin manifest must declare read_only=true")
    if manifest.get("order_tools_allowed") is not False:
        raise ForbiddenToolError("plugin manifest must forbid order tools")
    skills = manifest.get("skills")
    if not isinstance(skills, list) or not skills:
        raise StateContractError("plugin manifest must declare a non-empty skills list")
    for entry in skills:
        if not isinstance(entry, dict):
            raise StateContractError("plugin skill entry must be an object")
        for key in ("id", "path", "schema"):
            val = entry.get(key)
            if not isinstance(val, str) or not val.strip():
                raise StateContractError(f"plugin skill entry missing non-empty {key!r}")
        for rel_key in ("path", "schema"):
            candidate = (root / entry[rel_key]).resolve()
            if not candidate.is_relative_to(root):
                raise ForbiddenToolError(
                    f"plugin skill {rel_key!r} escapes skills root: {entry[rel_key]!r}"
                )
    return manifest
