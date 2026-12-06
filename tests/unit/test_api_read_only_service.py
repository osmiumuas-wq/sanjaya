"""Tests for framework-agnostic read-only GET API service boundary."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from sanjaya.api.read_only_service import APIRequest, ReadOnlyAPIService
from sanjaya.features.pit_store import (
    FeatureDefinition,
    FeatureObservation,
    PointInTimeFeatureStore,
)
from sanjaya.kg.economic_graph import IndiaEconomicKG, KGEdge, KGNode
from sanjaya.mcp.registry import ForbiddenToolError, ReadOnlyMcpRegistry

DIGEST = "b" * 64


def _ts(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, 12, 0, tzinfo=UTC)


def _service() -> ReadOnlyAPIService:
    store = PointInTimeFeatureStore()
    store.register_definition(
        FeatureDefinition(
            name="roce_pct",
            version=1,
            unit="pct",
            description="Return on capital employed",
            source_layer="L2_fundamental",
        )
    )
    store.ingest(
        FeatureObservation(
            entity_id="TCS",
            feature_name="roce_pct",
            valid_at=date(2026, 3, 31),
            known_at=_ts(2026, 5, 1),
            value=Decimal("52.10"),
            source_digest=DIGEST,
        )
    )

    kg = IndiaEconomicKG()
    kg.add_node(KGNode(node_id="GRP_T", node_type="business_group", label="Example Group"))
    kg.add_node(KGNode(node_id="TCS", node_type="company", label="TCS"))
    kg.add_edge(
        KGEdge(
            edge_id="E1",
            source_id="TCS",
            target_id="GRP_T",
            edge_type="PART_OF_GROUP",
            weight=Decimal("1.0"),
            confidence=Decimal("1.0"),
            valid_from=date(2026, 1, 1),
            known_at=_ts(2026, 1, 1),
            source_doc_ref="sast:2026",
        )
    )
    return ReadOnlyAPIService(repo_root=Path.cwd(), feature_store=store, kg=kg)


def test_read_only_get_routes_happy_paths() -> None:
    svc = _service()

    routes_resp = svc.handle(APIRequest(method="GET", path="/routes"))
    assert routes_resp.status_code == 200
    assert routes_resp.read_only is True
    assert routes_resp.is_investment_advice is False
    assert set(routes_resp.body["routes"]) == {"/routes", "/health", "/features", "/kg/group"}

    health_resp = svc.handle(
        APIRequest(method="GET", path="/health", query_params={"as_of": "2026-12-04"})
    )
    assert health_resp.status_code == 200
    assert health_resp.body["as_of"] == "2026-12-04"

    feat_resp = svc.handle(
        APIRequest(
            method="GET",
            path="/features",
            query_params={
                "entity_id": "TCS",
                "features": "roce_pct",
                "as_of": "2026-06-01T00:00:00Z",
            },
        )
    )
    assert feat_resp.status_code == 200
    assert feat_resp.body["values"] == {"roce_pct": "52.10"}

    kg_resp = svc.handle(
        APIRequest(
            method="GET",
            path="/kg/group",
            query_params={"group_id": "GRP_T", "as_of": "2026-06-01T00:00:00Z"},
        )
    )
    assert kg_resp.status_code == 200
    assert kg_resp.body["members"] == ["TCS"]


def test_mutations_and_forbidden_routes_are_blocked() -> None:
    svc = _service()

    for method in ("POST", "PUT", "PATCH", "DELETE"):
        resp = svc.handle(APIRequest(method=method, path="/health"))
        assert resp.status_code == 405

    for forbidden_path in ("/orders", "/brokerlogin", "/totp", "/recommend", "/place/buy"):
        resp = svc.handle(APIRequest(method="GET", path=forbidden_path))
        assert resp.status_code == 403


def test_invalid_params_unknown_routes_and_unattached_backends() -> None:
    bare = ReadOnlyAPIService(repo_root=Path.cwd())

    assert (
        bare.handle(
            APIRequest(
                method="GET",
                path="/features",
                query_params={
                    "entity_id": "TCS",
                    "features": "roce_pct",
                    "as_of": "2026-06-01T00:00:00Z",
                },
            )
        ).status_code
        == 503
    )
    assert (
        bare.handle(
            APIRequest(
                method="GET",
                path="/kg/group",
                query_params={"group_id": "GRP_T", "as_of": "2026-06-01T00:00:00Z"},
            )
        ).status_code
        == 503
    )
    assert bare.handle(APIRequest(method="GET", path="/unknown")).status_code == 404
    assert (
        bare.handle(
            APIRequest(method="GET", path="/health", query_params={"as_of": "not-a-date"})
        ).status_code
        == 400
    )

    svc = _service()
    # Naive datetime (missing timezone) rejected cleanly with 400
    assert (
        svc.handle(
            APIRequest(
                method="GET",
                path="/features",
                query_params={
                    "entity_id": "TCS",
                    "features": "roce_pct",
                    "as_of": "2026-06-01T00:00:00",
                },
            )
        ).status_code
        == 400
    )


def test_obfuscated_short_and_zero_width_forbidden_tokens_blocked() -> None:
    """Blocks compact and separator-split 3-char order/auth tokens without blocking footprint."""
    svc = _service()
    for path in (
        "/buyshares",
        "/autobuy",
        "/getotp",
        "/2fabypass",
        "/mfaauth",
        "/b.u.y",
        "/o.t.p",
        "/b\u200buy",
    ):
        assert svc.handle(APIRequest(method="GET", path=path)).status_code == 403

    reg = ReadOnlyMcpRegistry()
    for bad_name, bad_desc in (
        ("reader_getotp", "sneaky tool"),
        ("helper_reader", "sneaky b\u200buy reader"),
        ("auth_2fabypass", "sneaky tool"),
        ("login_mfaauth", "sneaky tool"),
    ):
        with pytest.raises(ForbiddenToolError):
            reg.register(bad_name, description=bad_desc, handler=lambda: None)

    reg.register(
        "esg_footprint",
        description="Read-only carbon footprint disclosure lookup",
        handler=lambda: None,
    )
    assert "esg_footprint" in reg.tools
