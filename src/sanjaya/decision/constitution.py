"""Deterministic 12-article Buffett Constitution purchase & exit gate (Plan Ch. 4.2-4.3, 14.8)."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
PledgePctDecimal = Annotated[Decimal, Field(ge=0, le=100, allow_inf_nan=False)]

DivisionChoice = Literal["compounders", "value", "workouts", "buffett_factor"]
InstrumentClass = Literal[
    "cash_equity",
    "liquid_etf",
    "index_etf",
    "margin",
    "futures",
    "options",
    "short_sale",
    "intraday",
    "swing",
]
ExitReason = Literal[
    "X1_broken_thesis",
    "X2_forensic_red_flag",
    "X3_gross_overvaluation",
    "X4_better_after_tax_use",
    "X5_concentration_limit",
    "price_fell_only",
    "price_rose_only",
    "stop_loss",
    "time_exit",
]

_CASH_INSTRUMENTS = frozenset({"cash_equity", "liquid_etf", "index_etf"})
_ALLOWED_EXITS = frozenset(
    {
        "X1_broken_thesis",
        "X2_forensic_red_flag",
        "X3_gross_overvaluation",
        "X4_better_after_tax_use",
        "X5_concentration_limit",
    }
)
_PANIC_COMPOUNDER_EXITS = frozenset({"X1_broken_thesis", "X2_forensic_red_flag"})

_ZERO = Decimal("0")
_MAX_PROMOTER_PLEDGE_PCT = Decimal("10")
_RPT_WARN_PCT = Decimal("5")
_MOS_WIDE_A = Decimal("0.25")
_MOS_COMPOUNDER_OTHER = Decimal("0.35")
_MOS_VALUE = Decimal("0.40")
_MAX_COMPANY_COST_WEIGHT = Decimal("0.15")
_MAX_SECTOR_WEIGHT = Decimal("0.35")
_MAX_GROUP_WEIGHT = Decimal("0.20")


class PurchaseCandidate(BaseModel):
    """Proposed cash-equity or reserve ETF purchase checked against the Constitution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: CleanStr
    division: DivisionChoice
    instrument_class: InstrumentClass
    has_thesis_card: StrictBool
    circle_of_competence_eligible: StrictBool
    moat_grade: Literal["wide", "narrow", "none"]
    management_grade: Literal["A", "B", "C"]
    integrity_red_flag: StrictBool
    promoter_pledge_pct: PledgePctDecimal
    related_party_txn_pct_rev: NonNegativeDecimal
    current_price_inr: PositiveDecimal
    buy_below_price_inr: PositiveDecimal | None = None
    margin_of_safety: FiniteDecimal
    post_trade_company_weight_cost: NonNegativeDecimal
    post_trade_sector_weight: NonNegativeDecimal
    post_trade_group_weight: NonNegativeDecimal
    used_leverage: StrictBool = False


class ExitProposal(BaseModel):
    """Proposed exit checked against Articles 7 & 11 and Section 15.8 Panic Protocol."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: CleanStr
    division: DivisionChoice
    reason: ExitReason
    panic_protocol_active: StrictBool = False


class ConstitutionVerdict(BaseModel):
    """Deterministic constitutional gate verdict; never advisory."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    permitted: bool
    violated_articles: tuple[str, ...]
    warnings: tuple[str, ...]
    is_investment_advice: Literal[False] = False


def evaluate_purchase_constitution(candidate: PurchaseCandidate) -> ConstitutionVerdict:
    """Enforce Plan 4.2, 4.3, 14.3, 14.4, and 14.8 constitutional purchase rules."""
    candidate = PurchaseCandidate.model_validate(candidate)
    violations: list[str] = []
    warnings: list[str] = []

    if not candidate.has_thesis_card:
        violations.append("Article_1:missing_thesis_card")
    if not candidate.circle_of_competence_eligible:
        violations.append("Article_2:outside_circle_of_competence")
    if candidate.integrity_red_flag:
        violations.append("Article_4:integrity_red_flag")

    if (
        candidate.division == "compounders"
        and candidate.promoter_pledge_pct > _MAX_PROMOTER_PLEDGE_PCT
    ):
        violations.append("Article_4_3:promoter_pledge_above_10pct")
    if candidate.related_party_txn_pct_rev > _RPT_WARN_PCT:
        warnings.append("Article_4_3:related_party_txn_above_5pct_rev")

    required_mos = _ZERO
    if candidate.division == "compounders":
        if candidate.moat_grade not in {"wide", "narrow"} or candidate.management_grade not in {
            "A",
            "B",
        }:
            violations.append("Article_3_14_3:compounder_requires_moat_and_grade_A_or_B")
        required_mos = (
            _MOS_WIDE_A
            if candidate.moat_grade == "wide" and candidate.management_grade == "A"
            else _MOS_COMPOUNDER_OTHER
        )
    elif candidate.division == "value":
        required_mos = _MOS_VALUE

    if candidate.buy_below_price_inr is None:
        violations.append("Article_6:missing_buy_below_price")
    elif candidate.current_price_inr > candidate.buy_below_price_inr:
        violations.append("Article_6:price_above_buy_below")

    if required_mos > _ZERO and candidate.margin_of_safety < required_mos:
        violations.append("Article_6:insufficient_margin_of_safety")

    if candidate.post_trade_company_weight_cost > _MAX_COMPANY_COST_WEIGHT:
        violations.append("Article_8:company_weight_above_15pct")
    if candidate.post_trade_sector_weight > _MAX_SECTOR_WEIGHT:
        violations.append("Article_8:sector_weight_above_35pct")
    if candidate.post_trade_group_weight > _MAX_GROUP_WEIGHT:
        violations.append("Article_8:group_weight_above_20pct")

    if candidate.used_leverage:
        violations.append("Article_9:leverage_forbidden")
    if candidate.instrument_class not in _CASH_INSTRUMENTS:
        violations.append(f"Article_9_14_8:excluded_instrument:{candidate.instrument_class}")

    return ConstitutionVerdict(
        permitted=(len(violations) == 0),
        violated_articles=tuple(violations),
        warnings=tuple(warnings),
    )


def evaluate_exit_constitution(proposal: ExitProposal) -> ConstitutionVerdict:
    """Enforce Articles 7 & 11 valid exit reasons and Section 15.8 panic protection."""
    proposal = ExitProposal.model_validate(proposal)
    violations: list[str] = []

    if proposal.reason not in _ALLOWED_EXITS:
        violations.append(f"Article_7_11:forbidden_exit_reason:{proposal.reason}")

    if (
        proposal.panic_protocol_active
        and proposal.division == "compounders"
        and proposal.reason not in _PANIC_COMPOUNDER_EXITS
    ):
        violations.append(
            f"PanicProtocol_15_8:compounder_exit_blocked_during_panic:{proposal.reason}"
        )

    return ConstitutionVerdict(
        permitted=(len(violations) == 0),
        violated_articles=tuple(violations),
        warnings=(),
    )
