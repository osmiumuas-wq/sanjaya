"""Standalone A0/A1 standing-order book and snapshot verifier matching OrderStateMachine.tla."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated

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
FrozenDecimalMap = Annotated[
    Mapping[Ref, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, FiniteDecimal]),
]

ZERO = Decimal("0")


class StandingBookError(ValueError):
    """Illegal standing-order placement, fill-time cap failure, or frozen-symbol mutation."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class StandingOrderEntry(_Record):
    """Single resting buy-below GTT standing order per symbol."""

    symbol: Ref
    value_inr: PositiveDecimal
    buy_below_price_inr: PositiveDecimal
    placed_at: Clock
    active: StrictBool = True
    frozen_awaiting_review: StrictBool = False
    last_review_reason: Ref | None = None


class StandingBookSnapshot(_Record):
    """Serialisable standing-order book snapshot inspected by sanjaya-doctor."""

    as_of: Clock
    mode: str = "A1_paper"
    max_standing_value_inr: NonNegativeDecimal
    cap_value_inr: NonNegativeDecimal
    positions_inr: FrozenDecimalMap = Field(default_factory=lambda: MappingProxyType({}))
    entries: tuple[StandingOrderEntry, ...] = ()
    killed: StrictBool = False


@dataclass(frozen=True)
class StandingBookVerification:
    """Result of checking standing-order book invariants (caps, kills, frozen, no shorts)."""

    all_passed: bool
    active_count: int
    frozen_count: int
    violations: tuple[str, ...]


def verify_standing_book_snapshot(snapshot: StandingBookSnapshot) -> StandingBookVerification:
    """Verify standing-order caps, post-kill empty book, and non-short position limits."""
    snapshot = StandingBookSnapshot.model_validate(snapshot)
    violations: list[str] = []

    if snapshot.mode not in {"A0_shadow", "A1_paper"}:
        violations.append(f"unsupported_mode:{snapshot.mode}")

    seen_syms: set[str] = set()
    active_cnt = 0
    frozen_cnt = 0
    for sym, pos in sorted(snapshot.positions_inr.items()):
        if pos < ZERO:
            violations.append(f"NoShortPosition:{sym}")
        if pos > snapshot.cap_value_inr:
            violations.append(f"NoPositionAboveCap:{sym}")

    for entry in snapshot.entries:
        if entry.symbol in seen_syms:
            violations.append(f"duplicate_symbol:{entry.symbol}")
        seen_syms.add(entry.symbol)
        if entry.active:
            active_cnt += 1
            if snapshot.killed:
                violations.append(f"NoExecutableAfterKill:standing_active:{entry.symbol}")
            if entry.frozen_awaiting_review:
                violations.append(f"frozen_and_active_conflict:{entry.symbol}")
            if entry.value_inr > snapshot.max_standing_value_inr:
                violations.append(f"StandingCap:{entry.symbol}")
        if entry.frozen_awaiting_review:
            frozen_cnt += 1

    return StandingBookVerification(
        all_passed=(len(violations) == 0),
        active_count=active_cnt,
        frozen_count=frozen_cnt,
        violations=tuple(violations),
    )


class StandingOrderBook:
    """In-memory manager for resting A0/A1 buy-below standing orders."""

    def __init__(self, *, max_standing_value_inr: Decimal) -> None:
        if (
            not isinstance(max_standing_value_inr, Decimal)
            or not max_standing_value_inr.is_finite()
            or max_standing_value_inr < ZERO
        ):
            raise StandingBookError("max_standing_value_inr must be finite non-negative Decimal")
        self._max_standing_value_inr = max_standing_value_inr
        self._entries: dict[str, StandingOrderEntry] = {}

    @property
    def max_standing_value_inr(self) -> Decimal:
        return self._max_standing_value_inr

    @property
    def entries(self) -> Mapping[str, StandingOrderEntry]:
        return MappingProxyType(dict(self._entries))

    def place_standing(
        self,
        *,
        symbol: str,
        value_inr: Decimal,
        buy_below_price_inr: Decimal,
        placed_at: datetime,
    ) -> StandingOrderEntry:
        """Rest one new standing order if not already active or frozen for review."""
        if not isinstance(value_inr, Decimal) or not isinstance(buy_below_price_inr, Decimal):
            raise StandingBookError("value_inr and buy_below_price_inr must be Decimal")
        clean_sym = symbol.strip()
        existing = self._entries.get(clean_sym)
        if existing is not None:
            if existing.active:
                raise StandingBookError(f"standing order already active for {clean_sym!r}")
            if existing.frozen_awaiting_review:
                raise StandingBookError(
                    f"company {clean_sym!r} is frozen awaiting post-fill review"
                )
        if value_inr > self.max_standing_value_inr:
            raise StandingBookError(
                f"standing value {value_inr} exceeds max_standing_value_inr "
                f"{self.max_standing_value_inr}"
            )
        entry = StandingOrderEntry(
            symbol=clean_sym,
            value_inr=value_inr,
            buy_below_price_inr=buy_below_price_inr,
            placed_at=placed_at,
            active=True,
            frozen_awaiting_review=False,
        )
        self._entries[clean_sym] = entry
        return entry

    def mark_filled_and_freeze(self, symbol: str) -> StandingOrderEntry:
        """Mark resting standing order filled (even outside session) and freeze symbol."""
        clean_sym = symbol.strip()
        entry = self._entries.get(clean_sym)
        if entry is None or not entry.active:
            raise StandingBookError(f"no active standing order for {clean_sym!r}")
        updated = entry.model_copy(update={"active": False, "frozen_awaiting_review": True})
        self._entries[clean_sym] = updated
        return updated

    def review_and_unfreeze(self, symbol: str, *, reason: str) -> StandingOrderEntry:
        """Clear frozen-after-fill status once human/thesis review finishes."""
        clean_sym = symbol.strip()
        clean_reason = reason.strip()
        if not clean_reason:
            raise StandingBookError("unfreeze review requires non-empty reason")
        entry = self._entries.get(clean_sym)
        if entry is None or not entry.frozen_awaiting_review:
            raise StandingBookError(f"symbol {clean_sym!r} is not frozen for review")
        updated = entry.model_copy(
            update={"frozen_awaiting_review": False, "last_review_reason": clean_reason}
        )
        self._entries[clean_sym] = updated
        return updated

    def cancel_all_on_kill(self) -> tuple[str, ...]:
        """Cancel every resting standing order atomically on kill-switch engagement."""
        cancelled: list[str] = []
        for sym, entry in sorted(self._entries.items()):
            if entry.active:
                self._entries[sym] = entry.model_copy(update={"active": False})
                cancelled.append(sym)
        return tuple(cancelled)
