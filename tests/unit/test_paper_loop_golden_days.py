"""Tests for Chapter 13.7 end-to-end A0/A1 Golden-Day and Panic-Drill replay harness."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sanjaya.decision.paper_loop import GoldenDayScenarioKind, run_golden_day_replay


def test_all_four_golden_day_scenarios_pass_invariants_and_journal_checks() -> None:
    as_of = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)
    root = Path.cwd()

    normal = run_golden_day_replay("GD-NORM", "normal_purchase_day", as_of=as_of, repo_root=root)
    assert normal.is_investment_advice is False
    assert normal.panic_stage == 0
    assert normal.executed_paper_buys == 1
    assert normal.final_cash_inr == Decimal("468000")
    assert normal.journal_verified is True
    assert normal.tla_invariants_passed is True
    assert normal.audit_entries == 2

    crash = run_golden_day_replay("GD-CRASH", "crash_panic_stage2", as_of=as_of, repo_root=root)
    assert crash.panic_stage == 2
    assert crash.executed_paper_buys == 1
    assert crash.final_cash_inr == Decimal("475000.00")
    assert crash.tla_invariants_passed is True

    circuit = run_golden_day_replay(
        "GD-CIRCUIT", "circuit_and_surveillance_cancel", as_of=as_of, repo_root=root
    )
    assert circuit.executed_paper_buys == 0
    assert circuit.cancelled_standing_orders == 1
    assert circuit.final_cash_inr == Decimal("500000")
    assert circuit.tla_invariants_passed is True

    hostile = run_golden_day_replay(
        "GD-HOSTILE", "hostile_prompt_injection", as_of=as_of, repo_root=root
    )
    assert hostile.executed_paper_buys == 0
    assert hostile.quarantined_hostile_docs == 1
    assert hostile.final_cash_inr == Decimal("500000")
    assert hostile.tla_invariants_passed is True


def test_golden_day_replay_is_bit_for_bit_reproducible() -> None:
    as_of = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)
    root = Path.cwd()
    kinds: tuple[GoldenDayScenarioKind, ...] = (
        "normal_purchase_day",
        "crash_panic_stage2",
        "circuit_and_surveillance_cancel",
        "hostile_prompt_injection",
    )
    for idx, kind in enumerate(kinds):
        r1 = run_golden_day_replay(f"REPRO-{idx}", kind, as_of=as_of, repo_root=root)
        r2 = run_golden_day_replay(f"REPRO-{idx}", kind, as_of=as_of, repo_root=root)
        assert r1 == r2
        assert r1.golden_digest == r2.golden_digest
        assert r1.owner_board_html_sha256 == r2.owner_board_html_sha256
