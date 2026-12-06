"""Tests for sandboxed upstream point-in-time data adapter and anonymisation."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from sanjaya.adapters.pit_bridge import (
    AdapterError,
    AdapterRequest,
    build_upstream_pit_pack,
)
from sanjaya.features.pit_store import (
    FeatureDefinition,
    FeatureObservation,
    PointInTimeFeatureStore,
)
from sanjaya.kg.economic_graph import IndiaEconomicKG, KGEdge, KGNode
from sanjaya.value.value_card import ValueCardInput, build_value_card

DIGEST = "a" * 64


def _ts(year: int, month: int, day: int, hour: int = 12) -> datetime:
    return datetime(year, month, day, hour, 0, tzinfo=UTC)


def _setup_world():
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
            entity_id="INFY",
            feature_name="roce_pct",
            valid_at=date(2026, 3, 31),
            known_at=_ts(2026, 5, 1),
            value=Decimal("32.5"),
            source_digest=DIGEST,
        )
    )
    store.ingest(
        FeatureObservation(
            entity_id="INFY",
            feature_name="roce_pct",
            valid_at=date(2026, 6, 30),
            known_at=_ts(2026, 8, 1),
            value=Decimal("99.9"),
            source_digest=DIGEST,
        )
    )

    kg = IndiaEconomicKG()
    kg.add_node(KGNode(node_id="INFY", node_type="company", label="Infosys"))
    kg.add_node(KGNode(node_id="US_BFSI", node_type="country_or_region", label="US BFSI Clients"))
    kg.add_edge(
        KGEdge(
            edge_id="K1",
            source_id="INFY",
            target_id="US_BFSI",
            edge_type="SELLS_TO_REGION",
            weight=Decimal("0.60"),
            confidence=Decimal("0.90"),
            valid_from=date(2026, 1, 1),
            known_at=_ts(2026, 4, 15),
            source_doc_ref="ar:2026:geo",
        )
    )

    vc = build_value_card(
        ValueCardInput(
            symbol="INFY",
            as_of=date(2026, 5, 15),
            sector="industrial",
            diluted_shares=Decimal("1000000"),
            current_price_inr=Decimal("1400.00"),
            multiple_low=Decimal("15"),
            multiple_high=Decimal("20"),
            required_margin_of_safety=Decimal("0.20"),
            owner_earnings_low_inr=Decimal("100000000"),
            owner_earnings_high_inr=Decimal("120000000"),
            adr046_reported_value_inr=Decimal("2500000000"),
        )
    )
    return store, kg, vc


def test_pit_pack_includes_verified_features_kg_and_value_card() -> None:
    store, kg, vc = _setup_world()
    pack = build_upstream_pit_pack(
        AdapterRequest(
            pipeline_name="finrobot",
            symbol="INFY",
            as_of=_ts(2026, 6, 1),
            feature_names=("roce_pct",),
        ),
        feature_store=store,
        kg=kg,
        value_card=vc,
    )
    assert pack.read_only is True
    assert pack.contains_order_tools is False
    assert pack.is_investment_advice is False
    assert pack.entity_token == "INFY"  # noqa: S105
    assert pack.anonymised is False
    assert pack.feature_values["roce_pct"] == Decimal("32.5")
    assert pack.kg_active_edge_count == 1
    assert pack.kg_neighbour_tokens == ("US_BFSI",)
    assert pack.value_card_status == "computed"
    assert pack.buy_below_price_inr == Decimal("1200.00")


def test_anonymisation_masks_real_ticker_and_kg_neighbours() -> None:
    store, kg, vc = _setup_world()
    pack = build_upstream_pit_pack(
        AdapterRequest(
            pipeline_name="trading_agents",
            symbol="INFY",
            as_of=_ts(2026, 6, 1),
            feature_names=("roce_pct",),
            anonymise=True,
            anonymised_alias="CO_ALPHA",
        ),
        feature_store=store,
        kg=kg,
        value_card=vc,
    )
    assert pack.anonymised is True
    assert pack.entity_token == "CO_ALPHA"  # noqa: S105
    assert "INFY" not in pack.entity_token
    assert all("US_BFSI" not in tok and tok.startswith("ANON_") for tok in pack.kg_neighbour_tokens)


def test_future_value_card_and_mismatched_symbol_rejected() -> None:
    store, kg, vc = _setup_world()
    with pytest.raises(AdapterError):
        build_upstream_pit_pack(
            AdapterRequest(
                pipeline_name="ai_hedge_fund",
                symbol="INFY",
                as_of=_ts(2026, 5, 10),  # before ValueCard 2026-05-15 date!
                feature_names=("roce_pct",),
            ),
            feature_store=store,
            kg=kg,
            value_card=vc,
        )

    with pytest.raises(AdapterError):
        build_upstream_pit_pack(
            AdapterRequest(
                pipeline_name="ai_hedge_fund",
                symbol="TCS",
                as_of=_ts(2026, 6, 1),
                feature_names=("roce_pct",),
            ),
            feature_store=store,
            kg=kg,
            value_card=vc,
        )
