"""L08 source origins, transmission chains, incentive clustering, and UPSI controls."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC
from types import MappingProxyType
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

ActorRole = Literal[
    "dealer",
    "distributor",
    "executive",
    "adviser",
    "independent_regulator",
    "audited_filing",
    "customer",
    "research_analyst",
]
IncentiveNature = Literal[
    "none",
    "advisory_fee",
    "equity_compensation",
    "employment_link",
    "underwriting_mandate",
    "brokerage_commission",
    "supply_agreement",
]


class EvidenceIncentiveError(ValueError):
    """Invalid field-evidence provenance, UPSI invariant violation, or duplicate submission."""


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise EvidenceIncentiveError(f"{name} must be an integer >= {minimum}")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class EvidenceSubmission(_Record):
    """Single field or disclosure report with origin, transmission hops, and incentives."""

    submission_id: Ref
    claim_ref: Ref
    reported_by: Ref
    role: ActorRole
    original_source: Ref
    transmission_chain: tuple[Ref, ...] = Field(min_length=1)
    economic_incentives: tuple[IncentiveNature, ...] = ("none",)
    incentive_cluster_id: Ref | None = None
    collection_authorised: StrictBool = True
    collection_basis_ref: Ref
    upsi_flagged: StrictBool = False
    upsi_ref: Ref | None = None
    observed_at: Clock
    fact_payload: Ref

    @model_validator(mode="after")
    def _validate_provenance_and_controls(self) -> Self:
        if self.transmission_chain[0] != self.original_source:
            raise ValueError("transmission_chain[0] must match original_source")
        if not self.economic_incentives:
            raise ValueError("economic_incentives cannot be empty; use ('none',)")
        has_paid_incentive = any(inc != "none" for inc in self.economic_incentives)
        if has_paid_incentive and self.incentive_cluster_id is None:
            raise ValueError(
                "non-none economic_incentives require an explicit incentive_cluster_id"
            )
        if self.upsi_flagged and self.upsi_ref is None:
            raise ValueError("upsi_flagged=True requires an explicit upsi_ref")
        return self


@dataclass(frozen=True)
class EvidenceIndependenceReport:
    """Independence audit collapsing shared origins/incentive groups and enforcing UPSI holds."""

    claim_ref: str
    submitted_count: int
    authorised_count: int
    excluded_unauthorised_ids: tuple[str, ...]
    effective_origin_count: int
    distinct_origins: tuple[str, ...]
    independent_confirmation_count: int
    independence_cluster_members: Mapping[str, tuple[str, ...]]
    unauthorised_evidence_blocked: bool
    upsi_hold_active: bool
    upsi_flagged_submission_ids: tuple[str, ...]
    publication_blocked: bool
    misconduct_inferred: bool
    compliance_reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.claim_ref.strip():
            raise EvidenceIncentiveError("claim_ref cannot be empty")
        _check_int(self.submitted_count, "submitted_count", minimum=0)
        _check_int(self.authorised_count, "authorised_count", minimum=0)
        _check_int(self.effective_origin_count, "effective_origin_count", minimum=0)
        _check_int(self.independent_confirmation_count, "independent_confirmation_count", minimum=0)
        for flag_name in (
            "unauthorised_evidence_blocked",
            "upsi_hold_active",
            "publication_blocked",
            "misconduct_inferred",
        ):
            if not isinstance(getattr(self, flag_name), bool):
                raise EvidenceIncentiveError(f"{flag_name} must be bool")
        if self.misconduct_inferred is not False:
            raise EvidenceIncentiveError(
                "economic incentives alone establish no misconduct; "
                "misconduct_inferred must be False"
            )
        if self.upsi_hold_active and not self.publication_blocked:
            raise EvidenceIncentiveError("upsi_hold_active=True requires publication_blocked=True")
        object.__setattr__(self, "excluded_unauthorised_ids", tuple(self.excluded_unauthorised_ids))
        object.__setattr__(self, "distinct_origins", tuple(self.distinct_origins))
        object.__setattr__(
            self, "upsi_flagged_submission_ids", tuple(self.upsi_flagged_submission_ids)
        )
        object.__setattr__(self, "compliance_reasons", tuple(self.compliance_reasons))
        frozen_clusters = {str(k): tuple(v) for k, v in self.independence_cluster_members.items()}
        object.__setattr__(self, "independence_cluster_members", MappingProxyType(frozen_clusters))


def _collapse_connected_clusters(
    submissions: Sequence[EvidenceSubmission],
) -> dict[str, tuple[str, ...]]:
    """Collapse submissions sharing an original_source OR an incentive_cluster_id."""
    if not submissions:
        return {}
    parent = {s.submission_id: s.submission_id for s in submissions}

    def _find(node: str) -> str:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def _union(a: str, b: str) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    by_origin: dict[str, list[str]] = {}
    by_incentive: dict[str, list[str]] = {}
    for sub in submissions:
        by_origin.setdefault(sub.original_source, []).append(sub.submission_id)
        if sub.incentive_cluster_id is not None:
            by_incentive.setdefault(sub.incentive_cluster_id, []).append(sub.submission_id)

    for ids in by_origin.values():
        head = ids[0]
        for other in ids[1:]:
            _union(head, other)
    for ids in by_incentive.values():
        head = ids[0]
        for other in ids[1:]:
            _union(head, other)

    grouped: dict[str, list[str]] = {}
    for sub in submissions:
        grouped.setdefault(_find(sub.submission_id), []).append(sub.submission_id)

    return {
        f"cluster-{idx:02d}": tuple(sorted(members))
        for idx, (_root, members) in enumerate(
            sorted(grouped.items(), key=lambda kv: sorted(kv[1])), start=1
        )
    }


def evaluate_evidence_independence(
    submissions: Sequence[EvidenceSubmission],
) -> EvidenceIndependenceReport:
    """Count distinct origins and independent confirmations after incentive/UPSI controls."""
    if not submissions:
        raise EvidenceIncentiveError("submissions cannot be empty")
    validated = [EvidenceSubmission.model_validate(s) for s in submissions]
    if len({s.submission_id for s in validated}) != len(validated):
        raise EvidenceIncentiveError("duplicate submission_id in submissions")
    claim_refs = {s.claim_ref for s in validated}
    if len(claim_refs) != 1:
        raise EvidenceIncentiveError("all submissions must address one single claim_ref")
    claim_ref = next(iter(claim_refs))

    unauthorised = sorted(s.submission_id for s in validated if not s.collection_authorised)
    upsi_flagged = sorted(s.submission_id for s in validated if s.upsi_flagged)

    eligible = [s for s in validated if s.collection_authorised and not s.upsi_flagged]
    reasons: list[str] = []
    if unauthorised:
        reasons.append("unauthorised_field_collection_excluded")
    upsi_hold_active = bool(upsi_flagged)
    if upsi_hold_active:
        reasons.append("upsi_hold_active_publication_blocked")

    distinct_origins = tuple(sorted({s.original_source for s in eligible}))
    clusters = _collapse_connected_clusters(eligible)

    if any(s.incentive_cluster_id is not None for s in validated):
        reasons.append("economic_incentive_relationship_clustered_without_inferring_misconduct")

    # Under an active UPSI hold, zero independent confirmations are cleared for publication!
    cleared_confirmations = 0 if upsi_hold_active else len(clusters)

    return EvidenceIndependenceReport(
        claim_ref=claim_ref,
        submitted_count=len(validated),
        authorised_count=len(validated) - len(unauthorised),
        excluded_unauthorised_ids=tuple(unauthorised),
        effective_origin_count=len(distinct_origins),
        distinct_origins=distinct_origins,
        independent_confirmation_count=cleared_confirmations,
        independence_cluster_members=clusters,
        unauthorised_evidence_blocked=bool(unauthorised),
        upsi_hold_active=upsi_hold_active,
        upsi_flagged_submission_ids=tuple(upsi_flagged),
        publication_blocked=upsi_hold_active,
        misconduct_inferred=False,
        compliance_reasons=tuple(reasons),
    )
