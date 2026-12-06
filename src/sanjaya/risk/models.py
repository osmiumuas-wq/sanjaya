"""Shared pure value models and invariants for SANJAYA's ADR-034 Two-Key Risk Kernel."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictBool,
    StringConstraints,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]

AutonomyMode = Literal["A0_shadow", "A1_paper"]
DecisionStatus = Literal["new", "announced", "cleared", "filled", "vetoed", "cancelled"]
KernelActionKind = Literal[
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
]

FrozenDecimalMap = Annotated[
    Mapping[Ref, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, FiniteDecimal]),
]
FrozenBoolMap = Annotated[
    Mapping[Ref, StrictBool],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, StrictBool]),
]

ZERO = Decimal("0")


class RiskKernelError(ValueError):
    """Invalid risk state, cap violation, or forbidden live/short/levered order path."""


class TwoKeyDisagreementError(RiskKernelError):
    """Key A and Key B disagreed or a TLA+ safety invariant failed; blocks execution."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class KernelConfig(_Record):
    """Signed mandate & risk caps governing A0/A1 paper execution."""

    mode: AutonomyMode = "A1_paper"
    cap_value_inr: NonNegativeDecimal
    max_standing_value_inr: NonNegativeDecimal


class DecisionRecord(_Record):
    """Single cash-equity decision tracking status, notice delivery, and Plan 16.2 gates."""

    decision_id: Ref
    symbol: Ref
    value_inr: PositiveDecimal
    status: DecisionStatus = "new"
    delivered: StrictBool = False
    thesis_card_present: StrictBool = True
    eligible_company: StrictBool = True
    within_buy_below_price: StrictBool = True


FrozenDecisionMap = Annotated[
    Mapping[Ref, DecisionRecord],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, DecisionRecord]),
]


class OrderStateSnapshot(_Record):
    """Serialisable snapshot of cash, positions, session, decisions, and standing book."""

    as_of: Clock
    mode: AutonomyMode = "A1_paper"
    cash_inr: FiniteDecimal
    positions_inr: FrozenDecimalMap = Field(default_factory=lambda: MappingProxyType({}))
    session_active: StrictBool = False
    killed: StrictBool = False
    decisions: FrozenDecisionMap = Field(default_factory=lambda: MappingProxyType({}))
    standing_active: FrozenBoolMap = Field(default_factory=lambda: MappingProxyType({}))
    standing_values_inr: FrozenDecimalMap = Field(default_factory=lambda: MappingProxyType({}))
    frozen_symbols: FrozenBoolMap = Field(default_factory=lambda: MappingProxyType({}))
    restricted_symbols: tuple[Ref, ...] = ()
    asm_gsm_or_t2t_blocked_symbols: tuple[Ref, ...] = ()


class ProposedOrderTransition(_Record):
    """Proposed action submitted to BOTH Risk Kernel keys before any state transition."""

    action: KernelActionKind
    decision_id: Ref | None = None
    symbol: Ref | None = None
    standing_value_inr: PositiveDecimal | None = None
    within_2pct_of_price_band: StrictBool = False
    circuit_locked: StrictBool = False
    exceeds_10pct_daily_volume: StrictBool = False
    idempotency_key: Ref | None = None


@dataclass(frozen=True)
class KernelVerdict:
    """Single-key verdict listing permitted decision and exact refusal reasons."""

    key_name: str
    permitted: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class InvariantCheckReport:
    """Verification result across all six TLA+ safety invariants in OrderStateMachine.tla."""

    all_passed: bool
    violated_invariants: tuple[str, ...]


def verify_tla_invariants(
    state: OrderStateSnapshot,
    config: KernelConfig,
) -> InvariantCheckReport:
    """Evaluate every formal safety invariant from OrderStateMachine.tla at runtime."""
    state = OrderStateSnapshot.model_validate(state)
    config = KernelConfig.model_validate(config)
    violations: list[str] = []

    if state.cash_inr < ZERO:
        violations.append("NoLeverage:negative_cash")

    for sym, pos_val in sorted(state.positions_inr.items()):
        if pos_val < ZERO:
            violations.append(f"NoShortPosition:{sym}")
        if pos_val > config.cap_value_inr:
            violations.append(f"NoPositionAboveCap:{sym}")

    for dec_id, dec in sorted(state.decisions.items()):
        if dec.status == "filled" and not dec.delivered:
            violations.append(f"NoOrderWithoutNotice:{dec_id}")

    if state.killed:
        for sym, is_rest in sorted(state.standing_active.items()):
            if is_rest:
                violations.append(f"NoExecutableAfterKill:standing_active:{sym}")
        for dec_id, dec in sorted(state.decisions.items()):
            if dec.status in {"announced", "cleared"}:
                violations.append(f"NoExecutableAfterKill:pending_decision:{dec_id}")

    for sym, is_rest in sorted(state.standing_active.items()):
        if is_rest:
            val = state.standing_values_inr.get(sym, ZERO)
            if val <= ZERO:
                violations.append(f"StandingValueInvalid:{sym}")
            elif val > config.max_standing_value_inr:
                violations.append(f"StandingCap:{sym}")
            if state.frozen_symbols.get(sym, False):
                violations.append(f"FrozenAndActiveConflict:{sym}")

    return InvariantCheckReport(
        all_passed=(len(violations) == 0),
        violated_invariants=tuple(violations),
    )
