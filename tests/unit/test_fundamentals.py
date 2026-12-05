"""Point-in-time fundamentals and Coffee Can screen tests (T1.4 / Chapter 34 L13)."""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from datetime import date, datetime
from decimal import Decimal

import pytest

from sanjaya.engines.fundamentals import (
    AnnualFundamental,
    FundamentalsError,
    cash_conversion,
    compute_roce,
    compute_roe,
    evaluate_coffee_can,
    run_coffee_can_cohort,
    select_point_in_time_fundamentals,
)
from sanjaya.ingest.exchange.eod import IST
from sanjaya.secmaster import (
    LifecycleEvent,
    NamePeriod,
    Security,
    SecurityMaster,
    SymbolPeriod,
)

ISIN_ELIGIBLE = "INE002A01018"  # Delisted later in 2020 (must stay in frozen 2015 cohort).
ISIN_AVG_FAIL = "INE009A01021"  # Passes 9/10 years strongly, fails 1 year.
ISIN_MISSING = "INE467B01029"  # Missing 1 required filing (insufficient evidence).
ISIN_FUTURE = "INE040A01034"  # Listed only in 2017 (excluded from 2015 cohort).


def _build_series(
    isin: str,
    *,
    years: range = range(2004, 2015),
    growth: Decimal = Decimal("0.15"),
    override_growth: dict[int, Decimal] | None = None,
    override_ebit_ratio: dict[int, Decimal] | None = None,
    skip_years: AbstractSet[int] = frozenset(),
    quarantine_years: AbstractSet[int] = frozenset(),
    sector_kind: str = "general",
    basis: str = "consolidated",
) -> list[AnnualFundamental]:
    overrides_g = override_growth or {}
    overrides_e = override_ebit_ratio or {}
    rev = Decimal("1000")
    records: list[AnnualFundamental] = []
    for fy in years:
        if fy > years.start:
            g = overrides_g.get(fy, growth)
            rev = (rev * (Decimal("1") + g)).quantize(Decimal("0.0001"))
        if fy in skip_years:
            continue
        ret_factor = overrides_e.get(fy, Decimal("0.25"))
        # Average capital employed = 1000 + 0 - 0 = 1000 => EBIT = ret_factor * 1000.
        ebit = (ret_factor * Decimal("1000")).quantize(Decimal("0.0001"))
        pat = (ret_factor * Decimal("800")).quantize(Decimal("0.0001"))
        records.append(
            AnnualFundamental(
                isin=isin,
                exchange="NSE",
                fiscal_year=fy,
                period_start=date(fy - 1, 4, 1),
                period_end=date(fy, 3, 31),
                basis=basis,  # type: ignore[arg-type]
                sector_kind=sector_kind,  # type: ignore[arg-type]
                known_at=datetime(fy, 5, 25, 16, 0, tzinfo=IST),
                quarantined=fy in quarantine_years,
                revenue=rev,
                ebit=ebit,
                pat=pat,
                operating_cash_flow=ebit,
                ebitda=ebit,
                equity_open=Decimal("800"),
                equity_close=Decimal("1000"),
                debt_open=Decimal("100"),
                debt_close=Decimal("100"),
                cash_open=Decimal("0"),
                cash_close=Decimal("0"),
            )
        )
    return records


def _cohort_master() -> SecurityMaster:
    return SecurityMaster(
        [
            Security(
                isin=ISIN_ELIGIBLE,
                names=(NamePeriod(name="Compounder Co", valid_from=date(2000, 1, 1)),),
                symbols=(
                    SymbolPeriod(
                        symbol="CMPND",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2000, 1, 1),
                        valid_to=date(2020, 6, 30),
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2000, 1, 1)),
                    LifecycleEvent(kind="delisted", exchange="NSE", effective_on=date(2020, 7, 1)),
                ),
            ),
            Security(
                isin=ISIN_AVG_FAIL,
                names=(NamePeriod(name="Average Trap Ltd", valid_from=date(2000, 1, 1)),),
                symbols=(
                    SymbolPeriod(
                        symbol="AVGT",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2000, 1, 1),
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2000, 1, 1)),
                ),
            ),
            Security(
                isin=ISIN_MISSING,
                names=(NamePeriod(name="Missing Filing Ltd", valid_from=date(2000, 1, 1)),),
                symbols=(
                    SymbolPeriod(
                        symbol="MISS",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2000, 1, 1),
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2000, 1, 1)),
                ),
            ),
            Security(
                isin=ISIN_FUTURE,
                names=(NamePeriod(name="Future Listed Ltd", valid_from=date(2017, 1, 1)),),
                symbols=(
                    SymbolPeriod(
                        symbol="FUTR",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2017, 1, 1),
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2017, 1, 1)),
                ),
            ),
        ]
    )


def test_point_in_time_consolidated_preference_and_ratios() -> None:
    standalone_2014 = AnnualFundamental(
        isin=ISIN_AVG_FAIL,
        exchange="NSE",
        fiscal_year=2014,
        period_start=date(2013, 4, 1),
        period_end=date(2014, 3, 31),
        basis="standalone",
        known_at=datetime(2014, 5, 15, 16, 0, tzinfo=IST),
        revenue=Decimal("1000"),
        ebit=Decimal("250"),
        pat=Decimal("180"),
        operating_cash_flow=Decimal("240"),
        ebitda=Decimal("300"),
        equity_open=Decimal("700"),
        equity_close=Decimal("900"),
        debt_open=Decimal("200"),
        debt_close=Decimal("200"),
        cash_open=Decimal("0"),
        cash_close=Decimal("0"),
    )
    consolidated_2014 = standalone_2014.model_copy(
        update={
            "basis": "consolidated",
            "known_at": datetime(2014, 5, 25, 16, 0, tzinfo=IST),
            "revenue": Decimal("1500"),
        }
    )
    future_restatement = consolidated_2014.model_copy(
        update={"known_at": datetime(2015, 2, 1, 16, 0, tzinfo=IST), "revenue": Decimal("1450")}
    )

    at_may20 = select_point_in_time_fundamentals(
        [standalone_2014, consolidated_2014, future_restatement],
        isin=ISIN_AVG_FAIL,
        as_of=datetime(2014, 5, 20, 12, 0, tzinfo=IST),
    )
    assert at_may20[2014].basis == "standalone"

    at_jan2015 = select_point_in_time_fundamentals(
        [standalone_2014, consolidated_2014, future_restatement],
        isin=ISIN_AVG_FAIL,
        as_of=datetime(2015, 1, 1, 9, 0, tzinfo=IST),
    )
    assert at_jan2015[2014].basis == "consolidated"
    assert at_jan2015[2014].revenue == Decimal("1500")

    # avg capital = (700+200 + 900+200)/2 = 1000; avg eq = 800
    assert compute_roce(standalone_2014) == Decimal("0.25")
    assert compute_roe(standalone_2014) == Decimal("0.225")
    assert cash_conversion(standalone_2014) == Decimal("0.8")


def test_l13_one_failed_year_rejects_high_average_and_missing_is_insufficient() -> None:
    master = _cohort_master()
    as_of = datetime(2015, 1, 1, 9, 0, tzinfo=IST)

    # 9 years of +30% revenue growth & 30% ROCE, plus FY2010 at +9.5% growth -> REJECTED.
    avg_trap_series = _build_series(
        ISIN_AVG_FAIL,
        growth=Decimal("0.30"),
        override_growth={2010: Decimal("0.095")},
        override_ebit_ratio={fy: Decimal("0.30") for fy in range(2005, 2015)},
    )
    eval_fail = evaluate_coffee_can(
        master,
        avg_trap_series,
        isin=ISIN_AVG_FAIL,
        exchange="NSE",
        as_of=as_of,
        end_fiscal_year=2014,
    )
    assert eval_fail.disposition == "rejected"
    assert eval_fail.failed_years == (2010,)
    assert eval_fail.missing_years == ()
    assert eval_fail.mean_revenue_growth is not None
    assert eval_fail.mean_revenue_growth > Decimal("0.25")
    assert eval_fail.mean_return_on_capital == Decimal("0.30")

    # Missing/quarantined filing -> insufficient_evidence (not eligible).
    missing_series = _build_series(ISIN_MISSING, quarantine_years={2009})
    eval_miss = evaluate_coffee_can(
        master,
        missing_series,
        isin=ISIN_MISSING,
        exchange="NSE",
        as_of=as_of,
        end_fiscal_year=2014,
    )
    assert eval_miss.disposition == "insufficient_evidence"
    # Skipping FY2009 makes both FY2009 (current missing) and FY2010 (prior missing) uncomputable.
    assert eval_miss.missing_years == (2009, 2010)


def test_lender_uses_roe_and_frozen_cohort_retains_later_delistings() -> None:
    master = _cohort_master()
    cohort_day = date(2015, 1, 1)
    as_of = datetime(2015, 1, 1, 9, 0, tzinfo=IST)

    # Compounder (bank) passes every year via ROE = PAT / avg_equity = (0.25*800)/900 = 0.2222...
    # while debt is None (lender path ignores ROCE debt requirement).
    bank_series = [
        item.model_copy(
            update={"sector_kind": "bank", "ebit": None, "debt_open": None, "debt_close": None}
        )
        for item in _build_series(ISIN_ELIGIBLE, growth=Decimal("0.15"))
    ]
    fail_series = _build_series(
        ISIN_AVG_FAIL,
        growth=Decimal("0.25"),
        override_ebit_ratio={2012: Decimal("0.14")},
    )
    miss_series = _build_series(ISIN_MISSING, skip_years={2008})
    future_series = _build_series(ISIN_FUTURE, years=range(2017, 2025))

    summary = run_coffee_can_cohort(
        master,
        [*bank_series, *fail_series, *miss_series, *future_series],
        exchange="NSE",
        cohort_date=cohort_day,
        as_of=as_of,
        end_fiscal_year=2014,
    )
    # ISIN_FUTURE excluded from 2015 cohort; ISIN_ELIGIBLE retained despite 2020 delisting.
    assert summary.cohort_size == 3
    assert summary.eligible_count == 1
    assert summary.rejected_count == 1
    assert summary.insufficient_count == 1
    assert summary.delisted_later_count == 1
    assert summary.eligible_rate == Decimal("1") / Decimal("3")
    assert summary.insufficient_rate == Decimal("1") / Decimal("3")
    by_isin = {item.isin: item for item in summary.evaluations}
    assert by_isin[ISIN_ELIGIBLE].later_delisted is True
    assert by_isin[ISIN_ELIGIBLE].sector_kind == "bank"
    assert by_isin[ISIN_ELIGIBLE].yearly_checks[-1].return_metric_name == "roe"


def test_invalid_fundamental_timestamps_refused() -> None:
    with pytest.raises(ValueError, match="known_at"):
        AnnualFundamental(
            isin=ISIN_ELIGIBLE,
            exchange="NSE",
            fiscal_year=2025,
            period_start=date(2024, 4, 1),
            period_end=date(2025, 3, 31),
            basis="consolidated",
            known_at=datetime(2025, 3, 30, 10, 0, tzinfo=IST),
            revenue=Decimal("100"),
            pat=Decimal("10"),
        )


def test_fundamentals_hardening_cross_basis_temporal_supersession_and_distressed_rejection() -> (
    None
):
    master = _cohort_master()
    as_of = datetime(2015, 6, 1, 9, 0, tzinfo=IST)

    # 1. Cross-basis pair (FY2013 standalone vs FY2014 consolidated) must NOT compute fake growth.
    standalone_2013 = AnnualFundamental(
        isin=ISIN_AVG_FAIL,
        exchange="NSE",
        fiscal_year=2013,
        period_start=date(2012, 4, 1),
        period_end=date(2013, 3, 31),
        basis="standalone",
        known_at=datetime(2013, 5, 25, 16, 0, tzinfo=IST),
        revenue=Decimal("1000"),
        ebit=Decimal("250"),
        pat=Decimal("180"),
        equity_open=Decimal("800"),
        equity_close=Decimal("1000"),
        debt_open=Decimal("100"),
        debt_close=Decimal("100"),
        cash_open=Decimal("0"),
        cash_close=Decimal("0"),
    )
    consolidated_2014 = AnnualFundamental(
        isin=ISIN_AVG_FAIL,
        exchange="NSE",
        fiscal_year=2014,
        period_start=date(2013, 4, 1),
        period_end=date(2014, 3, 31),
        basis="consolidated",
        known_at=datetime(2014, 5, 25, 16, 0, tzinfo=IST),
        revenue=Decimal("2000"),
        ebit=Decimal("500"),
        pat=Decimal("360"),
        equity_open=Decimal("800"),
        equity_close=Decimal("1000"),
        debt_open=Decimal("100"),
        debt_close=Decimal("100"),
        cash_open=Decimal("0"),
        cash_close=Decimal("0"),
    )
    cross_eval = evaluate_coffee_can(
        master,
        [standalone_2013, consolidated_2014],
        isin=ISIN_AVG_FAIL,
        exchange="NSE",
        as_of=as_of,
        end_fiscal_year=2014,
        years=1,
    )
    assert cross_eval.disposition == "insufficient_evidence"
    assert "cross-basis" in cross_eval.yearly_checks[0].reason

    # 2. Missing cash_open/cash_close returns None from compute_roce (no silent zero substitution).
    no_cash = consolidated_2014.model_copy(update={"cash_open": None, "cash_close": None})
    assert compute_roce(no_cash) is None

    # 3. Temporal superseded_at preserves earlier vintage before superseded_at and hides it after.
    orig_2014 = consolidated_2014.model_copy(
        update={
            "superseded_at": datetime(2015, 2, 1, 12, 0, tzinfo=IST),
            "revenue": Decimal("1800"),
        }
    )
    before_sup = select_point_in_time_fundamentals(
        [orig_2014], isin=ISIN_AVG_FAIL, as_of=datetime(2015, 1, 15, 12, 0, tzinfo=IST)
    )
    after_sup = select_point_in_time_fundamentals(
        [orig_2014], isin=ISIN_AVG_FAIL, as_of=datetime(2015, 2, 2, 12, 0, tzinfo=IST)
    )
    assert 2014 in before_sup
    assert 2014 not in after_sup

    # 4. Distressed negative equity rejects lender rather than classifying insufficient_evidence.
    distressed_bank_2013 = standalone_2013.model_copy(
        update={"sector_kind": "bank", "basis": "consolidated"}
    )
    distressed_bank_2014 = consolidated_2014.model_copy(
        update={
            "sector_kind": "bank",
            "equity_open": Decimal("-100"),
            "equity_close": Decimal("-200"),
            "pat": Decimal("-50"),
        }
    )
    distressed_eval = evaluate_coffee_can(
        master,
        [distressed_bank_2013, distressed_bank_2014],
        isin=ISIN_AVG_FAIL,
        exchange="NSE",
        as_of=as_of,
        end_fiscal_year=2014,
        years=1,
    )
    assert distressed_eval.disposition == "rejected"
    assert distressed_eval.failed_years == (2014,)

    # 5. Naive as_of and bool years are rejected cleanly.
    with pytest.raises(FundamentalsError, match="timezone-aware"):
        select_point_in_time_fundamentals(
            [consolidated_2014], isin=ISIN_AVG_FAIL, as_of=datetime(2015, 1, 1, 9, 0)
        )
    with pytest.raises(FundamentalsError, match="not bool"):
        evaluate_coffee_can(
            master,
            [consolidated_2014],
            isin=ISIN_AVG_FAIL,
            exchange="NSE",
            as_of=as_of,
            end_fiscal_year=2014,
            years=True,
        )
