"""ADR-034 Key B: independent declarative & post-state verifier (never imports Key A)."""

from __future__ import annotations

from collections.abc import Callable

from sanjaya.risk.models import (
    ZERO,
    KernelConfig,
    KernelVerdict,
    OrderStateSnapshot,
    ProposedOrderTransition,
    verify_tla_invariants,
)

Predicate = Callable[[OrderStateSnapshot, KernelConfig, ProposedOrderTransition], str | None]


def _simulate_post_state(
    state: OrderStateSnapshot,
    proposal: ProposedOrderTransition,
) -> OrderStateSnapshot:
    """Apply tentative state delta in memory strictly to check post-state invariants."""
    act = proposal.action
    if act == "kill":
        updated_decs = {
            did: (
                d.model_copy(update={"status": "cancelled"})
                if d.status in {"announced", "cleared"}
                else d
            )
            for did, d in state.decisions.items()
        }
        updated_standing = {s: False for s in state.standing_active}
        return state.model_copy(
            update={"killed": True, "decisions": updated_decs, "standing_active": updated_standing}
        )

    if act in {"execute", "execute_now"} and proposal.decision_id is not None:
        dec = state.decisions.get(proposal.decision_id)
        if dec is not None:
            pos = dict(state.positions_inr)
            pos[dec.symbol] = pos.get(dec.symbol, ZERO) + dec.value_inr
            decs = dict(state.decisions)
            decs[proposal.decision_id] = dec.model_copy(update={"status": "filled"})
            return state.model_copy(
                update={
                    "cash_inr": state.cash_inr - dec.value_inr,
                    "positions_inr": pos,
                    "decisions": decs,
                }
            )

    if act == "fill_standing" and proposal.symbol is not None:
        sym = proposal.symbol
        val = state.standing_values_inr.get(sym, ZERO)
        pos = dict(state.positions_inr)
        pos[sym] = pos.get(sym, ZERO) + val
        st_act = dict(state.standing_active)
        st_act[sym] = False
        frz = dict(state.frozen_symbols)
        frz[sym] = True
        return state.model_copy(
            update={
                "cash_inr": state.cash_inr - val,
                "positions_inr": pos,
                "standing_active": st_act,
                "frozen_symbols": frz,
            }
        )
    return state


def evaluate_independent_kernel(
    state: OrderStateSnapshot,
    config: KernelConfig,
    proposal: ProposedOrderTransition,
) -> KernelVerdict:
    """Independent Key B written directly from OrderStateMachine.tla + Plan 16.2 rules."""
    state = OrderStateSnapshot.model_validate(state)
    config = KernelConfig.model_validate(config)
    proposal = ProposedOrderTransition.model_validate(proposal)
    failures: list[str] = []

    if state.mode != config.mode:
        failures.append("mode_mismatch")

    act = proposal.action
    if act == "kill":
        if state.killed:
            failures.append("already_killed")
    elif act in {"announce", "deliver", "elapse", "veto", "execute", "execute_now"}:
        did = proposal.decision_id
        dec = state.decisions.get(did) if did is not None else None
        if dec is None:
            failures.append("decision_missing")
        else:
            expected_status = {
                "announce": {"new"},
                "deliver": {"announced"},
                "elapse": {"announced"},
                "veto": {"announced", "cleared"},
                "execute": {"cleared"},
                "execute_now": {"announced"},
            }[act]
            if dec.status not in expected_status:
                failures.append(f"bad_status_for_{act}")
            if act == "announce" and state.killed:
                failures.append("killed_cannot_announce")
            if act == "deliver" and dec.delivered:
                failures.append("already_delivered")
            if act == "elapse" and not dec.delivered:
                failures.append("undelivered_cannot_elapse")
            if act in {"execute", "execute_now"}:
                checks = (
                    (not dec.delivered, "notice_undelivered"),
                    (not state.session_active, "no_broker_session"),
                    (state.killed, "killed_cannot_execute"),
                    (state.cash_inr < dec.value_inr, "insufficient_cash"),
                    (
                        state.positions_inr.get(dec.symbol, ZERO) + dec.value_inr
                        > config.cap_value_inr,
                        "position_above_cap",
                    ),
                    (not dec.thesis_card_present, "no_thesis_card"),
                    (
                        not dec.eligible_company or dec.symbol in state.restricted_symbols,
                        "restricted_company",
                    ),
                    (dec.symbol in state.asm_gsm_or_t2t_blocked_symbols, "asm_gsm_blocked"),
                    (not dec.within_buy_below_price, "above_buy_below"),
                    (proposal.within_2pct_of_price_band, "near_price_band"),
                    (proposal.circuit_locked, "circuit_locked"),
                    (proposal.exceeds_10pct_daily_volume, "volume_cap_exceeded"),
                )
                for cond, msg in checks:
                    if cond:
                        failures.append(msg)
    else:
        sym = proposal.symbol
        if sym is None:
            failures.append("symbol_missing")
        elif act == "place_standing":
            if not state.session_active:
                failures.append("standing_place_requires_session")
            if state.killed:
                failures.append("killed_cannot_place_standing")
            if state.standing_active.get(sym, False):
                failures.append("already_standing")
            if state.frozen_symbols.get(sym, False):
                failures.append("symbol_frozen")
            if sym in state.restricted_symbols or sym in state.asm_gsm_or_t2t_blocked_symbols:
                failures.append("restricted_or_asm")
            val = proposal.standing_value_inr
            if val is None or val > config.max_standing_value_inr:
                failures.append("standing_cap_exceeded")
            elif state.positions_inr.get(sym, ZERO) + val > config.cap_value_inr:
                failures.append("position_cap_exceeded")
        elif act == "fill_standing":
            if not state.standing_active.get(sym, False):
                failures.append("not_standing")
            val = state.standing_values_inr.get(sym, ZERO)
            if val <= ZERO:
                failures.append("zero_standing_value")
            if state.cash_inr < val:
                failures.append("standing_fill_no_cash")
            if state.positions_inr.get(sym, ZERO) + val > config.cap_value_inr:
                failures.append("standing_fill_cap_exceeded")
        elif act == "review_standing" and not state.frozen_symbols.get(sym, False):
            failures.append("not_frozen")

    if not failures:
        post_state = _simulate_post_state(state, proposal)
        inv = verify_tla_invariants(post_state, config)
        if not inv.all_passed:
            failures.extend(inv.violated_invariants)

    return KernelVerdict("independent_key_b", len(failures) == 0, tuple(failures))
