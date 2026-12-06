"""A0/A1 paper decision & order state machine wired directly through TwoKeyRiskKernel."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType

from sanjaya.risk.models import (
    ZERO,
    DecisionRecord,
    KernelConfig,
    OrderStateSnapshot,
    ProposedOrderTransition,
    RiskKernelError,
    TwoKeyDisagreementError,
    verify_tla_invariants,
)
from sanjaya.risk.two_key import TwoKeyRiskKernel
from sanjaya.standing.standing_book import StandingBookSnapshot, StandingOrderBook


class PaperStateMachineError(RiskKernelError):
    """Transition rejected by TwoKeyRiskKernel or invalid A0/A1 operational precondition."""


_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class PaperOrderStateMachine:
    """Enforces formal/OrderStateMachine.tla transitions through ADR-034 TwoKeyRiskKernel."""

    def __init__(
        self,
        *,
        config: KernelConfig,
        initial_cash_inr: Decimal,
        as_of: datetime,
        kernel: TwoKeyRiskKernel | None = None,
        restricted_symbols: tuple[str, ...] = (),
        asm_gsm_or_t2t_blocked_symbols: tuple[str, ...] = (),
    ) -> None:
        self.config = KernelConfig.model_validate(config)
        if (
            not isinstance(initial_cash_inr, Decimal)
            or not initial_cash_inr.is_finite()
            or initial_cash_inr < ZERO
        ):
            raise PaperStateMachineError("initial_cash_inr must be non-negative Decimal")
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise PaperStateMachineError("as_of must be timezone-aware")

        self._as_of = as_of.astimezone(UTC)
        self._cash_inr = initial_cash_inr
        self._positions_inr: dict[str, Decimal] = {}
        self._session_active = False
        self._killed = False
        self._decisions: dict[str, DecisionRecord] = {}
        self._restricted = tuple(sorted({s.strip() for s in restricted_symbols if s.strip()}))
        self._asm_blocked = tuple(
            sorted({s.strip() for s in asm_gsm_or_t2t_blocked_symbols if s.strip()})
        )
        self._kernel = kernel or TwoKeyRiskKernel()
        self._standing = StandingOrderBook(
            max_standing_value_inr=self.config.max_standing_value_inr
        )
        self._delivered_channels: dict[str, str] = {}

    @property
    def cash_inr(self) -> Decimal:
        return self._cash_inr

    @property
    def positions_inr(self) -> Mapping[str, Decimal]:
        return MappingProxyType(dict(self._positions_inr))

    def snapshot(self) -> OrderStateSnapshot:
        """Return immutable snapshot ready for TwoKeyRiskKernel or sanjaya-doctor."""
        standing_active = {sym: entry.active for sym, entry in self._standing.entries.items()}
        standing_values = {sym: entry.value_inr for sym, entry in self._standing.entries.items()}
        frozen = {
            sym: entry.frozen_awaiting_review for sym, entry in self._standing.entries.items()
        }
        return OrderStateSnapshot(
            as_of=self._as_of,
            mode=self.config.mode,
            cash_inr=self._cash_inr,
            positions_inr=self._positions_inr,
            session_active=self._session_active,
            killed=self._killed,
            decisions=self._decisions,
            standing_active=standing_active,
            standing_values_inr=standing_values,
            frozen_symbols=frozen,
            restricted_symbols=self._restricted,
            asm_gsm_or_t2t_blocked_symbols=self._asm_blocked,
        )

    def standing_book_snapshot(self) -> StandingBookSnapshot:
        """Export serialisable StandingBookSnapshot for sanjaya-doctor verification."""
        return StandingBookSnapshot(
            as_of=self._as_of,
            mode=self.config.mode,
            max_standing_value_inr=self.config.max_standing_value_inr,
            cap_value_inr=self.config.cap_value_inr,
            positions_inr=self._positions_inr,
            entries=tuple(self._standing.entries.values()),
            killed=self._killed,
        )

    def _assert_kernel_and_invariants_after(self) -> None:
        inv = verify_tla_invariants(self.snapshot(), self.config)
        if not inv.all_passed:
            raise TwoKeyDisagreementError(
                f"post-transition TLA+ invariant violation: {inv.violated_invariants!r}"
            )

    def _check_kernel(self, proposal: ProposedOrderTransition) -> None:
        verdict = self._kernel.evaluate(self.snapshot(), self.config, proposal)
        if not verdict.permitted:
            raise PaperStateMachineError(
                f"transition {proposal.action!r} refused by TwoKeyRiskKernel: {verdict.reasons!r}"
            )

    def record_manual_session_login(self, *, at: datetime) -> None:
        """Record completed owner daily 2FA session (no automated login or secret handling)."""
        if at.tzinfo is None or at.utcoffset() is None:
            raise PaperStateMachineError("at must be timezone-aware")
        if self._session_active:
            raise PaperStateMachineError("broker session already active")
        at_utc = at.astimezone(UTC)
        if at_utc < self._as_of:
            raise PaperStateMachineError("session timestamp cannot precede current state as_of")
        self._as_of = at_utc
        self._session_active = True
        self._assert_kernel_and_invariants_after()

    def record_session_logout(self, *, at: datetime) -> None:
        """Record end-of-day logout while resting standing orders remain at broker."""
        if at.tzinfo is None or at.utcoffset() is None:
            raise PaperStateMachineError("at must be timezone-aware")
        if not self._session_active:
            raise PaperStateMachineError("no active broker session")
        at_utc = at.astimezone(UTC)
        if at_utc < self._as_of:
            raise PaperStateMachineError("session timestamp cannot precede current state as_of")
        self._as_of = at_utc
        self._session_active = False
        self._assert_kernel_and_invariants_after()

    def register_decision(self, decision: DecisionRecord) -> DecisionRecord:
        """Register an engine-originated decision in status='new' (undelivered)."""
        decision = DecisionRecord.model_validate(decision)
        if decision.decision_id in self._decisions:
            raise PaperStateMachineError(f"duplicate decision_id {decision.decision_id!r}")
        if decision.status != "new" or decision.delivered:
            raise PaperStateMachineError(
                "new registered decision must have status='new' and delivered=False"
            )
        self._decisions[decision.decision_id] = decision
        self._assert_kernel_and_invariants_after()
        return decision

    def announce(self, decision_id: str) -> DecisionRecord:
        self._check_kernel(ProposedOrderTransition(action="announce", decision_id=decision_id))
        updated = self._decisions[decision_id].model_copy(update={"status": "announced"})
        self._decisions[decision_id] = updated
        self._assert_kernel_and_invariants_after()
        return updated

    def deliver_notice(self, decision_id: str, *, channel: str) -> DecisionRecord:
        clean_chan = channel.strip()
        if not clean_chan:
            raise PaperStateMachineError("notice channel cannot be empty")
        self._check_kernel(ProposedOrderTransition(action="deliver", decision_id=decision_id))
        updated = self._decisions[decision_id].model_copy(update={"delivered": True})
        self._decisions[decision_id] = updated
        self._delivered_channels[decision_id] = clean_chan
        self._assert_kernel_and_invariants_after()
        return updated

    def elapse_veto_window(self, decision_id: str) -> DecisionRecord:
        self._check_kernel(ProposedOrderTransition(action="elapse", decision_id=decision_id))
        updated = self._decisions[decision_id].model_copy(update={"status": "cleared"})
        self._decisions[decision_id] = updated
        self._assert_kernel_and_invariants_after()
        return updated

    def veto(self, decision_id: str) -> DecisionRecord:
        self._check_kernel(ProposedOrderTransition(action="veto", decision_id=decision_id))
        updated = self._decisions[decision_id].model_copy(update={"status": "vetoed"})
        self._decisions[decision_id] = updated
        self._assert_kernel_and_invariants_after()
        return updated

    def execute(
        self,
        decision_id: str,
        *,
        within_2pct_of_price_band: bool = False,
        circuit_locked: bool = False,
        exceeds_10pct_daily_volume: bool = False,
    ) -> DecisionRecord:
        self._check_kernel(
            ProposedOrderTransition(
                action="execute",
                decision_id=decision_id,
                within_2pct_of_price_band=within_2pct_of_price_band,
                circuit_locked=circuit_locked,
                exceeds_10pct_daily_volume=exceeds_10pct_daily_volume,
            )
        )
        dec = self._decisions[decision_id]
        with localcontext(_CTX):
            self._cash_inr -= dec.value_inr
            self._positions_inr[dec.symbol] = (
                self._positions_inr.get(dec.symbol, ZERO) + dec.value_inr
            )
        updated = dec.model_copy(update={"status": "filled"})
        self._decisions[decision_id] = updated
        self._assert_kernel_and_invariants_after()
        return updated

    def execute_now(
        self,
        decision_id: str,
        *,
        within_2pct_of_price_band: bool = False,
        circuit_locked: bool = False,
        exceeds_10pct_daily_volume: bool = False,
    ) -> DecisionRecord:
        self._check_kernel(
            ProposedOrderTransition(
                action="execute_now",
                decision_id=decision_id,
                within_2pct_of_price_band=within_2pct_of_price_band,
                circuit_locked=circuit_locked,
                exceeds_10pct_daily_volume=exceeds_10pct_daily_volume,
            )
        )
        dec = self._decisions[decision_id]
        with localcontext(_CTX):
            self._cash_inr -= dec.value_inr
            self._positions_inr[dec.symbol] = (
                self._positions_inr.get(dec.symbol, ZERO) + dec.value_inr
            )
        updated = dec.model_copy(update={"status": "filled"})
        self._decisions[decision_id] = updated
        self._assert_kernel_and_invariants_after()
        return updated

    def place_standing(
        self,
        *,
        symbol: str,
        value_inr: Decimal,
        buy_below_price_inr: Decimal,
        placed_at: datetime,
    ) -> None:
        self._check_kernel(
            ProposedOrderTransition(
                action="place_standing",
                symbol=symbol,
                standing_value_inr=value_inr,
            )
        )
        self._standing.place_standing(
            symbol=symbol,
            value_inr=value_inr,
            buy_below_price_inr=buy_below_price_inr,
            placed_at=placed_at,
        )
        self._assert_kernel_and_invariants_after()

    def fill_standing(self, symbol: str) -> None:
        """Fill a resting standing order (allowed across logged-out session) and freeze symbol."""
        self._check_kernel(ProposedOrderTransition(action="fill_standing", symbol=symbol))
        entry = self._standing.mark_filled_and_freeze(symbol)
        with localcontext(_CTX):
            self._cash_inr -= entry.value_inr
            self._positions_inr[entry.symbol] = (
                self._positions_inr.get(entry.symbol, ZERO) + entry.value_inr
            )
        self._assert_kernel_and_invariants_after()

    def review_standing_fill(self, symbol: str, *, reason: str) -> None:
        self._check_kernel(ProposedOrderTransition(action="review_standing", symbol=symbol))
        self._standing.review_and_unfreeze(symbol, reason=reason)
        self._assert_kernel_and_invariants_after()

    def engage_kill_switch(self) -> None:
        """Cancel all pending announced/cleared decisions and resting standing orders atomically."""
        self._check_kernel(ProposedOrderTransition(action="kill"))
        self._killed = True
        self._standing.cancel_all_on_kill()
        for did, dec in list(self._decisions.items()):
            if dec.status in {"announced", "cleared"}:
                self._decisions[did] = dec.model_copy(update={"status": "cancelled"})
        self._assert_kernel_and_invariants_after()
