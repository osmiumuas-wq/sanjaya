"""Unit tests for Chapter 34.3 Coffee Can screens, survivorship, and missingness (L13)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from sanjaya.backtest.screen_selection_bias import (
    AnnualFundamentalRow,
    CohortCompanyRecord,
    CuratedWinnerEntity,
    ScreenSelectionBiasError,
    assess_curated_winner_collection,
    freeze_and_evaluate_coffee_can_cohort,
)

T0 = datetime(2020, 4, 1, 9, 0, tzinfo=UTC)


def test_l13_coffee_can_rejects_single_failed_year_despite_high_average_and_keeps_missing() -> None:
    """Evaluates every annual check independently and preserves failed/delisted/missing firms."""
    # Passes both growth >= 10% and ROCE >= 15% in ALL 3 required years -> PASS.
    clean_winner = CohortCompanyRecord(
        entity_id="CO-WINNER",
        status="active",
        annual_rows=(
            AnnualFundamentalRow(
                fiscal_year=2021,
                filing_available=True,
                revenue_growth=Decimal("0.15"),
                roce=Decimal("0.20"),
            ),
            AnnualFundamentalRow(
                fiscal_year=2022,
                filing_available=True,
                revenue_growth=Decimal("0.12"),
                roce=Decimal("0.18"),
            ),
            AnnualFundamentalRow(
                fiscal_year=2023,
                filing_available=True,
                revenue_growth=Decimal("0.14"),
                roce=Decimal("0.22"),
            ),
        ),
        realised_return=Decimal("0.30"),
        baseline_return=Decimal("0.12"),
    )

    # High 3-year average (mean growth = 0.23, mean ROCE = 0.20) BUT fails FY2022 growth (0.04)!
    high_avg_one_miss = CohortCompanyRecord(
        entity_id="CO-HIGH-AVG-MISS",
        status="active",
        annual_rows=(
            AnnualFundamentalRow(
                fiscal_year=2021,
                filing_available=True,
                revenue_growth=Decimal("0.40"),
                roce=Decimal("0.20"),
            ),
            AnnualFundamentalRow(
                fiscal_year=2022,
                filing_available=True,
                revenue_growth=Decimal("0.04"),
                roce=Decimal("0.20"),
            ),
            AnnualFundamentalRow(
                fiscal_year=2023,
                filing_available=True,
                revenue_growth=Decimal("0.25"),
                roce=Decimal("0.20"),
            ),
        ),
        realised_return=Decimal("0.18"),
        baseline_return=Decimal("0.12"),
    )

    # Delisted firm with unavailable filing in 2023 -> 'insufficient_evidence', stays in cohort!
    delisted_missing = CohortCompanyRecord(
        entity_id="CO-DELISTED-GAP",
        status="delisted",
        annual_rows=(
            AnnualFundamentalRow(
                fiscal_year=2021,
                filing_available=True,
                revenue_growth=Decimal("0.18"),
                roce=Decimal("0.22"),
            ),
            AnnualFundamentalRow(
                fiscal_year=2022,
                filing_available=True,
                revenue_growth=Decimal("0.11"),
                roce=Decimal("0.16"),
            ),
            AnnualFundamentalRow(
                fiscal_year=2023,
                filing_available=False,
            ),
        ),
        realised_return=Decimal("-0.80"),
        baseline_return=Decimal("0.12"),
    )

    rep = freeze_and_evaluate_coffee_can_cohort(
        cohort_id="coffee-can-2020",
        event_date=T0,
        required_years=(2021, 2022, 2023),
        companies=(clean_winner, high_avg_one_miss, delisted_missing),
    )
    # All 3 firms remain in the denominator; insufficient is NOT eligible and NOT dropped!
    assert rep.frozen_cohort_count == 3
    assert rep.retained_delisted_or_failed_count == 1
    assert rep.passed_count == 1
    assert rep.failed_threshold_count == 1
    assert rep.insufficient_evidence_count == 1
    assert rep.insufficient_treated_as_eligible is False
    assert rep.insufficient_retained_in_denominator is True

    by_id = {o.entity_id: o for o in rep.outcomes}
    assert by_id["CO-WINNER"].verdict == "passed"
    assert by_id["CO-HIGH-AVG-MISS"].verdict == "failed_annual_threshold"
    assert by_id["CO-HIGH-AVG-MISS"].failed_despite_high_average is True
    assert by_id["CO-HIGH-AVG-MISS"].failed_years == (2022,)
    assert by_id["CO-DELISTED-GAP"].verdict == "insufficient_evidence"
    assert by_id["CO-DELISTED-GAP"].eligible_for_screen_portfolio is False
    assert by_id["CO-DELISTED-GAP"].missing_years == (2023,)

    # Baseline comparison vs predeclared equal-weight benchmark
    assert rep.passed_mean_return == Decimal("0.30")
    assert rep.passed_mean_baseline_return == Decimal("0.12")
    assert rep.passed_excess_vs_baseline == Decimal("0.18")
    assert rep.full_cohort_mean_return is not None


def test_l13_curated_winner_collection_never_claims_population_return_estimate() -> None:
    """Ex-post winner collections generate hypotheses only and reject population inference."""
    from sanjaya.backtest.screen_selection_bias import CuratedCollectionAssessment

    res = assess_curated_winner_collection(
        collection_id="100-baggers-reading",
        entities=(
            CuratedWinnerEntity(
                entity_id="COMP-A",
                realised_return=Decimal("10.0"),
                selection_basis="Curated retrospective multi-bagger study",
            ),
        ),
    )
    assert res.generates_hypotheses_only is True
    assert res.valid_population_return_estimate is False

    with pytest.raises(ScreenSelectionBiasError, match="population return estimates"):
        CuratedCollectionAssessment(
            collection_id="bad",
            sample_count=1,
            descriptive_sample_mean_return=Decimal("10.0"),
            generates_hypotheses_only=True,
            valid_population_return_estimate=True,
            reason="invalid",
        )
