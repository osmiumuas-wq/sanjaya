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

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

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
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


class AccountingError(ValueError):
    """Invalid accounting scope, non-finite amount or inconsistent statement boundary."""


def _require_finite(name: str, value: Decimal | None) -> None:
    """Reject NaN and infinity before they can turn a residual into a false match."""
    if value is not None and not value.is_finite():
        raise AccountingError(f"{name} must be finite")


def _require_non_negative(name: str, value: Decimal | None) -> None:
    """Reject negative values on explicitly unsigned outflow/charge terms."""
    if value is not None and value < ZERO:
        raise AccountingError(f"{name} must be non-negative")


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{name} cannot be blank")
    return cleaned


class AccountingScopeMeta(BaseModel):
    """Mandatory Chapter 33.1 provenance metadata for statement reconciliation."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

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

    @field_validator("issuer_id", "currency", "unit_scale", "source_vintage", "framework")
    @classmethod
    def _validate_clean_strings(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "field")
        cleaned = _clean_text(str(field_name), value)
        if field_name == "currency" and len(cleaned) < 3:
            raise ValueError("currency must be at least 3 characters")
        return cleaned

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

    def __post_init__(self) -> None:
        if not self.bridge_name.strip():
            raise AccountingError("bridge_name must be non-empty")
        _require_finite("expected_closing", self.expected_closing)
        _require_finite("reported_closing", self.reported_closing)
        _require_finite("residual", self.residual)
        _require_finite("rounding_tolerance", self.rounding_tolerance)
        if self.rounding_tolerance < ZERO:
            raise AccountingError("rounding_tolerance cannot be negative")
        if self.status in {"reconciled", "unexplained_residual"}:
            if (
                self.expected_closing is None
                or self.reported_closing is None
                or self.residual is None
            ):
                raise AccountingError(f"status={self.status} requires computed closing/residual")
            if self.missing_fields:
                raise AccountingError(f"status={self.status} cannot list missing_fields")
        elif self.status == "insufficient_evidence" and not self.missing_fields:
            raise AccountingError("insufficient_evidence requires at least one missing_field")


def _evaluate_bridge(
    bridge_name: str,
    meta: AccountingScopeMeta,
    *,
    terms: dict[str, Decimal | None],
    signed_weights: dict[str, Decimal],
    reported_closing: Decimal | None,
    non_negative_terms: frozenset[str] = frozenset(),
    inapplicable_sectors: frozenset[IssuerSector] = frozenset(),
) -> BridgeResult:
    terms_tuple = tuple(terms.items())
    for name, value in terms.items():
        _require_finite(name, value)
        if name in non_negative_terms:
            _require_non_negative(name, value)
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
        non_negative_terms=frozenset({"owner_contributions", "distributions"}),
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
        non_negative_terms=frozenset({"dividends"}),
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
        non_negative_terms=frozenset(
            {"additions", "acquisitions", "disposals", "depreciation", "impairment"}
        ),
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
        non_negative_terms=frozenset({"borrowings", "repayments"}),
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

    def __post_init__(self) -> None:
        _require_finite("reported_earnings", self.reported_earnings)
        _require_finite("eligible_noncash_addbacks", self.eligible_noncash_addbacks)
        _require_finite("maintenance_capex_low", self.maintenance_capex_low)
        _require_finite("maintenance_capex_high", self.maintenance_capex_high)
        _require_finite("required_working_capital_change", self.required_working_capital_change)
        _require_finite("owner_earnings_low", self.owner_earnings_low)
        _require_finite("owner_earnings_high", self.owner_earnings_high)
        if not self.statutory_accounts_unchanged:
            raise AccountingError("statutory_accounts_unchanged must remain True")
        if self.status == "estimated":
            if self.owner_earnings_low is None or self.owner_earnings_high is None:
                raise AccountingError("estimated owner earnings require low and high bounds")
            if self.owner_earnings_low > self.owner_earnings_high:
                raise AccountingError("owner_earnings_low cannot exceed owner_earnings_high")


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

    if maintenance_capex_low is not None and maintenance_capex_low < ZERO:
        raise AccountingError("maintenance_capex interval must satisfy 0 <= low <= high")
    if maintenance_capex_high is not None and maintenance_capex_high < ZERO:
        raise AccountingError("maintenance_capex interval must satisfy 0 <= low <= high")
    if (
        maintenance_capex_low is not None
        and maintenance_capex_high is not None
        and maintenance_capex_high < maintenance_capex_low
    ):
        raise AccountingError("maintenance_capex interval must satisfy 0 <= low <= high")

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

    def __post_init__(self) -> None:
        _require_finite("prior_eps", self.prior_eps)
        _require_finite("current_eps", self.current_eps)
        _require_finite("earnings_change_ratio", self.earnings_change_ratio)
        _require_finite("share_dilution_ratio", self.share_dilution_ratio)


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
    diverged = (
        current_diluted_shares > prior_diluted_shares
        and current_earnings > prior_earnings
        and current_eps < prior_eps
    )
    return PerShareDilutionCheck(
        prior_eps=prior_eps,
        current_eps=current_eps,
        earnings_change_ratio=earnings_ratio,
        share_dilution_ratio=share_ratio,
        eps_fell_despite_earnings_rise=diverged,
    )


@dataclass(frozen=True)
class ReclassificationReview:
    """L05 operating-versus-investing/financing cash reclassification warning for human review."""

    classification_shift_suspected: bool
    review_required: bool
    ocf_delta: Decimal
    icf_delta: Decimal
    total_cash_flow_delta: Decimal
    classification_evidence: str | None
    note: str

    def __post_init__(self) -> None:
        _require_finite("ocf_delta", self.ocf_delta)
        _require_finite("icf_delta", self.icf_delta)
        _require_finite("total_cash_flow_delta", self.total_cash_flow_delta)
        if self.classification_shift_suspected != self.review_required:
            raise AccountingError("review_required must match classification_shift_suspected")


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
    """Flag offsetting OCF/ICF or OCF/FCF restatements leaving net cash unchanged (L05).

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
    cleaned_evidence: str | None = None
    if classification_evidence is not None:
        if _CONTROL_CHAR_RE.search(classification_evidence):
            raise AccountingError("classification_evidence cannot contain control characters")
        cleaned_evidence = classification_evidence.strip()
        if not cleaned_evidence:
            raise AccountingError("classification_evidence cannot be empty")

    ocf_delta = restated_ocf - prior_ocf
    icf_delta = restated_icf - prior_icf
    fcf_delta = restated_fcf - prior_fcf
    total_prior = prior_ocf + prior_icf + prior_fcf
    total_restated = restated_ocf + restated_icf + restated_fcf
    total_delta = total_restated - total_prior

    ocf_icf_offset = (
        abs(ocf_delta) > tolerance
        and abs(icf_delta) > tolerance
        and (ocf_delta * icf_delta) < 0
        and abs(total_delta) <= tolerance
        and abs(fcf_delta) <= tolerance
    )
    ocf_fcf_offset = (
        abs(ocf_delta) > tolerance
        and abs(fcf_delta) > tolerance
        and (ocf_delta * fcf_delta) < 0
        and abs(total_delta) <= tolerance
        and abs(icf_delta) <= tolerance
    )
    offsetting = ocf_icf_offset or ocf_fcf_offset
    if ocf_icf_offset:
        evidence_note = cleaned_evidence or "not supplied"
        note = (
            f"OCF changed by {ocf_delta} offset by ICF {icf_delta} with net cash fixed; "
            f"review required; classification evidence: {evidence_note}"
        )
    elif ocf_fcf_offset:
        evidence_note = cleaned_evidence or "not supplied"
        note = (
            f"OCF changed by {ocf_delta} offset by FCF {fcf_delta} with net cash fixed; "
            f"review required; classification evidence: {evidence_note}"
        )
    else:
        note = "no offsetting OCF/ICF or OCF/FCF reclassification detected"
    return ReclassificationReview(
        classification_shift_suspected=offsetting,
        review_required=offsetting,
        ocf_delta=ocf_delta,
        icf_delta=icf_delta,
        total_cash_flow_delta=total_delta,
        classification_evidence=cleaned_evidence,
        note=note,
    )
