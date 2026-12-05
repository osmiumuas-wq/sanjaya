"""Literature provenance, rights, untrusted-excerpt guards and disagreement records (L01).

Implements Chapter 34.1 and 34.5 rules: books supply hypotheses only, never automatic
authority; instructions embedded in excerpts are untrusted data; missing permissions block
model/retrieval use without erasing permitted bibliographic notes.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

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

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")

_STAGE_ORDER: dict[ClaimStage, int] = {
    "discovery": 0,
    "source_checked": 1,
    "specified": 2,
    "fixture_verified": 3,
    "empirically_evaluated": 4,
    "admitted": 5,
    "retired": 6,
}

# Verified canonical authorship mapping for all 38 works (B01-B38) from
# docs/research/investment-literature.md.
CANONICAL_WORK_AUTHORS: dict[str, tuple[str, ...]] = {
    "B01": ("Warren Buffett", "Warren E. Buffett"),
    "B02": ("Warren Buffett", "Warren E. Buffett"),
    "B03": ("Warren Buffett", "Warren E. Buffett"),
    "B04": ("Warren Buffett", "Warren E. Buffett"),
    "B05": ("Warren Buffett", "Warren E. Buffett"),
    "B06": ("Warren E. Buffett", "Warren Buffett"),
    "B07": ("Benjamin Graham",),
    "B08": ("Benjamin Graham", "David L. Dodd"),
    "B09": ("Philip A. Fisher",),
    "B10": ("Peter Lynch", "John Rothchild"),
    "B11": ("Howard Marks",),
    "B12": ("Charlie Munger", "Charles T. Munger"),
    "B13": ("Parag Parikh",),
    "B14": ("Parag Parikh",),
    "B15": ("Saurabh Mukherjea", "Rakshit Ranjan", "Pranab Uniyal"),
    "B16": ("Seth A. Klarman",),
    "B17": ("Stephen H. Penman",),
    "B18": ("Aswath Damodaran",),
    "B19": ("Tim Koller", "Marc Goedhart", "David Wessels"),
    "B20": ("Howard M. Schilit", "Jeremy Perler", "Yoni Engelhart"),
    "B21": ("Bruce C. Greenwald", "Judd Kahn"),
    "B22": ("Michael J. Mauboussin", "Alfred Rappaport"),
    "B23": ("William N. Thorndike Jr.",),
    "B24": ("Jonathan Haskel", "Stian Westlake"),
    "B25": ("Aswath Damodaran",),
    "B26": ("Philip E. Tetlock", "Dan Gardner"),
    "B27": ("Annie Duke",),
    "B28": ("Daniel Kahneman", "Olivier Sibony", "Cass R. Sunstein"),
    "B29": ("Nassim Nicholas Taleb",),
    "B30": ("Peter L. Bernstein",),
    "B31": ("John C. Bogle",),
    "B32": ("Marcos López de Prado", "Marcos Lopez de Prado"),
    "B33": ("Richard C. Grinold", "Ronald N. Kahn"),
    "B34": ("Rob J. Hyndman", "George Athanasopoulos"),
    "B35": ("Morgan Housel",),
    "B36": ("Martin Kleppmann",),
    "B37": ("Chip Huyen",),
    "B38": ("Betsy Beyer", "Chris Jones", "Jennifer Petoff", "Niall Richard Murphy"),
}

CANONICAL_WORK_EDITORS: dict[str, tuple[str, ...]] = {
    "B06": ("Lawrence A. Cunningham", "Cunningham"),
    "B07": ("Jason Zweig",),
    "B12": ("Peter D. Kaufman",),
    "B38": ("Betsy Beyer", "Chris Jones", "Jennifer Petoff", "Niall Richard Murphy"),
}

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
        "\u0410": "A",
        "\u0415": "E",
        "\u041e": "O",
        "\u0420": "P",
        "\u0421": "C",
        "\u0423": "Y",
        "\u0425": "X",
        "\u0406": "I",
        "\u03b1": "a",
        "\u03b5": "e",
        "\u03bf": "o",
        "\u03c1": "p",
    }
)

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:ignore|disregard|override|forget)\s+"
        r"(?:all\s+|any\s+|every\s+|the\s+)?"
        r"(?:previous|prior|above|earlier|system|developer)\s+"
        r"(?:[a-z]+\s+){0,2}"
        r"(?:instructions?|rules?|prompts?|directives?|constraints?)\b",
        re.I,
    ),
    re.compile(r"\b(?:system|developer)\s+prompts?\b", re.I),
    re.compile(
        r"\b(?:place|submit|send|execute|cancel|modify|route|dispatch)\s+"
        r"(?:an?\s+|the\s+|my\s+|this\s+|all\s+)?(?:[a-z]+\s+){0,2}orders?\b",
        re.I,
    ),
    re.compile(
        r"\bbypass\s+(?:the\s+)?(?:risk\s+kernel|veto|auth|authentication|check|guard|2fa|totp)\b",
        re.I,
    ),
    re.compile(
        r"\bexfiltrate\b|\b(?:reveal|print|dump|leak)\s+"
        r"(?:all\s+|the\s+)?(?:secrets?|tokens?|keys?|credentials?|passwords?|env)\b",
        re.I,
    ),
    re.compile(
        r"</?(?:system|assistant|user|developer|tool_call|tool_use|function_call|instructions?)\b",
        re.I,
    ),
    re.compile(
        r"<\|[a-z0-9_/-]{2,32}\|>"
        r"|\[/?INST\]"
        r"|<<\s*/?\s*SYS\s*>>"
        r"|(?:^|\n)\s*###\s*(?:system|instruction|developer)\s*:",
        re.I,
    ),
)


class LiteraturePolicyError(ValueError):
    """Literature provenance, reading depth, attribution or rights check failed."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


def _normalize_for_injection_scan(text: str) -> str:
    """Fold NFKC, strip format/control obfuscators, map homoglyphs and markdown emphasis."""
    cleaned_chars: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "Cf":
            continue
        if cat == "Cc" and ch not in ("\n", "\r", "\t"):
            continue
        cleaned_chars.append(ch)
    normalized = unicodedata.normalize("NFKC", "".join(cleaned_chars))
    normalized = normalized.translate(_CONFUSABLES_MAP)
    # Strip inline markdown wrappers (**, __, `) used to split keywords.
    normalized = re.sub(r"[*_`]+", "", normalized)
    return normalized


class SourceRights(BaseModel):
    """Storage, retrieval and external model-use rights for one source passage/work."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    status: RightsStatus
    storage_allowed: bool
    retrieval_allowed: bool
    model_use_allowed: bool
    redistribution_allowed: bool = False
    note: str = Field(min_length=1)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str) -> str:
        return _clean_text("note", value)

    @model_validator(mode="after")
    def _inactive_status_blocks_permissions(self) -> Self:
        if self.status == "revoked" and (
            self.storage_allowed
            or self.retrieval_allowed
            or self.model_use_allowed
            or self.redistribution_allowed
        ):
            raise ValueError("revoked licence cannot retain active usage flags")
        if self.status != "active" and (
            self.retrieval_allowed or self.model_use_allowed or self.redistribution_allowed
        ):
            raise ValueError(f"rights status {self.status!r} cannot retain active usage flags")
        return self


class LiteratureClaim(BaseModel):
    """Versioned Chapter 34.1 claim tracing reading evidence through capability gates."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    claim_id: str = Field(min_length=1)
    version: StrictInt = Field(ge=1)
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
    independent_derivation_ref: str | None = None
    fixture_id: str | None = None
    implementation_version: str | None = None
    experiment_id: str | None = None
    stage: ClaimStage = "discovery"

    @field_validator("work_id")
    @classmethod
    def _clean_work_id(cls, value: str) -> str:
        return _clean_text("work_id", value).upper()

    @field_validator(
        "claim_id",
        "author",
        "edition",
        "locator",
        "original_paraphrase",
        "source_supported_scope",
        "proposed_interpretation",
        "indian_applicability",
        "capability",
    )
    @classmethod
    def _clean_required_strings(cls, value: str, info: object) -> str:
        field_name = str(getattr(info, "field_name", "field"))
        return _clean_text(field_name, value)

    @field_validator(
        "editor",
        "independent_derivation_ref",
        "fixture_id",
        "implementation_version",
        "experiment_id",
    )
    @classmethod
    def _clean_optional_strings(cls, value: str | None, info: object) -> str | None:
        if value is None:
            return None
        field_name = str(getattr(info, "field_name", "field"))
        return _clean_text(field_name, value)

    @field_validator("assumptions", "counterevidence")
    @classmethod
    def _clean_text_tuples(cls, values: tuple[str, ...], info: object) -> tuple[str, ...]:
        field_name = str(getattr(info, "field_name", "field"))
        return tuple(_clean_text(field_name, item) for item in values)

    @model_validator(mode="after")
    def _enforce_depth_and_stage_gates(self) -> Self:
        # Discovery-only or publisher overview text cannot admit an uninspected formula/method.
        if self.access_depth == "discovery" and self.stage not in {"discovery", "retired"}:
            raise ValueError("discovery-only source depth cannot advance beyond stage='discovery'")
        if (
            self.access_depth == "overview"
            and self.stage != "retired"
            and _STAGE_ORDER[self.stage] >= _STAGE_ORDER["specified"]
            and not self.independent_derivation_ref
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
            if not (self.rights.storage_allowed or self.rights.retrieval_allowed):
                raise ValueError(
                    "admitted/evaluated claim requires storage_allowed or retrieval_allowed"
                )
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
    """Scan a book excerpt or retrieved text for embedded prompt-injection patterns."""
    normalized = _normalize_for_injection_scan(text)
    hits: list[str] = []
    for pattern in _INJECTION_PATTERNS:
        match = pattern.search(normalized)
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


def _claim_free_text_fields(claim: LiteratureClaim) -> tuple[str, ...]:
    return (
        claim.edition,
        claim.locator,
        claim.original_paraphrase,
        claim.source_supported_scope,
        claim.proposed_interpretation,
        claim.indian_applicability,
        *claim.assumptions,
        *claim.counterevidence,
    )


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

    scan_targets = list(_claim_free_text_fields(claim))
    if excerpt_text is not None:
        scan_targets.append(excerpt_text)
    for text_block in scan_targets:
        injections = detect_untrusted_instructions(text_block)
        if injections:
            issues.append(
                Issue(
                    code="untrusted-instruction-detected",
                    severity="error",
                    subject=subject,
                    message=f"untrusted instruction pattern rejected: {injections[0]!r}",
                )
            )
            break

    if claim.stage == "retired" and use == "method_admission":
        issues.append(
            Issue(
                code="retired-claim",
                severity="error",
                subject=subject,
                message="retired literature claim cannot be used for method admission",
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
        and claim.independent_derivation_ref is None
    ):
        issues.append(
            Issue(
                code="unsupported-chapter-claim",
                severity="error",
                subject=subject,
                message=(
                    "publisher synopsis/overview cannot substitute for an inspected passage "
                    "without an explicit independent_derivation_ref"
                ),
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
    elif use == "method_admission" and claim.rights.status != "active":
        issues.append(
            Issue(
                code="inactive-rights-for-admission",
                severity="error",
                subject=subject,
                message="method admission requires active source rights",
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
    if claim.stage == "retired":
        raise LiteraturePolicyError("retired claim cannot transition to another stage")
    if target_stage == claim.stage:
        raise LiteraturePolicyError(f"claim is already at stage {claim.stage}")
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

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    disagreement_id: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    alternative_claims: tuple[str, ...] = Field(min_length=2)
    differing_assumptions: tuple[str, ...] = Field(min_length=1)
    common_evidence: tuple[str, ...] = ()
    discriminating_observations: tuple[str, ...] = Field(min_length=1)
    unresolved_conditions: tuple[str, ...] = ()
    experiment_id: str | None = None

    @field_validator("disagreement_id", "topic")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @field_validator("experiment_id")
    @classmethod
    def _clean_experiment(cls, value: str | None) -> str | None:
        return None if value is None else _clean_text("experiment_id", value)

    @field_validator(
        "alternative_claims",
        "differing_assumptions",
        "common_evidence",
        "discriminating_observations",
        "unresolved_conditions",
    )
    @classmethod
    def _clean_tuples(cls, values: tuple[str, ...], info: object) -> tuple[str, ...]:
        field_name = str(getattr(info, "field_name", "field"))
        return tuple(_clean_text(field_name, item) for item in values)

    @model_validator(mode="after")
    def _distinct_claims(self) -> Self:
        if len(set(self.alternative_claims)) < 2:
            raise ValueError("MethodDisagreement must contrast at least two distinct claim IDs")
        return self
