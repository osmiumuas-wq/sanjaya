"""Dated entity-link candidates and review evidence, stored in the F68 ledger."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
from itertools import pairwise
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

from sanjaya.ledger.propagation import (
    ArtifactNode,
    EvidenceCorrection,
    EvidencePropagationGraph,
    GenerationSnapshot,
    MissingDependencyError,
    PropagationReport,
    StaleGenerationError,
)

EntityKind = Literal["security", "legal_entity", "business_group", "plant", "person"]
Relation = Literal[
    "canonical_identity",
    "issued_by",
    "owns",
    "subsidiary_of",
    "operates",
    "director_of",
    "successor_of",
    "demerged_from",
]
EvidenceKind = Literal[
    "direct_assertion",
    "identifier_match",
    "identifier_conflict",
    "name_similarity",
    "address_similarity",
]
LinkStatus = Literal["proposed", "needs_review", "confirmed", "rejected"]
Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1F\x7F]+$"
    ),
]

_EXCLUSIVE = {"canonical_identity", "issued_by"}
_FIXED_KINDS = {
    "issued_by": ("security", "legal_entity"),
    "subsidiary_of": ("legal_entity", "legal_entity"),
    "operates": ("legal_entity", "plant"),
    "director_of": ("person", "legal_entity"),
    "successor_of": ("legal_entity", "legal_entity"),
    "demerged_from": ("legal_entity", "legal_entity"),
}


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", hide_input_in_errors=True, revalidate_instances="always"
    )


class EntityRef(_Record):
    kind: EntityKind
    identifier: Ref


class IdentifierComparison(_Record):
    """Two source-supplied identifiers in the same stable identifier namespace."""

    namespace: Ref
    subject_value: Ref
    target_value: Ref


class LinkEvidence(_Record):
    source_ref: Ref
    kind: EvidenceKind
    observed_at: Clock
    identifiers: IdentifierComparison | None = None

    @model_validator(mode="after")
    def _comparison_matches_kind(self) -> Self:
        if self.kind in ("identifier_match", "identifier_conflict"):
            if self.identifiers is None:
                raise ValueError("identifier evidence requires a comparison")
            matches = self.identifiers.subject_value == self.identifiers.target_value
            if matches != (self.kind == "identifier_match"):
                raise ValueError("identifier evidence disagrees with the comparison")
        elif self.identifiers is not None:
            raise ValueError("only identifier evidence may contain a comparison")
        return self


class LinkReview(_Record):
    verdict: Literal["confirmed", "rejected"]
    reviewer_ref: Ref
    evidence_refs: tuple[Ref, ...] = Field(min_length=1)
    reviewed_at: Clock


class EntityLink(_Record):
    """One dated candidate with optional reviewed disposition and calibrated score."""

    link_id: Ref
    subject: EntityRef
    target: EntityRef
    relation: Relation
    valid_from: date
    valid_to: date | None = None
    evidence: tuple[LinkEvidence, ...] = Field(min_length=1)
    probability: Decimal | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    calibration_ref: Ref | None = None
    review: LinkReview | None = None

    @model_validator(mode="after")
    def _validate_link(self) -> Self:
        if self.subject == self.target or (
            self.valid_to is not None and self.valid_to < self.valid_from
        ):
            raise ValueError("invalid endpoints or dates")
        required = _FIXED_KINDS.get(self.relation)
        if required is not None and (self.subject.kind, self.target.kind) != required:
            raise ValueError("relationship has incompatible entity kinds")
        if self.relation == "owns" and (
            self.subject.kind not in ("person", "legal_entity", "business_group")
            or self.target.kind != "legal_entity"
        ):
            raise ValueError("ownership requires a person, entity or group owning a legal entity")
        if self.relation == "canonical_identity" and self.subject.kind != self.target.kind:
            raise ValueError("canonical identity requires matching entity kinds")
        if (self.probability is None) != (self.calibration_ref is None):
            raise ValueError("a probability requires a calibration reference and vice versa")
        by_ref = {item.source_ref: item for item in self.evidence}
        if len(by_ref) != len(self.evidence):
            raise ValueError("duplicate source reference in link")
        if self.review is None:
            return self
        refs = self.review.evidence_refs
        if len(set(refs)) != len(refs) or not set(refs) <= by_ref.keys():
            raise ValueError("review must cite distinct evidence in the link")
        if any(item.observed_at > self.review.reviewed_at for item in self.evidence):
            raise ValueError("evidence must precede review")
        if self.review.verdict == "confirmed":
            if any(item.kind == "identifier_conflict" for item in self.evidence):
                raise ValueError("unresolved identifier conflict prevents confirmation")
            if not any(by_ref[ref].kind == "direct_assertion" for ref in refs):
                raise ValueError("confirmation requires cited direct evidence")
        return self

    @property
    def status(self) -> LinkStatus:
        if self.review is not None:
            return self.review.verdict
        if any(item.kind == "identifier_conflict" for item in self.evidence):
            return "needs_review"
        return "proposed"


class IdentityLinks(_Record):
    """One immutable resolver output, with candidate intervals and dated evidence."""

    resolver_version: Ref
    links: tuple[EntityLink, ...]

    @model_validator(mode="after")
    def _validate_links(self) -> Self:
        if len({link.link_id for link in self.links}) != len(self.links):
            raise ValueError("duplicate link identifier")
        groups: dict[tuple[EntityRef, Relation], list[EntityLink]] = defaultdict(list)
        for link in self.links:
            if link.status == "confirmed" and link.relation in _EXCLUSIVE:
                groups[link.subject, link.relation].append(link)
        for group in groups.values():
            ordered = sorted(group, key=lambda link: link.valid_from)
            for left, right in pairwise(ordered):
                if left.valid_to is None or right.valid_from <= left.valid_to:
                    raise ValueError("conflicting confirmed dates for an exclusive relationship")
        for (_subject, relation), group in groups.items():
            if relation != "canonical_identity":
                continue
            for link in group:
                for outgoing in groups.get((link.target, relation), ()):
                    if max(link.valid_from, outgoing.valid_from) <= min(
                        link.valid_to or date.max, outgoing.valid_to or date.max
                    ):
                        raise ValueError("canonical identity target must be terminal")
        return self

    def candidates(
        self, subject: EntityRef, relation: Relation, *, on: date
    ) -> tuple[EntityLink, ...]:
        """Return every candidate for the date, including rejected candidates."""
        return tuple(
            link
            for link in self.links
            if link.subject == subject
            and link.relation == relation
            and link.valid_from <= on <= (link.valid_to or date.max)
        )


class IdentityLabel(_Record):
    """One independently labelled, dated pair used for an offline comparison."""

    subject: EntityRef
    target: EntityRef
    relation: Relation
    on: date
    matches: StrictBool


@dataclass(frozen=True)
class IdentityScore:
    positive_labels: int
    negative_labels: int
    false_merges: int
    missed_matches: int


def score_identity(record: IdentityLinks, labels: Sequence[IdentityLabel]) -> IdentityScore:
    if not labels:
        raise ValueError("identity scoring requires labelled pairs")
    record = IdentityLinks.model_validate(record)
    seen: set[tuple[EntityRef, EntityRef, Relation, date]] = set()
    positives = false_merges = missed = 0
    for raw_label in labels:
        label = IdentityLabel.model_validate(raw_label)
        key = (label.subject, label.target, label.relation, label.on)
        if key in seen:
            raise ValueError("duplicate identity label pair and date")
        seen.add(key)
        confirmed = any(
            link.target == label.target and link.status == "confirmed"
            for link in record.candidates(label.subject, label.relation, on=label.on)
        )
        positives += int(label.matches)
        false_merges += int(confirmed and not label.matches)
        missed += int(label.matches and not confirmed)
    return IdentityScore(positives, len(seen) - positives, false_merges, missed)


def _validate_evidence_time(record: IdentityLinks, committed_at: datetime) -> None:
    if committed_at.tzinfo is None or committed_at.utcoffset() is None:
        raise ValueError("commit time must be timezone-aware")
    cutoff = committed_at.astimezone(UTC)
    for link in record.links:
        if any(evidence.observed_at.astimezone(UTC) > cutoff for evidence in link.evidence):
            raise ValueError("cannot publish future identity evidence")
        if link.review is not None and link.review.reviewed_at.astimezone(UTC) > cutoff:
            raise ValueError("cannot publish a future identity review")


def publish_identity(
    graph: EvidencePropagationGraph,
    artifact_id: str,
    record: IdentityLinks,
    *,
    committed_at: datetime,
) -> ArtifactNode:
    record = IdentityLinks.model_validate(record)
    _validate_evidence_time(record, committed_at)
    return graph.register_artifact(
        artifact_id=artifact_id,
        kind="identity_links",
        value=record.model_dump_json(),
        committed_at=committed_at,
    )


def _decode_identity(node: ArtifactNode) -> IdentityLinks:
    if (
        node.kind != "identity_links"
        or sha256(node.value.encode()).hexdigest() != node.value_sha256
    ):
        raise ValueError("invalid identity artifact")
    record = IdentityLinks.model_validate_json(node.value)
    _validate_evidence_time(record, node.committed_at)
    return record


def correct_identity(
    graph: EvidencePropagationGraph,
    artifact_id: str,
    record: IdentityLinks,
    *,
    expected_digest: str,
    expected_generation: int,
    correction_id: str,
    reason: str,
    committed_at: datetime,
) -> PropagationReport:
    """Publish a correction on the graph's single writer and stale prior consumers."""
    current = graph.get_current(artifact_id)
    if (current.value_sha256, current.generation) != (expected_digest, expected_generation):
        raise StaleGenerationError("identity correction needs the current artifact version")
    _decode_identity(current)
    record = IdentityLinks.model_validate(record)
    _validate_evidence_time(record, committed_at)
    correction_id = correction_id.strip()
    if any(item.correction_id == correction_id for item in graph.correction_history):
        raise ValueError("identity correction identifier already exists")
    return graph.apply_corrections(
        (
            EvidenceCorrection(
                correction_id=correction_id,
                target_artifact_id=artifact_id,
                new_value=record.model_dump_json(),
                reason=reason,
                corrected_at=committed_at,
            ),
        ),
        committed_at=committed_at,
    )


def read_identity(snapshot: GenerationSnapshot, artifact_id: str) -> IdentityLinks:
    """Read from the captured snapshot, even while its generation receives new artifacts."""
    node = snapshot.nodes.get(artifact_id)
    if node is None:
        raise MissingDependencyError("identity artifact was absent from the requested generation")
    if node.freshness != "current":
        raise StaleGenerationError("identity links are stale in the requested generation")
    if node.committed_at.astimezone(UTC) > snapshot.committed_at.astimezone(UTC):
        raise ValueError("identity artifact was committed after the snapshot")
    return _decode_identity(node)
