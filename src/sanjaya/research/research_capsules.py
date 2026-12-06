"""Reproducible research capsules, deterministic replay, and export (Chapter 31.5 / F72).

Implements capability 72 (ADR-070):
- Packages every published internal research result in a portable manifest recording data
  rights, source artifacts and SHA-256 hashes, transformations, code and dependency lock
  digests, registered hypothesis, recorded model responses, seed, numerical tolerances,
  expected results, known limitations, and redacted trace references.
- Verifies full source availability, dependency lock digest, and recorded model response
  completeness BEFORE replaying; marks any capsule ``incomplete`` whenever a required
  licensed source, recorded model response, or dependency digest cannot be matched
  (requiring a new trial rather than silently re-running live model inference).
- Enforces explicit owner approval and per-source export rights on export, while stripping
  sensitive payload attributes from supporting telemetry metadata.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
FrozenDecimalMap = Annotated[
    Mapping[Ref, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, FiniteDecimal]),
]

ReplayStatus = Literal["reproduced", "mismatch", "incomplete"]
_VALID_REPLAY_STATUSES: frozenset[str] = frozenset({"reproduced", "mismatch", "incomplete"})
_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "api_key",
    "token",
    "secret",
    "password",
    "bearer",
    "credential",
    "raw_prompt",
    "raw_response",
    "payload",
    "authorization",
)
_SENSITIVE_VALUE_PREFIXES: tuple[str, ...] = ("bearer ", "sk-", "ghp_")


def _is_hex64(value: str) -> bool:
    return len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ResearchCapsuleError(ValueError):
    """Malformed capsule manifest or replay verification error."""


class CapsuleRightsError(PermissionError):
    """Unapproved export or disallowed licensed source export attempt."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ResearchCapsuleError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise ResearchCapsuleError(f"{name} cannot be negative")


class CapsuleSourceArtifact(_Record):
    """Pinned input source artifact with licence, local availability, and export rights."""

    artifact_id: Ref
    sha256: Digest
    licence_id: Ref
    available_in_environment: StrictBool
    export_permitted: StrictBool


class RecordedModelResponse(_Record):
    """Cryptographically hashed recorded model response for offline deterministic replay."""

    call_id: Ref
    prompt_sha256: Digest
    response_sha256: Digest
    response_payload: Ref
    recorded_at: Clock

    @model_validator(mode="after")
    def _verify_payload_digest(self) -> Self:
        actual = sha256(self.response_payload.encode("utf-8")).hexdigest()
        if actual != self.response_sha256:
            raise ValueError("response_payload SHA-256 does not match response_sha256")
        return self


class ResearchCapsuleManifest(_Record):
    """Portable manifest for a published internal research result (Chapter 31.5 / F72)."""

    capsule_id: Ref
    schema_version: Ref = "sanjaya-f72-v1"
    registered_hypothesis_id: Ref
    data_rights_summary: Ref
    source_artifacts: tuple[CapsuleSourceArtifact, ...] = Field(min_length=1)
    transformations: tuple[Ref, ...] = Field(min_length=1)
    code_digest: Digest
    dependency_lock_digest: Digest
    recorded_model_responses: tuple[RecordedModelResponse, ...] = ()
    required_model_call_ids: tuple[Ref, ...] = ()
    seed: Annotated[StrictInt, Field(ge=0, le=2**31 - 1)]
    numerical_tolerance: NonNegativeDecimal
    expected_results: FrozenDecimalMap = Field(min_length=1)
    known_limitations: tuple[Ref, ...] = Field(min_length=1)
    telemetry_trace_id: Ref | None = None

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        if len({s.artifact_id for s in self.source_artifacts}) != len(self.source_artifacts):
            raise ValueError("duplicate source artifact_id in capsule manifest")
        if len({r.call_id for r in self.recorded_model_responses}) != len(
            self.recorded_model_responses
        ):
            raise ValueError("duplicate call_id in recorded_model_responses")
        if len(set(self.required_model_call_ids)) != len(self.required_model_call_ids):
            raise ValueError("duplicate call_id in required_model_call_ids")
        return self

    @property
    def manifest_sha256(self) -> str:
        payload = self.model_dump(mode="json")
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return sha256(encoded).hexdigest()


@dataclass(frozen=True)
class CapsuleReplayReport:
    """Result of environment verification and deterministic replay for a capsule."""

    capsule_id: str
    manifest_sha256: str
    status: ReplayStatus
    requires_new_trial_for_fresh_inference: bool
    missing_evidence: tuple[str, ...]
    environment_drifts: tuple[str, ...]
    replayed_results: Mapping[str, Decimal] | None
    max_residual: Decimal | None
    detail: str

    def __post_init__(self) -> None:
        if not self.capsule_id.strip() or not self.detail.strip():
            raise ResearchCapsuleError("capsule_id and detail cannot be empty")
        if not _is_hex64(self.manifest_sha256):
            raise ResearchCapsuleError(
                "manifest_sha256 must be a 64-character lowercase hex digest"
            )
        if self.status not in _VALID_REPLAY_STATUSES:
            raise ResearchCapsuleError(f"invalid status: {self.status!r}")
        if not isinstance(self.requires_new_trial_for_fresh_inference, bool):
            raise ResearchCapsuleError("requires_new_trial_for_fresh_inference must be bool")
        object.__setattr__(self, "missing_evidence", tuple(self.missing_evidence))
        object.__setattr__(self, "environment_drifts", tuple(self.environment_drifts))
        if self.replayed_results is not None:
            rep_map = dict(self.replayed_results)
            for k, v in rep_map.items():
                _check_finite(v, f"replayed_results[{k!r}]")
            object.__setattr__(self, "replayed_results", MappingProxyType(rep_map))
        if self.max_residual is not None:
            _check_finite(self.max_residual, "max_residual", non_negative=True)
        if self.status == "incomplete":
            if not (self.missing_evidence or self.environment_drifts):
                raise ResearchCapsuleError(
                    "incomplete status requires missing_evidence or environment_drifts"
                )
            if self.replayed_results is not None or self.max_residual is not None:
                raise ResearchCapsuleError("incomplete replay cannot report replayed_results")
        else:
            if self.missing_evidence or self.environment_drifts:
                raise ResearchCapsuleError(
                    f"status={self.status!r} cannot have missing_evidence or environment_drifts"
                )
            if self.replayed_results is None or self.max_residual is None:
                raise ResearchCapsuleError(
                    f"status={self.status!r} requires replayed_results and max_residual"
                )


@dataclass(frozen=True)
class CapsuleExportBundle:
    """Owner-approved, rights-cleared export bundle with scrubbed telemetry metadata."""

    capsule_id: str
    manifest_sha256: str
    manifest_json: str
    telemetry_attributes: Mapping[str, str]
    redacted_telemetry_keys: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.capsule_id.strip() or not self.manifest_json.strip():
            raise ResearchCapsuleError("capsule_id and manifest_json cannot be empty")
        if not _is_hex64(self.manifest_sha256):
            raise ResearchCapsuleError(
                "manifest_sha256 must be a 64-character lowercase hex digest"
            )
        object.__setattr__(
            self,
            "telemetry_attributes",
            MappingProxyType(dict(self.telemetry_attributes)),
        )
        object.__setattr__(self, "redacted_telemetry_keys", tuple(self.redacted_telemetry_keys))


def verify_and_replay_capsule(
    manifest: ResearchCapsuleManifest,
    *,
    available_source_digests: Mapping[str, str],
    current_dependency_lock_digest: str,
    replay_fn: Callable[[ResearchCapsuleManifest], Mapping[str, Decimal]],
    current_code_digest: str | None = None,
) -> CapsuleReplayReport:
    """Verify source/dependency/recorded-model prerequisites before replaying deterministically."""
    manifest = ResearchCapsuleManifest.model_validate(manifest)
    missing: list[str] = []
    drifts: list[str] = []
    requires_new_trial = False

    for src in manifest.source_artifacts:
        if not src.available_in_environment or src.artifact_id not in available_source_digests:
            missing.append(f"unavailable_source:{src.artifact_id}")
        elif available_source_digests[src.artifact_id] != src.sha256:
            drifts.append(f"source_digest_mismatch:{src.artifact_id}")

    recorded_ids = {r.call_id for r in manifest.recorded_model_responses}
    for req_id in manifest.required_model_call_ids:
        if req_id not in recorded_ids:
            missing.append(f"missing_model_response:{req_id}")
            requires_new_trial = True

    if current_dependency_lock_digest != manifest.dependency_lock_digest:
        drifts.append("dependency_lock_digest_changed")
    if current_code_digest is not None and current_code_digest != manifest.code_digest:
        drifts.append("code_digest_changed")

    if missing or drifts:
        parts: list[str] = []
        if missing:
            parts.append(f"missing={','.join(missing)}")
        if drifts:
            parts.append(f"drifts={','.join(drifts)}")
        return CapsuleReplayReport(
            capsule_id=manifest.capsule_id,
            manifest_sha256=manifest.manifest_sha256,
            status="incomplete",
            requires_new_trial_for_fresh_inference=requires_new_trial,
            missing_evidence=tuple(missing),
            environment_drifts=tuple(drifts),
            replayed_results=None,
            max_residual=None,
            detail="capsule incomplete (" + "; ".join(parts) + ")",
        )

    with localcontext(_CTX):
        try:
            raw_out = replay_fn(manifest)
        except ResearchCapsuleError:
            raise
        except Exception as exc:
            raise ResearchCapsuleError(f"replay_fn raised an unexpected error: {exc}") from exc
        replayed = {str(k): v for k, v in raw_out.items()}
        for k, v in replayed.items():
            _check_finite(v, f"replayed_results[{k!r}]")
        missing_keys = sorted(set(manifest.expected_results) - set(replayed))
        if missing_keys:
            raise ResearchCapsuleError(f"replay_fn omitted expected result keys: {missing_keys!r}")
        residuals = [
            abs(replayed[k] - expected_val) for k, expected_val in manifest.expected_results.items()
        ]
        max_res = max(residuals, default=ZERO)
        status: ReplayStatus = (
            "reproduced" if max_res <= manifest.numerical_tolerance else "mismatch"
        )
        detail = (
            f"reproduced within tolerance {manifest.numerical_tolerance} (max_residual={max_res})"
            if status == "reproduced"
            else f"replay residual {max_res} exceeded tolerance {manifest.numerical_tolerance}"
        )

    return CapsuleReplayReport(
        capsule_id=manifest.capsule_id,
        manifest_sha256=manifest.manifest_sha256,
        status=status,
        requires_new_trial_for_fresh_inference=False,
        missing_evidence=(),
        environment_drifts=(),
        replayed_results=replayed,
        max_residual=max_res,
        detail=detail,
    )


def export_research_capsule(
    manifest: ResearchCapsuleManifest,
    *,
    owner_approved_export: bool,
    telemetry_attributes: Mapping[str, str] = MappingProxyType({}),
) -> CapsuleExportBundle:
    """Export a capsule strictly after owner sign-off, source-rights check, and log redaction."""
    manifest = ResearchCapsuleManifest.model_validate(manifest)
    if not isinstance(owner_approved_export, bool) or not owner_approved_export:
        raise CapsuleRightsError("capsule export requires explicit owner_approved_export=True")

    disallowed = [s.artifact_id for s in manifest.source_artifacts if not s.export_permitted]
    if disallowed:
        raise CapsuleRightsError(f"export blocked by source rights for artifact(s): {disallowed!r}")

    scrubbed: dict[str, str] = {}
    redacted_keys: list[str] = []
    for k, v in sorted(telemetry_attributes.items()):
        lowered_key = k.lower()
        val_str = str(v)
        lowered_val = val_str.strip().lower()
        if any(tok in lowered_key for tok in _SENSITIVE_KEY_TOKENS) or lowered_val.startswith(
            _SENSITIVE_VALUE_PREFIXES
        ):
            scrubbed[k] = "[REDACTED]"
            redacted_keys.append(k)
        else:
            scrubbed[k] = val_str

    manifest_json = json.dumps(manifest.model_dump(mode="json"), sort_keys=True, indent=2)
    return CapsuleExportBundle(
        capsule_id=manifest.capsule_id,
        manifest_sha256=manifest.manifest_sha256,
        manifest_json=manifest_json,
        telemetry_attributes=scrubbed,
        redacted_telemetry_keys=tuple(redacted_keys),
    )
