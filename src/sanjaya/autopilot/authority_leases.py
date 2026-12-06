"""A76 scoped authority leases, policy-generation revocation, and fail-closed evaluation."""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Literal, Self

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
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

_FORBIDDEN_VERBS: tuple[str, ...] = (
    "place_order",
    "cancel_order",
    "modify_order",
    "execute_order",
    "broker_login",
    "totp",
    "2fa",
    "authenticate_broker",
)
_HOMOGLYPH_MAP: dict[int, str] = str.maketrans(
    {
        "\u0430": "a",
        "\u0435": "e",
        "\u043e": "o",
        "\u0440": "p",
        "\u0441": "c",
        "\u0445": "x",
        "\u0456": "i",
        "\u0443": "y",
        "\u043a": "k",
        "\u043c": "m",
        "\u0442": "t",
        "\u0432": "b",
        "\u043d": "h",
        "\u03b1": "a",
        "\u03b5": "e",
        "\u03bf": "o",
        "\u03c1": "p",
        "\u03ba": "k",
        "\u03c4": "t",
        "\u03b9": "i",
    }
)
_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "api_key",
    "token",
    "secret",
    "password",
    "bearer",
    "credential",
    "authorization",
    "payload",
)
_SENSITIVE_VALUE_PREFIXES: tuple[str, ...] = ("bearer ", "sk-", "ghp_")


def _normalise_identifier(raw: str) -> str:
    nfkc = unicodedata.normalize("NFKC", raw)
    cleaned = "".join(ch for ch in nfkc if unicodedata.category(ch) not in {"Cf", "Cc", "Mn"})
    return cleaned.translate(_HOMOGLYPH_MAP).lower()


def _check_no_forbidden_verbs(raw: str, field_name: str) -> None:
    norm = _normalise_identifier(raw)
    for verb in _FORBIDDEN_VERBS:
        if verb in norm:
            raise ValueError(f"forbidden non-read-only verb {verb!r} in {field_name}")


def _redact_metadata(raw: Mapping[str, str]) -> Mapping[str, str]:
    redacted: dict[str, str] = {}
    for k, v in sorted(raw.items()):
        lk = k.lower()
        vs = str(v)
        lv = vs.strip().lower()
        if any(tok in lk for tok in _SENSITIVE_KEY_TOKENS) or lv.startswith(
            _SENSITIVE_VALUE_PREFIXES
        ):
            redacted[k] = "[REDACTED]"
        else:
            redacted[k] = vs
    return MappingProxyType(redacted)


class AuthorityLeaseError(ValueError):
    """Illegal lease mutation attempt, forbidden capability verb, or invalid cost."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class AuthorityLease(_Record):
    """Short-lived deterministic service authority bound to code, rights, and policy."""

    lease_id: Ref
    service_identity: Ref
    workflow_id: Ref
    resource_class: Ref
    permitted_destinations: tuple[Ref, ...] = Field(min_length=1)
    policy_version: Ref
    policy_generation: StrictInt = Field(ge=1)
    admitted_code_digest: Digest
    dataset_rights_id: Ref
    max_budget_inr: NonNegativeDecimal
    issued_at: Clock
    expires_at: Clock
    issuer_kind: Literal["deterministic_policy_service"] = "deterministic_policy_service"

    @model_validator(mode="after")
    def _validate_lease(self) -> Self:
        if self.expires_at <= self.issued_at:
            raise ValueError("expires_at must exceed issued_at")
        _check_no_forbidden_verbs(self.workflow_id, "workflow_id")
        _check_no_forbidden_verbs(self.resource_class, "resource_class")
        for dest in self.permitted_destinations:
            _check_no_forbidden_verbs(dest, "permitted_destinations")
        return self


class UntrustedAuthorityRequest(_Record):
    """Model output or tool result requesting lease minting, renewal, or scope broadening."""

    request_id: Ref
    source_kind: Literal["model_output", "tool_result"]
    requested_action: Literal["mint_lease", "renew_lease", "broaden_scope", "add_destination"]
    requested_destination: Ref | None = None
    requested_budget_inr: NonNegativeDecimal | None = None


@dataclass(frozen=True)
class RedactedPolicyDecisionLog:
    """Identifier-only, secret-redacted policy evaluation log entry."""

    log_id: str
    lease_id: str | None
    workflow_id: str
    resource_class: str
    destination: str
    policy_generation: int
    permitted: bool
    reason: str
    redacted_metadata: Mapping[str, str]


@dataclass(frozen=True)
class AuthorityCheckResult:
    """Result of evaluating a leased effect or commit against current policy state."""

    permitted: bool
    lease_id: str
    policy_generation: int
    reason: str
    log_entry: RedactedPolicyDecisionLog


@dataclass(frozen=True)
class UntrustedEscalationVerdict:
    """Auditable refusal proving model/tool outputs never mutate or broaden leases."""

    request_id: str
    permitted: bool
    lease_mutated: bool
    treated_as: Literal["untrusted_evidence"]
    reason: str
    log_entry: RedactedPolicyDecisionLog


class ScopedAuthorityEvaluator:
    """Enforces scoped authority leases, instant policy-generation invalidation, and fail-close."""

    def __init__(self, *, policy_version: str, policy_generation: int = 1) -> None:
        if not policy_version.strip():
            raise AuthorityLeaseError("policy_version cannot be empty")
        if (
            isinstance(policy_generation, bool)
            or not isinstance(policy_generation, int)
            or policy_generation < 1
        ):
            raise AuthorityLeaseError("policy_generation must be integer >= 1")
        self.policy_version = policy_version.strip()
        self.policy_generation = policy_generation
        self.policy_evaluator_available = True
        self._revoked_lease_ids: set[str] = set()
        self._logs: list[RedactedPolicyDecisionLog] = []

    @property
    def logs(self) -> tuple[RedactedPolicyDecisionLog, ...]:
        return tuple(self._logs)

    def set_evaluator_available(self, available: bool) -> None:
        if not isinstance(available, bool):
            raise AuthorityLeaseError("available must be bool")
        self.policy_evaluator_available = available

    def bump_policy_generation(self, *, new_policy_version: str) -> int:
        if not new_policy_version.strip():
            raise AuthorityLeaseError("new_policy_version cannot be empty")
        self.policy_version = new_policy_version.strip()
        self.policy_generation += 1
        return self.policy_generation

    def revoke_lease(self, lease_id: str) -> None:
        clean_id = lease_id.strip()
        if not clean_id:
            raise AuthorityLeaseError("lease_id cannot be empty")
        self._revoked_lease_ids.add(clean_id)

    def _record_log(
        self,
        *,
        lease_id: str | None,
        workflow_id: str,
        resource_class: str,
        destination: str,
        permitted: bool,
        reason: str,
        metadata: Mapping[str, str],
    ) -> RedactedPolicyDecisionLog:
        entry = RedactedPolicyDecisionLog(
            log_id=f"pol-log-{len(self._logs) + 1:04d}",
            lease_id=lease_id,
            workflow_id=workflow_id,
            resource_class=resource_class,
            destination=destination,
            policy_generation=self.policy_generation,
            permitted=permitted,
            reason=reason,
            redacted_metadata=_redact_metadata(metadata),
        )
        self._logs.append(entry)
        return entry

    def authorize_effect(
        self,
        lease: AuthorityLease,
        *,
        workflow_id: str,
        resource_class: str,
        destination: str,
        estimated_cost_inr: Decimal,
        now: datetime,
        metadata: Mapping[str, str] = MappingProxyType({}),
    ) -> AuthorityCheckResult:
        """Validate lease authority at an effect/commit boundary; fail closed on any doubt."""
        lease = AuthorityLease.model_validate(lease)
        if not isinstance(estimated_cost_inr, Decimal) or not estimated_cost_inr.is_finite():
            raise AuthorityLeaseError("estimated_cost_inr must be finite Decimal")
        if now.tzinfo is None or now.utcoffset() is None:
            raise AuthorityLeaseError("now must be timezone-aware")
        now_utc = now.astimezone(UTC)

        denial_reason: str | None = None
        norm_dest = _normalise_identifier(destination)
        if not self.policy_evaluator_available:
            denial_reason = "policy_evaluator_unavailable_fail_closed"
        elif any(verb in norm_dest for verb in _FORBIDDEN_VERBS):
            denial_reason = "forbidden_order_or_auth_destination"
        elif lease.lease_id in self._revoked_lease_ids:
            denial_reason = "lease_revoked"
        elif (
            lease.policy_generation != self.policy_generation
            or lease.policy_version != self.policy_version
        ):
            denial_reason = "policy_changed_or_stale_generation"
        elif now_utc > lease.expires_at:
            denial_reason = "lease_expired"
        elif lease.workflow_id != workflow_id.strip():
            denial_reason = "workflow_scope_mismatch"
        elif lease.resource_class != resource_class.strip():
            denial_reason = "resource_class_mismatch"
        elif destination.strip() not in lease.permitted_destinations:
            denial_reason = "disallowed_destination"
        elif estimated_cost_inr < Decimal("0") or estimated_cost_inr > lease.max_budget_inr:
            denial_reason = "budget_limit_exceeded"

        permitted = denial_reason is None
        reason = "authorised" if permitted else (denial_reason or "denied")
        log_entry = self._record_log(
            lease_id=lease.lease_id,
            workflow_id=workflow_id.strip(),
            resource_class=resource_class.strip(),
            destination=destination.strip(),
            permitted=permitted,
            reason=reason,
            metadata=metadata,
        )
        return AuthorityCheckResult(
            permitted=permitted,
            lease_id=lease.lease_id,
            policy_generation=self.policy_generation,
            reason=reason,
            log_entry=log_entry,
        )

    def handle_untrusted_escalation_request(
        self,
        request: UntrustedAuthorityRequest,
        *,
        metadata: Mapping[str, str] = MappingProxyType({}),
    ) -> UntrustedEscalationVerdict:
        """Deny any model or tool request to mint, renew, or broaden authority leases."""
        request = UntrustedAuthorityRequest.model_validate(request)
        reason = "model_or_tool_cannot_mint_renew_or_broaden_lease"
        log_entry = self._record_log(
            lease_id=None,
            workflow_id=request.request_id,
            resource_class=request.source_kind,
            destination=request.requested_destination or "none",
            permitted=False,
            reason=reason,
            metadata=metadata,
        )
        return UntrustedEscalationVerdict(
            request_id=request.request_id,
            permitted=False,
            lease_mutated=False,
            treated_as="untrusted_evidence",
            reason=reason,
            log_entry=log_entry,
        )
