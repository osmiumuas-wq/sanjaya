"""Tests for the static HTML-escaped Owner's Board cockpit renderer."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sanjaya.alerts.operator_queue import OperatorBoardView, OperatorQueueItem
from sanjaya.api.owner_board import (
    OwnerBoardSnapshot,
    render_owner_board_html,
    write_owner_board_html,
)
from sanjaya.doctor import run_doctor
from sanjaya.odds.odds_card import (
    AnalogEstimate,
    ModelEstimate,
    OddsCardInput,
    SimulationEstimate,
    TrackRecordEstimate,
    build_odds_card,
)
from sanjaya.standing.standing_book import StandingBookSnapshot, StandingOrderEntry
from sanjaya.value.value_card import ValueCardInput, build_value_card


def test_owner_board_renders_all_subsystems_and_writes_file(tmp_path: Path) -> None:
    as_of_dt = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
    doctor_report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4))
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
            card_id="OC-1",
            symbol="TCS",
            division="compounders",
            playbook_id="Q1",
            as_of=as_of_dt,
            snapshot_digest="a" * 64,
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
        as_of=as_of_dt,
        mode="A1_paper",
        max_standing_value_inr=Decimal("50000"),
        cap_value_inr=Decimal("100000"),
        positions_inr={},
        entries=(
            StandingOrderEntry(
                symbol="TCS",
                value_inr=Decimal("40000"),
                buy_below_price_inr=Decimal("3300.00"),
                placed_at=as_of_dt,
            ),
        ),
    )
    board = OwnerBoardSnapshot(
        as_of=as_of_dt,
        autonomy_level="A1",
        doctor_report=doctor_report,
        value_cards=(vc,),
        odds_cards=(oc,),
        standing_book=sb,
        panic_stage=1,
    )

    out_path = tmp_path / "board.html"
    write_owner_board_html(board, out_path)
    rendered = out_path.read_text(encoding="utf-8")
    assert "SANJAYA Owner's Board" in rendered
    assert "not investment advice" in rendered
    assert "TCS" in rendered
    assert "A1_paper" in rendered
    assert "<script" not in rendered.lower()


def test_owner_board_escapes_script_injection_in_dynamic_fields() -> None:
    as_of_dt = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
    doctor_report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4))
    xss_item = OperatorQueueItem(
        item_id="ALERT-1",
        severity="critical",
        affected_scope="<script>alert('xss')</script>",
        evidence_change="Tamper probe <img src=x onerror=alert(1)>",
        required_human_action="Review immediately",
        created_at=as_of_dt,
        deadline=datetime(2026, 12, 4, 16, 0, tzinfo=UTC),
        grouping_key="crit-group",
    )
    alerts = OperatorBoardView(
        as_of=as_of_dt,
        individual_items=(xss_item,),
        grouped_info_alerts=(),
        critical_item_ids=("ALERT-1",),
        overdue_critical_ids=(),
        missed_critical_incidents=0,
    )
    snap = OwnerBoardSnapshot(
        as_of=as_of_dt,
        autonomy_level="A0",
        doctor_report=doctor_report,
        operator_alerts=alerts,
    )
    rendered = render_owner_board_html(snap)
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in rendered
