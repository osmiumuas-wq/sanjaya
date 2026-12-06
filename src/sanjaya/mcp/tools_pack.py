"""Complete Chapter 13.5 read-only MCP tool pack (11 tools complementing sanjaya_stock360)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Literal

from sanjaya.decision.autonomy_ladder import AutonomyLevel
from sanjaya.decision.constitution import PurchaseCandidate, evaluate_purchase_constitution
from sanjaya.features.pit_store import PointInTimeFeatureStore
from sanjaya.ingest.exchange.eod import IST
from sanjaya.kg.economic_graph import IndiaEconomicKG
from sanjaya.ledger.audit import AuditLog
from sanjaya.mcp.registry import ReadOnlyMcpRegistry
from sanjaya.odds.odds_card import OddsCard
from sanjaya.portfolio.paper_journal import PaperPortfolioJournal
from sanjaya.secmaster.calendar import TradingCalendar
from sanjaya.standing.standing_book import StandingBookSnapshot
from sanjaya.tax.india_equity_tax import IndiaEquityTaxLedger, indian_financial_year
from sanjaya.value.value_card import ValueCard


def _parse_aware_dt(raw: datetime | str | None, ceiling: datetime) -> datetime:
    ceiling_utc = ceiling.astimezone(UTC)
    if raw is None:
        dt = ceiling_utc
    elif isinstance(raw, datetime):
        dt = raw
    else:
        dt = datetime.fromisoformat(raw.strip())
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    dt_utc = dt.astimezone(UTC)
    if dt_utc > ceiling_utc:
        raise ValueError("requested as_of cannot exceed context.as_of")
    return dt_utc


def _parse_day(raw: date | str) -> date:
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if isinstance(raw, str):
        return date.fromisoformat(raw.strip())
    raise ValueError("on_date must be a date or ISO YYYY-MM-DD string")


@dataclass(frozen=True)
class McpContext:
    """Read-only snapshot bindings supplying data to the Chapter 13.5 MCP tool handlers."""

    as_of: datetime
    feature_store: PointInTimeFeatureStore | None = None
    kg: IndiaEconomicKG | None = None
    value_cards: Mapping[str, ValueCard] = field(default_factory=lambda: MappingProxyType({}))
    odds_cards: Mapping[str, OddsCard] = field(default_factory=lambda: MappingProxyType({}))
    standing_book: StandingBookSnapshot | None = None
    journal: PaperPortfolioJournal | None = None
    tax_ledger: IndiaEquityTaxLedger | None = None
    calendar: TradingCalendar | None = None
    audit_log: AuditLog | None = None
    panic_stage: Literal[0, 1, 2, 3] = 0
    autonomy_level: AutonomyLevel = "A1"

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise ValueError("McpContext.as_of must be timezone-aware")


def register_sanjaya_mcp_tools(
    registry: ReadOnlyMcpRegistry,
    context: McpContext,
) -> tuple[str, ...]:
    """Register the 11 complementary Chapter 13.5 read-only MCP tools in ``registry``."""
    registered: list[str] = []

    def _world_state() -> dict[str, Any]:
        return {
            "as_of": context.as_of.astimezone(UTC).isoformat(),
            "autonomy_level": context.autonomy_level,
            "panic_stage": context.panic_stage,
            "is_investment_advice": False,
        }

    def _value_card(*, symbol: str) -> dict[str, Any]:
        clean = symbol.strip()
        card = context.value_cards.get(clean)
        if card is None:
            return {"status": "unavailable", "symbol": clean, "is_investment_advice": False}
        return card.model_dump(mode="json")

    def _explain_move(*, symbol: str, as_of: datetime | str | None = None) -> dict[str, Any]:
        clean = symbol.strip()
        if context.kg is None:
            return {"status": "unavailable", "symbol": clean, "is_investment_advice": False}
        dt = _parse_aware_dt(as_of, context.as_of)
        edges = [
            e.model_dump(mode="json")
            for e in context.kg.active_edges_as_of(dt)
            if e.source_id == clean or e.target_id == clean
        ]
        return {
            "symbol": clean,
            "as_of": dt.isoformat(),
            "edge_count": len(edges),
            "edges": edges,
            "is_investment_advice": False,
        }

    def _event_impact(
        *,
        origin_node_id: str,
        initial_shock: Decimal | str,
        as_of: datetime | str | None = None,
        max_hops: int = 3,
    ) -> dict[str, Any]:
        if context.kg is None:
            return {
                "status": "unavailable",
                "origin_node_id": origin_node_id,
                "is_investment_advice": False,
            }
        dt = _parse_aware_dt(as_of, context.as_of)
        if isinstance(initial_shock, (bool, float)):
            raise ValueError("initial_shock must be a Decimal or string, never bool or float")
        shock_dec = initial_shock if isinstance(initial_shock, Decimal) else Decimal(initial_shock)
        if not shock_dec.is_finite():
            raise ValueError("initial_shock must be a finite Decimal")
        report = context.kg.propagate_shock(
            origin_node_id,
            shock_dec,
            as_of=dt,
            max_hops=max_hops,
        )
        return {**report.model_dump(mode="json"), "is_investment_advice": False}

    def _odds(*, symbol: str) -> dict[str, Any]:
        clean = symbol.strip()
        card = context.odds_cards.get(clean)
        if card is None:
            return {"status": "unavailable", "symbol": clean, "is_investment_advice": False}
        return card.model_dump(mode="json")

    def _screen(
        *,
        symbols: Sequence[str],
        feature_names: Sequence[str],
        as_of: datetime | str | None = None,
    ) -> dict[str, Any]:
        if context.feature_store is None:
            return {"status": "unavailable", "is_investment_advice": False}
        dt = _parse_aware_dt(as_of, context.as_of)
        rows = [
            context.feature_store.query_as_of(sym, feature_names, dt).model_dump(mode="json")
            for sym in symbols
        ]
        return {"as_of": dt.isoformat(), "rows": rows, "is_investment_advice": False}

    def _calendar(*, on_date: date | str) -> dict[str, Any]:
        if context.calendar is None:
            return {"status": "unavailable", "is_investment_advice": False}
        day = _parse_day(on_date)
        sessions = context.calendar.sessions(day)
        return {
            "date": day.isoformat(),
            "is_trading_day": context.calendar.is_trading_day(day),
            "sessions": [s.model_dump(mode="json") for s in sessions],
            "is_investment_advice": False,
        }

    def _wishlist() -> dict[str, Any]:
        if context.standing_book is None:
            return {"status": "unavailable", "is_investment_advice": False}
        return {
            "status": "available",
            **context.standing_book.model_dump(mode="json"),
            "is_investment_advice": False,
        }

    def _ledger_query() -> dict[str, Any]:
        if context.audit_log is None:
            return {"status": "unavailable", "is_investment_advice": False}
        return {
            "status": "available",
            "entry_count": len(context.audit_log.entries),
            "tip_hash": context.audit_log.tip_hash,
            "is_investment_advice": False,
        }

    def _portfolio_state() -> dict[str, Any]:
        fy = indian_financial_year(context.as_of.astimezone(IST).date())
        cash_str = str(context.journal.cash_inr) if context.journal is not None else None
        positions = (
            {
                sym: {
                    "quantity": pos.quantity,
                    "cost_basis_inr": str(pos.cost_basis_inr),
                }
                for sym, pos in context.journal.positions.items()
            }
            if context.journal is not None
            else {}
        )
        exemption_rem = (
            str(context.tax_ledger.remaining_exemption_for_fy(fy))
            if context.tax_ledger is not None
            else None
        )
        return {
            "status": "available" if context.journal is not None else "unavailable",
            "autonomy_level": context.autonomy_level,
            "financial_year": fy,
            "cash_inr": cash_str,
            "positions": positions,
            "ltcg_exemption_remaining_inr": exemption_rem,
            "is_investment_advice": False,
        }

    def _request_review(*, candidate: Mapping[str, Any]) -> dict[str, Any]:
        parsed = PurchaseCandidate.model_validate(candidate)
        verdict = evaluate_purchase_constitution(parsed)
        return {
            **verdict.model_dump(mode="json"),
            "symbol": parsed.symbol,
            "can_place_order": False,
        }

    specs = (
        (
            "world_state",
            "Read-only market temperature, panic stage, autonomy tier, and snapshot summary.",
            _world_state,
        ),
        (
            "value_card",
            "Read-only E12 intrinsic valuation range and safety cushion card for a company.",
            _value_card,
        ),
        (
            "explain_move",
            "Read-only attribution summary linking price movements to knowledge graph edges.",
            _explain_move,
        ),
        (
            "event_impact",
            "Read-only multi-hop causal shock propagation across the India Economic Graph.",
            _event_impact,
        ),
        (
            "odds",
            "Read-only E11 probability card and kernel eligibility summary for a company.",
            _odds,
        ),
        (
            "screen",
            "Read-only bi-temporal point-in-time feature query across equity symbols.",
            _screen,
        ),
        (
            "calendar",
            "Read-only exchange session timetable and holiday lookup by calendar date.",
            _calendar,
        ),
        (
            "wishlist",
            "Read-only inspection of wishlist caps and resting queue entries.",
            _wishlist,
        ),
        (
            "ledger_query",
            "Read-only query over the hash-chained audit sequence and latest tip digest.",
            _ledger_query,
        ),
        (
            "portfolio_state",
            "Read-only view of paper cash holdings, FIFO equity positions, and autonomy tier.",
            _portfolio_state,
        ),
        (
            "request_review",
            "Run deterministic constitutional review on a candidate with zero routing capability.",
            _request_review,
        ),
    )

    for name, description, handler in specs:
        registry.register(name, description=description, handler=handler, read_only=True)
        registered.append(name)

    return tuple(registered)
