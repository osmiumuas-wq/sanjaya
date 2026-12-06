"""Unit tests for Chapter 34.3 frozen operational forecast baselines (L15)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.research.forecast_baselines import (
    ForecastBaselineError,
    FrozenBaselineSpec,
    ImmutableForecastArchive,
    PairedForecastEntry,
    compare_against_frozen_baseline,
    generate_baseline_forecasts,
)

T0 = datetime(2026, 4, 1, 9, 0, tzinfo=UTC)


def test_l15_quarterly_seasonal_naive_matches_year_ago_and_blocks_nonseasonal_abuse() -> None:
    """Quarterly repeating pattern matches year-ago baseline exactly; rejects nonseasonal force."""
    with pytest.raises(ValidationError, match="nonseasonal"):
        FrozenBaselineSpec(
            baseline_id="bad-seasonal",
            baseline_kind="seasonal_naive",
            target_definition="daily_realised_volatility",
            target_seasonality="nonseasonal",
            seasonal_period=4,
            frozen_at=T0,
        )

    spec = FrozenBaselineSpec(
        baseline_id="qtr-seasonal-naive",
        baseline_kind="seasonal_naive",
        target_definition="quarterly_revenue_inr_cr",
        target_seasonality="seasonal",
        seasonal_period=4,
        frozen_at=T0,
    )
    history = [
        Decimal("10"),
        Decimal("20"),
        Decimal("30"),
        Decimal("40"),
        Decimal("10"),
        Decimal("20"),
        Decimal("30"),
        Decimal("40"),
    ]
    preds = generate_baseline_forecasts(history, spec, horizons=(1, 2, 3, 4))
    assert preds == {
        1: Decimal("10"),
        2: Decimal("20"),
        3: Decimal("30"),
        4: Decimal("40"),
    }


def test_l15_archive_immutability_mismatched_masks_refused_and_horizon_coverage_reported() -> None:
    """Later revisions cannot overwrite historical forecasts; aligns origins/horizons/masks."""
    archive = ImmutableForecastArchive()
    archive.record_forecast(
        entity_id="CO-01",
        target_definition="annual_eps_inr",
        origin_at=T0,
        horizon=1,
        forecast_value=Decimal("25.50"),
        recorded_at=T0,
    )
    with pytest.raises(ForecastBaselineError, match="cannot rewrite archived forecast"):
        archive.record_forecast(
            entity_id="CO-01",
            target_definition="annual_eps_inr",
            origin_at=T0,
            horizon=1,
            forecast_value=Decimal("28.00"),
            recorded_at=T0 + timedelta(days=90),
        )

    spec = FrozenBaselineSpec(
        baseline_id="rw-last-value",
        baseline_kind="last_value",
        target_definition="annual_eps_inr",
        target_seasonality="nonseasonal",
        frozen_at=T0,
    )
    entries = (
        PairedForecastEntry(
            entry_id="e-h1-mature",
            entity_id="CO-01",
            target_definition="annual_eps_inr",
            origin_at=T0,
            horizon=1,
            matured=True,
            candidate_target_definition="annual_eps_inr",
            candidate_origin_at=T0,
            candidate_horizon=1,
            candidate_matured=True,
            candidate_forecast=Decimal("27"),
            baseline_forecast=Decimal("25"),
            realised_value=Decimal("28"),
        ),
        PairedForecastEntry(
            entry_id="e-h1-immature",
            entity_id="CO-02",
            target_definition="annual_eps_inr",
            origin_at=T0,
            horizon=1,
            matured=False,
            candidate_target_definition="annual_eps_inr",
            candidate_origin_at=T0,
            candidate_horizon=1,
            candidate_matured=False,
            candidate_forecast=Decimal("15"),
            baseline_forecast=Decimal("14"),
            realised_value=None,
        ),
    )
    rep = compare_against_frozen_baseline(entries, spec=spec)
    assert rep.total_entries == 2
    assert rep.total_matured == 1
    assert rep.overall_coverage == Decimal("0.5")
    h1 = rep.by_horizon[1]
    assert h1.matured_count == 1
    assert h1.coverage == Decimal("0.5")
    assert h1.candidate_mae == Decimal("1")
    assert h1.baseline_mae == Decimal("3")
    assert h1.mae_improvement == Decimal("2")

    # Mismatched origin date between candidate and baseline is rejected immediately!
    mismatched = entries[0].model_copy(update={"candidate_origin_at": T0 + timedelta(days=1)})
    with pytest.raises(ForecastBaselineError, match="as-of origin mismatch"):
        compare_against_frozen_baseline((mismatched,), spec=spec)
