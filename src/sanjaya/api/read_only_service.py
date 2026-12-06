"""Framework-agnostic read-only GET API service boundary (Plan Ch. 13.5 / 19.2)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer

from sanjaya.doctor import run_doctor
from sanjaya.features.pit_store import FeatureStoreError, PointInTimeFeatureStore
from sanjaya.kg.economic_graph import IndiaEconomicKG, KnowledgeGraphError
from sanjaya.mcp.registry import ForbiddenToolError, _check_forbidden_tokens

_CONTROL_OR_SPACE_RE = re.compile(r"[\s\x00-\x1f\x7f]")

FrozenQueryMap = Annotated[
    Mapping[str, str],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[str, str]),
]
FrozenBodyMap = Annotated[
    Mapping[str, Any],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[str, Any]),
]


class APIRequest(BaseModel):
    """Framework-agnostic HTTP-style read request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    method: str = Field(min_length=1, max_length=16)
    path: str = Field(min_length=1, max_length=256)
    query_params: FrozenQueryMap = Field(default_factory=lambda: MappingProxyType({}))


class APIResponse(BaseModel):
    """Framework-agnostic read-only JSON response envelope."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status_code: int = Field(ge=100, le=599)
    body: FrozenBodyMap
    read_only: Literal[True] = True
    is_investment_advice: Literal[False] = False


def _error_response(status_code: int, message: str) -> APIResponse:
    return APIResponse(status_code=status_code, body={"error": message})


def _parse_iso_aware_datetime(raw_value: str) -> datetime:
    parsed = datetime.fromisoformat(raw_value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("as_of must be a timezone-aware ISO datetime")
    return parsed.astimezone(UTC)


class ReadOnlyAPIService:
    """Strict GET-only dispatcher enforcing the order/broker-auth/advisory firewall."""

    _ROUTES: tuple[str, ...] = ("/routes", "/health", "/features", "/kg/group")

    def __init__(
        self,
        *,
        repo_root: Path = Path("."),
        feature_store: PointInTimeFeatureStore | None = None,
        kg: IndiaEconomicKG | None = None,
    ) -> None:
        self.repo_root = repo_root
        self.feature_store = feature_store
        self.kg = kg

    def handle(self, request: APIRequest) -> APIResponse:
        """Dispatch a read-only GET request after enforcing method and path firewall checks."""
        request = APIRequest.model_validate(request)
        method = request.method.strip().upper()
        if method != "GET":
            return _error_response(405, "only read-only GET requests are permitted")

        path = request.path.strip()
        if not path.startswith("/") or _CONTROL_OR_SPACE_RE.search(path):
            return _error_response(
                400,
                "path must start with '/' and contain no whitespace or control characters",
            )

        try:
            _check_forbidden_tokens("api route path", path)
        except ForbiddenToolError as error:
            return _error_response(403, str(error))

        if path == "/routes":
            return APIResponse(
                status_code=200,
                body={"routes": list(self._ROUTES), "read_only": True},
            )
        if path == "/health":
            return self._handle_health(request.query_params)
        if path == "/features":
            return self._handle_features(request.query_params)
        if path == "/kg/group":
            return self._handle_kg_group(request.query_params)
        return _error_response(404, f"unknown read-only route: {path}")

    def _handle_health(self, params: Mapping[str, str]) -> APIResponse:
        as_of_raw = params.get("as_of")
        as_of_day: date | None = None
        if as_of_raw is not None:
            try:
                as_of_day = date.fromisoformat(as_of_raw.strip())
            except ValueError as error:
                return _error_response(400, f"invalid as_of date: {error}")

        report = run_doctor(root=self.repo_root, as_of=as_of_day)
        return APIResponse(status_code=200, body=report.model_dump(mode="json"))

    def _handle_features(self, params: Mapping[str, str]) -> APIResponse:
        if self.feature_store is None:
            return _error_response(503, "feature_store backend is not attached")

        entity_id = params.get("entity_id", "").strip()
        features_raw = params.get("features", "").strip()
        as_of_raw = params.get("as_of", "").strip()
        if not entity_id or not features_raw or not as_of_raw:
            return _error_response(400, "entity_id, features, and as_of parameters are required")

        feature_names = [part.strip() for part in features_raw.split(",") if part.strip()]
        if not feature_names:
            return _error_response(400, "features parameter must list at least one feature")

        try:
            as_of_dt = _parse_iso_aware_datetime(as_of_raw)
            row = self.feature_store.query_as_of(entity_id, feature_names, as_of_dt)
        except (FeatureStoreError, ValueError) as error:
            return _error_response(400, str(error))

        return APIResponse(status_code=200, body=row.model_dump(mode="json"))

    def _handle_kg_group(self, params: Mapping[str, str]) -> APIResponse:
        if self.kg is None:
            return _error_response(503, "knowledge graph backend is not attached")

        group_id = params.get("group_id", "").strip()
        as_of_raw = params.get("as_of", "").strip()
        if not group_id or not as_of_raw:
            return _error_response(400, "group_id and as_of parameters are required")

        try:
            as_of_dt = _parse_iso_aware_datetime(as_of_raw)
            members = self.kg.business_group_members(group_id, as_of=as_of_dt)
        except (KnowledgeGraphError, ValueError) as error:
            return _error_response(400, str(error))

        return APIResponse(
            status_code=200,
            body={
                "group_id": group_id,
                "as_of": as_of_dt.isoformat(),
                "members": list(members),
            },
        )
