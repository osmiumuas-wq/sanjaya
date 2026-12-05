"""Bitemporal source history: public and observed reads (T0.11).

A fact is never selected by valid time alone. A public read uses dissemination time;
an observed read uses the snapshot that accepted the source locally. The two modes can
disagree, and the disagreement is returned rather than hidden.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Mode = Literal["public", "observed"]
Quality = Literal["exact", "bounded", "ambiguous"]
FactValue = str | int | float | bool | None


class HistoryError(ValueError):
    """A history operation would make the record ambiguous or mutable."""


class RevisionError(HistoryError):
    """A revision does not name a compatible earlier version."""


class SnapshotError(HistoryError):
    """A snapshot manifest, sequence or acceptance is inconsistent."""


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class SourceVersion(BaseModel):
    """One disseminated source version, accepted at most once."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str = Field(min_length=1)
    fact_id: str = Field(min_length=1)
    value: FactValue
    valid_from: date
    valid_to: date | None = None
    known_at: AwareDatetime | None
    received_at: AwareDatetime
    quality: Quality = "exact"
    revision_of: str | None = None
    provenance: str = Field(min_length=1)
    content_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _times_and_quality_agree(self) -> Self:
        if self.quality == "ambiguous":
            if self.known_at is not None:
                raise ValueError("an ambiguous version cannot claim a dissemination time")
        elif self.known_at is None:
            raise ValueError("a timed version needs a dissemination time")
        if self.known_at is not None and _utc(self.received_at) < _utc(self.known_at):
            raise ValueError("receipt cannot precede dissemination")
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to cannot precede valid_from")
        return self

    def public_time(self) -> datetime | None:
        """The conservative time at which this version was public, if known."""
        if self.quality == "ambiguous" or self.known_at is None:
            return None
        return _utc(self.known_at)


class SnapshotManifest(BaseModel):
    """The immutable pins that make a local acceptance reproducible."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    parser: str = Field(min_length=1)
    taxonomy: str = Field(min_length=1)
    schema_version: str = Field(min_length=1)
    configuration: str = Field(min_length=1)
    universe: str = Field(min_length=1)
    calendar: str = Field(min_length=1)
    cost_schedule: str = Field(min_length=1)
    transformations: tuple[str, ...] = ()
    source_objects: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _pins_are_sorted_and_unique(self) -> Self:
        for name, values in (
            ("source objects", self.source_objects),
            ("transformations", self.transformations),
        ):
            if tuple(sorted(set(values))) != values:
                raise ValueError(f"{name} must be sorted and unique")
        return self

    def digest(self) -> str:
        payload = self.model_dump(mode="json")
        return hashlib.sha256(_canonical(payload).encode()).hexdigest()


class Snapshot(BaseModel):
    """One committed local view; sequence and accepted content never change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sequence: int = Field(ge=1)
    committed_at: AwareDatetime
    manifest: SnapshotManifest
    accepted: tuple[SourceVersion, ...] = ()

    @model_validator(mode="after")
    def _acceptance_matches_manifest(self) -> Self:
        identifiers = [item.source_id for item in self.accepted]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("a source may be accepted only once per snapshot")
        digests = tuple(sorted(item.content_digest for item in self.accepted))
        if digests != self.manifest.source_objects:
            raise ValueError("accepted content is not pinned by the manifest")
        for item in self.accepted:
            if _utc(item.received_at) > _utc(self.committed_at):
                raise ValueError("a snapshot cannot accept content received later")
            if item.known_at is not None and _utc(item.known_at) > _utc(self.committed_at):
                raise ValueError("a snapshot cannot accept content known later")
        return self

    def digest(self) -> str:
        payload = self.model_dump(mode="json")
        return hashlib.sha256(_canonical(payload).encode()).hexdigest()


class Acceptance(BaseModel):
    """Where a source version entered the local record."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str
    sequence: int
    snapshot_id: str
    committed_at: datetime


class ResolvedFact(BaseModel):
    """The one visible version of a fact at a cut-off."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fact_id: str
    value: FactValue
    source_id: str
    known_at: datetime | None
    quality: Quality
    revision_of: str | None


class AsOfResult(BaseModel):
    """Facts plus the mode metadata needed to replay the query."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: Mode
    at: AwareDatetime
    snapshot_id: str | None
    local_snapshot_id: str | None
    facts: tuple[ResolvedFact, ...]
    quarantined: tuple[str, ...]

    @model_validator(mode="after")
    def _public_reads_have_no_local_snapshot(self) -> Self:
        if self.mode == "public" and self.snapshot_id is not None:
            raise ValueError("a public read has no local snapshot")
        for name, value in (
            ("snapshot", self.snapshot_id),
            ("local snapshot", self.local_snapshot_id),
        ):
            if value is not None and len(value) != 64:
                raise ValueError(f"a {name} identifier must be a SHA-256 digest")
        return self


class TimeMachine:
    """An append-only source register and a sequence of immutable snapshots."""

    def __init__(self) -> None:
        self._versions: dict[str, SourceVersion] = {}
        self._snapshots: list[Snapshot] = []
        self._accepted: dict[str, Acceptance] = {}

    @property
    def snapshots(self) -> tuple[Snapshot, ...]:
        return tuple(self._snapshots)

    def register(self, version: SourceVersion) -> None:
        """Register a source version without accepting it into a snapshot."""
        if version.source_id in self._versions:
            raise HistoryError(f"source already registered: {version.source_id}")
        parent = self._versions.get(version.revision_of or "")
        if parent is not None and parent.fact_id != version.fact_id:
            raise RevisionError("a revision must name the same fact")
        if parent is not None:
            self._reject_cycle(version)
        self._versions[version.source_id] = version

    def _reject_cycle(self, version: SourceVersion) -> None:
        seen = {version.source_id}
        parent_id = version.revision_of
        while parent_id is not None:
            if parent_id in seen:
                raise RevisionError("a revision chain cannot contain a cycle")
            seen.add(parent_id)
            parent = self._versions.get(parent_id)
            parent_id = parent.revision_of if parent is not None else None

    def commit(self, snapshot: Snapshot) -> None:
        """Accept a snapshot; its sequence must extend the current chain."""
        if snapshot.sequence != len(self._snapshots) + 1:
            raise SnapshotError("a snapshot sequence must extend the committed chain")
        if self._snapshots and _utc(snapshot.committed_at) < _utc(self._snapshots[-1].committed_at):
            raise SnapshotError("a snapshot cannot be committed before its predecessor")
        for version in snapshot.accepted:
            if version.source_id in self._accepted:
                raise SnapshotError(f"source already accepted: {version.source_id}")
            registered = self._versions.get(version.source_id)
            if registered != version:
                raise SnapshotError("a snapshot may accept only a registered version")
        self._snapshots.append(snapshot)
        for version in snapshot.accepted:
            self._accepted[version.source_id] = Acceptance(
                source_id=version.source_id,
                sequence=snapshot.sequence,
                snapshot_id=snapshot.digest(),
                committed_at=snapshot.committed_at,
            )

    def acceptance(self, source_id: str) -> Acceptance:
        """Return the commit that accepted a source, or raise."""
        try:
            return self._accepted[source_id]
        except KeyError as error:
            raise HistoryError(f"source was not accepted: {source_id}") from error

    def registered(self, source_id: str) -> SourceVersion | None:
        """Return a registered source version (committed or pending), if present."""
        return self._versions.get(source_id)

    def as_of(self, at: datetime, mode: Mode = "public") -> AsOfResult:
        """Reconstruct the visible facts at a cut-off in the requested mode."""
        cutoff = _utc(at)
        local_snapshot_id = None
        for snapshot in self._snapshots:
            if _utc(snapshot.committed_at) <= cutoff:
                local_snapshot_id = snapshot.digest()
        if mode == "public":
            visible = []
            for item in self._versions.values():
                public = item.public_time()
                if public is not None and public <= cutoff:
                    visible.append(item)
            snapshot_id = None
        elif mode == "observed":
            visible = []
            snapshot_id = None
            for snapshot in self._snapshots:
                if _utc(snapshot.committed_at) <= cutoff:
                    visible.extend(snapshot.accepted)
                    snapshot_id = snapshot.digest()
        else:
            raise HistoryError(f"unknown history mode: {mode}")
        facts, quarantined = self._resolve(visible)
        return AsOfResult(
            mode=mode,
            at=cutoff,
            snapshot_id=snapshot_id,
            local_snapshot_id=local_snapshot_id,
            facts=facts,
            quarantined=quarantined,
        )

    def _resolve(
        self, visible: list[SourceVersion]
    ) -> tuple[tuple[ResolvedFact, ...], tuple[str, ...]]:
        by_id = {item.source_id: item for item in visible}
        superseded: set[str] = set()
        for item in visible:
            parent_id = item.revision_of
            while parent_id is not None:
                parent = self._versions.get(parent_id)
                if parent is None:
                    raise RevisionError("a revision names an unknown version")
                if parent.fact_id != item.fact_id:
                    raise RevisionError("a revision must name the same fact")
                if parent.source_id in by_id:
                    superseded.add(parent.source_id)
                parent_id = parent.revision_of
        groups: dict[str, list[SourceVersion]] = {}
        for item in visible:
            groups.setdefault(item.fact_id, []).append(item)
        facts: list[ResolvedFact] = []
        quarantined: list[str] = []
        for fact_id in sorted(groups):
            heads = [item for item in groups[fact_id] if item.source_id not in superseded]
            if len(heads) != 1:
                quarantined.append(fact_id)
                continue
            head = heads[0]
            facts.append(
                ResolvedFact(
                    fact_id=head.fact_id,
                    value=head.value,
                    source_id=head.source_id,
                    known_at=head.known_at,
                    quality=head.quality,
                    revision_of=head.revision_of,
                )
            )
        return tuple(facts), tuple(quarantined)
