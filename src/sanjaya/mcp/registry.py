"""Read-only MCP tool registry and Chapter 13.3 skill state-contract verification (T1.5)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_FORBIDDEN_TOOL_TOKENS = (
    "order",
    "place",
    "modify",
    "cancel",
    "trade",
    "buy",
    "sell",
    "broker_login",
    "totp",
)


class ForbiddenToolError(PermissionError):
    """Raised when any tool tries to cross AGENTS.md / Chapter 8.6 order or auth boundaries."""


class StateContractError(ValueError):
    """Raised when a skill state envelope fails schema, hash, snapshot or freshness checks."""


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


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

    model_config = ConfigDict(frozen=True, extra="forbid")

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

    @field_validator("document_sha256")
    @classmethod
    def _validate_digest(cls, value: str) -> str:
        if _DIGEST_RE.fullmatch(value) is None:
            raise ValueError("document_sha256 must be a lowercase 64-character hex SHA-256")
        return value

    @model_validator(mode="after")
    def _verify_hash(self) -> Self:
        expected = _compute_envelope_digest(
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
        canonical_payload = json.loads(_canonical_json(dict(payload)))
        sorted_inputs = tuple(sorted(set(input_hashes)))
        sorted_ledgers = tuple(sorted(set(ledger_ids)))
        digest = _compute_envelope_digest(
            schema_name=schema_name,
            schema_version=schema_version,
            as_of=as_of,
            snapshot_id=snapshot_id,
            skill_name=skill_name,
            skill_version=skill_version,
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
    try:
        envelope = (
            raw
            if isinstance(raw, SkillStateEnvelope)
            else SkillStateEnvelope.model_validate(json.loads(raw.decode("utf-8")))
        )
    except (ValueError, TypeError, UnicodeError) as error:
        raise StateContractError(f"invalid state envelope: {error}") from error

    if envelope.schema_name != expected_schema or envelope.schema_version != expected_version:
        raise StateContractError(
            f"unexpected schema {envelope.schema_name}@{envelope.schema_version}"
        )
    if max_age is not None:
        reference_now = datetime.now(UTC) if now is None else now.astimezone(UTC)
        if reference_now - envelope.as_of.astimezone(UTC) > max_age:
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
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("tool name must be non-empty")
        lowered = cleaned.lower()
        for token in _FORBIDDEN_TOOL_TOKENS:
            if token in lowered:
                raise ForbiddenToolError(f"forbidden tool name token {token!r} in {cleaned!r}")
        if not read_only:
            raise ForbiddenToolError("SANJAYA MCP registry permits read-only tools only")
        if cleaned in self._tools:
            raise ValueError(f"tool already registered: {cleaned}")
        tool = RegisteredTool(
            name=cleaned,
            description=description.strip(),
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
    """Load the repository plugin manifest from ``skills/plugin.json``."""
    root = Path(__file__).resolve().parents[3] / "skills" if skills_root is None else skills_root
    manifest = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("read_only") is not True:
        raise ForbiddenToolError("plugin manifest must declare read_only=true")
    if manifest.get("order_tools_allowed") is not False:
        raise ForbiddenToolError("plugin manifest must forbid order tools")
    return manifest
