"""Deterministic Buffett Owner-Value Card (Engine E12, Plan Chapter 17 / ADR-046)."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sanjaya.engines.accounting import OwnerEarningsEstimate
from sanjaya.engines.scenario_intangibles import ScenarioSeparationReport

_DEC_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
_CRORE = Decimal("10000000")
_PAISA = Decimal("0.01")
_RATIO_Q = Decimal("0.0001")
_INAPPLICABLE_SECTORS = frozenset({"bank", "nbfc", "insurer"})

ValueCardStatus = Literal["computed", "insufficient_evidence", "inapplicable"]


class ValueCardError(ValueError):
    """Raised when ValueCard inputs violate domain or ADR-046 invariants."""


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_PAISA, context=_DEC_CTX)


def _q4(value: Decimal) -> Decimal:
    return value.quantize(_RATIO_Q, context=_DEC_CTX)


def _require_finite(name: str, value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueCardError(f"{name} must be finite Decimal, got {value!r}")
    return value


def _require_positive(name: str, value: Decimal) -> Decimal:
    _require_finite(name, value)
    if value <= _ZERO:
        raise ValueCardError(f"{name} must be > 0, got {value!r}")
    return value


class ValueCardInput(BaseModel):
    """Inputs for computing a deterministic, non-advisory ValueCard."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str = Field(min_length=1, max_length=64)
    as_of: date
    sector: str = Field(default="industrial", min_length=1, max_length=32)
    diluted_shares: Decimal
    current_price_inr: Decimal
    multiple_low: Decimal
    multiple_high: Decimal
    required_margin_of_safety: Decimal
    owner_earnings_low_inr: Decimal | None = None
    owner_earnings_high_inr: Decimal | None = None
    adr046_reported_value_inr: Decimal | None = None
    adr046_adjusted_value_inr: Decimal | None = None
    evidence_note: str = Field(default="", max_length=512)

    @model_validator(mode="after")
    def _validate_inputs(self) -> ValueCardInput:
        object.__setattr__(self, "symbol", self.symbol.strip())
        object.__setattr__(self, "sector", self.sector.strip().lower())
        if not self.symbol:
            raise ValueCardError("symbol must not be blank")
        if not self.sector:
            raise ValueCardError("sector must not be blank")

        _require_positive("diluted_shares", self.diluted_shares)
        _require_positive("current_price_inr", self.current_price_inr)
        _require_positive("multiple_low", self.multiple_low)
        _require_positive("multiple_high", self.multiple_high)
        if self.multiple_low > self.multiple_high:
            raise ValueCardError("multiple_low cannot exceed multiple_high")

        _require_finite("required_margin_of_safety", self.required_margin_of_safety)
        if self.required_margin_of_safety < _ZERO or self.required_margin_of_safety >= _ONE:
            raise ValueCardError("required_margin_of_safety must lie in [0, 1)")

        _require_finite("owner_earnings_low_inr", self.owner_earnings_low_inr)
        _require_finite("owner_earnings_high_inr", self.owner_earnings_high_inr)
        if (
            self.owner_earnings_low_inr is not None
            and self.owner_earnings_high_inr is not None
            and self.owner_earnings_low_inr > self.owner_earnings_high_inr
        ):
            raise ValueCardError("owner_earnings_low_inr cannot exceed owner_earnings_high_inr")

        _require_finite("adr046_reported_value_inr", self.adr046_reported_value_inr)
        _require_finite("adr046_adjusted_value_inr", self.adr046_adjusted_value_inr)
        if self.adr046_reported_value_inr is not None and self.adr046_reported_value_inr < _ZERO:
            raise ValueCardError("adr046_reported_value_inr must be >= 0")
        if self.adr046_adjusted_value_inr is not None and self.adr046_adjusted_value_inr < _ZERO:
            raise ValueCardError("adr046_adjusted_value_inr must be >= 0")
        return self


class ValueCard(BaseModel):
    """Analytical intrinsic-value card composing owner-earnings bounds and ADR-046."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str
    as_of: date
    sector: str
    status: ValueCardStatus
    owner_earnings_low_inr: Decimal | None
    owner_earnings_high_inr: Decimal | None
    adr046_reported_value_inr: Decimal | None
    adr046_adjusted_value_inr: Decimal | None
    adr046_conservative_cap_inr: Decimal | None
    intrinsic_value_low_per_share_inr: Decimal | None
    intrinsic_value_mid_per_share_inr: Decimal | None
    intrinsic_value_high_per_share_inr: Decimal | None
    buy_below_price_inr: Decimal | None
    current_price_inr: Decimal
    implied_margin_of_safety: Decimal | None
    price_at_or_below_buy_below: bool
    valuation_raised_by_intangible_adjustment: Literal[False] = False
    is_investment_advice: Literal[False] = False
    detail: str = ""

    @model_validator(mode="after")
    def _validate_invariants(self) -> ValueCard:
        if self.is_investment_advice is not False:
            raise ValueCardError("ValueCard must never be marked as investment advice")
        if self.valuation_raised_by_intangible_adjustment is not False:
            raise ValueCardError("ADR-046 forbids lifting valuation via intangible adjustment")

        if self.status != "computed":
            non_null_outputs = (
                self.intrinsic_value_low_per_share_inr,
                self.intrinsic_value_mid_per_share_inr,
                self.intrinsic_value_high_per_share_inr,
                self.buy_below_price_inr,
                self.implied_margin_of_safety,
            )
            if any(field is not None for field in non_null_outputs):
                raise ValueCardError("non-computed ValueCard must clear per-share valuation fields")
            if self.price_at_or_below_buy_below:
                raise ValueCardError(
                    "non-computed ValueCard cannot flag price_at_or_below_buy_below"
                )
            return self

        if (
            self.intrinsic_value_low_per_share_inr is None
            or self.intrinsic_value_mid_per_share_inr is None
            or self.intrinsic_value_high_per_share_inr is None
            or self.buy_below_price_inr is None
            or self.adr046_conservative_cap_inr is None
        ):
            raise ValueCardError("computed ValueCard requires full intrinsic and buy-below bounds")

        if not (
            self.intrinsic_value_low_per_share_inr
            <= self.intrinsic_value_mid_per_share_inr
            <= self.intrinsic_value_high_per_share_inr
        ):
            raise ValueCardError("intrinsic value range must satisfy low <= mid <= high")

        if (
            self.adr046_reported_value_inr is not None
            and self.adr046_conservative_cap_inr > self.adr046_reported_value_inr
        ):
            raise ValueCardError(
                "ADR-046 violation: conservative cap exceeds reported statutory basis"
            )
        if (
            self.adr046_adjusted_value_inr is not None
            and self.adr046_conservative_cap_inr > self.adr046_adjusted_value_inr
        ):
            raise ValueCardError(
                "ADR-046 violation: conservative cap exceeds adjusted analytical basis"
            )
        return self


def _resolve_owner_earnings(
    inputs: ValueCardInput,
    owner_earnings: OwnerEarningsEstimate | None,
) -> tuple[Decimal | None, Decimal | None, str | None]:
    if owner_earnings is None:
        return inputs.owner_earnings_low_inr, inputs.owner_earnings_high_inr, None

    if owner_earnings.scope.issuer_id != inputs.symbol:
        raise ValueCardError(
            f"entity mismatch: ValueCardInput={inputs.symbol!r}, "
            f"owner_earnings={owner_earnings.scope.issuer_id!r}"
        )
    if owner_earnings.scope.sector != inputs.sector:
        raise ValueCardError(
            f"sector mismatch: ValueCardInput={inputs.sector!r}, "
            f"owner_earnings={owner_earnings.scope.sector!r}"
        )
    if inputs.owner_earnings_low_inr is not None or inputs.owner_earnings_high_inr is not None:
        raise ValueCardError(
            "pass owner_earnings_low/high_inr on inputs OR owner_earnings estimate, not both"
        )
    if owner_earnings.status == "inapplicable":
        return None, None, owner_earnings.detail or "inapplicable sector for owner earnings"
    if owner_earnings.status == "insufficient_evidence":
        return None, None, owner_earnings.detail or "missing maintenance capex evidence"
    return owner_earnings.owner_earnings_low, owner_earnings.owner_earnings_high, None


def _resolve_adr046_values(
    inputs: ValueCardInput,
    scenario_report: ScenarioSeparationReport | None,
    scenario_unit_inr: Decimal,
) -> tuple[Decimal | None, Decimal | None]:
    if scenario_report is None:
        return inputs.adr046_reported_value_inr, inputs.adr046_adjusted_value_inr

    if scenario_report.entity_id != inputs.symbol:
        raise ValueCardError(
            f"entity mismatch: ValueCardInput={inputs.symbol!r}, "
            f"scenario_report={scenario_report.entity_id!r}"
        )

    if inputs.adr046_reported_value_inr is not None or inputs.adr046_adjusted_value_inr is not None:
        raise ValueCardError("pass adr046_*_value_inr on inputs OR scenario_report, not both")
    with localcontext(_DEC_CTX):
        reported_cr = scenario_report.exclusive_scenarios.statutory_reported_going_concern_inr_cr
        adjusted_cr = scenario_report.exclusive_scenarios.analytical_adjusted_going_concern_inr_cr
        reported_inr = reported_cr * scenario_unit_inr
        adjusted_inr = adjusted_cr * scenario_unit_inr if adjusted_cr is not None else None
    return reported_inr, adjusted_inr


def build_value_card(
    inputs: ValueCardInput,
    *,
    owner_earnings: OwnerEarningsEstimate | None = None,
    scenario_report: ScenarioSeparationReport | None = None,
    scenario_unit_inr: Decimal = _CRORE,
) -> ValueCard:
    """Build an immutable ValueCard strictly bounded by owner earnings and ADR-046."""
    inputs = ValueCardInput.model_validate(inputs)
    _require_positive("scenario_unit_inr", scenario_unit_inr)

    oe_low, oe_high, oe_reason = _resolve_owner_earnings(inputs, owner_earnings)
    reported_val, adjusted_val = _resolve_adr046_values(inputs, scenario_report, scenario_unit_inr)
    conservative_cap = (
        min(reported_val, adjusted_val)
        if reported_val is not None and adjusted_val is not None
        else reported_val
    )

    if inputs.sector in _INAPPLICABLE_SECTORS or (
        owner_earnings is not None and owner_earnings.status == "inapplicable"
    ):
        return ValueCard(
            symbol=inputs.symbol,
            as_of=inputs.as_of,
            sector=inputs.sector,
            status="inapplicable",
            owner_earnings_low_inr=oe_low,
            owner_earnings_high_inr=oe_high,
            adr046_reported_value_inr=reported_val,
            adr046_adjusted_value_inr=adjusted_val,
            adr046_conservative_cap_inr=conservative_cap,
            intrinsic_value_low_per_share_inr=None,
            intrinsic_value_mid_per_share_inr=None,
            intrinsic_value_high_per_share_inr=None,
            buy_below_price_inr=None,
            current_price_inr=inputs.current_price_inr,
            implied_margin_of_safety=None,
            price_at_or_below_buy_below=False,
            detail=(
                oe_reason
                or f"industrial owner-earnings multiples are inapplicable to sector {inputs.sector}"
            ),
        )

    if oe_low is None or oe_high is None or conservative_cap is None:
        return ValueCard(
            symbol=inputs.symbol,
            as_of=inputs.as_of,
            sector=inputs.sector,
            status="insufficient_evidence",
            owner_earnings_low_inr=oe_low,
            owner_earnings_high_inr=oe_high,
            adr046_reported_value_inr=reported_val,
            adr046_adjusted_value_inr=adjusted_val,
            adr046_conservative_cap_inr=conservative_cap,
            intrinsic_value_low_per_share_inr=None,
            intrinsic_value_mid_per_share_inr=None,
            intrinsic_value_high_per_share_inr=None,
            buy_below_price_inr=None,
            current_price_inr=inputs.current_price_inr,
            implied_margin_of_safety=None,
            price_at_or_below_buy_below=False,
            detail=(
                oe_reason
                or "insufficient evidence: requires owner-earnings bounds and "
                "ADR-046 reported basis"
            ),
        )

    with localcontext(_DEC_CTX):
        candidates = (
            oe_low * inputs.multiple_low,
            oe_low * inputs.multiple_high,
            oe_high * inputs.multiple_low,
            oe_high * inputs.multiple_high,
        )
        raw_low = min(candidates)
        raw_high = max(candidates)
        # ADR-046: neither upward intangible adjustment nor an aggressive multiple
        # may lift the conservative intrinsic range above min(reported, adjusted).
        capped_low = min(raw_low, conservative_cap)
        capped_high = min(raw_high, conservative_cap)

        per_share_low = _q2(capped_low / inputs.diluted_shares)
        per_share_high = _q2(capped_high / inputs.diluted_shares)
        per_share_mid = _q2((per_share_low + per_share_high) / _TWO)

        if per_share_low <= _ZERO:
            buy_below = _ZERO.quantize(_PAISA)
            below_flag = False
        else:
            buy_below = _q2(per_share_low * (_ONE - inputs.required_margin_of_safety))
            below_flag = inputs.current_price_inr <= buy_below

        implied_mos = (
            _q4((per_share_mid - inputs.current_price_inr) / per_share_mid)
            if per_share_mid > _ZERO
            else None
        )

    return ValueCard(
        symbol=inputs.symbol,
        as_of=inputs.as_of,
        sector=inputs.sector,
        status="computed",
        owner_earnings_low_inr=oe_low,
        owner_earnings_high_inr=oe_high,
        adr046_reported_value_inr=reported_val,
        adr046_adjusted_value_inr=adjusted_val,
        adr046_conservative_cap_inr=conservative_cap,
        intrinsic_value_low_per_share_inr=per_share_low,
        intrinsic_value_mid_per_share_inr=per_share_mid,
        intrinsic_value_high_per_share_inr=per_share_high,
        buy_below_price_inr=buy_below,
        current_price_inr=inputs.current_price_inr,
        implied_margin_of_safety=implied_mos,
        price_at_or_below_buy_below=below_flag,
        detail=inputs.evidence_note or "analytical valuation card (non-advisory)",
    )
