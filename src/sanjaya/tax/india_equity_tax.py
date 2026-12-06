"""Versioned Indian cash-equity FIFO tax engine and demerger cost-basis split (16.4)."""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class IndiaEquityTaxError(ValueError):
    """Insufficient share lot, invalid demerger ratio, or negative charge input."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class IndiaEquityTaxPolicy(_Record):
    """Dated Indian listed equity capital-gains rules (Budget 2026 / Income-tax Act, 2025)."""

    policy_version: Ref
    effective_from: date
    stcg_rate: UnitDecimal = Decimal("0.20")
    ltcg_rate: UnitDecimal = Decimal("0.125")
    ltcg_annual_exemption_inr: NonNegativeDecimal = Decimal("125000")
    long_term_min_months_strictly_over: StrictInt = Field(default=12, ge=1)
    buyback_capital_gains_treatment: StrictBool = True
    source_ref: Ref


class EquityTaxLot(_Record):
    """Single cash-equity purchase or demerger-derived tax lot."""

    lot_id: Ref
    symbol: Ref
    acquired_on: date
    quantity: StrictInt = Field(ge=1)
    total_cost_basis_inr: NonNegativeDecimal


def indian_financial_year(on: date) -> str:
    """Return Indian FY label (April 1 through March 31)."""
    start_year = on.year if on.month >= 4 else on.year - 1
    end_short = (start_year + 1) % 100
    return f"FY{start_year}-{end_short:02d}"


def is_long_term_holding(acquired_on: date, sold_on: date, *, months: int = 12) -> bool:
    """Return True strictly when holding period exceeds ``months`` calendar months."""
    if sold_on < acquired_on:
        raise IndiaEquityTaxError("sold_on cannot precede acquired_on")
    total_months = (acquired_on.month - 1) + months
    anniv_year = acquired_on.year + (total_months // 12)
    anniv_month = (total_months % 12) + 1
    max_day = calendar.monthrange(anniv_year, anniv_month)[1]
    anniv_day = min(acquired_on.day, max_day)
    anniversary = date(anniv_year, anniv_month, anniv_day)
    return sold_on > anniversary


@dataclass(frozen=True)
class LotSaleBreakdown:
    """One consumed FIFO slice inside a pre-sale preview or committed disposal."""

    lot_id: str
    acquired_on: date
    quantity_sold: int
    holding_kind: Literal["STCG", "LTCG"]
    cost_basis_inr: Decimal
    proceeds_inr: Decimal
    gain_or_loss_inr: Decimal


@dataclass(frozen=True)
class PreSaleTaxPreview:
    """Estimated capital-gains tax computed prior to opening the veto window."""

    symbol: str
    financial_year: str
    policy_version: str
    quantity_to_sell: int
    sale_price_inr: Decimal
    stcg_gain_or_loss_inr: Decimal
    ltcg_gain_or_loss_inr: Decimal
    ltcg_exemption_used_inr: Decimal
    remaining_fy_ltcg_exemption_after_inr: Decimal
    taxable_ltcg_inr: Decimal
    estimated_stcg_tax_inr: Decimal
    estimated_ltcg_tax_inr: Decimal
    estimated_total_tax_inr: Decimal
    thesis_broken: bool
    tax_blocks_broken_thesis_exit: bool
    lot_breakdowns: tuple[LotSaleBreakdown, ...]


@dataclass(frozen=True)
class LtcgExemptionHarvestVerdict:
    """Evaluates whether year-end LTCG exemption harvest saves more tax than charges."""

    financial_year: str
    remaining_fy_exemption_inr: Decimal
    eligible_unrealised_ltcg_inr: Decimal
    harvestable_gain_inr: Decimal
    future_tax_saved_inr: Decimal
    round_trip_charges_inr: Decimal
    net_benefit_inr: Decimal
    worth_harvesting: bool


@dataclass(frozen=True)
class DemergerCostSplitResult:
    """Result of splitting an existing equity tax lot across parent and demerged entities."""

    parent_lot: EquityTaxLot
    demerged_lot: EquityTaxLot
    preserved_original_acquired_on: date
    total_original_cost_basis_inr: Decimal
    total_split_cost_basis_inr: Decimal


def apply_demerger_cost_split(
    original_lot: EquityTaxLot,
    *,
    parent_cost_ratio: Decimal,
    demerged_cost_ratio: Decimal,
    demerged_symbol: str,
    demerged_quantity: int,
    parent_lot_id: str,
    demerged_lot_id: str,
) -> DemergerCostSplitResult:
    """Split cost basis by statutory notice ratio while preserving original acquisition date."""
    original_lot = EquityTaxLot.model_validate(original_lot)
    if (
        not isinstance(parent_cost_ratio, Decimal)
        or not isinstance(demerged_cost_ratio, Decimal)
        or not parent_cost_ratio.is_finite()
        or not demerged_cost_ratio.is_finite()
        or parent_cost_ratio <= ZERO
        or demerged_cost_ratio <= ZERO
    ):
        raise IndiaEquityTaxError("cost-split ratios must be strictly positive finite Decimals")
    with localcontext(_CTX):
        if abs((parent_cost_ratio + demerged_cost_ratio) - ONE) > Decimal("1e-9"):
            raise IndiaEquityTaxError("parent_cost_ratio + demerged_cost_ratio must sum to 1")
        parent_cost = (original_lot.total_cost_basis_inr * parent_cost_ratio).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_EVEN
        )
        demerged_cost = original_lot.total_cost_basis_inr - parent_cost
        total_split = parent_cost + demerged_cost

    parent_new = EquityTaxLot(
        lot_id=parent_lot_id.strip(),
        symbol=original_lot.symbol,
        acquired_on=original_lot.acquired_on,
        quantity=original_lot.quantity,
        total_cost_basis_inr=parent_cost,
    )
    demerged_new = EquityTaxLot(
        lot_id=demerged_lot_id.strip(),
        symbol=demerged_symbol.strip(),
        acquired_on=original_lot.acquired_on,
        quantity=demerged_quantity,
        total_cost_basis_inr=demerged_cost,
    )
    return DemergerCostSplitResult(
        parent_lot=parent_new,
        demerged_lot=demerged_new,
        preserved_original_acquired_on=original_lot.acquired_on,
        total_original_cost_basis_inr=original_lot.total_cost_basis_inr,
        total_split_cost_basis_inr=total_split,
    )


class IndiaEquityTaxLedger:
    """FIFO cash-equity tax ledger supporting pre-sale previews, sales, and LTCG harvesting."""

    def __init__(self, policy: IndiaEquityTaxPolicy) -> None:
        self.policy = IndiaEquityTaxPolicy.model_validate(policy)
        self._lots_by_symbol: dict[str, list[EquityTaxLot]] = {}
        self._exemption_used_by_fy: dict[str, Decimal] = {}

    def lots_for(self, symbol: str) -> tuple[EquityTaxLot, ...]:
        return tuple(self._lots_by_symbol.get(symbol.strip(), ()))

    def remaining_exemption_for_fy(self, fy: str) -> Decimal:
        clean_fy = fy.strip()
        if not clean_fy:
            raise IndiaEquityTaxError("fy must not be empty")
        with localcontext(_CTX):
            used = self._exemption_used_by_fy.get(clean_fy, ZERO)
            return max(ZERO, self.policy.ltcg_annual_exemption_inr - used)

    def add_lot(self, lot: EquityTaxLot) -> None:
        lot = EquityTaxLot.model_validate(lot)
        if lot.acquired_on < self.policy.effective_from:
            raise IndiaEquityTaxError(
                f"lot acquired_on {lot.acquired_on} precedes policy effective_from "
                f"{self.policy.effective_from}"
            )
        lots = self._lots_by_symbol.setdefault(lot.symbol, [])
        if any(existing.lot_id == lot.lot_id for existing in lots):
            raise IndiaEquityTaxError(f"duplicate lot_id {lot.lot_id!r}")
        lots.append(lot)
        lots.sort(key=lambda item: (item.acquired_on, item.lot_id))

    def _evaluate_fifo(
        self,
        *,
        symbol: str,
        quantity: int,
        sale_price_inr: Decimal,
        sold_on: date,
        thesis_broken: bool,
    ) -> tuple[PreSaleTaxPreview, list[EquityTaxLot], Decimal]:
        clean_sym = symbol.strip()
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise IndiaEquityTaxError("quantity must be positive integer")
        if (
            not isinstance(sale_price_inr, Decimal)
            or not sale_price_inr.is_finite()
            or (sale_price_inr <= ZERO)
        ):
            raise IndiaEquityTaxError("sale_price_inr must be strictly positive Decimal")
        if sold_on < self.policy.effective_from:
            raise IndiaEquityTaxError(
                f"sold_on {sold_on} precedes policy effective_from {self.policy.effective_from}"
            )

        lots = self._lots_by_symbol.get(clean_sym, [])
        held = sum(lot.quantity for lot in lots)
        if quantity > held:
            raise IndiaEquityTaxError(f"cannot sell {quantity} {clean_sym}: held {held}")

        fy = indian_financial_year(sold_on)
        rem_to_sell = quantity
        new_lots: list[EquityTaxLot] = []
        slices: list[LotSaleBreakdown] = []
        stcg_net = ZERO
        ltcg_net = ZERO

        with localcontext(_CTX):
            for lot in lots:
                if rem_to_sell == 0:
                    new_lots.append(lot)
                    continue
                take = min(rem_to_sell, lot.quantity)
                rem_to_sell -= take
                if take == lot.quantity:
                    cost_part = lot.total_cost_basis_inr
                else:
                    cost_part = (
                        lot.total_cost_basis_inr * Decimal(take) / Decimal(lot.quantity)
                    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
                    rem_cost = lot.total_cost_basis_inr - cost_part
                    new_lots.append(
                        EquityTaxLot(
                            lot_id=lot.lot_id,
                            symbol=lot.symbol,
                            acquired_on=lot.acquired_on,
                            quantity=lot.quantity - take,
                            total_cost_basis_inr=rem_cost,
                        )
                    )
                proceeds_part = Decimal(take) * sale_price_inr
                gain = proceeds_part - cost_part
                kind: Literal["STCG", "LTCG"] = (
                    "LTCG"
                    if is_long_term_holding(
                        lot.acquired_on,
                        sold_on,
                        months=self.policy.long_term_min_months_strictly_over,
                    )
                    else "STCG"
                )
                if kind == "STCG":
                    stcg_net += gain
                else:
                    ltcg_net += gain
                slices.append(
                    LotSaleBreakdown(
                        lot_id=lot.lot_id,
                        acquired_on=lot.acquired_on,
                        quantity_sold=take,
                        holding_kind=kind,
                        cost_basis_inr=cost_part,
                        proceeds_inr=proceeds_part,
                        gain_or_loss_inr=gain,
                    )
                )

            rem_exempt = self.remaining_exemption_for_fy(fy)
            exempt_used = min(max(ZERO, ltcg_net), rem_exempt)
            taxable_ltcg = max(ZERO, ltcg_net - exempt_used)
            est_stcg_tax = (max(ZERO, stcg_net) * self.policy.stcg_rate).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_EVEN
            )
            est_ltcg_tax = (taxable_ltcg * self.policy.ltcg_rate).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_EVEN
            )
            est_total_tax = est_stcg_tax + est_ltcg_tax

        preview = PreSaleTaxPreview(
            symbol=clean_sym,
            financial_year=fy,
            policy_version=self.policy.policy_version,
            quantity_to_sell=quantity,
            sale_price_inr=sale_price_inr,
            stcg_gain_or_loss_inr=stcg_net,
            ltcg_gain_or_loss_inr=ltcg_net,
            ltcg_exemption_used_inr=exempt_used,
            remaining_fy_ltcg_exemption_after_inr=rem_exempt - exempt_used,
            taxable_ltcg_inr=taxable_ltcg,
            estimated_stcg_tax_inr=est_stcg_tax,
            estimated_ltcg_tax_inr=est_ltcg_tax,
            estimated_total_tax_inr=est_total_tax,
            thesis_broken=thesis_broken,
            tax_blocks_broken_thesis_exit=False,
            lot_breakdowns=tuple(slices),
        )
        return preview, new_lots, exempt_used

    def estimate_pre_sale_tax(
        self,
        *,
        symbol: str,
        quantity: int,
        sale_price_inr: Decimal,
        sold_on: date,
        thesis_broken: bool = False,
    ) -> PreSaleTaxPreview:
        """Preview exact FIFO tax cost before opening the decision veto window."""
        preview, _new_lots, _exempt = self._evaluate_fifo(
            symbol=symbol,
            quantity=quantity,
            sale_price_inr=sale_price_inr,
            sold_on=sold_on,
            thesis_broken=thesis_broken,
        )
        return preview

    def commit_sale(
        self,
        *,
        symbol: str,
        quantity: int,
        sale_price_inr: Decimal,
        sold_on: date,
        thesis_broken: bool = False,
    ) -> PreSaleTaxPreview:
        """Commit FIFO lot consumption and update used annual ₹1.25 lakh FY exemption."""
        preview, new_lots, exempt_used = self._evaluate_fifo(
            symbol=symbol,
            quantity=quantity,
            sale_price_inr=sale_price_inr,
            sold_on=sold_on,
            thesis_broken=thesis_broken,
        )
        clean_sym = symbol.strip()
        if new_lots:
            self._lots_by_symbol[clean_sym] = new_lots
        else:
            self._lots_by_symbol.pop(clean_sym, None)
        with localcontext(_CTX):
            self._exemption_used_by_fy[preview.financial_year] = (
                self._exemption_used_by_fy.get(preview.financial_year, ZERO) + exempt_used
            )
        return preview

    def evaluate_ltcg_exemption_harvest(
        self,
        *,
        as_of: date,
        eligible_unrealised_ltcg_inr: Decimal,
        round_trip_charges_inr: Decimal,
    ) -> LtcgExemptionHarvestVerdict:
        """Evaluate year-end LTCG exemption harvest vs exact round-trip market charges."""
        if (
            not isinstance(eligible_unrealised_ltcg_inr, Decimal)
            or not isinstance(round_trip_charges_inr, Decimal)
            or not eligible_unrealised_ltcg_inr.is_finite()
            or eligible_unrealised_ltcg_inr < ZERO
            or not round_trip_charges_inr.is_finite()
            or round_trip_charges_inr < ZERO
        ):
            raise IndiaEquityTaxError(
                "harvest gain and round_trip_charges_inr must be non-negative Decimals"
            )
        fy = indian_financial_year(as_of)
        rem_exempt = self.remaining_exemption_for_fy(fy)
        with localcontext(_CTX):
            harvestable = min(eligible_unrealised_ltcg_inr, rem_exempt)
            tax_saved = (harvestable * self.policy.ltcg_rate).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_EVEN
            )
            net_benefit = tax_saved - round_trip_charges_inr
        return LtcgExemptionHarvestVerdict(
            financial_year=fy,
            remaining_fy_exemption_inr=rem_exempt,
            eligible_unrealised_ltcg_inr=eligible_unrealised_ltcg_inr,
            harvestable_gain_inr=harvestable,
            future_tax_saved_inr=tax_saved,
            round_trip_charges_inr=round_trip_charges_inr,
            net_benefit_inr=net_benefit,
            worth_harvesting=(net_benefit > ZERO),
        )


def filter_long_term_lots(lots: Sequence[EquityTaxLot], *, as_of: date) -> tuple[EquityTaxLot, ...]:
    """Helper listing eligible lots strictly exceeding 12 months as of a cutoff date."""
    return tuple(lot for lot in lots if is_long_term_holding(lot.acquired_on, as_of, months=12))
