"""A80 evaluated continuity routing, substitute scoping, and cache identity checks."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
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
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]

DataClassification = Literal[
    "public_filing",
    "licensed_research",
    "restricted_upsi",
    "owner_private",
]
ResolutionStatus = Literal[
    "primary_active",
    "switched_to_evaluated_substitute",
    "abstained_no_evaluated_substitute",
]


class ContinuityRoutingError(ValueError):
    """Duplicate substitute configuration or invalid cache timestamp."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class SubstituteCandidate(_Record):
    """Prevalidated substitute scoped by role, language, classification, and schema contract."""

    substitute_id: Ref
    destination_id: Ref
    admitted: StrictBool
    admitted_roles: tuple[Ref, ...] = Field(min_length=1)
    supported_languages: tuple[Ref, ...] = Field(min_length=1)
    permitted_classifications: tuple[DataClassification, ...] = Field(min_length=1)
    output_contract_version: Ref
    quality_delta: FiniteDecimal
    latency_delta_ms: FiniteDecimal
    cost_delta_inr: FiniteDecimal
    admission_record_ref: Ref


class ContinuityRouteRequest(_Record):
    """Live routing request carrying task scope, classification, schema, and outage state."""

    request_id: Ref
    dossier_id: Ref
    primary_provider_id: Ref
    task_role: Ref
    language: Ref
    data_classification: DataClassification
    expected_output_contract_version: Ref
    primary_available: StrictBool
    observed_schema_version: Ref | None = None


class CachedOutputRecord(_Record):
    """Cached result bound to input digest, policy generation, contract version, and expiry."""

    cache_key: Ref
    input_sha256: Digest
    policy_generation: StrictInt = Field(ge=1)
    expires_at: Clock
    output_contract_version: Ref
    payload_ref: Ref


@dataclass(frozen=True)
class RouteSwitchRecord:
    """Recorded provider switch quantifying quality, latency, and cost effects."""

    request_id: str
    dossier_id: str
    from_provider_id: str
    to_substitute_id: str
    quality_delta: Decimal
    latency_delta_ms: Decimal
    cost_delta_inr: Decimal
    admission_record_ref: str


@dataclass(frozen=True)
class ContinuityRouteDecision:
    """Routing decision leaving unresolved items abstained and annotating affected dossiers."""

    request_id: str
    dossier_id: str
    resolution_status: ResolutionStatus
    selected_provider_id: str | None
    switch_record: RouteSwitchRecord | None
    rejected_substitute_reasons: tuple[tuple[str, str], ...]
    dossier_continuity_tag: str
    continuity_status_attached: bool


@dataclass(frozen=True)
class CacheValidationVerdict:
    """Strict input/policy/schema/expiry check prior to reusing any cached output."""

    cache_key: str
    usable: bool
    rejection_reason: str | None


class EvaluatedContinuityRouter:
    """Evaluates continuity matrix substitutions with strict role/language/data/schema guards."""

    def __init__(self, substitutes: Sequence[SubstituteCandidate]) -> None:
        val_subs = [SubstituteCandidate.model_validate(s) for s in substitutes]
        if len({s.substitute_id for s in val_subs}) != len(val_subs):
            raise ContinuityRoutingError("duplicate substitute_id in matrix")
        self._substitutes = tuple(val_subs)
        self._switches: list[RouteSwitchRecord] = []

    @property
    def switch_history(self) -> tuple[RouteSwitchRecord, ...]:
        return tuple(self._switches)

    def route(self, request: ContinuityRouteRequest) -> ContinuityRouteDecision:
        """Select primary or strictly in-scope substitute; otherwise abstain and tag dossier."""
        req = ContinuityRouteRequest.model_validate(request)
        schema_ok = (
            req.observed_schema_version is None
            or req.observed_schema_version == req.expected_output_contract_version
        )
        if req.primary_available and schema_ok:
            return ContinuityRouteDecision(
                request_id=req.request_id,
                dossier_id=req.dossier_id,
                resolution_status="primary_active",
                selected_provider_id=req.primary_provider_id,
                switch_record=None,
                rejected_substitute_reasons=(),
                dossier_continuity_tag=f"continuity:primary:{req.primary_provider_id}",
                continuity_status_attached=True,
            )

        rejected: list[tuple[str, str]] = []
        eligible: list[SubstituteCandidate] = []
        for sub in self._substitutes:
            if not sub.admitted:
                rejected.append((sub.substitute_id, "substitute_not_admitted"))
            elif req.task_role not in sub.admitted_roles:
                rejected.append((sub.substitute_id, "outside_admitted_role_scope"))
            elif req.language not in sub.supported_languages:
                rejected.append((sub.substitute_id, f"unsupported_language:{req.language}"))
            elif req.data_classification not in sub.permitted_classifications:
                rejected.append(
                    (
                        sub.substitute_id,
                        f"destination_not_permitted_for:{req.data_classification}",
                    )
                )
            elif sub.output_contract_version != req.expected_output_contract_version:
                rejected.append((sub.substitute_id, "output_contract_schema_mismatch"))
            else:
                eligible.append(sub)

        if not eligible:
            return ContinuityRouteDecision(
                request_id=req.request_id,
                dossier_id=req.dossier_id,
                resolution_status="abstained_no_evaluated_substitute",
                selected_provider_id=None,
                switch_record=None,
                rejected_substitute_reasons=tuple(rejected),
                dossier_continuity_tag="continuity:abstained_unresolved",
                continuity_status_attached=True,
            )

        chosen = max(eligible, key=lambda s: (s.quality_delta, -s.cost_delta_inr, s.substitute_id))
        switch = RouteSwitchRecord(
            request_id=req.request_id,
            dossier_id=req.dossier_id,
            from_provider_id=req.primary_provider_id,
            to_substitute_id=chosen.substitute_id,
            quality_delta=chosen.quality_delta,
            latency_delta_ms=chosen.latency_delta_ms,
            cost_delta_inr=chosen.cost_delta_inr,
            admission_record_ref=chosen.admission_record_ref,
        )
        self._switches.append(switch)
        return ContinuityRouteDecision(
            request_id=req.request_id,
            dossier_id=req.dossier_id,
            resolution_status="switched_to_evaluated_substitute",
            selected_provider_id=chosen.substitute_id,
            switch_record=switch,
            rejected_substitute_reasons=tuple(rejected),
            dossier_continuity_tag=f"continuity:substitute:{chosen.substitute_id}",
            continuity_status_attached=True,
        )


def validate_cached_output(
    cached: CachedOutputRecord,
    *,
    expected_input_sha256: str,
    current_policy_generation: int,
    expected_contract_version: str,
    now: datetime,
) -> CacheValidationVerdict:
    """Validate cached output against full input, policy generation, schema, and expiry."""
    cached = CachedOutputRecord.model_validate(cached)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ContinuityRoutingError("now must be timezone-aware")
    now_utc = now.astimezone(UTC)

    reason: str | None = None
    if cached.input_sha256 != expected_input_sha256:
        reason = "cache_input_digest_mismatch"
    elif cached.policy_generation != current_policy_generation:
        reason = "cache_policy_generation_stale"
    elif cached.output_contract_version != expected_contract_version.strip():
        reason = "cache_output_contract_mismatch"
    elif now_utc > cached.expires_at:
        reason = "cache_expired"

    return CacheValidationVerdict(
        cache_key=cached.cache_key,
        usable=(reason is None),
        rejection_reason=reason,
    )
