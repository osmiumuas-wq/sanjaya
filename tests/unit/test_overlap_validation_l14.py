"""Unit tests for Chapter 34.3 label-interval purging, embargo, and holdout limits (L14)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.backtest.overlap_validation import (
    CumulativeHoldoutTracker,
    LabelledObservation,
    OverlapValidationError,
    build_purged_embargoed_split,
    intervals_overlap,
)

D0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def test_l14_interval_overlap_overlapping_touching_and_disjoint_under_both_conventions() -> None:
    """Tests overlapping, exactly touching, and disjoint intervals cleanly."""
    # Overlapping intervals under both conventions:
    assert (
        intervals_overlap(
            D0,
            D0 + timedelta(days=10),
            D0 + timedelta(days=5),
            D0 + timedelta(days=15),
            convention="closed",
        )
        is True
    )
    assert (
        intervals_overlap(
            D0,
            D0 + timedelta(days=10),
            D0 + timedelta(days=5),
            D0 + timedelta(days=15),
            convention="half_open_right",
        )
        is True
    )

    # Exactly touching ([D0, D0+10] vs [D0+10, D0+20]): overlaps under closed, disjoint half-open!
    assert (
        intervals_overlap(
            D0,
            D0 + timedelta(days=10),
            D0 + timedelta(days=10),
            D0 + timedelta(days=20),
            convention="closed",
        )
        is True
    )
    assert (
        intervals_overlap(
            D0,
            D0 + timedelta(days=10),
            D0 + timedelta(days=10),
            D0 + timedelta(days=20),
            convention="half_open_right",
        )
        is False
    )

    # Strictly disjoint under both conventions:
    assert (
        intervals_overlap(
            D0,
            D0 + timedelta(days=9),
            D0 + timedelta(days=10),
            D0 + timedelta(days=20),
            convention="closed",
        )
        is False
    )


def test_l14_purging_embargo_boundary_training_only_scaler_and_holdout_limit() -> None:
    """Purges pre-val label overlap, tests embargo boundary, and fits preprocessing train-only."""
    val_start = D0 + timedelta(days=20)
    val_end = D0 + timedelta(days=30)

    # Safe pre-val training observations with high extreme feature in validation excluded!
    clean_train_1 = LabelledObservation(
        obs_id="tr-clean-1",
        feature_available_at=D0,
        label_start_at=D0 + timedelta(days=1),
        label_end_at=D0 + timedelta(days=10),
        feature_value=Decimal("10"),
    )
    clean_train_2 = LabelledObservation(
        obs_id="tr-clean-2",
        feature_available_at=D0 + timedelta(days=1),
        label_start_at=D0 + timedelta(days=2),
        label_end_at=D0 + timedelta(days=15),
        feature_value=Decimal("20"),
    )
    # Pre-val feature dated BEFORE val_start, BUT its label_end_at overlaps val_start -> PURGED!
    leaky_pre = LabelledObservation(
        obs_id="tr-leaky-overlap",
        feature_available_at=D0 + timedelta(days=12),
        label_start_at=D0 + timedelta(days=13),
        label_end_at=D0 + timedelta(days=25),
        feature_value=Decimal("9999"),
    )
    val_row = LabelledObservation(
        obs_id="val-1",
        feature_available_at=D0 + timedelta(days=22),
        label_start_at=D0 + timedelta(days=23),
        label_end_at=D0 + timedelta(days=29),
        feature_value=Decimal("1000"),  # Extreme validation value must NEVER enter scaler!
    )
    # Post-validation observations at exact calendar embargo boundary (5 days -> D0+35):
    emb_boundary = LabelledObservation(
        obs_id="post-on-boundary",
        feature_available_at=val_end + timedelta(days=5),
        label_start_at=val_end + timedelta(days=5),
        label_end_at=val_end + timedelta(days=10),
        feature_value=Decimal("500"),
    )
    emb_cleared = LabelledObservation(
        obs_id="post-cleared",
        feature_available_at=val_end + timedelta(days=6),
        label_start_at=val_end + timedelta(days=6),
        label_end_at=val_end + timedelta(days=12),
        feature_value=Decimal("30"),
    )

    # Under 'closed', post-on-boundary (== val_end + 5d) sits INSIDE embargo and is excluded!
    closed_split = build_purged_embargoed_split(
        (clean_train_1, clean_train_2, leaky_pre, val_row, emb_boundary, emb_cleared),
        val_start=val_start,
        val_end=val_end,
        convention="closed",
        embargo_units=5,
        embargo_unit_kind="calendar_days",
    )
    assert closed_split.purged_obs_ids == ("tr-leaky-overlap",)
    assert closed_split.embargoed_obs_ids == ("post-on-boundary",)
    assert closed_split.train_obs_ids == ("tr-clean-1", "tr-clean-2", "post-cleared")
    assert closed_split.scaler.fit_obs_ids == ("tr-clean-1", "tr-clean-2", "post-cleared")
    # Surviving training values are [10, 20, 30] -> exact mean 20 (NOT distorted by val=1000!).
    assert closed_split.scaler.mean_value == Decimal("20")

    # Under 'half_open_right', boundary point [val_end, val_end+5d) is cleared immediately!
    half_open_split = build_purged_embargoed_split(
        (clean_train_1, clean_train_2, val_row, emb_boundary),
        val_start=val_start,
        val_end=val_end,
        convention="half_open_right",
        embargo_units=5,
        embargo_unit_kind="calendar_days",
    )
    assert half_open_split.embargoed_obs_ids == ()
    assert "post-on-boundary" in half_open_split.train_obs_ids

    # Trading-session embargo boundary test:
    sessions = [date(2026, 1, d) for d in range(1, 31) if date(2026, 1, d).weekday() < 5]
    # Pick validation end at sessions[5]; 2 embargo sessions -> sessions[7] cutoff!
    s_split = build_purged_embargoed_split(
        (
            LabelledObservation(
                obs_id="s-tr",
                feature_available_at=datetime.combine(sessions[0], datetime.min.time(), tzinfo=UTC),
                label_start_at=datetime.combine(sessions[0], datetime.min.time(), tzinfo=UTC),
                label_end_at=datetime.combine(sessions[1], datetime.min.time(), tzinfo=UTC),
                feature_value=Decimal("10"),
            ),
            LabelledObservation(
                obs_id="s-val",
                feature_available_at=datetime.combine(sessions[4], datetime.min.time(), tzinfo=UTC),
                label_start_at=datetime.combine(sessions[4], datetime.min.time(), tzinfo=UTC),
                label_end_at=datetime.combine(sessions[5], datetime.min.time(), tzinfo=UTC),
                feature_value=Decimal("20"),
            ),
            LabelledObservation(
                obs_id="s-emb",
                feature_available_at=datetime.combine(sessions[6], datetime.min.time(), tzinfo=UTC),
                label_start_at=datetime.combine(sessions[6], datetime.min.time(), tzinfo=UTC),
                label_end_at=datetime.combine(sessions[7], datetime.min.time(), tzinfo=UTC),
                feature_value=Decimal("30"),
            ),
            LabelledObservation(
                obs_id="s-after",
                feature_available_at=datetime.combine(sessions[8], datetime.min.time(), tzinfo=UTC),
                label_start_at=datetime.combine(sessions[8], datetime.min.time(), tzinfo=UTC),
                label_end_at=datetime.combine(sessions[9], datetime.min.time(), tzinfo=UTC),
                feature_value=Decimal("40"),
            ),
        ),
        val_start=datetime.combine(sessions[3], datetime.min.time(), tzinfo=UTC),
        val_end=datetime.combine(sessions[5], datetime.min.time(), tzinfo=UTC),
        convention="closed",
        embargo_units=2,
        embargo_unit_kind="trading_sessions",
        trading_sessions=sessions,
    )
    assert s_split.embargoed_obs_ids == ("s-emb",)
    assert "s-after" in s_split.train_obs_ids

    # Cumulative holdout tracker refuses further trials once ceiling is reached.
    tracker = CumulativeHoldoutTracker(holdout_id="ho-2026", max_confirmatory_exposures=2)
    assert tracker.register_confirmatory_trial("trial-1") == 1
    assert tracker.register_confirmatory_trial("trial-2") == 2
    with pytest.raises(OverlapValidationError, match="exhausted"):
        tracker.register_confirmatory_trial("trial-3")
