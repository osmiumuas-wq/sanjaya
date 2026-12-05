"""Point-in-time fundamentals (E2 v0) and Coffee Can screen (T1.4 / Chapter 34 L13).

Enforces strict dissemination-time cutoffs (`known_at <= as_of`), consolidated-over-
standalone preference on matched reporting bases, separate lender ROE vs non-financial
ROCE rules, per-year evaluation without averaging away bad years, and survivorship-free
cohort accounting.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

from sanjaya.ingest.exchange.eod import IST
from sanjaya.secmaster import Exchange, SecurityMaster, isin_is_valid

AccountingBasis = Literal["consolidated", "standalone"]
CompanySectorKind = Literal["general", "bank", "nbfc"]
ScreenDisposition = Literal["eligible", "rejected", "insufficient_evidence"]

COFFEE_CAN_YEARS = 10
MAX_COFFEE_CAN_YEARS = 50
MIN_REVENUE_GROWTH = Decimal("0.10")
MIN_RETURN_ON_CAPITAL = Decimal("0.15")


class FundamentalsError(ValueError):
    """Invalid annual fundamental record or point-in-time evaluation parameter."""


def _require_aware(name: str, value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise FundamentalsError(f"{name} must be timezone-aware")
    return value


def _require_finite(name: str, value: Decimal) -> Decimal:
    if not value.is_finite():
        raise FundamentalsError(f"{name} must be finite")
    return value


def _require_plain_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise FundamentalsError(f"{name} must be an integer, not bool")
    return value


class AnnualFundamental(BaseModel):
    """One disseminated annual financial statement for a fiscal year ending on ``period_end``."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    isin: str
    exchange: Exchange
    fiscal_year: StrictInt = Field(ge=1990, le=2099)
    period_start: date
    period_end: date
    basis: AccountingBasis
    sector_kind: CompanySectorKind = "general"
    known_at: AwareDatetime
    superseded: bool = False
    superseded_at: AwareDatetime | None = None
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
        if self.period_end.year != self.fiscal_year:
            raise ValueError("fiscal_year must match period_end.year")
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
        if self.superseded_at is not None and self.superseded_at.astimezone(
            UTC
        ) < self.known_at.astimezone(UTC):
            raise ValueError("superseded_at cannot precede known_at")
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

    def __post_init__(self) -> None:
        if self.revenue_growth is not None and not self.revenue_growth.is_finite():
            raise FundamentalsError("revenue_growth must be finite")
        if self.return_value is not None and not self.return_value.is_finite():
            raise FundamentalsError("return_value must be finite")
        if not self.reason.strip():
            raise FundamentalsError("reason must be non-empty")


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

    def __post_init__(self) -> None:
        _require_aware("as_of", self.as_of)
        if not isin_is_valid(self.isin):
            raise FundamentalsError("invalid ISIN")
        if len(self.yearly_checks) != len(self.target_years):
            raise FundamentalsError("yearly_checks must align with target_years")
        expected: ScreenDisposition = (
            "rejected"
            if self.failed_years
            else ("insufficient_evidence" if self.missing_years else "eligible")
        )
        if self.disposition != expected:
            raise FundamentalsError(
                f"disposition={self.disposition!r} inconsistent with failed/missing years"
            )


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

    def __post_init__(self) -> None:
        _require_aware("as_of", self.as_of)
        if self.cohort_size != len(self.evaluations):
            raise FundamentalsError("cohort_size must match len(evaluations)")
        if self.eligible_count + self.rejected_count + self.insufficient_count != self.cohort_size:
            raise FundamentalsError("disposition counts must sum to cohort_size")
        if self.delisted_later_count < 0 or self.delisted_later_count > self.cohort_size:
            raise FundamentalsError("delisted_later_count out of range")


def compute_roce(statement: AnnualFundamental) -> Decimal | None:
    """ROCE = EBIT / average(equity + debt - cash); returns None if inputs/denominator invalid."""
    if (
        statement.ebit is None
        or statement.equity_open is None
        or statement.equity_close is None
        or statement.debt_open is None
        or statement.debt_close is None
        or statement.cash_open is None
        or statement.cash_close is None
    ):
        return None
    cap_open = statement.equity_open + statement.debt_open - statement.cash_open
    cap_close = statement.equity_close + statement.debt_close - statement.cash_close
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


def _is_visible_at(statement: AnnualFundamental, cutoff_utc: datetime) -> bool:
    if statement.quarantined:
        return False
    if statement.superseded and statement.superseded_at is None:
        return False
    if statement.known_at.astimezone(UTC) > cutoff_utc:
        return False
    return not (
        statement.superseded_at is not None
        and statement.superseded_at.astimezone(UTC) <= cutoff_utc
    )


def _select_point_in_time_by_basis(
    statements: Iterable[AnnualFundamental],
    *,
    isin: str,
    as_of: datetime,
    exchange: Exchange | None = None,
) -> dict[tuple[int, AccountingBasis], AnnualFundamental]:
    """Select latest visible statement per ``(fiscal_year, basis)`` at ``as_of``."""
    _require_aware("as_of", as_of)
    if not isin_is_valid(isin):
        raise FundamentalsError("invalid ISIN")
    cutoff_utc = as_of.astimezone(UTC)
    selected: dict[tuple[int, AccountingBasis], AnnualFundamental] = {}
    for stmt in statements:
        if stmt.isin != isin:
            continue
        if exchange is not None and stmt.exchange != exchange:
            continue
        if not _is_visible_at(stmt, cutoff_utc):
            continue
        key = (stmt.fiscal_year, stmt.basis)
        existing = selected.get(key)
        if existing is None:
            selected[key] = stmt
            continue
        stmt_rank = (stmt.known_at.astimezone(UTC), stmt.exchange)
        existing_rank = (existing.known_at.astimezone(UTC), existing.exchange)
        if stmt_rank > existing_rank:
            selected[key] = stmt
    return selected


def select_point_in_time_fundamentals(
    statements: Iterable[AnnualFundamental],
    *,
    isin: str,
    as_of: datetime,
    exchange: Exchange | None = None,
) -> dict[int, AnnualFundamental]:
    """Select latest non-quarantined statement per fiscal year known at ``as_of``.

    Prefers consolidated over standalone when both are public at ``as_of``.
    """
    by_basis = _select_point_in_time_by_basis(statements, isin=isin, as_of=as_of, exchange=exchange)
    by_year: dict[int, AnnualFundamental] = {}
    for (fy, basis), stmt in by_basis.items():
        existing = by_year.get(fy)
        if existing is None:
            by_year[fy] = stmt
            continue
        stmt_rank = (
            1 if basis == "consolidated" else 0,
            stmt.known_at.astimezone(UTC),
            stmt.exchange,
        )
        existing_rank = (
            1 if existing.basis == "consolidated" else 0,
            existing.known_at.astimezone(UTC),
            existing.exchange,
        )
        if stmt_rank > existing_rank:
            by_year[fy] = stmt
    return by_year


def _later_delisted(master: SecurityMaster, isin: str, exchange: Exchange, after: date) -> bool:
    security = master.get(isin)
    return any(
        event.exchange == exchange and event.kind == "delisted" and event.effective_on > after
        for event in security.events
    )


def _select_matched_pair(
    by_basis: dict[tuple[int, AccountingBasis], AnnualFundamental],
    year: int,
) -> tuple[AnnualFundamental | None, AnnualFundamental | None, str | None]:
    """Return a same-basis ``(curr, prev)`` pair, preferring consolidated over standalone."""
    for basis in ("consolidated", "standalone"):
        curr = by_basis.get((year, basis))
        prev = by_basis.get((year - 1, basis))
        if curr is not None and prev is not None:
            return curr, prev, None

    curr_any = by_basis.get((year, "consolidated")) or by_basis.get((year, "standalone"))
    prev_any = by_basis.get((year - 1, "consolidated")) or by_basis.get((year - 1, "standalone"))
    if curr_any is not None and prev_any is not None and curr_any.basis != prev_any.basis:
        return (
            curr_any,
            None,
            "cross-basis comparison requires explicit reconciliation",
        )
    return curr_any, None, "missing current or prior fiscal-year filing at as_of"


def _evaluate_return_hurdle(
    curr: AnnualFundamental,
    *,
    year_metric: Literal["roce", "roe"],
    min_return: Decimal,
) -> tuple[Decimal | None, bool | None, str | None]:
    """Return ``(return_value, passed_or_none, failure_or_missing_reason)``."""
    if year_metric == "roe":
        if curr.equity_open is None or curr.equity_close is None:
            return None, None, "missing equity inputs for ROE"
        avg_eq = (curr.equity_open + curr.equity_close) / Decimal("2")
        if avg_eq <= 0:
            return None, False, "non-positive average equity"
        ret_val = curr.pat / avg_eq
        return ret_val, ret_val >= min_return, None

    if (
        curr.ebit is None
        or curr.equity_open is None
        or curr.equity_close is None
        or curr.debt_open is None
        or curr.debt_close is None
        or curr.cash_open is None
        or curr.cash_close is None
    ):
        return None, None, "missing capital employed inputs for ROCE"
    cap_open = curr.equity_open + curr.debt_open - curr.cash_open
    cap_close = curr.equity_close + curr.debt_close - curr.cash_close
    avg_cap = (cap_open + cap_close) / Decimal("2")
    if avg_cap <= 0:
        if curr.ebit <= 0:
            return None, False, "non-positive EBIT on non-positive average capital employed"
        return None, None, "non-positive average capital employed with positive EBIT"
    ret_val = curr.ebit / avg_cap
    return ret_val, ret_val >= min_return, None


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
    _require_aware("as_of", as_of)
    _require_plain_int("years", years)
    _require_plain_int("end_fiscal_year", end_fiscal_year)
    _require_finite("min_growth", min_growth)
    _require_finite("min_return", min_return)
    if years < 1 or years > MAX_COFFEE_CAN_YEARS:
        raise FundamentalsError(f"years must be between 1 and {MAX_COFFEE_CAN_YEARS}")
    if end_fiscal_year < 1990 or end_fiscal_year > 2099:
        raise FundamentalsError("end_fiscal_year must be between 1990 and 2099")
    if not isin_is_valid(isin):
        raise FundamentalsError("invalid ISIN")

    as_of_ist_date = as_of.astimezone(IST).date()
    listed_now = master.is_listed(isin, exchange, as_of_ist_date)
    later_delisted = _later_delisted(master, isin, exchange, as_of_ist_date)

    by_basis = _select_point_in_time_by_basis(statements, isin=isin, as_of=as_of, exchange=exchange)
    target_years = tuple(range(end_fiscal_year - years + 1, end_fiscal_year + 1))

    # Infer sector template from latest visible filing; default general.
    sector_kind: CompanySectorKind = "general"
    for yr in reversed(target_years):
        latest_stmt = by_basis.get((yr, "consolidated")) or by_basis.get((yr, "standalone"))
        if latest_stmt is not None:
            sector_kind = latest_stmt.sector_kind
            break

    yearly: list[YearlyCoffeeCanCheck] = []
    failed_years: list[int] = []
    missing_years: list[int] = []
    growth_samples: list[Decimal] = []
    return_samples: list[tuple[Literal["roce", "roe"], Decimal]] = []

    default_metric: Literal["roce", "roe"] = "roe" if sector_kind in {"bank", "nbfc"} else "roce"

    for yr in target_years:
        curr, prev, pair_issue = _select_matched_pair(by_basis, yr)
        if curr is None or prev is None:
            year_metric: Literal["roce", "roe"] = (
                ("roe" if curr.sector_kind in {"bank", "nbfc"} else "roce")
                if curr is not None
                else default_metric
            )
            ret_val: Decimal | None = None
            ret_ok: bool | None = None
            ret_reason: str | None = None
            if curr is not None:
                ret_val, ret_ok, ret_reason = _evaluate_return_hurdle(
                    curr, year_metric=year_metric, min_return=min_return
                )
            if ret_ok is False:
                failed_years.append(yr)
                reason = ret_reason or f"return={ret_val:.4f} (min {min_return})"
                yearly.append(
                    YearlyCoffeeCanCheck(
                        fiscal_year=yr,
                        basis_used=curr.basis if curr is not None else None,
                        revenue_growth=None,
                        return_metric_name=year_metric,
                        return_value=ret_val,
                        passed=False,
                        reason=reason,
                    )
                )
                continue

            missing_years.append(yr)
            yearly.append(
                YearlyCoffeeCanCheck(
                    fiscal_year=yr,
                    basis_used=curr.basis if curr is not None else None,
                    revenue_growth=None,
                    return_metric_name=year_metric,
                    return_value=ret_val,
                    passed=None,
                    reason=pair_issue or "missing current or prior fiscal-year filing at as_of",
                )
            )
            continue

        year_metric = "roe" if curr.sector_kind in {"bank", "nbfc"} else "roce"
        ret_val, ret_ok, ret_reason = _evaluate_return_hurdle(
            curr, year_metric=year_metric, min_return=min_return
        )
        growth: Decimal | None = None
        growth_ok: bool | None = None
        if prev.revenue > 0:
            growth = (curr.revenue - prev.revenue) / prev.revenue
            growth_samples.append(growth)
            growth_ok = growth >= min_growth
        if ret_val is not None:
            return_samples.append((year_metric, ret_val))

        if growth_ok is False or ret_ok is False:
            failed_years.append(yr)
            parts: list[str] = []
            if growth is not None:
                parts.append(f"growth={growth:.4f} (min {min_growth})")
            else:
                parts.append("non-positive base revenue")
            if ret_val is not None:
                parts.append(f"return={ret_val:.4f} (min {min_return})")
            elif ret_reason is not None:
                parts.append(ret_reason)
            yearly.append(
                YearlyCoffeeCanCheck(
                    fiscal_year=yr,
                    basis_used=curr.basis,
                    revenue_growth=growth,
                    return_metric_name=year_metric,
                    return_value=ret_val,
                    passed=False,
                    reason="; ".join(parts),
                )
            )
            continue

        if growth_ok is None or ret_ok is None:
            missing_years.append(yr)
            reason_parts = []
            if growth_ok is None:
                reason_parts.append("non-positive base revenue")
            if ret_ok is None:
                reason_parts.append(ret_reason or "unavailable capital metric")
            yearly.append(
                YearlyCoffeeCanCheck(
                    fiscal_year=yr,
                    basis_used=curr.basis,
                    revenue_growth=growth,
                    return_metric_name=year_metric,
                    return_value=ret_val,
                    passed=None,
                    reason="; ".join(reason_parts),
                )
            )
            continue

        yearly.append(
            YearlyCoffeeCanCheck(
                fiscal_year=yr,
                basis_used=curr.basis,
                revenue_growth=growth,
                return_metric_name=year_metric,
                return_value=ret_val,
                passed=True,
                reason="passed annual thresholds",
            )
        )

    mean_growth = (
        sum(growth_samples, Decimal("0")) / Decimal(len(growth_samples)) if growth_samples else None
    )
    metric_kinds = {kind for kind, _ in return_samples}
    mean_return = (
        sum((val for _, val in return_samples), Decimal("0")) / Decimal(len(return_samples))
        if return_samples and len(metric_kinds) == 1
        else None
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
    _require_aware("as_of", as_of)
    _require_plain_int("years", years)
    _require_plain_int("end_fiscal_year", end_fiscal_year)
    if years < 1 or years > MAX_COFFEE_CAN_YEARS:
        raise FundamentalsError(f"years must be between 1 and {MAX_COFFEE_CAN_YEARS}")
    if end_fiscal_year < 1990 or end_fiscal_year > 2099:
        raise FundamentalsError("end_fiscal_year must be between 1990 and 2099")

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
