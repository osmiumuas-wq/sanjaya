"""ADR-034 Key A: primary procedural Risk Kernel implemented from OrderStateMachine.tla."""

from __future__ import annotations

from sanjaya.risk.models import (
    ZERO,
    KernelConfig,
    KernelVerdict,
    OrderStateSnapshot,
    ProposedOrderTransition,
)


def _check_pre_trade_execution_guards(
    state: OrderStateSnapshot,
    config: KernelConfig,
    proposal: ProposedOrderTransition,
    decision_id: str,
) -> list[str]:
    """Enforce Plan 16.2 and TLA+ CanExecute(d) guards shared by Execute and ExecuteNow."""
    reasons: list[str] = []
    dec = state.decisions.get(decision_id)
    if dec is None:
        return [f"unknown_decision:{decision_id}"]

    if not dec.delivered:
        reasons.append("NoOrderWithoutNotice:notice_not_delivered")
    if not state.session_active:
        reasons.append("session_inactive_daily_login_required")
    if state.killed:
        reasons.append("kill_switch_engaged")
    if state.cash_inr < dec.value_inr:
        reasons.append("NoLeverage:insufficient_cash")
    if state.positions_inr.get(dec.symbol, ZERO) + dec.value_inr > config.cap_value_inr:
        reasons.append("NoPositionAboveCap:cap_exceeded")

    if not dec.thesis_card_present:
        reasons.append("missing_thesis_card")
    if not dec.eligible_company or dec.symbol in state.restricted_symbols:
        reasons.append("company_ineligible_or_restricted")
    if dec.symbol in state.asm_gsm_or_t2t_blocked_symbols:
        reasons.append("blocked_asm_gsm_or_trade_for_trade")
    if not dec.within_buy_below_price:
        reasons.append("price_above_buy_below_threshold")
    if proposal.within_2pct_of_price_band:
        reasons.append("within_2pct_of_price_band")
    if proposal.circuit_locked:
        reasons.append("stock_circuit_locked")
    if proposal.exceeds_10pct_daily_volume:
        reasons.append("exceeds_10pct_daily_volume")
    return reasons


def evaluate_primary_kernel(
    state: OrderStateSnapshot,
    config: KernelConfig,
    proposal: ProposedOrderTransition,
) -> KernelVerdict:
    """Evaluate a proposed transition via procedural TLA+ guard logic (Key A)."""
    state = OrderStateSnapshot.model_validate(state)
    config = KernelConfig.model_validate(config)
    proposal = ProposedOrderTransition.model_validate(proposal)
    reasons: list[str] = []

    if state.mode != config.mode:
        reasons.append("autonomy_mode_mismatch")

    act = proposal.action
    if act == "kill":
        if state.killed:
            reasons.append("kill_switch_already_engaged")
        return KernelVerdict("primary_key_a", len(reasons) == 0, tuple(reasons))

    if act in {"announce", "deliver", "elapse", "veto", "execute", "execute_now"}:
        if proposal.decision_id is None:
            return KernelVerdict("primary_key_a", False, ("missing_decision_id",))
        dec = state.decisions.get(proposal.decision_id)
        if dec is None:
            return KernelVerdict(
                "primary_key_a", False, (f"unknown_decision:{proposal.decision_id}",)
            )
        if act == "announce":
            if dec.status != "new":
                reasons.append("announce_requires_status_new")
            if state.killed:
                reasons.append("kill_switch_engaged")
        elif act == "deliver":
            if dec.status != "announced":
                reasons.append("deliver_requires_status_announced")
            if dec.delivered:
                reasons.append("notice_already_delivered")
        elif act == "elapse":
            if dec.status != "announced":
                reasons.append("elapse_requires_status_announced")
            if not dec.delivered:
                reasons.append("elapse_requires_delivered_notice")
        elif act == "veto":
            if dec.status not in {"announced", "cleared"}:
                reasons.append("veto_requires_announced_or_cleared")
        elif act == "execute":
            if dec.status != "cleared":
                reasons.append("execute_requires_status_cleared")
            reasons.extend(
                _check_pre_trade_execution_guards(state, config, proposal, dec.decision_id)
            )
        else:
            if dec.status != "announced":
                reasons.append("execute_now_requires_status_announced")
            reasons.extend(
                _check_pre_trade_execution_guards(state, config, proposal, dec.decision_id)
            )
        return KernelVerdict("primary_key_a", len(reasons) == 0, tuple(reasons))

    # Standing-order & company-review transitions
    if proposal.symbol is None:
        return KernelVerdict("primary_key_a", False, ("missing_symbol",))
    sym = proposal.symbol
    if act == "place_standing":
        if not state.session_active:
            reasons.append("place_standing_requires_active_session")
        if state.killed:
            reasons.append("kill_switch_engaged")
        if state.standing_active.get(sym, False):
            reasons.append("standing_order_already_active")
        if state.frozen_symbols.get(sym, False):
            reasons.append("symbol_frozen_awaiting_review")
        if sym in state.restricted_symbols or sym in state.asm_gsm_or_t2t_blocked_symbols:
            reasons.append("symbol_restricted_or_blocked")
        val = proposal.standing_value_inr
        if val is None:
            reasons.append("missing_standing_value_inr")
        else:
            if val > config.max_standing_value_inr:
                reasons.append("StandingCap:exceeds_max_standing_value")
            if state.positions_inr.get(sym, ZERO) + val > config.cap_value_inr:
                reasons.append("NoPositionAboveCap:cap_exceeded")
    elif act == "fill_standing":
        if not state.standing_active.get(sym, False):
            reasons.append("no_active_standing_order")
        val = state.standing_values_inr.get(sym, ZERO)
        if val <= ZERO:
            reasons.append("missing_resting_standing_value")
        if state.cash_inr < val:
            reasons.append("NoLeverage:insufficient_cash_for_standing_fill")
        if state.positions_inr.get(sym, ZERO) + val > config.cap_value_inr:
            reasons.append("NoPositionAboveCap:standing_fill_exceeds_cap")
    elif act == "review_standing" and not state.frozen_symbols.get(sym, False):
        reasons.append("symbol_not_frozen")

    return KernelVerdict("primary_key_a", len(reasons) == 0, tuple(reasons))
