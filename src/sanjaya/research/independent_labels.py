"""Synthetic reference-label freezing, lineage checks and coverage accounting for M91."""

import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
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

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Amount = Annotated[Decimal, Field(allow_inf_nan=False)]


class _Input(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class Endpoint(_Input):
    endpoint_id: Ref
    issuer_ref: Ref
    metric: Ref
    scope: Literal["standalone", "consolidated"]
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    unit_scale: Ref
    rule_ref: Ref
    period_start: date
    period_end: date

    @model_validator(mode="after")
    def _valid_period(self) -> Self:
        if self.period_start > self.period_end:
            raise ValueError("endpoint period is reversed")
        return self


class Trial(_Input):
    trial_id: Ref
    registered_at: Clock
    endpoints: tuple[Endpoint, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _distinct_endpoints(self) -> Self:
        if len({item.endpoint_id for item in self.endpoints}) != len(self.endpoints):
            raise ValueError("duplicate trial endpoint")
        return self


class EvidenceLineage(_Input):
    raw_refs: tuple[Ref, ...] = Field(min_length=1)
    extraction_ref: Ref
    transformations: tuple[Ref, ...]

    def processing_refs(self) -> set[str]:
        return {self.extraction_ref, *self.transformations}


class ReferenceLabel(_Input):
    endpoint: Endpoint
    value: Amount
    adjudicator_ref: Ref
    lineage: EvidenceLineage
    method: Literal["independent_calculation", "independent_raw_review"]
    evidence_known_at: Clock
    labelled_at: Clock
    candidate_identity_visible: StrictBool
    candidate_output_visible: StrictBool

    @model_validator(mode="after")
    def _evidence_precedes_label(self) -> Self:
        if self.evidence_known_at > self.labelled_at:
            raise ValueError("reference evidence must be available at adjudication")
        if self.method == "independent_calculation" and not self.lineage.transformations:
            raise ValueError("independent calculation requires a transformation reference")
        return self


class CandidateLabel(_Input):
    endpoint: Endpoint
    value: Amount
    lineage: EvidenceLineage


class CandidateBatch(_Input):
    candidate_ref: Ref
    freeze_sha256: Digest
    released_at: Clock
    labels: tuple[CandidateLabel, ...]


def _seal_digest(trial: Trial, labelled: tuple[ReferenceLabel, ...], at: datetime) -> str:
    data = {
        "schema": "sanjaya-independent-labels-v1",
        "trial": trial.model_dump(mode="json"),
        "labels": [row.model_dump(mode="json") for row in labelled],
        "frozen_at": at.astimezone(UTC).isoformat(),
    }
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class ReferenceFreeze(_Input):
    """Internal receipt for immutable sample, reference inputs and release order."""

    trial: Trial
    labels: tuple[ReferenceLabel, ...]
    frozen_at: Clock
    digest: Digest

    @model_validator(mode="after")
    def _receipt_is_consistent(self) -> Self:
        if self.digest != _seal_digest(self.trial, self.labels, self.frozen_at):
            raise ValueError("reference receipt digest does not match sealed contents")
        if self.trial.registered_at > self.frozen_at:
            raise ValueError("reference freeze predates the trial registration")
        expected_ids = {item.endpoint_id for item in self.trial.endpoints}
        seen: set[tuple[str, str]] = set()
        for row in self.labels:
            key = (row.endpoint.endpoint_id, row.adjudicator_ref.casefold())
            if key in seen:
                raise ValueError("duplicate initial label by adjudicator and endpoint")
            seen.add(key)
            if (
                row.endpoint.endpoint_id not in expected_ids
                or not self.trial.registered_at < row.labelled_at <= self.frozen_at
            ):
                raise ValueError("reference label is outside its registered endpoint or freeze")
        return self


def freeze_reference(
    trial: Trial,
    labels: Sequence[ReferenceLabel],
    *,
    frozen_at: datetime,
) -> ReferenceFreeze:
    if frozen_at.tzinfo is None or frozen_at.utcoffset() is None:
        raise ValueError("reference freeze time must be timezone-aware")
    at = frozen_at.astimezone(UTC)
    validated = [ReferenceLabel.model_validate(item) for item in labels]
    visible = tuple(
        sorted(
            (item for item in validated if item.labelled_at <= at),
            key=lambda item: (item.endpoint.endpoint_id, item.adjudicator_ref.casefold()),
        )
    )
    trial = Trial.model_validate(trial)
    return ReferenceFreeze(
        trial=trial, labels=visible, frozen_at=at, digest=_seal_digest(trial, visible, at)
    )


OutcomeStatus = Literal[
    "scored",
    "reference_missing",
    "reference_unblinded",
    "reference_basis_mismatch",
    "reference_disagreement",
    "candidate_missing",
    "candidate_basis_mismatch",
    "shared_pipeline",
]


@dataclass(frozen=True)
class LabelOutcome:
    endpoint_id: str
    status: OutcomeStatus
    absolute_error: Decimal | None = None
    shared_raw_refs: tuple[str, ...] = ()
    shared_processing_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class IndependentLabelReport:
    trial_id: str
    freeze_sha256: str
    candidate_ref: str
    frozen_at: datetime
    released_at: datetime
    expected_count: int
    scored_count: int
    outcomes: tuple[LabelOutcome, ...]


def _lineage_overlap(
    references: list[ReferenceLabel],
    candidate: CandidateLabel | None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if candidate is None or not references:
        return (), ()
    reference_raw = {ref for row in references for ref in row.lineage.raw_refs}
    reference_processing = {ref for row in references for ref in row.lineage.processing_refs()}
    candidate_raw = set(candidate.lineage.raw_refs)
    candidate_processing = candidate.lineage.processing_refs()
    shared_processing = (
        reference_processing & (candidate_raw | candidate_processing)
        | reference_raw & candidate_processing
    )
    shared_raw = (reference_raw & candidate_raw) - shared_processing
    return tuple(sorted(shared_raw)), tuple(sorted(shared_processing))


def _outcome(
    endpoint: Endpoint,
    references: list[ReferenceLabel],
    candidate: CandidateLabel | None,
    candidate_ref: str,
) -> LabelOutcome:
    key = endpoint.endpoint_id
    shared_raw, shared_processing = _lineage_overlap(references, candidate)

    def outcome(status: OutcomeStatus, error: Decimal | None = None) -> LabelOutcome:
        return LabelOutcome(key, status, error, shared_raw, shared_processing)

    if not references:
        return outcome("reference_missing")
    if any(
        row.candidate_identity_visible
        or row.candidate_output_visible
        or row.adjudicator_ref.casefold() == candidate_ref.casefold()
        for row in references
    ):
        return outcome("reference_unblinded")
    if any(row.endpoint != endpoint for row in references):
        return outcome("reference_basis_mismatch")
    if len({row.value for row in references}) != 1:
        return outcome("reference_disagreement")
    if candidate is None:
        return outcome("candidate_missing")
    if candidate.endpoint != endpoint:
        return outcome("candidate_basis_mismatch")
    if shared_processing:
        return outcome("shared_pipeline")
    difference = abs(Fraction(candidate.value) - Fraction(references[0].value))
    with localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN)):
        error = Decimal(difference.numerator) / Decimal(difference.denominator)
    return outcome("scored", error)


def score_independent_labels(
    seal: ReferenceFreeze, batch: CandidateBatch
) -> IndependentLabelReport:
    """Check an already registered, frozen reference against a single released candidate."""
    seal = ReferenceFreeze.model_validate(seal)
    batch = CandidateBatch.model_validate(batch)
    if batch.freeze_sha256 != seal.digest:
        raise ValueError("candidate receipt digest does not match the reference freeze")
    if batch.released_at <= seal.frozen_at:
        raise ValueError("candidate must be released after the reference freeze")
    expected = {item.endpoint_id for item in seal.trial.endpoints}
    candidates = {item.endpoint.endpoint_id: item for item in batch.labels}
    if len(candidates) != len(batch.labels) or not candidates.keys() <= expected:
        raise ValueError("candidate labels contain extra or duplicate endpoints")
    reference_by_id: dict[str, list[ReferenceLabel]] = defaultdict(list)
    for item in seal.labels:
        reference_by_id[item.endpoint.endpoint_id].append(item)
    outcomes = tuple(
        _outcome(
            endpoint,
            reference_by_id[endpoint.endpoint_id],
            candidates.get(endpoint.endpoint_id),
            batch.candidate_ref,
        )
        for endpoint in seal.trial.endpoints
    )
    return IndependentLabelReport(
        seal.trial.trial_id,
        seal.digest,
        batch.candidate_ref,
        seal.frozen_at,
        batch.released_at,
        len(expected),
        sum(item.status == "scored" for item in outcomes),
        outcomes,
    )
