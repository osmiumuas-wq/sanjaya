"""Point-in-time fundamentals (E2 v0) and Coffee Can screen (T1.4 / Chapter 34 L13).

Enforces strict dissemination-time cutoffs (`known_at <= as_of`), consolidated-over-
standalone preference, separate lender ROE vs non-financial ROCE rules, per-year
evaluation without averaging away bad years, and survivorship-free cohort accounting.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from sanjaya.ingest.exchange.eod import IST
from sanjaya.secmaster import Exchange, SecurityMaster, isin_is_valid

AccountingBasis = Literal["consolidated", "standalone"]
CompanySectorKind = Literal["general", "bank", "nbfc"]
ScreenDisposition = Literal["eligible", "rejected", "insufficient_evidence"]

COFFEE_CAN_YEARS = 10
MIN_REVENUE_GROWTH = Decimal("0.10")
MIN_RETURN_ON_CAPITAL = Decimal("0.15")


class FundamentalsError(ValueError):
    """Invalid annual fundamental record or point-in-time evaluation parameter."""


class AnnualFundamental(BaseModel):
    """One disseminated annual financial statement for a fiscal year ending on ``period_end``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    isin: str
    exchange: Exchange
    fiscal_year: int = Field(ge=1990, le=2099)
    period_start: date
    period_end: date
    basis: AccountingBasis
    sector_kind: CompanySectorKind = "general"
    known_at: AwareDatetime
    superseded: bool = False
    quarantined: bool = False
    revenue: Decimal
    ebit: Decimal | None = None
    pat: Decimal
    operating_cash_flow: Decimal | None = None
    ebitda: Decimal | None = None
    equity_open: Decimal | None = None
    equity_close: Decimal | None = None
    debt_open: Decimal | None = None
    debt_close: Decimal | None = None
    cash_open: Decimal | None = None
    cash_close: Decimal | None = None

    @field_validator("isin")
    @classmethod
    def _validate_isin(cls, value: str) -> str:
        if not isin_is_valid(value):
            raise ValueError("invalid ISIN")
        return value

    @model_validator(mode="after")
    def _check_dates_and_finite(self) -> Self:
        if self.period_end < self.period_start:
            raise ValueError("period_end cannot precede period_start")
        for attr in (
            "revenue",
            "ebit",
            "pat",
            "operating_cash_flow",
            "ebitda",
            "equity_open",
            "equity_close",
            "debt_open",
            "debt_close",
            "cash_open",
            "cash_close",
        ):
            val = getattr(self, attr)
            if val is not None and not val.is_finite():
                raise ValueError(f"{attr} must be finite")
        if self.known_at.astimezone(IST).date() < self.period_end:
            raise ValueError("known_at cannot precede fiscal period_end")
        return self


@dataclass(frozen=True)
class YearlyCoffeeCanCheck:
    """Single-year result evaluated cleanly without substituting multi-year averages."""

    fiscal_year: int
    basis_used: AccountingBasis | None
    revenue_growth: Decimal | None
    return_metric_name: Literal["roce", "roe"]
    return_value: Decimal | None
    passed: bool | None
    reason: str


@dataclass(frozen=True)
class CoffeeCanEvaluation:
    """Point-in-time 10-year Coffee Can outcome retaining missing/delisted diagnostics."""

    isin: str
    as_of: datetime
    target_years: tuple[int, ...]
    sector_kind: CompanySectorKind
    listed_on_as_of: bool
    later_delisted: bool
    disposition: ScreenDisposition
    mean_revenue_growth: Decimal | None
    mean_return_on_capital: Decimal | None
    failed_years: tuple[int, ...]
    missing_years: tuple[int, ...]
    yearly_checks: tuple[YearlyCoffeeCanCheck, ...]


@dataclass(frozen=True)
class CohortScreenSummary:
    """Survivorship-free summary keeping eligible, rejected and insufficient counts explicit."""

    cohort_date: date
    as_of: datetime
    target_years: tuple[int, ...]
    cohort_size: int
    eligible_count: int
    rejected_count: int
    insufficient_count: int
    delisted_later_count: int
    eligible_rate: Decimal
    insufficient_rate: Decimal
    evaluations: tuple[CoffeeCanEvaluation, ...]


def compute_roce(statement: AnnualFundamental) -> Decimal | None:
    """ROCE = EBIT / average(equity + debt - cash); returns None if inputs/denominator invalid."""
    if (
        statement.ebit is None
        or statement.equity_open is None
        or statement.equity_close is None
        or statement.debt_open is None
        or statement.debt_close is None
    ):
        return None
    cash_open = statement.cash_open if statement.cash_open is not None else Decimal("0")
    cash_close = statement.cash_close if statement.cash_close is not None else Decimal("0")
    cap_open = statement.equity_open + statement.debt_open - cash_open
    cap_close = statement.equity_close + statement.debt_close - cash_close
    avg_cap = (cap_open + cap_close) / Decimal("2")
    if avg_cap <= 0:
        return None
    return statement.ebit / avg_cap


def compute_roe(statement: AnnualFundamental) -> Decimal | None:
    """ROE = PAT / average equity; returns None if equity inputs are missing or non-positive."""
    if statement.equity_open is None or statement.equity_close is None:
        return None
    avg_eq = (statement.equity_open + statement.equity_close) / Decimal("2")
    if avg_eq <= 0:
        return None
    return statement.pat / avg_eq


def cash_conversion(statement: AnnualFundamental) -> Decimal | None:
    """Operating cash flow divided by EBITDA when both exist and EBITDA > 0."""
    if statement.operating_cash_flow is None or statement.ebitda is None or statement.ebitda <= 0:
        return None
    return statement.operating_cash_flow / statement.ebitda


def select_point_in_time_fundamentals(
    statements: Iterable[AnnualFundamental],
    *,
    isin: str,
    as_of: datetime,
) -> dict[int, AnnualFundamental]:
    """Select latest non-quarantined statement per fiscal year known at ``as_of``.

    Prefers consolidated over standalone when both are public at ``as_of``.
    """
    cutoff_utc = as_of.astimezone(UTC)
    by_year: dict[int, AnnualFundamental] = {}
    for stmt in statements:
        if stmt.isin != isin or stmt.superseded or stmt.quarantined:
            continue
        if stmt.known_at.astimezone(UTC) > cutoff_utc:
            continue
        existing = by_year.get(stmt.fiscal_year)
        if existing is None:
            by_year[stmt.fiscal_year] = stmt
            continue
        # Prefer consolidated over standalone; break ties by later known_at.
        stmt_rank = (1 if stmt.basis == "consolidated" else 0, stmt.known_at.astimezone(UTC))
        existing_rank = (
            1 if existing.basis == "consolidated" else 0,
            existing.known_at.astimezone(UTC),
        )
        if stmt_rank > existing_rank:
            by_year[stmt.fiscal_year] = stmt
    return by_year


def _later_delisted(master: SecurityMaster, isin: str, exchange: Exchange, after: date) -> bool:
    security = master.get(isin)
    return any(
        event.exchange == exchange and event.kind == "delisted" and event.effective_on > after
        for event in security.events
    )


def evaluate_coffee_can(
    master: SecurityMaster,
    statements: Iterable[AnnualFundamental],
    *,
    isin: str,
    exchange: Exchange,
    as_of: datetime,
    end_fiscal_year: int,
    years: int = COFFEE_CAN_YEARS,
    min_growth: Decimal = MIN_REVENUE_GROWTH,
    min_return: Decimal = MIN_RETURN_ON_CAPITAL,
) -> CoffeeCanEvaluation:
    """Evaluate ``years`` consecutive annual growth and return checks at point-in-time ``as_of``."""
    if years < 1:
        raise FundamentalsError("years must be at least 1")
    as_of_ist_date = as_of.astimezone(IST).date()
    listed_now = master.is_listed(isin, exchange, as_of_ist_date)
    later_delisted = _later_delisted(master, isin, exchange, as_of_ist_date)

    by_year = select_point_in_time_fundamentals(statements, isin=isin, as_of=as_of)
    target_years = tuple(range(end_fiscal_year - years + 1, end_fiscal_year + 1))

    # Infer sector template from latest visible filing; default general.
    sector_kind: CompanySectorKind = "general"
    for yr in reversed(target_years):
        if yr in by_year:
            sector_kind = by_year[yr].sector_kind
            break

    yearly: list[YearlyCoffeeCanCheck] = []
    failed_years: list[int] = []
    missing_years: list[int] = []
    growth_samples: list[Decimal] = []
    return_samples: list[Decimal] = []

    metric_name: Literal["roce", "roe"] = "roe" if sector_kind in {"bank", "nbfc"} else "roce"

    for yr in target_years:
        curr = by_year.get(yr)
        prev = by_year.get(yr - 1)
        if curr is None or prev is None:
            missing_years.append(yr)
            yearly.append(
                YearlyCoffeeCanCheck(
                    fiscal_year=yr,
                    basis_used=curr.basis if curr else None,
                    revenue_growth=None,
                    return_metric_name=metric_name,
                    return_value=None,
                    passed=None,
                    reason="missing current or prior fiscal-year filing at as_of",
                )
            )
            continue

        year_metric: Literal["roce", "roe"] = (
            "roe" if curr.sector_kind in {"bank", "nbfc"} else "roce"
        )
        ret_val = compute_roe(curr) if year_metric == "roe" else compute_roce(curr)
        if prev.revenue <= 0 or ret_val is None:
            missing_years.append(yr)
            yearly.append(
                YearlyCoffeeCanCheck(
                    fiscal_year=yr,
                    basis_used=curr.basis,
                    revenue_growth=None,
                    return_metric_name=year_metric,
                    return_value=ret_val,
                    passed=None,
                    reason="non-positive base revenue or unavailable capital metric",
                )
            )
            continue

        growth = (curr.revenue - prev.revenue) / prev.revenue
        growth_samples.append(growth)
        return_samples.append(ret_val)
        year_ok = growth >= min_growth and ret_val >= min_return
        if not year_ok:
            failed_years.append(yr)
            reason = (
                f"growth={growth:.4f} (min {min_growth}) return={ret_val:.4f} (min {min_return})"
            )
        else:
            reason = "passed annual thresholds"

        yearly.append(
            YearlyCoffeeCanCheck(
                fiscal_year=yr,
                basis_used=curr.basis,
                revenue_growth=growth,
                return_metric_name=year_metric,
                return_value=ret_val,
                passed=year_ok,
                reason=reason,
            )
        )

    mean_growth = (
        sum(growth_samples, Decimal("0")) / Decimal(len(growth_samples)) if growth_samples else None
    )
    mean_return = (
        sum(return_samples, Decimal("0")) / Decimal(len(return_samples)) if return_samples else None
    )

    if failed_years:
        disposition: ScreenDisposition = "rejected"
    elif missing_years:
        disposition = "insufficient_evidence"
    else:
        disposition = "eligible"

    return CoffeeCanEvaluation(
        isin=isin,
        as_of=as_of,
        target_years=target_years,
        sector_kind=sector_kind,
        listed_on_as_of=listed_now,
        later_delisted=later_delisted,
        disposition=disposition,
        mean_revenue_growth=mean_growth,
        mean_return_on_capital=mean_return,
        failed_years=tuple(failed_years),
        missing_years=tuple(missing_years),
        yearly_checks=tuple(yearly),
    )


def run_coffee_can_cohort(
    master: SecurityMaster,
    statements: Sequence[AnnualFundamental],
    *,
    exchange: Exchange,
    cohort_date: date,
    as_of: datetime,
    end_fiscal_year: int,
    years: int = COFFEE_CAN_YEARS,
) -> CohortScreenSummary:
    """Freeze all securities listed on ``cohort_date`` and evaluate without survivorship bias.

    Companies listed at ``cohort_date`` remain inside the denominator even if they later
    delist or lack required filings (counted explicitly as ``rejected`` or
    ``insufficient_evidence``).
    """
    frozen_isins = [
        sec.isin for sec in master.securities if master.is_listed(sec.isin, exchange, cohort_date)
    ]
    evaluations = tuple(
        evaluate_coffee_can(
            master,
            statements,
            isin=isin,
            exchange=exchange,
            as_of=as_of,
            end_fiscal_year=end_fiscal_year,
            years=years,
        )
        for isin in frozen_isins
    )
    cohort_size = len(evaluations)
    eligible = sum(1 for item in evaluations if item.disposition == "eligible")
    rejected = sum(1 for item in evaluations if item.disposition == "rejected")
    insufficient = sum(1 for item in evaluations if item.disposition == "insufficient_evidence")
    delisted_later = sum(
        1 for item in evaluations if _later_delisted(master, item.isin, exchange, cohort_date)
    )
    denom = Decimal(cohort_size)
    return CohortScreenSummary(
        cohort_date=cohort_date,
        as_of=as_of,
        target_years=tuple(range(end_fiscal_year - years + 1, end_fiscal_year + 1)),
        cohort_size=cohort_size,
        eligible_count=eligible,
        rejected_count=rejected,
        insufficient_count=insufficient,
        delisted_later_count=delisted_later,
        eligible_rate=Decimal(eligible) / denom if cohort_size else Decimal("0"),
        insufficient_rate=Decimal(insufficient) / denom if cohort_size else Decimal("0"),
        evaluations=evaluations,
    )
