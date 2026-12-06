"""Evidence correction propagation and atomic generation ledger (Chapter 31 / F68).

Implements capability 68 (ADR-070; W3C PROV-O derivation vocabulary):
- Tracks an immutable DAG from ``raw_fact`` through ``claim``, ``identity_links``,
  ``feature``, ``model``, ``dossier`` and ``paper_decision`` nodes across committed
  generations.
- Refuses missing dependencies and cyclic lineage before mutating state.
- On one or more simultaneous evidence corrections, immediately marks every transitive
  descendant ``stale`` so no new decision can consume stale or mixed-generation inputs.
- Enforces an atomic stale-generation guard: a dossier or decision built against an
  earlier generation cannot commit after a correction arrives mid-flight, and partial
  recomputation over a still-stale sibling parent never promotes mixed-generation state.
- Recomputes affected descendants in strict topological order, commits a new consistent
  generation, reports affected decisions and recomputation cost, and preserves all prior
  generations and correction records intact even if an earlier value is later restored.
"""

from __future__ import annotations

import heapq
import re
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from types import MappingProxyType
from typing import Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

ArtifactKind = Literal[
    "raw_fact",
    "claim",
    "identity_links",
    "feature",
    "model",
    "dossier",
    "paper_decision",
]
ArtifactFreshness = Literal["current", "stale", "degraded"]

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


class PropagationError(ValueError):
    """Base error for F68 lineage, missing dependency, cycle or generation errors."""


class MissingDependencyError(PropagationError):
    """Raised when an artifact references an unknown dependency node."""


class CyclicLineageError(PropagationError):
    """Raised when adding or updating derivation edges would introduce a cycle."""


class StaleGenerationError(PropagationError):
    """Raised when a stale artifact or superseded generation tries to feed a new decision."""


class MixedGenerationError(PropagationError):
    """Raised when a view or artifact combines dependencies from incompatible generations."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise PropagationError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise PropagationError(f"{name} must not be empty")
    return cleaned


def _require_aware(name: str, value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise PropagationError(f"{name} must be timezone-aware")
    return value


def _require_pos_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PropagationError(f"{name} must be a positive integer")
    return value


def _require_non_neg_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PropagationError(f"{name} must be a non-negative integer")
    return value


def _value_digest(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


class ArtifactNode(BaseModel):
    """Immutable PROV-O entity snapshot pinned to one committed generation."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    artifact_id: str = Field(min_length=1)
    kind: ArtifactKind
    generation: StrictInt = Field(ge=1)
    committed_at: AwareDatetime
    value: str = Field(min_length=1)
    value_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    derived_from: tuple[str, ...] = ()
    dependency_generations: tuple[tuple[str, StrictInt], ...] = ()
    freshness: ArtifactFreshness = "current"

    @field_validator("artifact_id", "value")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @field_validator("derived_from")
    @classmethod
    def _clean_derived_from(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        cleaned = tuple(_clean_text("derived_from", item) for item in values)
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("derived_from cannot contain duplicate entries")
        return cleaned

    @model_validator(mode="after")
    def _validate_node_integrity(self) -> Self:
        if self.value_sha256 != _value_digest(self.value):
            raise ValueError("value_sha256 does not match sha256(value)")
        if self.artifact_id in self.derived_from:
            raise ValueError("artifact cannot derive from itself")
        dep_ids = tuple(pid for pid, _ in self.dependency_generations)
        if dep_ids != self.derived_from:
            raise ValueError("dependency_generations must align 1:1 with derived_from")
        for _, dep_gen in self.dependency_generations:
            if dep_gen < 1 or dep_gen > self.generation:
                raise ValueError("dependency generation must lie in [1, node.generation]")
        return self


@dataclass(frozen=True)
class EvidenceCorrection:
    """One timestamped evidence correction applied to a source or upstream artifact."""

    correction_id: str
    target_artifact_id: str
    new_value: str
    reason: str
    corrected_at: datetime
    restores_generation: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "correction_id", _clean_text("correction_id", self.correction_id))
        object.__setattr__(
            self,
            "target_artifact_id",
            _clean_text("target_artifact_id", self.target_artifact_id),
        )
        object.__setattr__(self, "new_value", _clean_text("new_value", self.new_value))
        object.__setattr__(self, "reason", _clean_text("reason", self.reason))
        _require_aware("corrected_at", self.corrected_at)
        if self.restores_generation is not None:
            _require_pos_int("restores_generation", self.restores_generation)


@dataclass(frozen=True)
class GenerationSnapshot:
    """Immutable committed generation preserved permanently for replay."""

    generation: int
    committed_at: datetime
    nodes: Mapping[str, ArtifactNode]
    correction_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _require_pos_int("generation", self.generation)
        _require_aware("committed_at", self.committed_at)
        cleaned_cids = tuple(_clean_text("correction_ids", cid) for cid in self.correction_ids)
        if len(set(cleaned_cids)) != len(cleaned_cids):
            raise PropagationError("correction_ids cannot contain duplicates")
        object.__setattr__(self, "correction_ids", cleaned_cids)
        copied = dict(self.nodes)
        for key, node in copied.items():
            if key != node.artifact_id:
                raise PropagationError(
                    f"snapshot key {key!r} != node.artifact_id {node.artifact_id!r}"
                )
            if node.generation > self.generation:
                raise PropagationError(
                    f"node {node.artifact_id!r}@gen{node.generation} exceeds snapshot "
                    f"gen{self.generation}"
                )
        object.__setattr__(self, "nodes", MappingProxyType(copied))


@dataclass(frozen=True)
class PropagationReport:
    """Audit report emitted when corrections mark descendants stale and/or recompute."""

    previous_generation: int
    committed_generation: int
    correction_ids: tuple[str, ...]
    affected_artifacts: tuple[str, ...]
    affected_decisions: tuple[str, ...]
    recomputation_order: tuple[str, ...]
    recomputation_cost_units: int

    def __post_init__(self) -> None:
        _require_pos_int("previous_generation", self.previous_generation)
        _require_pos_int("committed_generation", self.committed_generation)
        if self.committed_generation <= self.previous_generation:
            raise PropagationError("committed_generation must exceed previous_generation")
        if not self.correction_ids:
            raise PropagationError("PropagationReport requires at least one correction_id")
        _require_non_neg_int("recomputation_cost_units", self.recomputation_cost_units)
        if self.recomputation_cost_units != len(self.recomputation_order):
            raise PropagationError("recomputation_cost_units must equal len(recomputation_order)")
        if not set(self.affected_decisions).issubset(set(self.affected_artifacts)):
            raise PropagationError("affected_decisions must be a subset of affected_artifacts")


@dataclass(frozen=True)
class InFlightDossierHandle:
    """Token capturing the generation active when a dossier started generating."""

    dossier_id: str
    started_generation: int
    dependency_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "dossier_id", _clean_text("dossier_id", self.dossier_id))
        _require_pos_int("started_generation", self.started_generation)
        cleaned_deps = tuple(_clean_text("dependency_ids", d) for d in self.dependency_ids)
        if len(set(cleaned_deps)) != len(cleaned_deps):
            raise PropagationError("dependency_ids cannot contain duplicates")
        object.__setattr__(self, "dependency_ids", cleaned_deps)


class EvidencePropagationGraph:
    """F68 dependency DAG and atomic generation store with stale-generation guards."""

    def __init__(self, *, created_at: datetime) -> None:
        _require_aware("created_at", created_at)
        self._generation: int = 1
        self._nodes: dict[str, ArtifactNode] = {}
        self._children: dict[str, set[str]] = {}
        self._correction_history: list[EvidenceCorrection] = []
        self._seen_correction_ids: set[str] = set()
        self._generations: dict[int, GenerationSnapshot] = {
            1: GenerationSnapshot(
                generation=1,
                committed_at=created_at.astimezone(UTC),
                nodes={},
                correction_ids=(),
            )
        }

    @property
    def current_generation(self) -> int:
        return self._generation

    @property
    def correction_history(self) -> tuple[EvidenceCorrection, ...]:
        return tuple(self._correction_history)

    def replay_generation(self, generation: int) -> GenerationSnapshot:
        """Return an immutable snapshot of any historical committed generation."""
        _require_pos_int("generation", generation)
        try:
            return self._generations[generation]
        except KeyError as error:
            raise PropagationError(f"unknown generation: {generation}") from error

    def get_current(self, artifact_id: str, *, allow_stale: bool = False) -> ArtifactNode:
        """Read current artifact; refuses stale/degraded nodes for decision use by default."""
        try:
            node = self._nodes[artifact_id]
        except KeyError as error:
            raise MissingDependencyError(f"unknown artifact_id: {artifact_id}") from error
        if not allow_stale and node.freshness != "current":
            raise StaleGenerationError(
                f"artifact {artifact_id!r} is {node.freshness} and cannot feed a new decision"
            )
        return node

    def _assert_no_cycle(self, artifact_id: str, parents: Sequence[str]) -> None:
        if artifact_id in parents:
            raise CyclicLineageError(f"self-cycle detected on {artifact_id!r}")
        visited: set[str] = set()
        queue: deque[str] = deque([artifact_id])
        parent_set = set(parents)
        while queue:
            cur = queue.popleft()
            for child in self._children.get(cur, ()):
                if child in parent_set:
                    raise CyclicLineageError(
                        f"cyclic lineage detected involving {artifact_id!r} and {child!r}"
                    )
                if child not in visited:
                    visited.add(child)
                    queue.append(child)

    def _check_commit_time(self, committed_at: datetime) -> None:
        _require_aware("committed_at", committed_at)
        if committed_at.astimezone(UTC) < self._generations[self._generation].committed_at:
            raise PropagationError("commit predates the current generation")

    def register_artifact(
        self,
        *,
        artifact_id: str,
        kind: ArtifactKind,
        value: str,
        derived_from: Sequence[str] = (),
        committed_at: datetime,
    ) -> ArtifactNode:
        """Register an artifact in the current generation after dependency and cycle checks."""
        self._check_commit_time(committed_at)
        cleaned_id = _clean_text("artifact_id", artifact_id)
        cleaned_val = _clean_text("value", value)
        if cleaned_id in self._nodes:
            raise PropagationError(f"artifact already registered: {cleaned_id}")

        unique_parents = tuple(dict.fromkeys(_clean_text("derived_from", p) for p in derived_from))
        for parent_id in unique_parents:
            if parent_id not in self._nodes:
                raise MissingDependencyError(
                    f"artifact {cleaned_id!r} references missing dependency {parent_id!r}"
                )
            parent_node = self._nodes[parent_id]
            if parent_node.freshness != "current":
                raise StaleGenerationError(
                    f"cannot derive {cleaned_id!r} from {parent_node.freshness} "
                    f"dependency {parent_id!r}"
                )

        self._assert_no_cycle(cleaned_id, unique_parents)

        dep_gens = tuple((pid, self._nodes[pid].generation) for pid in unique_parents)
        node = ArtifactNode(
            artifact_id=cleaned_id,
            kind=kind,
            generation=self._generation,
            committed_at=committed_at.astimezone(UTC),
            value=cleaned_val,
            value_sha256=_value_digest(cleaned_val),
            derived_from=unique_parents,
            dependency_generations=dep_gens,
            freshness="current",
        )
        self._nodes[cleaned_id] = node
        self._children.setdefault(cleaned_id, set())
        for pid in unique_parents:
            self._children.setdefault(pid, set()).add(cleaned_id)
        self._snapshot_current_generation(committed_at, correction_ids=())
        return node

    def add_derivation_edge(self, *, parent_id: str, child_id: str) -> None:
        """Add a derivation edge after missing-node, freshness, generation, and cycle checks."""
        if parent_id not in self._nodes:
            raise MissingDependencyError(f"missing parent_id: {parent_id}")
        if child_id not in self._nodes:
            raise MissingDependencyError(f"missing child_id: {child_id}")
        parent = self._nodes[parent_id]
        child = self._nodes[child_id]
        if parent.freshness != "current":
            raise StaleGenerationError(f"cannot wire {parent.freshness} parent {parent_id!r}")
        if child.freshness != "current":
            raise StaleGenerationError(f"cannot wire into {child.freshness} child {child_id!r}")
        if parent.generation > child.generation:
            raise MixedGenerationError(
                f"parent {parent_id!r}@gen{parent.generation} postdates child "
                f"{child_id!r}@gen{child.generation}"
            )
        self._assert_no_cycle(child_id, (parent_id,))
        if parent_id in child.derived_from:
            return
        new_parents = (*child.derived_from, parent_id)
        new_dep_gens = (*child.dependency_generations, (parent_id, parent.generation))
        updated_child = ArtifactNode(
            artifact_id=child.artifact_id,
            kind=child.kind,
            generation=child.generation,
            committed_at=child.committed_at,
            value=child.value,
            value_sha256=child.value_sha256,
            derived_from=new_parents,
            dependency_generations=new_dep_gens,
            freshness=child.freshness,
        )
        self._nodes[child_id] = updated_child
        self._children.setdefault(parent_id, set()).add(child_id)
        self._snapshot_current_generation(
            self._generations[self._generation].committed_at,
            correction_ids=(),
        )

    def _snapshot_current_generation(
        self,
        committed_at: datetime,
        *,
        correction_ids: tuple[str, ...],
    ) -> None:
        prev = self._generations.get(self._generation)
        merged_cids = (
            tuple(dict.fromkeys((*prev.correction_ids, *correction_ids)))
            if prev is not None
            else correction_ids
        )
        self._generations[self._generation] = GenerationSnapshot(
            generation=self._generation,
            committed_at=committed_at.astimezone(UTC),
            nodes=dict(self._nodes),
            correction_ids=merged_cids,
        )

    def affected_descendants(self, source_ids: Sequence[str]) -> tuple[str, ...]:
        """Return all transitive descendants of ``source_ids`` in topological order."""
        roots: list[str] = []
        for sid in source_ids:
            if sid not in self._nodes:
                raise MissingDependencyError(f"unknown correction target: {sid}")
            roots.append(sid)

        descendant_set: set[str] = set()
        queue: deque[str] = deque(roots)
        while queue:
            cur = queue.popleft()
            for child in sorted(self._children.get(cur, ())):
                if child not in descendant_set:
                    descendant_set.add(child)
                    queue.append(child)

        # Kahn's topological sort using a min-heap for deterministic O((V+E) log V) order.
        in_degree: dict[str, int] = {node_id: 0 for node_id in descendant_set}
        for node_id in descendant_set:
            for parent_id in self._nodes[node_id].derived_from:
                if parent_id in descendant_set:
                    in_degree[node_id] += 1

        ready_heap: list[str] = [nid for nid, deg in in_degree.items() if deg == 0]
        heapq.heapify(ready_heap)
        ordered: list[str] = []
        while ready_heap:
            nid = heapq.heappop(ready_heap)
            ordered.append(nid)
            for child in self._children.get(nid, ()):
                if child in in_degree:
                    in_degree[child] -= 1
                    if in_degree[child] == 0:
                        heapq.heappush(ready_heap, child)
        return tuple(ordered)

    def begin_dossier_generation(
        self,
        *,
        dossier_id: str,
        dependency_ids: Sequence[str],
    ) -> InFlightDossierHandle:
        """Start generating a dossier against a verified consistent current generation."""
        cleaned = _clean_text("dossier_id", dossier_id)
        deps = tuple(dict.fromkeys(_clean_text("dependency_ids", d) for d in dependency_ids))
        for dep_id in deps:
            node = self.get_current(dep_id, allow_stale=False)
            if node.freshness != "current":
                raise StaleGenerationError(f"dependency {dep_id!r} is stale")
        if deps:
            self.verify_consistent_view(deps)
        return InFlightDossierHandle(
            dossier_id=cleaned,
            started_generation=self._generation,
            dependency_ids=deps,
        )

    def commit_dossier_generation(
        self,
        handle: InFlightDossierHandle,
        *,
        value: str,
        committed_at: datetime,
    ) -> ArtifactNode:
        """Commit an in-flight dossier ONLY if no correction invalidated its generation."""
        _require_aware("committed_at", committed_at)
        if handle.started_generation != self._generation:
            raise StaleGenerationError(
                f"dossier {handle.dossier_id!r} started on generation "
                f"{handle.started_generation} but current generation is {self._generation}"
            )
        if handle.dependency_ids:
            self.verify_consistent_view(handle.dependency_ids)
        return self.register_artifact(
            artifact_id=handle.dossier_id,
            kind="dossier",
            value=value,
            derived_from=handle.dependency_ids,
            committed_at=committed_at,
        )

    def verify_consistent_view(self, artifact_ids: Sequence[str]) -> int:
        """Verify transitive closure has zero stale nodes and never mixes generations."""
        if not artifact_ids:
            raise PropagationError("artifact_ids cannot be empty")
        visited: set[str] = set()
        queue: deque[str] = deque(artifact_ids)
        while queue:
            aid = queue.popleft()
            if aid in visited:
                continue
            visited.add(aid)
            node = self.get_current(aid, allow_stale=False)
            for dep_id, recorded_gen in node.dependency_generations:
                dep_now = self._nodes.get(dep_id)
                if dep_now is None:
                    raise MissingDependencyError(f"missing dependency {dep_id!r}")
                if dep_now.freshness != "current":
                    raise StaleGenerationError(f"dependency {dep_id!r} is {dep_now.freshness}")
                if dep_now.generation != recorded_gen:
                    raise MixedGenerationError(
                        f"artifact {aid!r} references {dep_id!r}@gen{recorded_gen} "
                        f"while current is gen{dep_now.generation}"
                    )
                if dep_id not in visited:
                    queue.append(dep_id)
        return self._generation

    def apply_corrections(
        self,
        corrections: Sequence[EvidenceCorrection],
        *,
        recompute: Callable[[ArtifactNode, Mapping[str, ArtifactNode]], str] | None = None,
        committed_at: datetime,
    ) -> PropagationReport:
        """Apply one or more simultaneous corrections, mark stale, and atomically commit new gen.

        If ``recompute`` is ``None``, affected descendants stay ``stale`` in the new generation
        and are blocked from feeding decisions until recomputed. If ``recompute`` is provided,
        descendants whose parents are all ``current`` are recomputed in topological order and
        committed cleanly while preserving every prior generation for replay; descendants with
        any still-stale sibling parent remain ``stale`` rather than mixing generations.
        """
        self._check_commit_time(committed_at)
        if not corrections:
            raise PropagationError("corrections cannot be empty")

        committed_utc = committed_at.astimezone(UTC)
        seen_targets: set[str] = set()
        batch_cids: set[str] = set()
        for corr in corrections:
            if corr.corrected_at.astimezone(UTC) > committed_utc:
                raise PropagationError("cannot commit a future correction")
            if corr.correction_id in self._seen_correction_ids or corr.correction_id in batch_cids:
                raise PropagationError(f"duplicate correction_id: {corr.correction_id!r}")
            batch_cids.add(corr.correction_id)
            if corr.target_artifact_id not in self._nodes:
                raise MissingDependencyError(
                    f"correction {corr.correction_id!r} targets unknown artifact "
                    f"{corr.target_artifact_id!r}"
                )
            if corr.target_artifact_id in seen_targets:
                raise PropagationError(
                    f"conflicting simultaneous corrections on {corr.target_artifact_id!r}"
                )
            seen_targets.add(corr.target_artifact_id)
            if corr.restores_generation is not None:
                if corr.restores_generation not in self._generations:
                    raise PropagationError(
                        f"restores_generation={corr.restores_generation} does not exist"
                    )
                if corr.target_artifact_id not in self._generations[corr.restores_generation].nodes:
                    raise PropagationError(
                        f"target {corr.target_artifact_id!r} did not exist in generation "
                        f"{corr.restores_generation}"
                    )

        prev_gen = self._generation
        next_gen = prev_gen + 1

        target_ids = [c.target_artifact_id for c in corrections]
        descendants = self.affected_descendants(target_ids)
        target_set = set(target_ids)
        recompute_targets = tuple(d for d in descendants if d not in target_set)

        next_nodes: dict[str, ArtifactNode] = dict(self._nodes)

        # 1a. Mark EVERY affected non-target descendant stale first.
        for desc_id in recompute_targets:
            old_desc = next_nodes[desc_id]
            next_nodes[desc_id] = old_desc.model_copy(update={"freshness": "stale"})

        # 1b. Update all corrected targets to next_gen in two passes so parent+child
        # simultaneous corrections are independent of caller-supplied input ordering.
        for corr in corrections:
            old_node = next_nodes[corr.target_artifact_id]
            next_nodes[corr.target_artifact_id] = old_node.model_copy(
                update={
                    "generation": next_gen,
                    "committed_at": committed_utc,
                    "value": corr.new_value,
                    "value_sha256": _value_digest(corr.new_value),
                }
            )
        for corr in corrections:
            updated = next_nodes[corr.target_artifact_id]
            all_parents_current = all(
                next_nodes[pid].freshness == "current" for pid in updated.derived_from
            )
            freshness: ArtifactFreshness = "current" if all_parents_current else "stale"
            next_nodes[corr.target_artifact_id] = ArtifactNode(
                artifact_id=updated.artifact_id,
                kind=updated.kind,
                generation=next_gen,
                committed_at=committed_utc,
                value=updated.value,
                value_sha256=_value_digest(updated.value),
                derived_from=updated.derived_from,
                dependency_generations=tuple(
                    (pid, next_nodes[pid].generation) for pid in updated.derived_from
                ),
                freshness=freshness,
            )

        # 2. Recompute descendants in topological order ONLY when every parent is current.
        recomputed_order: list[str] = []
        if recompute is not None:
            for desc_id in recompute_targets:
                old_desc = next_nodes[desc_id]
                if not all(next_nodes[pid].freshness == "current" for pid in old_desc.derived_from):
                    continue
                parent_map = {pid: next_nodes[pid] for pid in old_desc.derived_from}
                new_val = _clean_text(f"recomputed({desc_id})", recompute(old_desc, parent_map))
                next_nodes[desc_id] = ArtifactNode(
                    artifact_id=old_desc.artifact_id,
                    kind=old_desc.kind,
                    generation=next_gen,
                    committed_at=committed_utc,
                    value=new_val,
                    value_sha256=_value_digest(new_val),
                    derived_from=old_desc.derived_from,
                    dependency_generations=tuple(
                        (pid, next_nodes[pid].generation) for pid in old_desc.derived_from
                    ),
                    freshness="current",
                )
                recomputed_order.append(desc_id)

        # 3. Commit atomically while preserving all prior generations & full correction history.
        self._generation = next_gen
        self._nodes = next_nodes
        self._correction_history.extend(corrections)
        self._seen_correction_ids.update(batch_cids)
        cids = tuple(c.correction_id for c in corrections)
        self._generations[next_gen] = GenerationSnapshot(
            generation=next_gen,
            committed_at=committed_utc,
            nodes=dict(next_nodes),
            correction_ids=cids,
        )

        affected_decisions = tuple(
            nid for nid in recompute_targets if next_nodes[nid].kind == "paper_decision"
        )
        return PropagationReport(
            previous_generation=prev_gen,
            committed_generation=next_gen,
            correction_ids=cids,
            affected_artifacts=recompute_targets,
            affected_decisions=affected_decisions,
            recomputation_order=tuple(recomputed_order),
            recomputation_cost_units=len(recomputed_order),
        )
