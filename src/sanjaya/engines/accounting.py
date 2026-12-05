"""Issuer statement bridges, owner-earnings bounds and cash/dilution checks (M86, L02, L05).

Implements Chapter 33.1 (capability 86) and Chapter 34.2 (L02, L05):
- Period roll-forward cash, equity, retained-earnings, PP&E and debt bridges with
  scope and rounding gates
- Owner-earnings uncertainty interval rejecting silent depreciation substitutions
- Diluted per-share versus headline-earnings divergence and cash reclassification review flags

The module is an offline analytical contract. It records the reporting basis, currency, scale,
period and knowledge time, but does not authenticate a filing, adjust for corporate actions,
or replace an independent statement reconciliation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from sanjaya.ingest.exchange.eod import IST

AccountingScope = Literal["consolidated", "standalone"]
IssuerSector = Literal["industrial", "services", "bank", "nbfc", "insurer"]
BridgeStatus = Literal[
    "reconciled",
    "unexplained_residual",
    "insufficient_evidence",
    "inapplicable",
]
OwnerEarningsStatus = Literal["estimated", "insufficient_evidence", "inapplicable"]
ZERO = Decimal("0")


class AccountingError(ValueError):
    """Invalid accounting scope, non-finite amount or inconsistent statement boundary."""


def _require_finite(name: str, value: Decimal | None) -> None:
    """Reject NaN and infinity before they can turn a residual into a false match."""
    if value is not None and not value.is_finite():
        raise AccountingError(f"{name} must be finite")


class AccountingScopeMeta(BaseModel):
    """Mandatory Chapter 33.1 provenance metadata for statement reconciliation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    issuer_id: str = Field(min_length=1)
    basis: AccountingScope
    currency: str = Field(min_length=3, max_length=10)
    unit_scale: str = Field(min_length=1)
    period_start: date
    period_end: date
    known_at: AwareDatetime
    source_vintage: str = Field(min_length=1)
    framework: str = Field(min_length=1)
    sector: IssuerSector = "industrial"
    rounding_tolerance: Decimal = Field(default=ZERO, ge=0)

    @model_validator(mode="after")
    def _check_dates(self) -> Self:
        if self.period_end < self.period_start:
            raise ValueError("period_end cannot precede period_start")
        if not self.rounding_tolerance.is_finite():
            raise ValueError("rounding_tolerance must be finite")
        if self.known_at.astimezone(IST).date() < self.period_end:
            raise ValueError("known_at cannot precede period_end")
        return self


@dataclass(frozen=True)
class BridgeResult:
    """Typed outcome of one M86/L05 accounting reconciliation bridge."""

    bridge_name: str
    scope: AccountingScopeMeta
    status: BridgeStatus
    expected_closing: Decimal | None
    reported_closing: Decimal | None
    residual: Decimal | None
    rounding_tolerance: Decimal
    missing_fields: tuple[str, ...]
    terms: tuple[tuple[str, Decimal | None], ...]
    detail: str


def _evaluate_bridge(
    bridge_name: str,
    meta: AccountingScopeMeta,
    *,
    terms: dict[str, Decimal | None],
    signed_weights: dict[str, Decimal],
    reported_closing: Decimal | None,
    inapplicable_sectors: frozenset[IssuerSector] = frozenset(),
) -> BridgeResult:
    terms_tuple = tuple(terms.items())
    for name, value in terms.items():
        _require_finite(name, value)
    _require_finite("closing", reported_closing)

    if meta.sector in inapplicable_sectors:
        return BridgeResult(
            bridge_name=bridge_name,
            scope=meta,
            status="inapplicable",
            expected_closing=None,
            reported_closing=reported_closing,
            residual=None,
            rounding_tolerance=meta.rounding_tolerance,
            missing_fields=(),
            terms=terms_tuple,
            detail=f"{bridge_name} is inapplicable for sector={meta.sector}",
        )

    missing: list[str] = [name for name, value in terms.items() if value is None]
    if reported_closing is None:
        missing.append("closing")
    if missing:
        missing_fields = tuple(sorted(missing))
        return BridgeResult(
            bridge_name=bridge_name,
            scope=meta,
            status="insufficient_evidence",
            expected_closing=None,
            reported_closing=reported_closing,
            residual=None,
            rounding_tolerance=meta.rounding_tolerance,
            missing_fields=missing_fields,
            terms=terms_tuple,
            detail=f"missing required term(s): {', '.join(missing_fields)}",
        )

    expected = ZERO
    for name, weight in signed_weights.items():
        value = terms[name]
        if value is None:
            raise AccountingError(f"missing term {name} escaped validation")
        expected += weight * value
    if reported_closing is None:
        raise AccountingError("closing escaped validation")
    residual = reported_closing - expected
    status: BridgeStatus = (
        "reconciled" if abs(residual) <= meta.rounding_tolerance else "unexplained_residual"
    )
    return BridgeResult(
        bridge_name=bridge_name,
        scope=meta,
        status=status,
        expected_closing=expected,
        reported_closing=reported_closing,
        residual=residual,
        rounding_tolerance=meta.rounding_tolerance,
        missing_fields=(),
        terms=terms_tuple,
        detail=(
            f"reconciled within tolerance {meta.rounding_tolerance}"
            if status == "reconciled"
            else f"unexplained residual {residual} exceeds tolerance {meta.rounding_tolerance}"
        ),
    )


def reconcile_cash_bridge(
    meta: AccountingScopeMeta,
    *,
    opening_cash: Decimal | None,
    operating_cash: Decimal | None,
    investing_cash: Decimal | None,
    financing_cash: Decimal | None,
    fx_effect: Decimal | None,
    closing_cash: Decimal | None,
) -> BridgeResult:
    """Ind AS 7 / M86 cash bridge: opening + OCF + ICF + FCF + FX == closing."""
    return _evaluate_bridge(
        "cash_bridge",
        meta,
        terms={
            "opening_cash": opening_cash,
            "operating_cash": operating_cash,
            "investing_cash": investing_cash,
            "financing_cash": financing_cash,
            "fx_effect": fx_effect,
        },
        signed_weights={
            "opening_cash": Decimal("1"),
            "operating_cash": Decimal("1"),
            "investing_cash": Decimal("1"),
            "financing_cash": Decimal("1"),
            "fx_effect": Decimal("1"),
        },
        reported_closing=closing_cash,
    )


def reconcile_equity_bridge(
    meta: AccountingScopeMeta,
    *,
    opening_equity: Decimal | None,
    earnings: Decimal | None,
    oci: Decimal | None = ZERO,
    owner_contributions: Decimal | None = ZERO,
    distributions: Decimal | None = ZERO,
    other_changes: Decimal | None = ZERO,
    closing_equity: Decimal | None = None,
) -> BridgeResult:
    """L05 equity bridge: opening + earnings + OCI + contributions - distributions + other."""
    return _evaluate_bridge(
        "equity_bridge",
        meta,
        terms={
            "opening_equity": opening_equity,
            "earnings": earnings,
            "oci": oci,
            "owner_contributions": owner_contributions,
            "distributions": distributions,
            "other_changes": other_changes,
        },
        signed_weights={
            "opening_equity": Decimal("1"),
            "earnings": Decimal("1"),
            "oci": Decimal("1"),
            "owner_contributions": Decimal("1"),
            "distributions": Decimal("-1"),
            "other_changes": Decimal("1"),
        },
        reported_closing=closing_equity,
    )


def reconcile_retained_earnings_bridge(
    meta: AccountingScopeMeta,
    *,
    opening_retained_earnings: Decimal | None,
    profit_for_period: Decimal | None,
    dividends: Decimal | None,
    prior_period_adjustments: Decimal | None = ZERO,
    other_changes: Decimal | None = ZERO,
    closing_retained_earnings: Decimal | None = None,
) -> BridgeResult:
    """M86 retained-earnings bridge: opening + profit - dividends + adjustments."""
    return _evaluate_bridge(
        "retained_earnings_bridge",
        meta,
        terms={
            "opening_retained_earnings": opening_retained_earnings,
            "profit_for_period": profit_for_period,
            "dividends": dividends,
            "prior_period_adjustments": prior_period_adjustments,
            "other_changes": other_changes,
        },
        signed_weights={
            "opening_retained_earnings": Decimal("1"),
            "profit_for_period": Decimal("1"),
            "dividends": Decimal("-1"),
            "prior_period_adjustments": Decimal("1"),
            "other_changes": Decimal("1"),
        },
        reported_closing=closing_retained_earnings,
    )


def reconcile_ppe_bridge(
    meta: AccountingScopeMeta,
    *,
    opening_ppe: Decimal | None,
    additions: Decimal | None,
    acquisitions: Decimal | None,
    disposals: Decimal | None,
    depreciation: Decimal | None,
    impairment: Decimal | None,
    fx_and_other: Decimal | None = ZERO,
    closing_ppe: Decimal | None = None,
) -> BridgeResult:
    """M86 net PP&E bridge: opening + additions/acquisitions - disposals - depreciation.

    ``additions`` are ordinary capital expenditure and ``acquisitions`` are additions from
    business combinations, so the caller must not put the same amount in both. ``disposals``
    is the carrying amount removed, and ``depreciation`` and ``impairment`` are positive
    charges. The terms are net carrying amounts, not gross cost and accumulated depreciation.
    """
    return _evaluate_bridge(
        "ppe_bridge",
        meta,
        terms={
            "opening_ppe": opening_ppe,
            "additions": additions,
            "acquisitions": acquisitions,
            "disposals": disposals,
            "depreciation": depreciation,
            "impairment": impairment,
            "fx_and_other": fx_and_other,
        },
        signed_weights={
            "opening_ppe": Decimal("1"),
            "additions": Decimal("1"),
            "acquisitions": Decimal("1"),
            "disposals": Decimal("-1"),
            "depreciation": Decimal("-1"),
            "impairment": Decimal("-1"),
            "fx_and_other": Decimal("1"),
        },
        reported_closing=closing_ppe,
    )


def reconcile_debt_bridge(
    meta: AccountingScopeMeta,
    *,
    opening_debt: Decimal | None,
    borrowings: Decimal | None,
    repayments: Decimal | None,
    fx_and_other: Decimal | None = ZERO,
    closing_debt: Decimal | None = None,
) -> BridgeResult:
    """M86 debt roll-forward: opening + borrowings - repayments + fx/other == closing."""
    return _evaluate_bridge(
        "debt_bridge",
        meta,
        terms={
            "opening_debt": opening_debt,
            "borrowings": borrowings,
            "repayments": repayments,
            "fx_and_other": fx_and_other,
        },
        signed_weights={
            "opening_debt": Decimal("1"),
            "borrowings": Decimal("1"),
            "repayments": Decimal("-1"),
            "fx_and_other": Decimal("1"),
        },
        reported_closing=closing_debt,
        inapplicable_sectors=frozenset({"bank", "insurer"}),
    )


@dataclass(frozen=True)
class OwnerEarningsEstimate:
    """L02 uncertainty interval separating statutory inputs from maintenance estimates."""

    status: OwnerEarningsStatus
    scope: AccountingScopeMeta
    reported_earnings: Decimal
    eligible_noncash_addbacks: Decimal
    maintenance_capex_low: Decimal | None
    maintenance_capex_high: Decimal | None
    required_working_capital_change: Decimal | None
    owner_earnings_low: Decimal | None
    owner_earnings_high: Decimal | None
    statutory_accounts_unchanged: bool = True
    detail: str = ""


def compute_owner_earnings(
    meta: AccountingScopeMeta,
    *,
    reported_earnings: Decimal,
    eligible_noncash_addbacks: Decimal,
    maintenance_capex_low: Decimal | None,
    maintenance_capex_high: Decimal | None,
    required_working_capital_change: Decimal | None,
) -> OwnerEarningsEstimate:
    """Compute the L02 owner-earnings interval without substituting depreciation.

    Formula: earnings + eligible non-cash addbacks - maintenance capex - working capital.
    Callers must supply an evidence-backed maintenance interval; the statutory accounts
    remain unchanged and the result is analytical, not a filed figure.
    """
    for name, value in (
        ("reported_earnings", reported_earnings),
        ("eligible_noncash_addbacks", eligible_noncash_addbacks),
        ("maintenance_capex_low", maintenance_capex_low),
        ("maintenance_capex_high", maintenance_capex_high),
        ("required_working_capital_change", required_working_capital_change),
    ):
        _require_finite(name, value)

    if meta.sector in {"bank", "nbfc", "insurer"}:
        return OwnerEarningsEstimate(
            scope=meta,
            status="inapplicable",
            reported_earnings=reported_earnings,
            eligible_noncash_addbacks=eligible_noncash_addbacks,
            maintenance_capex_low=maintenance_capex_low,
            maintenance_capex_high=maintenance_capex_high,
            required_working_capital_change=required_working_capital_change,
            owner_earnings_low=None,
            owner_earnings_high=None,
            detail=f"L02 industrial owner-earnings formula is inapplicable to {meta.sector}",
        )
    if (
        maintenance_capex_low is None
        or maintenance_capex_high is None
        or required_working_capital_change is None
    ):
        return OwnerEarningsEstimate(
            scope=meta,
            status="insufficient_evidence",
            reported_earnings=reported_earnings,
            eligible_noncash_addbacks=eligible_noncash_addbacks,
            maintenance_capex_low=maintenance_capex_low,
            maintenance_capex_high=maintenance_capex_high,
            required_working_capital_change=required_working_capital_change,
            owner_earnings_low=None,
            owner_earnings_high=None,
            detail=(
                "maintenance capex interval or working capital requirement unknown; "
                "depreciation cannot substitute silently"
            ),
        )
    if maintenance_capex_low < 0 or maintenance_capex_high < maintenance_capex_low:
        raise AccountingError("maintenance_capex interval must satisfy 0 <= low <= high")

    gross = reported_earnings + eligible_noncash_addbacks - required_working_capital_change
    low = gross - maintenance_capex_high
    high = gross - maintenance_capex_low
    return OwnerEarningsEstimate(
        scope=meta,
        status="estimated",
        reported_earnings=reported_earnings,
        eligible_noncash_addbacks=eligible_noncash_addbacks,
        maintenance_capex_low=maintenance_capex_low,
        maintenance_capex_high=maintenance_capex_high,
        required_working_capital_change=required_working_capital_change,
        owner_earnings_low=low,
        owner_earnings_high=high,
        detail=f"analytical interval [{low}, {high}] computed cleanly",
    )


@dataclass(frozen=True)
class PerShareDilutionCheck:
    """L05 comparison between total earnings growth and diluted per-share earnings."""

    prior_eps: Decimal
    current_eps: Decimal
    earnings_change_ratio: Decimal
    share_dilution_ratio: Decimal
    eps_fell_despite_earnings_rise: bool


def check_earnings_vs_per_share_dilution(
    *,
    prior_earnings: Decimal,
    prior_diluted_shares: Decimal,
    current_earnings: Decimal,
    current_diluted_shares: Decimal,
) -> PerShareDilutionCheck:
    """Detect share issuance that eroded diluted EPS while headline earnings rose."""
    for name, value in (
        ("prior_earnings", prior_earnings),
        ("prior_diluted_shares", prior_diluted_shares),
        ("current_earnings", current_earnings),
        ("current_diluted_shares", current_diluted_shares),
    ):
        _require_finite(name, value)
    if prior_diluted_shares <= 0 or current_diluted_shares <= 0:
        raise AccountingError("diluted share counts must be positive")
    if prior_earnings == 0:
        raise AccountingError("prior_earnings cannot be zero for growth ratio")

    prior_eps = prior_earnings / prior_diluted_shares
    current_eps = current_earnings / current_diluted_shares
    earnings_ratio = (current_earnings - prior_earnings) / abs(prior_earnings)
    share_ratio = (current_diluted_shares - prior_diluted_shares) / prior_diluted_shares
    diverged = current_earnings > prior_earnings and current_eps < prior_eps
    return PerShareDilutionCheck(
        prior_eps=prior_eps,
        current_eps=current_eps,
        earnings_change_ratio=earnings_ratio,
        share_dilution_ratio=share_ratio,
        eps_fell_despite_earnings_rise=diverged,
    )


@dataclass(frozen=True)
class ReclassificationReview:
    """L05 operating-versus-investing cash reclassification warning for human review."""

    classification_shift_suspected: bool
    review_required: bool
    ocf_delta: Decimal
    icf_delta: Decimal
    total_cash_flow_delta: Decimal
    classification_evidence: str | None
    note: str


def detect_cash_reclassification(
    *,
    prior_ocf: Decimal,
    prior_icf: Decimal,
    prior_fcf: Decimal,
    restated_ocf: Decimal,
    restated_icf: Decimal,
    restated_fcf: Decimal,
    classification_evidence: str | None = None,
    tolerance: Decimal = ZERO,
) -> ReclassificationReview:
    """Flag offsetting OCF/ICF restatements leaving total cash flow unchanged (L05).

    The flag requests a review; it does not assert misconduct. The supplied evidence is
    recorded on the result, and its absence is stated rather than inferred.
    """
    _require_finite("tolerance", tolerance)
    if tolerance < 0:
        raise AccountingError("tolerance cannot be negative")
    for name, value in (
        ("prior_ocf", prior_ocf),
        ("prior_icf", prior_icf),
        ("prior_fcf", prior_fcf),
        ("restated_ocf", restated_ocf),
        ("restated_icf", restated_icf),
        ("restated_fcf", restated_fcf),
    ):
        _require_finite(name, value)
    if classification_evidence is not None and not classification_evidence.strip():
        raise AccountingError("classification_evidence cannot be empty")

    ocf_delta = restated_ocf - prior_ocf
    icf_delta = restated_icf - prior_icf
    total_prior = prior_ocf + prior_icf + prior_fcf
    total_restated = restated_ocf + restated_icf + restated_fcf
    total_delta = total_restated - total_prior

    offsetting = (
        abs(ocf_delta) > tolerance
        and abs(icf_delta) > tolerance
        and (ocf_delta * icf_delta) < 0
        and abs(total_delta) <= tolerance
        and abs(restated_fcf - prior_fcf) <= tolerance
    )
    if offsetting:
        evidence_note = classification_evidence or "not supplied"
        note = (
            f"OCF changed by {ocf_delta} offset by ICF {icf_delta} with net cash fixed; "
            f"review required; classification evidence: {evidence_note}"
        )
    else:
        note = "no offsetting OCF/ICF reclassification detected"
    return ReclassificationReview(
        classification_shift_suspected=offsetting,
        review_required=offsetting,
        ocf_delta=ocf_delta,
        icf_delta=icf_delta,
        total_cash_flow_delta=total_delta,
        classification_evidence=classification_evidence,
        note=note,
    )
