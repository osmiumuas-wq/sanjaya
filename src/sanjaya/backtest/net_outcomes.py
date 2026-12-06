"""L16 comparable net outcomes, Carino multi-period attribution, and impairment labels."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
RateDecimal = Annotated[Decimal, Field(gt=-1, allow_inf_nan=False)]

ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class NetOutcomeError(ValueError):
    """Mismatched twin flow/date/currency, unverified policy, or reconciliation break."""


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise NetOutcomeError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise NetOutcomeError(f"{name} cannot be negative")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class NetOutcomePeriod(_Record):
    """One valuation period comparing paper portfolio against an identical-twin index."""

    period_id: Ref
    valuation_date: date
    benchmark_valuation_date: date
    currency: Currency
    benchmark_currency: Currency
    portfolio_start_capital: PositiveDecimal
    portfolio_gross_end_capital: PositiveDecimal
    portfolio_external_flow: FiniteDecimal = ZERO
    fees_and_costs: NonNegativeDecimal = ZERO
    taxes: NonNegativeDecimal = ZERO
    benchmark_start_capital: PositiveDecimal
    benchmark_gross_end_capital: PositiveDecimal
    benchmark_external_flow: FiniteDecimal = ZERO
    inflation_rate: RateDecimal
    inflation_series_licensed_verified: StrictBool
    inflation_source_ref: Ref
    tax_policy_dated_verified: StrictBool
    tax_policy_ref: Ref

    @model_validator(mode="after")
    def _validate_twin_comparability_and_verification(self) -> Self:
        if self.valuation_date != self.benchmark_valuation_date:
            raise ValueError("portfolio and benchmark valuation_date must be identical")
        if self.currency != self.benchmark_currency:
            raise ValueError("portfolio and benchmark currency must be identical")
        if self.portfolio_external_flow != self.benchmark_external_flow:
            raise ValueError("portfolio and benchmark external_flow must be identical")
        if not self.inflation_series_licensed_verified:
            raise ValueError("inflation series must be licensed and verified")
        if not self.tax_policy_dated_verified:
            raise ValueError("tax policy must be dated and verified")
        net_end = self.portfolio_gross_end_capital - self.fees_and_costs - self.taxes
        if net_end <= ZERO:
            raise ValueError("net ending capital after costs and taxes must stay positive")
        return self


@dataclass(frozen=True)
class PeriodOutcomeBreakdown:
    """Single-period decomposition separating gross, cost, tax, twin, active, and real return."""

    period_id: str
    valuation_date: date
    currency: str
    gross_end_capital: Decimal
    net_end_capital: Decimal
    gross_return: Decimal
    cost_drag: Decimal
    tax_drag: Decimal
    net_return: Decimal
    benchmark_return: Decimal
    active_return: Decimal
    tracking_difference: Decimal
    inflation_rate: Decimal
    real_net_return: Decimal


@dataclass(frozen=True)
class NetOutcomeReport:
    """Multi-period comparable net report with Carino linking and impairment separation."""

    currency: str
    linking_method: Literal["carino_logarithmic"]
    period_breakdowns: tuple[PeriodOutcomeBreakdown, ...]
    cumulative_gross_return: Decimal
    cumulative_net_return: Decimal
    cumulative_benchmark_return: Decimal
    cumulative_active_return: Decimal
    cumulative_real_net_return: Decimal
    linked_gross_active_contribution: Decimal
    linked_cost_drag_contribution: Decimal
    linked_tax_drag_contribution: Decimal
    reconciliation_residual: Decimal
    attribution_reconciled: bool
    benchmark_lag_labelled: bool
    business_impairment_labelled: bool
    formal_demotion_triggered: bool
    formal_demotion_rules_binding: bool

    def __post_init__(self) -> None:
        if self.formal_demotion_rules_binding is not True:
            raise NetOutcomeError("formal demotion rules must always remain binding")
        if not self.attribution_reconciled:
            raise NetOutcomeError("multi-period attribution failed reconciliation tolerance")
        object.__setattr__(self, "period_breakdowns", tuple(self.period_breakdowns))


def evaluate_comparable_net_outcomes(
    periods: Sequence[NetOutcomePeriod],
    *,
    tolerance: Decimal = Decimal("0.000001"),
    benchmark_lag_labelled: bool = False,
    business_impairment_labelled: bool = False,
    formal_demotion_triggered: bool = False,
) -> NetOutcomeReport:
    """Separate gross, cost, tax, twin active, and real returns with Carino linking."""
    _check_finite(tolerance, "tolerance", non_negative=True)
    if not isinstance(benchmark_lag_labelled, bool) or not isinstance(
        business_impairment_labelled, bool
    ):
        raise NetOutcomeError(
            "benchmark_lag_labelled and business_impairment_labelled must be bool"
        )
    if not isinstance(formal_demotion_triggered, bool):
        raise NetOutcomeError("formal_demotion_triggered must be bool")
    if not periods:
        raise NetOutcomeError("periods cannot be empty")
    val_periods = [NetOutcomePeriod.model_validate(p) for p in periods]
    if len({p.period_id for p in val_periods}) != len(val_periods):
        raise NetOutcomeError("duplicate period_id in periods")
    currencies = {p.currency for p in val_periods}
    if len(currencies) != 1:
        raise NetOutcomeError("all periods in one net-outcome series must share one currency")
    currency = next(iter(currencies))

    breakdowns: list[PeriodOutcomeBreakdown] = []
    with localcontext(_CTX):
        cum_gross_factor = ONE
        cum_net_factor = ONE
        cum_bench_factor = ONE
        cum_inf_factor = ONE

        for p in val_periods:
            # Strip shared end-of-period external flow so investment return stays flow-comparable.
            adj_gross_end = p.portfolio_gross_end_capital - p.portfolio_external_flow
            net_end = p.portfolio_gross_end_capital - p.fees_and_costs - p.taxes
            adj_net_end = net_end - p.portfolio_external_flow
            adj_bench_end = p.benchmark_gross_end_capital - p.benchmark_external_flow

            if adj_gross_end <= ZERO or adj_net_end <= ZERO or adj_bench_end <= ZERO:
                raise NetOutcomeError(
                    f"flow-adjusted ending capital non-positive in {p.period_id!r}"
                )

            r_gross = (adj_gross_end - p.portfolio_start_capital) / p.portfolio_start_capital
            c_drag = p.fees_and_costs / p.portfolio_start_capital
            t_drag = p.taxes / p.portfolio_start_capital
            r_net = (adj_net_end - p.portfolio_start_capital) / p.portfolio_start_capital
            r_bench = (adj_bench_end - p.benchmark_start_capital) / p.benchmark_start_capital
            active = r_net - r_bench
            r_real = (ONE + r_net) / (ONE + p.inflation_rate) - ONE

            cum_gross_factor *= ONE + r_gross
            cum_net_factor *= ONE + r_net
            cum_bench_factor *= ONE + r_bench
            cum_inf_factor *= ONE + p.inflation_rate

            breakdowns.append(
                PeriodOutcomeBreakdown(
                    period_id=p.period_id,
                    valuation_date=p.valuation_date,
                    currency=p.currency,
                    gross_end_capital=p.portfolio_gross_end_capital,
                    net_end_capital=net_end,
                    gross_return=r_gross,
                    cost_drag=c_drag,
                    tax_drag=t_drag,
                    net_return=r_net,
                    benchmark_return=r_bench,
                    active_return=active,
                    tracking_difference=active,
                    inflation_rate=p.inflation_rate,
                    real_net_return=r_real,
                )
            )

        cum_gross = cum_gross_factor - ONE
        cum_net = cum_net_factor - ONE
        cum_bench = cum_bench_factor - ONE
        cum_active = cum_net - cum_bench
        cum_real = (cum_net_factor / cum_inf_factor) - ONE

        # Carino logarithmic linking: handles cumulative zero-active cases smoothly without NaN.
        if cum_active != ZERO:
            total_log_diff = cum_net_factor.ln() - cum_bench_factor.ln()
            k_global = total_log_diff / cum_active
        else:
            k_global = ONE / cum_net_factor

        linked_gross_active = ZERO
        linked_cost = ZERO
        linked_tax = ZERO
        for bd in breakdowns:
            diff_t = bd.net_return - bd.benchmark_return
            if diff_t != ZERO:
                log_diff_t = (ONE + bd.net_return).ln() - (ONE + bd.benchmark_return).ln()
                k_t = log_diff_t / diff_t
            else:
                k_t = ONE / (ONE + bd.net_return)
            w_t = k_t / k_global
            linked_gross_active += w_t * (bd.gross_return - bd.benchmark_return)
            linked_cost += w_t * (-bd.cost_drag)
            linked_tax += w_t * (-bd.tax_drag)

        reconciled_sum = linked_gross_active + linked_cost + linked_tax
        residual = abs(cum_active - reconciled_sum)
        reconciled = residual <= tolerance

    return NetOutcomeReport(
        currency=currency,
        linking_method="carino_logarithmic",
        period_breakdowns=tuple(breakdowns),
        cumulative_gross_return=cum_gross,
        cumulative_net_return=cum_net,
        cumulative_benchmark_return=cum_bench,
        cumulative_active_return=cum_active,
        cumulative_real_net_return=cum_real,
        linked_gross_active_contribution=linked_gross_active,
        linked_cost_drag_contribution=linked_cost,
        linked_tax_drag_contribution=linked_tax,
        reconciliation_residual=residual,
        attribution_reconciled=reconciled,
        benchmark_lag_labelled=benchmark_lag_labelled,
        business_impairment_labelled=business_impairment_labelled,
        formal_demotion_triggered=formal_demotion_triggered,
        formal_demotion_rules_binding=True,
    )
