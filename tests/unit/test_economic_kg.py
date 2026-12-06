"""Tests for the bi-temporal India Economic Knowledge Graph and shock propagation."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from sanjaya.kg.economic_graph import (
    IndiaEconomicKG,
    KGEdge,
    KGNode,
    KnowledgeGraphError,
)


def _ts(year: int, month: int, day: int, hour: int = 12) -> datetime:
    return datetime(year, month, day, hour, 0, tzinfo=UTC)


def test_multihop_shock_propagation_with_signed_weights() -> None:
    kg = IndiaEconomicKG()
    kg.add_node(KGNode(node_id="CRUDE_OIL", node_type="product_or_commodity", label="Brent Crude"))
    kg.add_node(KGNode(node_id="CHEM_IND", node_type="sector", label="Specialty Chemicals"))
    kg.add_node(KGNode(node_id="PAINT_CO", node_type="company", label="Example Paints"))
    kg.add_node(KGNode(node_id="REFINERY_CO", node_type="company", label="Example Refinery"))

    # Rising crude hurts specialty chemicals margins (negative weight)
    kg.add_edge(
        KGEdge(
            edge_id="E1",
            source_id="CRUDE_OIL",
            target_id="CHEM_IND",
            edge_type="HURT_BY",
            weight=Decimal("-0.80"),
            confidence=Decimal("0.90"),
            valid_from=date(2026, 1, 1),
            known_at=_ts(2026, 1, 1),
            source_doc_ref="ar:2026:chem",
        )
    )
    kg.add_edge(
        KGEdge(
            edge_id="E2",
            source_id="CHEM_IND",
            target_id="PAINT_CO",
            edge_type="SUPPLIES",
            weight=Decimal("0.50"),
            confidence=Decimal("1.00"),
            valid_from=date(2026, 1, 1),
            known_at=_ts(2026, 1, 1),
            source_doc_ref="ar:2026:paint",
        )
    )
    kg.add_edge(
        KGEdge(
            edge_id="E3",
            source_id="CRUDE_OIL",
            target_id="REFINERY_CO",
            edge_type="BENEFITS_FROM",
            weight=Decimal("0.40"),
            confidence=Decimal("0.80"),
            valid_from=date(2026, 1, 1),
            known_at=_ts(2026, 1, 1),
            source_doc_ref="ar:2026:refinery",
        )
    )

    report = kg.propagate_shock(
        "CRUDE_OIL",
        Decimal("10.0"),
        as_of=_ts(2026, 6, 1),
        max_hops=2,
        damping=Decimal("0.5"),
    )
    by_id = {item.node_id: item for item in report.impacts}
    # CHEM_IND: 10 * (-0.8) * 0.9 * 0.5 = -3.600
    assert by_id["CHEM_IND"].cumulative_impact == Decimal("-3.600")
    assert by_id["CHEM_IND"].min_hops == 1
    # PAINT_CO: -3.600 * 0.5 * 1.0 * 0.5 = -0.9000
    assert by_id["PAINT_CO"].cumulative_impact == Decimal("-0.9000")
    assert by_id["PAINT_CO"].min_hops == 2
    assert by_id["PAINT_CO"].contributing_paths == (("CRUDE_OIL", "CHEM_IND", "PAINT_CO"),)
    # REFINERY_CO: 10 * 0.4 * 0.8 * 0.5 = +1.600
    assert by_id["REFINERY_CO"].cumulative_impact == Decimal("1.600")


def test_cycle_safety_on_bidirectional_edges() -> None:
    kg = IndiaEconomicKG()
    kg.add_node(KGNode(node_id="A", node_type="company", label="Company A"))
    kg.add_node(KGNode(node_id="B", node_type="company", label="Company B"))
    kg.add_node(KGNode(node_id="C", node_type="company", label="Company C"))

    for edge_id, src, dst in (
        ("AB", "A", "B"),
        ("BA", "B", "A"),
        ("BC", "B", "C"),
        ("CA", "C", "A"),
    ):
        kg.add_edge(
            KGEdge(
                edge_id=edge_id,
                source_id=src,
                target_id=dst,
                edge_type="SUPPLIES",
                weight=Decimal("0.8"),
                confidence=Decimal("1.0"),
                valid_from=date(2026, 1, 1),
                known_at=_ts(2026, 1, 1),
                source_doc_ref=f"doc:{edge_id}",
            )
        )

    report = kg.propagate_shock(
        "A",
        Decimal("10.0"),
        as_of=_ts(2026, 6, 1),
        max_hops=5,
        damping=Decimal("0.7"),
    )
    by_id = {item.node_id: item for item in report.impacts}
    assert "A" not in by_id  # origin never revisited via simple-path rule
    assert by_id["B"].contributing_paths == (("A", "B"),)
    assert by_id["C"].contributing_paths == (("A", "B", "C"),)


def test_bitemporal_filtering_business_groups_and_endpoint_validation() -> None:
    kg = IndiaEconomicKG()
    kg.add_node(KGNode(node_id="GRP_T", node_type="business_group", label="Example Group"))
    kg.add_node(KGNode(node_id="SUB_1", node_type="company", label="Subsidiary One"))
    kg.add_node(KGNode(node_id="SUB_2", node_type="company", label="Subsidiary Two"))

    # Active Jan..May, closed end of May
    kg.add_edge(
        KGEdge(
            edge_id="G1",
            source_id="SUB_1",
            target_id="GRP_T",
            edge_type="PART_OF_GROUP",
            weight=Decimal("1.0"),
            confidence=Decimal("1.0"),
            valid_from=date(2026, 1, 1),
            valid_to=date(2026, 5, 31),
            known_at=_ts(2026, 1, 5),
            source_doc_ref="filing:sast:1",
        )
    )
    # Announced only in July
    kg.add_edge(
        KGEdge(
            edge_id="G2",
            source_id="SUB_2",
            target_id="GRP_T",
            edge_type="PART_OF_GROUP",
            weight=Decimal("1.0"),
            confidence=Decimal("1.0"),
            valid_from=date(2026, 4, 1),
            known_at=_ts(2026, 7, 10),
            source_doc_ref="filing:sast:2",
        )
    )

    assert kg.business_group_members("GRP_T", as_of=_ts(2026, 5, 15)) == ("SUB_1",)
    assert kg.business_group_members("GRP_T", as_of=_ts(2026, 6, 15)) == ()
    assert kg.business_group_members("GRP_T", as_of=_ts(2026, 7, 15)) == ("SUB_2",)

    with pytest.raises(KnowledgeGraphError):
        kg.add_edge(
            KGEdge(
                edge_id="BAD_EDGE",
                source_id="MISSING_NODE",
                target_id="GRP_T",
                edge_type="SUPPLIES",
                weight=Decimal("0.5"),
                confidence=Decimal("0.5"),
                valid_from=date(2026, 1, 1),
                known_at=_ts(2026, 1, 1),
                source_doc_ref="bad:ref",
            )
        )

    with pytest.raises(KnowledgeGraphError, match="initial_shock"):
        kg.propagate_shock(
            "GRP_T",
            1.5,  # type: ignore[arg-type]
            as_of=_ts(2026, 5, 15),
        )
    with pytest.raises(KnowledgeGraphError, match="damping"):
        kg.propagate_shock(
            "GRP_T",
            Decimal("10"),
            as_of=_ts(2026, 5, 15),
            damping=0.7,  # type: ignore[arg-type]
        )
    with pytest.raises(KnowledgeGraphError, match="max_hops"):
        kg.propagate_shock(
            "GRP_T",
            Decimal("10"),
            as_of=_ts(2026, 5, 15),
            max_hops=True,
        )
