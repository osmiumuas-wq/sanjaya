"""Tests for the complete 12-tool Chapter 13.5 read-only MCP pack."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from sanjaya.features.pit_store import (
    FeatureDefinition,
    FeatureObservation,
    PointInTimeFeatureStore,
)
from sanjaya.kg.economic_graph import IndiaEconomicKG, KGEdge, KGNode
from sanjaya.ledger.audit import AuditLog
from sanjaya.mcp.registry import ForbiddenToolError, ReadOnlyMcpRegistry
from sanjaya.mcp.stock360 import register_stock360_tool
from sanjaya.mcp.tools_pack import McpContext, register_sanjaya_mcp_tools
from sanjaya.odds.odds_card import (
    AnalogEstimate,
    ModelEstimate,
    OddsCardInput,
    SimulationEstimate,
    TrackRecordEstimate,
    build_odds_card,
)
from sanjaya.portfolio.paper_journal import PaperPortfolioJournal
from sanjaya.secmaster.calendar import TradingCalendar
from sanjaya.secmaster.master import SecurityMaster
from sanjaya.standing.standing_book import StandingBookSnapshot, StandingOrderEntry
from sanjaya.tax.india_equity_tax import IndiaEquityTaxLedger, IndiaEquityTaxPolicy
from sanjaya.value.value_card import ValueCardInput, build_value_card

DIGEST = "c" * 64


def _ts() -> datetime:
    return datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _full_context() -> McpContext:
    as_of = _ts()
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
            known_at=datetime(2026, 5, 1, 12, 0, tzinfo=UTC),
            value=Decimal("45.0"),
            source_digest=DIGEST,
        )
    )

    kg = IndiaEconomicKG()
    kg.add_node(KGNode(node_id="AI_DEMAND", node_type="event", label="Enterprise AI Shift"))
    kg.add_node(KGNode(node_id="TCS", node_type="company", label="TCS"))
    kg.add_edge(
        KGEdge(
            edge_id="K1",
            source_id="AI_DEMAND",
            target_id="TCS",
            edge_type="BENEFITS_FROM",
            weight=Decimal("0.60"),
            confidence=Decimal("0.80"),
            valid_from=date(2026, 1, 1),
            known_at=datetime(2026, 2, 1, 12, 0, tzinfo=UTC),
            source_doc_ref="ar:2026:ai",
        )
    )

    vc = build_value_card(
        ValueCardInput(
            symbol="TCS",
            as_of=date(2026, 12, 4),
            sector="industrial",
            diluted_shares=Decimal("1000000"),
            current_price_inr=Decimal("3200.00"),
            multiple_low=Decimal("20"),
            multiple_high=Decimal("25"),
            required_margin_of_safety=Decimal("0.25"),
            owner_earnings_low_inr=Decimal("220000000"),
            owner_earnings_high_inr=Decimal("250000000"),
            adr046_reported_value_inr=Decimal("5500000000"),
        )
    )
    oc = build_odds_card(
        OddsCardInput(
            card_id="OC-TCS",
            symbol="TCS",
            division="compounders",
            playbook_id="Q1",
            as_of=as_of,
            snapshot_digest=DIGEST,
            horizon_years=3,
            hurdle_rate_cagr=Decimal("0.12"),
            reserve_yield_cagr=Decimal("0.07"),
            conviction_grade="A",
            margin_of_safety=Decimal("0.25"),
            analogs=AnalogEstimate(
                total_observations=100,
                effective_sample_size=60,
                expected_return_cagr=Decimal("0.16"),
                lower_80_cagr=Decimal("0.10"),
                upper_80_cagr=Decimal("0.22"),
                prob_loss=Decimal("0.10"),
            ),
            simulation=SimulationEstimate(
                path_count=5000,
                expected_return_cagr=Decimal("0.15"),
                lower_80_cagr=Decimal("0.09"),
                upper_80_cagr=Decimal("0.21"),
            ),
            model_view=ModelEstimate(
                prob_beats_benchmark=Decimal("0.65"),
                expected_return_cagr=Decimal("0.14"),
                lower_80_cagr=Decimal("0.09"),
                upper_80_cagr=Decimal("0.19"),
            ),
            track_record=TrackRecordEstimate(
                scored_card_count=20,
                trailing_brier=Decimal("0.20"),
                baseline_brier=Decimal("0.25"),
            ),
        )
    )
    sb = StandingBookSnapshot(
        as_of=as_of,
        mode="A1_paper",
        max_standing_value_inr=Decimal("50000"),
        cap_value_inr=Decimal("100000"),
        positions_inr={},
        entries=(
            StandingOrderEntry(
                symbol="TCS",
                value_inr=Decimal("40000"),
                buy_below_price_inr=Decimal("3300.00"),
                placed_at=as_of,
            ),
        ),
    )
    journal = PaperPortfolioJournal()
    journal.deposit_capital(amount_inr=Decimal("200000"), posted_at=as_of, idempotency_key="dep-1")
    audit = AuditLog()
    audit.append("tester", "snapshot.ready", {"ok": True}, at=as_of)
    cal = TradingCalendar()
    tax = IndiaEquityTaxLedger(
        IndiaEquityTaxPolicy(
            policy_version="FY2026-27",
            effective_from=date(2026, 4, 1),
            source_ref="finance_act_2026",
        )
    )
    return McpContext(
        as_of=as_of,
        feature_store=store,
        kg=kg,
        value_cards={"TCS": vc},
        odds_cards={"TCS": oc},
        standing_book=sb,
        journal=journal,
        tax_ledger=tax,
        calendar=cal,
        audit_log=audit,
        panic_stage=1,
        autonomy_level="A1",
    )


def test_all_twelve_chapter_13_5_tools_register_and_run_read_only() -> None:
    registry = ReadOnlyMcpRegistry()
    register_stock360_tool(registry, master=SecurityMaster(()))
    added = register_sanjaya_mcp_tools(registry, _full_context())
    assert len(added) == 11
    assert len(registry.tools) == 12

    ws = registry.call("world_state")
    assert ws["panic_stage"] == 1 and ws["is_investment_advice"] is False

    assert registry.call("value_card", symbol="TCS")["status"] == "computed"
    assert registry.call("odds", symbol="TCS")["verdict"] == "favourable"
    assert registry.call("explain_move", symbol="TCS")["edge_count"] == 1
    assert (
        len(
            registry.call("event_impact", origin_node_id="AI_DEMAND", initial_shock="10")["impacts"]
        )
        == 1
    )
    assert registry.call("screen", symbols=["TCS"], feature_names=["roce_pct"])["rows"][0][
        "values"
    ] == {"roce_pct": "45.0"}
    assert registry.call("calendar", on_date="2026-12-04")["is_trading_day"] is True
    assert registry.call("wishlist")["status"] == "available"
    assert registry.call("ledger_query")["entry_count"] == 1
    assert registry.call("portfolio_state")["cash_inr"] == "200000"


def test_request_review_is_non_executable_and_non_advisory() -> None:
    registry = ReadOnlyMcpRegistry()
    register_sanjaya_mcp_tools(registry, _full_context())
    out = registry.call(
        "request_review",
        candidate={
            "symbol": "TCS",
            "division": "compounders",
            "instrument_class": "cash_equity",
            "has_thesis_card": True,
            "circle_of_competence_eligible": True,
            "moat_grade": "wide",
            "management_grade": "A",
            "integrity_red_flag": False,
            "promoter_pledge_pct": "0",
            "related_party_txn_pct_rev": "1.0",
            "current_price_inr": "3200.00",
            "buy_below_price_inr": "3300.00",
            "margin_of_safety": "0.28",
            "post_trade_company_weight_cost": "0.10",
            "post_trade_sector_weight": "0.25",
            "post_trade_group_weight": "0.10",
        },
    )
    assert out["permitted"] is True
    assert out["can_place_order"] is False
    assert out["is_investment_advice"] is False


def test_forbidden_order_or_auth_tool_blocked_in_registry() -> None:
    registry = ReadOnlyMcpRegistry()
    register_sanjaya_mcp_tools(registry, _full_context())
    with pytest.raises(ForbiddenToolError):
        registry.register(
            "submit_order",
            description="Route limit order to broker",
            handler=lambda: None,
            read_only=True,
        )


def test_mcp_tools_block_future_as_of_and_float_shock_and_report_unavailable_portfolio() -> None:
    """Blocks look-ahead as_of parameters, float shocks, and missing journal silence."""
    registry = ReadOnlyMcpRegistry()
    register_sanjaya_mcp_tools(registry, _full_context())
    future_iso = "2026-12-04T12:00:01+00:00"

    with pytest.raises(ValueError, match=r"exceed context\.as_of"):
        registry.call("explain_move", symbol="TCS", as_of=future_iso)
    with pytest.raises(ValueError, match=r"exceed context\.as_of"):
        registry.call(
            "event_impact", origin_node_id="AI_DEMAND", initial_shock="5", as_of=future_iso
        )
    with pytest.raises(ValueError, match=r"exceed context\.as_of"):
        registry.call("screen", symbols=["TCS"], feature_names=["roce_pct"], as_of=future_iso)
    with pytest.raises(ValueError, match="never bool or float"):
        registry.call("event_impact", origin_node_id="AI_DEMAND", initial_shock=1.5)

    bare_registry = ReadOnlyMcpRegistry()
    register_sanjaya_mcp_tools(bare_registry, McpContext(as_of=_ts()))
    state = bare_registry.call("portfolio_state")
    assert state["status"] == "unavailable"
    assert state["cash_inr"] is None
