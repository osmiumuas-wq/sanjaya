"""Unit and 500-step TLA+ conformance tests for PaperOrderStateMachine and StandingOrderBook."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.decision.order_state_machine import (
    PaperOrderStateMachine,
    PaperStateMachineError,
)
from sanjaya.risk.models import DecisionRecord, KernelConfig, verify_tla_invariants
from sanjaya.standing.standing_book import StandingBookError, StandingOrderBook

T0 = datetime(2026, 12, 6, 9, 15, tzinfo=UTC)


def _machine(*, cash: Decimal = Decimal("100000")) -> PaperOrderStateMachine:
    return PaperOrderStateMachine(
        config=KernelConfig(
            mode="A1_paper",
            cap_value_inr=Decimal("60000"),
            max_standing_value_inr=Decimal("25000"),
        ),
        initial_cash_inr=cash,
        as_of=T0,
    )


def test_order_state_machine_full_lifecycle_standing_fill_cap_check_and_kill_switch() -> None:
    """Tests TLA+ transitions, fill-time cap check after logout, and kill switch."""
    sm = _machine(cash=Decimal("100000"))
    sm.record_manual_session_login(at=T0)

    # 1. Place standing order for RELIANCE (25,000), AND execute a normal tranche (40,000)!
    sm.place_standing(
        symbol="RELIANCE",
        value_inr=Decimal("25000"),
        buy_below_price_inr=Decimal("2800"),
        placed_at=T0,
    )
    sm.register_decision(
        DecisionRecord(
            decision_id="dec-1",
            symbol="RELIANCE",
            value_inr=Decimal("40000"),
        )
    )
    sm.announce("dec-1")
    # Veto window cannot elapse before notice delivery!
    with pytest.raises(PaperStateMachineError, match="elapse_requires_delivered_notice"):
        sm.elapse_veto_window("dec-1")
    sm.deliver_notice("dec-1", channel="telegram")
    sm.execute_now("dec-1")
    assert sm.positions_inr["RELIANCE"] == Decimal("40000")
    assert sm.cash_inr == Decimal("60000")

    # Logout ends session -> resting standing order still exists, BUT trying to fill it now
    # exceeds cap (40,000 + 25,000 = 65,000 > 60,000 cap!) so fill-time check blocks it!
    sm.record_session_logout(at=T0 + timedelta(hours=6))
    with pytest.raises(PaperStateMachineError, match="NoPositionAboveCap"):
        sm.fill_standing("RELIANCE")

    # Separate symbol TCS standing fill succeeds EVEN WITHOUT session, then freezes TCS!
    sm.record_manual_session_login(at=T0 + timedelta(days=1))
    sm.place_standing(
        symbol="TCS",
        value_inr=Decimal("20000"),
        buy_below_price_inr=Decimal("3900"),
        placed_at=T0 + timedelta(days=1),
    )
    sm.record_session_logout(at=T0 + timedelta(days=1, hours=6))
    sm.fill_standing("TCS")
    assert sm.positions_inr["TCS"] == Decimal("20000")
    assert sm.snapshot().frozen_symbols["TCS"] is True

    # Review unfreezes TCS cleanly:
    sm.review_standing_fill("TCS", reason="Quarterly thesis intact post-fill")
    assert sm.snapshot().frozen_symbols["TCS"] is False

    # Kill switch cancels remaining announced/cleared decisions and resting RELIANCE standing!
    sm.register_decision(
        DecisionRecord(decision_id="dec-pending", symbol="INFY", value_inr=Decimal("10000"))
    )
    sm.announce("dec-pending")
    sm.engage_kill_switch()
    snap = sm.snapshot()
    assert snap.killed is True
    assert snap.decisions["dec-pending"].status == "cancelled"
    assert snap.standing_active["RELIANCE"] is False
    assert verify_tla_invariants(snap, sm.config).all_passed is True


def test_500_step_randomised_trace_preserves_all_tla_safety_invariants() -> None:
    """Seeded 500-step adversarial transition fuzzer proves TLA+ invariants hold across paths."""
    rng = random.Random(20261206)  # noqa: S311
    sm = _machine(cash=Decimal("120000"))
    symbols = ("RELIANCE", "TCS", "INFY")
    dec_seq = 0
    step_time = T0

    for _ in range(500):
        step_time += timedelta(minutes=1)
        choice = rng.choice(
            (
                "login",
                "logout",
                "register",
                "announce",
                "deliver",
                "elapse",
                "veto",
                "execute",
                "execute_now",
                "place_standing",
                "fill_standing",
                "review_standing",
                "kill",
            )
        )
        try:
            snap = sm.snapshot()
            dec_ids = list(snap.decisions.keys())
            if choice == "login":
                sm.record_manual_session_login(at=step_time)
            elif choice == "logout":
                sm.record_session_logout(at=step_time)
            elif choice == "register":
                dec_seq += 1
                sm.register_decision(
                    DecisionRecord(
                        decision_id=f"d-{dec_seq}",
                        symbol=rng.choice(symbols),
                        value_inr=Decimal(str(rng.choice((10000, 20000, 30000)))),
                    )
                )
            elif choice in {"announce", "deliver", "elapse", "veto", "execute", "execute_now"}:
                if not dec_ids:
                    continue
                did = rng.choice(dec_ids)
                if choice == "announce":
                    sm.announce(did)
                elif choice == "deliver":
                    sm.deliver_notice(did, channel="telegram")
                elif choice == "elapse":
                    sm.elapse_veto_window(did)
                elif choice == "veto":
                    sm.veto(did)
                elif choice == "execute":
                    sm.execute(did)
                else:
                    sm.execute_now(did)
            elif choice == "place_standing":
                sm.place_standing(
                    symbol=rng.choice(symbols),
                    value_inr=Decimal("15000"),
                    buy_below_price_inr=Decimal("1000"),
                    placed_at=step_time,
                )
            elif choice == "fill_standing":
                sm.fill_standing(rng.choice(symbols))
            elif choice == "review_standing":
                sm.review_standing_fill(rng.choice(symbols), reason="post-fill check")
            else:
                sm.engage_kill_switch()
        except PaperStateMachineError:
            pass
        assert verify_tla_invariants(sm.snapshot(), sm.config).all_passed is True


def test_backwards_session_clock_and_float_standing_order_rejected() -> None:
    sm = _machine()
    with pytest.raises(PaperStateMachineError, match="cannot precede"):
        sm.record_manual_session_login(at=T0 - timedelta(minutes=1))

    sm.record_manual_session_login(at=T0 + timedelta(minutes=1))
    with pytest.raises(PaperStateMachineError, match="cannot precede"):
        sm.record_session_logout(at=T0)

    book = StandingOrderBook(max_standing_value_inr=Decimal("25000"))
    with pytest.raises(StandingBookError, match="must be Decimal"):
        book.place_standing(
            symbol="TCS",
            value_inr=10000.0,  # type: ignore[arg-type]
            buy_below_price_inr=Decimal("3200"),
            placed_at=T0,
        )
