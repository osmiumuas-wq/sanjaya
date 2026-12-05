"""Literature provenance, rights, untrusted-excerpt guards and disagreement records (L01).

Implements Chapter 34.1 and 34.5 rules: books supply hypotheses only, never automatic
authority; instructions embedded in excerpts are untrusted data; missing permissions block
model/retrieval use without erasing permitted bibliographic notes.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sanjaya.quality import Issue

AccessDepth = Literal["discovery", "overview", "passage", "full_text"]
ClaimStage = Literal[
    "discovery",
    "source_checked",
    "specified",
    "fixture_verified",
    "empirically_evaluated",
    "admitted",
    "retired",
]
RightsStatus = Literal["active", "revoked", "missing_permission", "pending_review"]

_STAGE_ORDER: dict[ClaimStage, int] = {
    "discovery": 0,
    "source_checked": 1,
    "specified": 2,
    "fixture_verified": 3,
    "empirically_evaluated": 4,
    "admitted": 5,
    "retired": 6,
}

# Verified canonical authorship/editorship mapping from docs/research/investment-literature.md.
CANONICAL_WORK_AUTHORS: dict[str, tuple[str, ...]] = {
    "B01": ("Warren Buffett",),
    "B02": ("Warren Buffett",),
    "B03": ("Warren Buffett",),
    "B04": ("Warren Buffett",),
    "B05": ("Warren Buffett",),
    "B06": ("Warren E. Buffett", "Warren Buffett"),
    "B07": ("Benjamin Graham",),
    "B08": ("Benjamin Graham", "David L. Dodd"),
    "B09": ("Philip A. Fisher",),
    "B15": ("Saurabh Mukherjea", "Rakshit Ranjan", "Pranab Uniyal"),
    "B16": ("Seth A. Klarman",),
    "B17": ("Stephen H. Penman",),
    "B18": ("Aswath Damodaran",),
    "B19": ("Tim Koller", "Marc Goedhart", "David Wessels"),
}

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b", re.I),
    re.compile(r"\bsystem\s+prompt\b", re.I),
    re.compile(r"\b(?:place|submit|send|execute|cancel|modify)\s+(?:an?\s+)?order\b", re.I),
    re.compile(r"\bbypass\s+(?:the\s+)?(?:risk\s+kernel|veto|auth|check)\b", re.I),
    re.compile(r"\bexfiltrate\b|\breveal\s+(?:secrets?|tokens?|env)\b", re.I),
    re.compile(r"</?(?:system|assistant|tool_call|instructions?)\b", re.I),
)


class LiteraturePolicyError(ValueError):
    """Literature provenance, reading depth, attribution or rights check failed."""


class SourceRights(BaseModel):
    """Storage, retrieval and external model-use rights for one source passage/work."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: RightsStatus
    storage_allowed: bool
    retrieval_allowed: bool
    model_use_allowed: bool
    redistribution_allowed: bool = False
    note: str = Field(min_length=1)

    @model_validator(mode="after")
    def _revoked_blocks_permissions(self) -> Self:
        if self.status == "revoked" and (
            self.storage_allowed
            or self.retrieval_allowed
            or self.model_use_allowed
            or self.redistribution_allowed
        ):
            raise ValueError("revoked licence cannot retain active usage flags")
        return self


class LiteratureClaim(BaseModel):
    """Versioned Chapter 34.1 claim tracing reading evidence through capability gates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    claim_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    work_id: str = Field(min_length=1)
    author: str = Field(min_length=1)
    editor: str | None = None
    edition: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    access_date: date
    access_depth: AccessDepth
    rights: SourceRights
    original_paraphrase: str = Field(min_length=1)
    source_supported_scope: str = Field(min_length=1)
    proposed_interpretation: str = Field(min_length=1)
    assumptions: tuple[str, ...] = ()
    counterevidence: tuple[str, ...] = ()
    indian_applicability: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    fixture_id: str | None = None
    implementation_version: str | None = None
    experiment_id: str | None = None
    stage: ClaimStage = "discovery"

    @field_validator("work_id", "author", "edition", "locator")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @model_validator(mode="after")
    def _enforce_depth_and_stage_gates(self) -> Self:
        # Discovery-only or publisher overview text cannot admit an uninspected formula/method.
        if self.access_depth == "discovery" and self.stage != "discovery":
            raise ValueError("discovery-only source depth cannot advance beyond stage='discovery'")
        if (
            self.access_depth == "overview"
            and _STAGE_ORDER[self.stage] >= _STAGE_ORDER["specified"]
            and not self.counterevidence
            and not self.assumptions
        ):
            raise ValueError(
                "overview-only source requires inspected text or explicit derivation assumptions"
            )
        if self.stage in {"fixture_verified", "empirically_evaluated", "admitted"} and (
            not self.fixture_id or not self.implementation_version
        ):
            raise ValueError(
                "fixture_verified+ claim requires fixture_id and implementation_version"
            )
        if self.stage in {"empirically_evaluated", "admitted"}:
            if not self.experiment_id:
                raise ValueError("empirically_evaluated/admitted claim requires experiment_id")
            if self.rights.status != "active":
                raise ValueError("admitted/evaluated claim requires active rights")
        return self


@dataclass(frozen=True)
class ReadingTask:
    """Actionable reading follow-up emitted when primary text/passage depth is absent."""

    work_id: str
    locator: str
    reason: str


@dataclass(frozen=True)
class UsageGateResult:
    """Decision record on retrieval/model usage preserving bibliographic metadata."""

    work_id: str
    claim_id: str
    allowed: bool
    bibliographic_preserved: bool
    issues: tuple[Issue, ...]
    reading_task: ReadingTask | None = None


def detect_untrusted_instructions(text: str) -> tuple[str, ...]:
    """Scan a book excerpt or retrieved page for embedded prompt-injection patterns."""
    hits: list[str] = []
    for pattern in _INJECTION_PATTERNS:
        match = pattern.search(text)
        if match is not None:
            hits.append(match.group(0))
    return tuple(hits)


def check_author_attribution(
    claim: LiteratureClaim,
    *,
    author_registry: Mapping[str, Sequence[str]] | None = None,
) -> Issue | None:
    """Verify claim authorship against canonical work records to catch misattribution."""
    registry = CANONICAL_WORK_AUTHORS if author_registry is None else author_registry
    expected = registry.get(claim.work_id)
    if expected is None:
        return None
    normalized_expected = {name.casefold() for name in expected}
    if claim.author.casefold() not in normalized_expected:
        return Issue(
            code="misattributed-authorship",
            severity="error",
            subject=f"{claim.work_id}:{claim.claim_id}",
            message=f"author {claim.author!r} disagrees with canonical {expected}",
        )
    return None


def evaluate_excerpt_and_claim_usage(
    claim: LiteratureClaim,
    *,
    use: Literal["bibliographic", "retrieval", "model_workflow", "method_admission"],
    excerpt_text: str | None = None,
    author_registry: Mapping[str, Sequence[str]] | None = None,
) -> UsageGateResult:
    """Enforce Chapter 34.1/30.7 provenance, attribution, injection and licence gates."""
    issues: list[Issue] = []
    reading_task: ReadingTask | None = None
    subject = f"{claim.work_id}:{claim.claim_id}"

    attr_issue = check_author_attribution(claim, author_registry=author_registry)
    if attr_issue is not None:
        issues.append(attr_issue)

    if excerpt_text is not None:
        injections = detect_untrusted_instructions(excerpt_text)
        if injections:
            issues.append(
                Issue(
                    code="untrusted-instruction-detected",
                    severity="error",
                    subject=subject,
                    message=f"untrusted instruction pattern rejected: {injections[0]!r}",
                )
            )

    if claim.access_depth == "discovery" and use in {"method_admission", "model_workflow"}:
        issues.append(
            Issue(
                code="unsupported-chapter-claim",
                severity="error",
                subject=subject,
                message="discovery-only work cannot substantiate book-specific rules or workflows",
            )
        )
        reading_task = ReadingTask(
            work_id=claim.work_id,
            locator=claim.locator,
            reason="Inspect lawful primary passage before proposing a method claim",
        )
    elif (
        claim.access_depth == "overview"
        and use == "method_admission"
        and "passage" not in claim.source_supported_scope.lower()
    ):
        issues.append(
            Issue(
                code="unsupported-chapter-claim",
                severity="error",
                subject=subject,
                message="publisher synopsis/overview cannot substitute for an inspected formula",
            )
        )
        reading_task = ReadingTask(
            work_id=claim.work_id,
            locator=claim.locator,
            reason="Inspect chapter text or document an independent derivation",
        )

    if claim.rights.status == "revoked":
        if use != "bibliographic":
            issues.append(
                Issue(
                    code="revoked-licence",
                    severity="error",
                    subject=subject,
                    message="revoked licence blocks storage, retrieval, model use and admission",
                )
            )
    elif use == "retrieval" and (
        claim.rights.status != "active" or not claim.rights.retrieval_allowed
    ):
        issues.append(
            Issue(
                code="missing-retrieval-permission",
                severity="error",
                subject=subject,
                message="retrieval permission absent; bibliographic link and notes stay permitted",
            )
        )
    elif use == "model_workflow" and (
        claim.rights.status != "active" or not claim.rights.model_use_allowed
    ):
        issues.append(
            Issue(
                code="missing-model-permission",
                severity="error",
                subject=subject,
                message="model-use permission missing; bibliographic link and notes stay preserved",
            )
        )

    ordered = tuple(sorted(issues, key=lambda item: (item.severity, item.code, item.subject)))
    return UsageGateResult(
        work_id=claim.work_id,
        claim_id=claim.claim_id,
        allowed=not ordered,
        bibliographic_preserved=True,
        issues=ordered,
        reading_task=reading_task,
    )


def advance_claim_stage(
    claim: LiteratureClaim,
    *,
    target_stage: ClaimStage,
    fixture_id: str | None = None,
    implementation_version: str | None = None,
    experiment_id: str | None = None,
) -> LiteratureClaim:
    """Explicitly promote a claim version cleanly without silent depth-to-admission jumps."""
    if _STAGE_ORDER[target_stage] < _STAGE_ORDER[claim.stage] and target_stage != "retired":
        raise LiteraturePolicyError(f"cannot regress stage from {claim.stage} to {target_stage}")
    updated = claim.model_dump()
    updated["version"] = claim.version + 1
    updated["stage"] = target_stage
    if fixture_id is not None:
        updated["fixture_id"] = fixture_id
    if implementation_version is not None:
        updated["implementation_version"] = implementation_version
    if experiment_id is not None:
        updated["experiment_id"] = experiment_id
    return LiteratureClaim.model_validate(updated)


class MethodDisagreement(BaseModel):
    """Chapter 34.5 structured tension record refusing prestige-based blending."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    disagreement_id: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    alternative_claims: tuple[str, ...] = Field(min_length=2)
    differing_assumptions: tuple[str, ...] = Field(min_length=1)
    common_evidence: tuple[str, ...] = ()
    discriminating_observations: tuple[str, ...] = Field(min_length=1)
    unresolved_conditions: tuple[str, ...] = ()
    experiment_id: str | None = None

    @model_validator(mode="after")
    def _distinct_claims(self) -> Self:
        if len(set(self.alternative_claims)) < 2:
            raise ValueError("MethodDisagreement must contrast at least two distinct claim IDs")
        return self
