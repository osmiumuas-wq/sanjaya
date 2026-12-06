"""Claim-level provenance analysis over dated, explicitly supplied derivations."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from graphlib import CycleError, TopologicalSorter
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

Stance = Literal["supports", "opposes"]
Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", hide_input_in_errors=True, revalidate_instances="always"
    )


class Origin(_Record):
    """Canonical identity of a primary observation and any evidenced independence group."""

    key: Ref
    group: Ref | None = None
    group_evidence: Ref | None = None

    @model_validator(mode="after")
    def _group_needs_evidence(self) -> Self:
        if (self.group is None) != (self.group_evidence is None):
            raise ValueError("independence group requires a reference to supporting evidence")
        return self


class LineageReview(_Record):
    """Dated evidence that the listed parents account for the claim in this document."""

    parent_ids: tuple[Ref, ...] = Field(min_length=1)
    evidence_ref: Ref
    reviewed_at: Clock

    @model_validator(mode="after")
    def _unique_parents(self) -> Self:
        if len(set(self.parent_ids)) != len(self.parent_ids):
            raise ValueError("lineage review parent identifiers must be unique")
        return self


class Trace(_Record):
    trace_id: Ref
    source_ref: Ref
    observed_at: Clock
    origin: Origin | None = None
    lineage: LineageReview | None = None

    @model_validator(mode="after")
    def _review_is_dated(self) -> Self:
        if self.lineage is not None and (
            self.origin or self.lineage.reviewed_at < self.observed_at
        ):
            raise ValueError("lineage review requires an observed, non-origin trace")
        return self


class Derivation(_Record):
    child: Ref
    parent: Ref
    kind: Literal["reproduction", "syndication", "quotation", "shared_dataset", "transformation"]
    evidence_ref: Ref
    observed_at: Clock
    preserves_claim: StrictBool = False


class ClaimEvidence(_Record):
    trace_id: Ref
    stance: Stance
    observed_at: Clock


def _ordered(traces: dict[str, Trace], parents: dict[str, list[Derivation]]) -> tuple[str, ...]:
    try:
        return tuple(
            TopologicalSorter(
                {key: [edge.parent for edge in parents.get(key, ())] for key in traces}
            ).static_order()
        )
    except CycleError:
        raise ValueError("cyclic evidence lineage") from None


class EvidenceGraph(_Record):
    claim_ref: Ref
    traces: tuple[Trace, ...]
    edges: tuple[Derivation, ...]
    citations: tuple[ClaimEvidence, ...]

    @model_validator(mode="after")
    def _validate_graph(self) -> Self:
        traces = {trace.trace_id: trace for trace in self.traces}
        if len(traces) != len(self.traces):
            raise ValueError("duplicate evidence trace identifier")
        for trace in self.traces:
            if trace.lineage is not None and any(
                parent_id not in traces or parent_id == trace.trace_id
                for parent_id in trace.lineage.parent_ids
            ):
                raise ValueError("lineage review references an unknown or self trace")
        seen_edges: set[tuple[str, str, str]] = set()
        parents: dict[str, list[Derivation]] = defaultdict(list)
        for edge in self.edges:
            if edge.child not in traces or edge.parent not in traces:
                raise ValueError("derivation references an unknown trace")
            child = traces[edge.child]
            if child.origin or edge.observed_at < child.observed_at:
                raise ValueError("derivation requires an observed, non-origin child")
            key = (edge.child, edge.parent, edge.kind)
            if key in seen_edges:
                raise ValueError("duplicate derivation")
            seen_edges.add(key)
            parents[edge.child].append(edge)
        _ordered(traces, parents)
        cited: set[str] = set()
        for citation in self.citations:
            trace = traces.get(citation.trace_id)
            if trace is None or citation.observed_at < trace.observed_at:
                raise ValueError("citation requires an observed trace")
            if citation.trace_id in cited:
                raise ValueError("duplicate claim citation")
            cited.add(citation.trace_id)
        return self


@dataclass(frozen=True)
class OriginReport:
    claim_ref: str
    as_of: datetime
    supporting_documents: tuple[str, ...]
    opposing_documents: tuple[str, ...]
    supporting_origins: tuple[str, ...]
    opposing_origins: tuple[str, ...]
    independent_support: tuple[str, ...]
    independent_opposition: tuple[str, ...]
    contested_groups: tuple[str, ...]
    unresolved_documents: tuple[str, ...]


def analyse_origins(graph: EvidenceGraph, *, as_of: datetime) -> OriginReport:
    """Report known roots and conservative, uncontested independence credit."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("evidence cut-off must be timezone-aware")
    as_of = as_of.astimezone(UTC)
    graph = EvidenceGraph.model_validate(graph)
    traces = {trace.trace_id: trace for trace in graph.traces if trace.observed_at <= as_of}
    parents: dict[str, list[Derivation]] = defaultdict(list)
    incomplete: set[str] = set()
    for edge in graph.edges:
        if edge.observed_at <= as_of and edge.child in traces:
            if edge.parent in traces:
                parents[edge.child].append(edge)
            else:
                incomplete.add(edge.child)
    roots: dict[str, set[str]] = {}
    claim_roots: dict[str, set[str]] = {}
    groups: dict[str, set[str]] = defaultdict(set)
    for key in _ordered(traces, parents):
        trace = traces[key]
        if trace.origin is not None:
            roots[key] = {trace.origin.key}
            claim_roots[key] = roots[key]
            if trace.origin.group is not None:
                groups[trace.origin.key].add(trace.origin.group)
            continue
        edges = parents.get(key, ())
        roots[key] = {root for edge in edges for root in roots[edge.parent]}
        claim_roots[key] = {
            root for edge in edges if edge.preserves_claim for root in claim_roots[edge.parent]
        }
        review = trace.lineage
        if (
            review is None
            or review.reviewed_at > as_of
            or set(review.parent_ids) != {edge.parent for edge in edges}
            or any(
                edge.parent in incomplete
                or not edge.preserves_claim
                or edge.observed_at > review.reviewed_at
                or traces[edge.parent].observed_at > review.reviewed_at
                for edge in edges
            )
        ):
            incomplete.add(key)

    documents: dict[Stance, set[str]] = defaultdict(set)
    origins: dict[Stance, set[str]] = defaultdict(set)
    attributed: dict[Stance, set[str]] = defaultdict(set)
    possible: dict[Stance, set[str]] = defaultdict(set)
    unresolved: set[str] = set()
    for citation in graph.citations:
        if citation.observed_at > as_of:
            continue
        key, stance = citation.trace_id, citation.stance
        documents[stance].add(key)
        origins[stance].update(roots[key])
        possible_groups = {group for root in claim_roots[key] for group in groups[root]}
        possible[stance].update(possible_groups)
        if (
            key in incomplete
            or len(roots[key]) != 1
            or not possible_groups
            or any(len(groups[root]) != 1 for root in roots[key])
        ):
            unresolved.add(key)
        else:
            attributed[stance].update(possible_groups)
    contested = possible["supports"] & possible["opposes"]
    return OriginReport(
        claim_ref=graph.claim_ref,
        as_of=as_of,
        supporting_documents=tuple(sorted(documents["supports"])),
        opposing_documents=tuple(sorted(documents["opposes"])),
        supporting_origins=tuple(sorted(origins["supports"])),
        opposing_origins=tuple(sorted(origins["opposes"])),
        independent_support=tuple(sorted(attributed["supports"] - contested)),
        independent_opposition=tuple(sorted(attributed["opposes"] - contested)),
        contested_groups=tuple(sorted(contested)),
        unresolved_documents=tuple(sorted(unresolved)),
    )
