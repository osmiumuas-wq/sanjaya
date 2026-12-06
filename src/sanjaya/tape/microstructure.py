"""Engine E10: deterministic Tape and Microstructure Engine (Plan Chapter 6 / E10).

Seconds-to-minutes execution guidance only: measures spread, five-level depth microprice,
order-book imbalance, relative volume, VWAP drift, circuit-lock / 2%-band guards, and
unusual-activity-without-news alerts. Never produces entry signals or investment advice.
"""

from __future__ import annotations

from datetime import UTC
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

_DEC_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_ZERO = Decimal("0")
_TWO = Decimal("2")
_BPS_SCALE = Decimal("10000")
_BPS_Q = Decimal("0.01")
_RATIO_Q = Decimal("0.0001")
_BAND_WARN_THRESHOLD = Decimal("0.02")
_DAILY_VOL_CAP = Decimal("0.10")
_WIDE_SPREAD_BPS = Decimal("50")
_UNUSUAL_REL_VOL = Decimal("3.0")

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
SymbolRef = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=64,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]

ExecutionGuidance = Literal[
    "limit_normal",
    "split_tranches",
    "defer_auction",
    "block_circuit_or_band",
]


class TapeError(ValueError):
    """Raised when market microstructure inputs violate book ordering or band invariants."""


class DepthLevel(BaseModel):
    """Single level of bid or ask market depth."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    price_inr: PositiveDecimal
    quantity: StrictInt = Field(gt=0)


class TapeSnapshot(BaseModel):
    """Seconds-to-minutes microstructure snapshot for execution quality evaluation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: SymbolRef
    as_of: Clock
    last_price_inr: PositiveDecimal
    vwap_inr: PositiveDecimal
    lower_band_inr: PositiveDecimal
    upper_band_inr: PositiveDecimal
    bids: tuple[DepthLevel, ...] = ()
    asks: tuple[DepthLevel, ...] = ()
    cumulative_volume: StrictInt = Field(ge=0)
    expected_volume_to_time: PositiveDecimal
    expected_full_day_volume: StrictInt = Field(gt=0)
    proposed_order_quantity: StrictInt = Field(default=0, ge=0)
    auction_reference_price_inr: PositiveDecimal | None = None
    auction_imbalance_shares: StrictInt = 0
    has_verified_news_or_filing: StrictBool = False
    realised_intraday_vol_bps: NonNegativeDecimal = _ZERO

    @model_validator(mode="after")
    def _validate_book_and_bands(self) -> Self:
        if self.upper_band_inr <= self.lower_band_inr:
            raise TapeError("upper_band_inr must exceed lower_band_inr")
        for idx in range(len(self.bids) - 1):
            if self.bids[idx].price_inr < self.bids[idx + 1].price_inr:
                raise TapeError("bids must be ordered non-increasing by price_inr")
        for idx in range(len(self.asks) - 1):
            if self.asks[idx].price_inr > self.asks[idx + 1].price_inr:
                raise TapeError("asks must be ordered non-decreasing by price_inr")
        if self.bids and self.asks and self.bids[0].price_inr > self.asks[0].price_inr:
            raise TapeError("crossed order book: best bid exceeds best ask")
        return self


class TapeAnalysis(BaseModel):
    """Execution-only microstructure diagnostics for a single TapeSnapshot."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str
    as_of: Clock
    spread_bps: Decimal | None
    microprice_inr: Decimal | None
    order_book_imbalance: Decimal | None
    relative_volume: Decimal
    distance_from_vwap_bps: Decimal
    band_proximity_pct: Decimal
    within_2pct_of_price_band: bool
    circuit_locked: bool
    exceeds_10pct_daily_volume: bool
    unusual_activity_without_news: bool
    execution_guidance: ExecutionGuidance
    informs_execution_only: Literal[True] = True
    is_investment_advice: Literal[False] = False


def analyse_tape_snapshot(snapshot: TapeSnapshot) -> TapeAnalysis:
    """Compute spread, microprice, OBI, relative volume, bands, and execution guidance."""
    snapshot = TapeSnapshot.model_validate(snapshot)

    with localcontext(_DEC_CTX):
        if snapshot.bids and snapshot.asks:
            best_bid = snapshot.bids[0]
            best_ask = snapshot.asks[0]
            mid = (best_bid.price_inr + best_ask.price_inr) / _TWO
            spread = best_ask.price_inr - best_bid.price_inr
            spread_bps: Decimal | None = (spread / mid * _BPS_SCALE).quantize(_BPS_Q)
            top_qty = Decimal(best_bid.quantity + best_ask.quantity)
            microprice: Decimal | None = (
                (
                    best_bid.price_inr * Decimal(best_ask.quantity)
                    + best_ask.price_inr * Decimal(best_bid.quantity)
                )
                / top_qty
            ).quantize(_RATIO_Q)
            obi: Decimal | None = (
                Decimal(best_bid.quantity - best_ask.quantity) / top_qty
            ).quantize(_RATIO_Q)
        else:
            spread_bps = None
            microprice = None
            obi = None

        rel_volume = (
            Decimal(snapshot.cumulative_volume) / snapshot.expected_volume_to_time
        ).quantize(_RATIO_Q)
        vwap_drift_bps = (
            (snapshot.last_price_inr - snapshot.vwap_inr) / snapshot.vwap_inr * _BPS_SCALE
        ).quantize(_BPS_Q)

        circuit_locked = (
            len(snapshot.bids) == 0
            or len(snapshot.asks) == 0
            or snapshot.last_price_inr <= snapshot.lower_band_inr
            or snapshot.last_price_inr >= snapshot.upper_band_inr
        )

        if (
            snapshot.last_price_inr <= snapshot.lower_band_inr
            or snapshot.last_price_inr >= snapshot.upper_band_inr
        ):
            band_proximity = Decimal("0.0000")
        else:
            upper_dist = (snapshot.upper_band_inr - snapshot.last_price_inr) / (
                snapshot.upper_band_inr
            )
            lower_dist = (snapshot.last_price_inr - snapshot.lower_band_inr) / (
                snapshot.lower_band_inr
            )
            band_proximity = min(upper_dist, lower_dist).quantize(_RATIO_Q)

        within_2pct = band_proximity <= _BAND_WARN_THRESHOLD
        exceeds_10pct = (
            Decimal(snapshot.proposed_order_quantity) / Decimal(snapshot.expected_full_day_volume)
            > _DAILY_VOL_CAP
        )
        unusual_no_news = (
            rel_volume >= _UNUSUAL_REL_VOL and not snapshot.has_verified_news_or_filing
        )

        if circuit_locked or within_2pct:
            guidance: ExecutionGuidance = "block_circuit_or_band"
        elif exceeds_10pct:
            guidance = "split_tranches"
        elif (
            spread_bps is not None
            and spread_bps > _WIDE_SPREAD_BPS
            and snapshot.auction_reference_price_inr is not None
        ):
            guidance = "defer_auction"
        else:
            guidance = "limit_normal"

    return TapeAnalysis(
        symbol=snapshot.symbol,
        as_of=snapshot.as_of,
        spread_bps=spread_bps,
        microprice_inr=microprice,
        order_book_imbalance=obi,
        relative_volume=rel_volume,
        distance_from_vwap_bps=vwap_drift_bps,
        band_proximity_pct=band_proximity,
        within_2pct_of_price_band=within_2pct,
        circuit_locked=circuit_locked,
        exceeds_10pct_daily_volume=exceeds_10pct,
        unusual_activity_without_news=unusual_no_news,
        execution_guidance=guidance,
    )
