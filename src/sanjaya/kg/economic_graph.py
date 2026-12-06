"""Bi-temporal India Economic Knowledge Graph and shock propagation (Plan Ch. 8.4 / 5.3)."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from sanjaya.ingest.exchange.eod import IST

_DEC_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_ZERO = Decimal("0")
_ONE = Decimal("1")

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
RefStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
WeightDecimal = Annotated[Decimal, Field(ge=-1, le=1, allow_inf_nan=False)]
ConfidenceDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

NodeType = Literal[
    "company",
    "security",
    "business_group",
    "person",
    "investor",
    "sector",
    "product_or_commodity",
    "country_or_region",
    "policy_or_scheme",
    "regulator",
    "event",
    "document",
]

EdgeType = Literal[
    "OWNS",
    "CONTROLS",
    "PART_OF_GROUP",
    "DIRECTOR_OF",
    "AUDITED_BY",
    "SUPPLIES",
    "CUSTOMER_OF",
    "COMPETES_WITH",
    "PRODUCES",
    "CONSUMES",
    "SELLS_TO_REGION",
    "REGULATED_BY",
    "BENEFITS_FROM",
    "HURT_BY",
    "PLEDGED_TO",
    "RELATED_PARTY_TXN",
    "RATED_BY",
    "MENTIONED_IN",
]


class KnowledgeGraphError(ValueError):
    """Raised on invalid KG nodes, edges, dates, or propagation parameters."""


def _normalise_as_of(as_of: datetime) -> tuple[datetime, date]:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise KnowledgeGraphError("as_of must be timezone-aware")
    return as_of.astimezone(UTC), as_of.astimezone(IST).date()


class KGNode(BaseModel):
    """Typed entity node in the India Economic Knowledge Graph."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_id: CleanStr
    node_type: NodeType
    label: CleanStr


class KGEdge(BaseModel):
    """Bi-temporal directed relationship edge with signed weight and confidence.

    Convention: negative ``weight`` indicates an adverse causal transmission (such as
    an adverse ``HURT_BY`` or cost-spike impact); positive ``weight`` indicates same-sign
    transmission.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    edge_id: CleanStr
    source_id: CleanStr
    target_id: CleanStr
    edge_type: EdgeType
    weight: WeightDecimal
    confidence: ConfidenceDecimal
    valid_from: date
    valid_to: date | None = None
    known_at: Clock
    source_doc_ref: RefStr

    @model_validator(mode="after")
    def _validate_dates(self) -> Self:
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise KnowledgeGraphError("valid_to cannot precede valid_from")
        return self


class ShockImpact(BaseModel):
    """Aggregated simple-path impact transmitted to a single target node."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_id: CleanStr
    node_type: NodeType
    cumulative_impact: Decimal
    min_hops: int = Field(ge=1)
    contributing_paths: tuple[tuple[str, ...], ...]


class ShockPropagationReport(BaseModel):
    """Deterministic multi-hop shock propagation output as of a knowledge time."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    origin_node_id: CleanStr
    as_of: Clock
    initial_shock: Decimal
    max_hops: int = Field(ge=1)
    damping: Decimal
    impacts: tuple[ShockImpact, ...]


class IndiaEconomicKG:
    """Point-in-time India Economic Knowledge Graph supporting cycle-safe shock propagation."""

    def __init__(self) -> None:
        self._nodes: dict[str, KGNode] = {}
        self._edges: dict[str, KGEdge] = {}

    def add_node(self, node: KGNode) -> None:
        """Register a graph node; reject conflicting redefinition of an existing ID."""
        node = KGNode.model_validate(node)
        existing = self._nodes.get(node.node_id)
        if existing is not None:
            if existing != node:
                raise KnowledgeGraphError(
                    f"node {node.node_id!r} already exists with conflicting metadata"
                )
            return
        self._nodes[node.node_id] = node

    def add_edge(self, edge: KGEdge) -> None:
        """Register a bi-temporal edge after confirming both endpoint nodes exist."""
        edge = KGEdge.model_validate(edge)
        if edge.source_id not in self._nodes:
            raise KnowledgeGraphError(f"unknown source_id {edge.source_id!r}")
        if edge.target_id not in self._nodes:
            raise KnowledgeGraphError(f"unknown target_id {edge.target_id!r}")
        existing = self._edges.get(edge.edge_id)
        if existing is not None:
            if existing != edge:
                raise KnowledgeGraphError(
                    f"edge {edge.edge_id!r} already exists with conflicting payload"
                )
            return
        self._edges[edge.edge_id] = edge

    def active_edges_as_of(self, as_of: datetime) -> tuple[KGEdge, ...]:
        """Return edges active on IST calendar date and strictly known by as_of."""
        as_of_utc, ist_day = _normalise_as_of(as_of)
        active = [
            edge
            for edge in self._edges.values()
            if edge.known_at <= as_of_utc
            and edge.valid_from <= ist_day
            and (edge.valid_to is None or ist_day <= edge.valid_to)
        ]
        active.sort(key=lambda item: item.edge_id)
        return tuple(active)

    def propagate_shock(
        self,
        origin_node_id: str,
        initial_shock: Decimal,
        *,
        as_of: datetime,
        max_hops: int = 3,
        damping: Decimal = Decimal("0.7"),
        min_abs_impact: Decimal = Decimal("0.0001"),
    ) -> ShockPropagationReport:
        """Propagate an initial shock across active edges using cycle-free simple paths."""
        clean_origin = origin_node_id.strip()
        if clean_origin not in self._nodes:
            raise KnowledgeGraphError(f"unknown origin node {origin_node_id!r}")
        if not isinstance(initial_shock, Decimal) or not initial_shock.is_finite():
            raise KnowledgeGraphError("initial_shock must be a finite Decimal")
        if (
            isinstance(max_hops, bool)
            or not isinstance(max_hops, int)
            or max_hops < 1
            or max_hops > 10
        ):
            raise KnowledgeGraphError("max_hops must lie in [1, 10]")
        if (
            not isinstance(damping, Decimal)
            or not damping.is_finite()
            or damping <= _ZERO
            or damping > _ONE
        ):
            raise KnowledgeGraphError("damping must lie in (0, 1]")
        if (
            not isinstance(min_abs_impact, Decimal)
            or not min_abs_impact.is_finite()
            or min_abs_impact < _ZERO
        ):
            raise KnowledgeGraphError("min_abs_impact must be a finite non-negative Decimal")

        as_of_utc, _ = _normalise_as_of(as_of)
        active = self.active_edges_as_of(as_of_utc)
        outgoing: dict[str, list[KGEdge]] = defaultdict(list)
        for edge in active:
            outgoing[edge.source_id].append(edge)

        totals: dict[str, Decimal] = defaultdict(lambda: _ZERO)
        min_hops_by_node: dict[str, int] = {}
        paths_by_node: dict[str, list[tuple[str, ...]]] = defaultdict(list)

        with localcontext(_DEC_CTX):
            stack: list[tuple[str, tuple[str, ...], Decimal, int]] = [
                (clean_origin, (clean_origin,), initial_shock, 0)
            ]
            while stack:
                current_id, path, impact, hops = stack.pop()
                if hops >= max_hops or abs(impact) < min_abs_impact:
                    continue
                for edge in outgoing.get(current_id, ()):
                    if edge.target_id in path:
                        continue
                    next_impact = impact * edge.weight * edge.confidence * damping
                    if abs(next_impact) < min_abs_impact:
                        continue
                    next_path = (*path, edge.target_id)
                    next_hops = hops + 1
                    totals[edge.target_id] += next_impact
                    paths_by_node[edge.target_id].append(next_path)
                    prior_hops = min_hops_by_node.get(edge.target_id)
                    if prior_hops is None or next_hops < prior_hops:
                        min_hops_by_node[edge.target_id] = next_hops
                    if next_hops < max_hops:
                        stack.append((edge.target_id, next_path, next_impact, next_hops))

        impacts: list[ShockImpact] = []
        for target_id, total in totals.items():
            if abs(total) < min_abs_impact:
                continue
            target_node = self._nodes[target_id]
            impacts.append(
                ShockImpact(
                    node_id=target_id,
                    node_type=target_node.node_type,
                    cumulative_impact=total,
                    min_hops=min_hops_by_node[target_id],
                    contributing_paths=tuple(sorted(paths_by_node[target_id])),
                )
            )
        impacts.sort(key=lambda item: (-abs(item.cumulative_impact), item.node_id))

        return ShockPropagationReport(
            origin_node_id=clean_origin,
            as_of=as_of_utc,
            initial_shock=initial_shock,
            max_hops=max_hops,
            damping=damping,
            impacts=tuple(impacts),
        )

    def business_group_members(self, group_id: str, *, as_of: datetime) -> tuple[str, ...]:
        """Return sorted node IDs belonging to ``group_id`` via PART_OF_GROUP at as_of."""
        clean_group = group_id.strip()
        if clean_group not in self._nodes:
            raise KnowledgeGraphError(f"unknown group_id {group_id!r}")
        members = {
            edge.source_id
            for edge in self.active_edges_as_of(as_of)
            if edge.edge_type == "PART_OF_GROUP" and edge.target_id == clean_group
        }
        return tuple(sorted(members))
