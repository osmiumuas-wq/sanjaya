"""Bi-temporal point-in-time feature store enforcing Law 1 zero look-ahead (T1 / Ch. 4.4)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictInt,
    StringConstraints,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Digest64 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
DescriptionStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=512,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
FrozenDecimalMap = Annotated[
    Mapping[CleanStr, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[CleanStr, FiniteDecimal]),
]
FrozenStrMap = Annotated[
    Mapping[CleanStr, Digest64],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[CleanStr, Digest64]),
]


class FeatureStoreError(ValueError):
    """Raised on unregistered features, conflicting revisions, or look-ahead violations."""


def _normalise_clock(stamp: datetime) -> datetime:
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise FeatureStoreError("as_of must be timezone-aware")
    return stamp.astimezone(UTC)


class FeatureDefinition(BaseModel):
    """Schema specification for a point-in-time registered feature."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: CleanStr
    version: StrictInt = Field(ge=1)
    unit: CleanStr
    description: DescriptionStr
    source_layer: CleanStr


class FeatureObservation(BaseModel):
    """Single bi-temporal feature observation with valid_at and known_at."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_id: CleanStr
    feature_name: CleanStr
    valid_at: date
    known_at: Clock
    value: FiniteDecimal
    source_digest: Digest64
    revision: StrictInt = Field(default=1, ge=1)


class PointInTimeFeatureRow(BaseModel):
    """Immutable snapshot row returned for an entity as of an exact knowledge timestamp."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_id: CleanStr
    as_of: Clock
    values: FrozenDecimalMap
    source_digests: FrozenStrMap
    missing_features: tuple[CleanStr, ...]
    manifest_digest: Digest64


class PointInTimeFeatureStore:
    """In-memory bi-temporal feature store selecting strictly by known_at <= as_of."""

    def __init__(self) -> None:
        self._definitions: dict[str, FeatureDefinition] = {}
        self._observations: list[FeatureObservation] = []
        self._obs_index: dict[tuple[str, str, date, datetime, int], FeatureObservation] = {}

    @property
    def definitions(self) -> Mapping[str, FeatureDefinition]:
        return MappingProxyType(dict(self._definitions))

    def register_definition(self, defn: FeatureDefinition) -> None:
        """Register a feature definition; reject silent redefinition under the same name."""
        defn = FeatureDefinition.model_validate(defn)
        existing = self._definitions.get(defn.name)
        if existing is not None and existing != defn:
            raise FeatureStoreError(
                f"feature {defn.name!r} already registered with a conflicting definition"
            )
        self._definitions[defn.name] = defn

    def ingest(self, obs: FeatureObservation) -> None:
        """Store a bi-temporal observation; enforce registration and immutability."""
        obs = FeatureObservation.model_validate(obs)
        if obs.feature_name not in self._definitions:
            raise FeatureStoreError(f"feature {obs.feature_name!r} is not registered")

        key = (obs.entity_id, obs.feature_name, obs.valid_at, obs.known_at, obs.revision)
        existing = self._obs_index.get(key)
        if existing is not None:
            if existing != obs:
                raise FeatureStoreError(f"conflicting observation for bi-temporal key {key!r}")
            return

        self._obs_index[key] = obs
        self._observations.append(obs)

    def query_as_of(
        self,
        entity_id: str,
        feature_names: Sequence[str],
        as_of: datetime,
        *,
        max_valid_at: date | None = None,
    ) -> PointInTimeFeatureRow:
        """Query the latest known value per requested feature with known_at <= as_of."""
        clean_entity = entity_id.strip()
        if not clean_entity:
            raise FeatureStoreError("entity_id must not be blank")
        as_of_utc = _normalise_clock(as_of)

        ordered_names = tuple(dict.fromkeys(name.strip() for name in feature_names))
        if not ordered_names:
            raise FeatureStoreError("feature_names must contain at least one feature")
        for name in ordered_names:
            if name not in self._definitions:
                raise FeatureStoreError(f"cannot query unregistered feature {name!r}")

        best_by_feature: dict[str, FeatureObservation] = {}
        requested_set = set(ordered_names)
        for obs in self._observations:
            if obs.entity_id != clean_entity or obs.feature_name not in requested_set:
                continue
            if obs.known_at > as_of_utc:
                continue
            if max_valid_at is not None and obs.valid_at > max_valid_at:
                continue
            prior = best_by_feature.get(obs.feature_name)
            obs_rank = (obs.valid_at, obs.known_at, obs.revision)
            if prior is None or obs_rank > (prior.valid_at, prior.known_at, prior.revision):
                best_by_feature[obs.feature_name] = obs

        values: dict[str, Decimal] = {}
        digests: dict[str, str] = {}
        missing: list[str] = []
        for name in ordered_names:
            chosen = best_by_feature.get(name)
            if chosen is None:
                missing.append(name)
            else:
                values[name] = chosen.value
                digests[name] = chosen.source_digest

        payload = {
            "as_of": as_of_utc.isoformat(),
            "entity_id": clean_entity,
            "items": [[name, str(values[name]), digests[name]] for name in sorted(values)],
            "missing": sorted(missing),
        }
        manifest = sha256(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ).hexdigest()

        return PointInTimeFeatureRow(
            entity_id=clean_entity,
            as_of=as_of_utc,
            values=MappingProxyType(values),
            source_digests=MappingProxyType(digests),
            missing_features=tuple(missing),
            manifest_digest=manifest,
        )

    def verify_no_lookahead(
        self,
        entity_id: str,
        feature_names: Sequence[str],
        as_of: datetime,
        future_obs: FeatureObservation,
    ) -> bool:
        """Prove ingesting a future observation does not alter an earlier as_of snapshot."""
        as_of_utc = _normalise_clock(as_of)
        future_obs = FeatureObservation.model_validate(future_obs)
        if future_obs.known_at <= as_of_utc:
            raise FeatureStoreError("future_obs.known_at must be strictly greater than as_of")

        before = self.query_as_of(entity_id, feature_names, as_of_utc)
        clone = PointInTimeFeatureStore()
        for defn in self._definitions.values():
            clone.register_definition(defn)
        for obs in self._observations:
            clone.ingest(obs)
        clone.ingest(future_obs)
        after = clone.query_as_of(entity_id, feature_names, as_of_utc)
        return before == after
