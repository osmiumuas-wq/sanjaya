"""Unit tests for Chapter 35.4 Q04 GuaranteeCard and delayed-feedback replay."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.ingest.exchange.eod import IST
from sanjaya.research.conformal_guarantee import (
    CalibrationForecastEvent,
    GuaranteeCard,
    run_delayed_feedback_aci_replay,
)


def _card(
    *,
    claim_type: str = "long_run",
    theorem_reference: str | None = "Gibbs & Candes (2021) Proposition 4.1",
    covers_delayed_feedback: bool = False,
    clips_widths: bool = False,
) -> GuaranteeCard:
    return GuaranteeCard(
        card_id="aci-v1",
        method_name="adaptive_conformal_inference",
        method_version="0.1.0",
        target="annual_revenue_growth",
        claim_type=claim_type,  # type: ignore[arg-type]
        theorem_reference=theorem_reference,
        covers_delayed_feedback=covers_delayed_feedback,
        assumptions=("bounded non-conformity scores", "online revealed feedback"),
        calibration_window="expanding_causal_revealed",
        outcome_revelation_order="dissemination_timestamp_asc",
        update_recursion="alpha_{t+1} = alpha_t + gamma * (alpha - err_t)",
        bounded_set_convention="preserve whole_line when alpha_t <= 0 without clipping",
        empty_set_convention="emit formal empty set when alpha_t >= 1",
        clips_widths=clips_widths,
    )


def test_q04_delayed_label_excluded_from_three_subsequent_calibration_states() -> None:
    t0 = datetime(2026, 4, 1, 9, 0, tzinfo=IST)
    # f0's label is delayed until AFTER f1, f2, f3 are frozen (revealed at t0 + 100d).
    events = (
        CalibrationForecastEvent(
            forecast_id="f0-delayed",
            regime="calm",
            frozen_at=t0,
            revealed_at=t0 + timedelta(days=100),
            point_prediction=Decimal("100"),
            observed=Decimal("130"),
            base_radius=Decimal("10"),
        ),
        CalibrationForecastEvent(
            forecast_id="f1",
            regime="calm",
            frozen_at=t0 + timedelta(days=10),
            revealed_at=t0 + timedelta(days=15),
            point_prediction=Decimal("100"),
            observed=Decimal("102"),
            base_radius=Decimal("10"),
        ),
        CalibrationForecastEvent(
            forecast_id="f2",
            regime="calm",
            frozen_at=t0 + timedelta(days=20),
            revealed_at=t0 + timedelta(days=25),
            point_prediction=Decimal("100"),
            observed=Decimal("103"),
            base_radius=Decimal("10"),
        ),
        CalibrationForecastEvent(
            forecast_id="f3",
            regime="calm",
            frozen_at=t0 + timedelta(days=30),
            revealed_at=t0 + timedelta(days=35),
            point_prediction=Decimal("100"),
            observed=Decimal("101"),
            base_radius=Decimal("10"),
        ),
        CalibrationForecastEvent(
            forecast_id="f4-after-reveal",
            regime="calm",
            frozen_at=t0 + timedelta(days=105),
            revealed_at=t0 + timedelta(days=110),
            point_prediction=Decimal("100"),
            observed=Decimal("105"),
            base_radius=Decimal("10"),
        ),
    )
    report = run_delayed_feedback_aci_replay(_card(), events)
    by_id = {step.forecast_id: step for step in report.steps}

    # None of f1, f2, f3 may contain f0-delayed in their calibration state.
    for fid in ("f1", "f2", "f3"):
        assert "f0-delayed" not in by_id[fid].calibration_label_ids
    # Only f4 (frozen after day 100) may incorporate f0-delayed.
    assert "f0-delayed" in by_id["f4-after-reveal"].calibration_label_ids

    # Delayed feedback outside theorem scope downgrades effective claim to empirical.
    assert report.delayed_feedback_observed is True
    assert report.declared_claim_type == "long_run"
    assert report.effective_claim_type == "empirical"
    assert any("delayed feedback" in reason for reason in report.downgrade_reasons)


def test_q04_regime_shift_and_unbounded_set_separation_from_usability() -> None:
    t0 = datetime(2026, 1, 1, 9, 0, tzinfo=IST)
    # Pre-shift calm hits followed by severe post-shift misses driving alpha_t <= 0 (whole_line).
    events = [
        CalibrationForecastEvent(
            forecast_id=f"calm-{i}",
            regime="pre_shift",
            frozen_at=t0 + timedelta(days=i * 2),
            revealed_at=t0 + timedelta(days=i * 2 + 1),
            point_prediction=Decimal("100"),
            observed=Decimal("101"),
            base_radius=Decimal("5"),
        )
        for i in range(3)
    ] + [
        CalibrationForecastEvent(
            forecast_id=f"shock-{j}",
            regime="post_shift",
            frozen_at=t0 + timedelta(days=20 + j * 2),
            revealed_at=t0 + timedelta(days=20 + j * 2 + 1),
            point_prediction=Decimal("100"),
            observed=Decimal(str(250 + j * 200)),
            base_radius=Decimal("5"),
        )
        for j in range(5)
    ]

    report = run_delayed_feedback_aci_replay(
        _card(covers_delayed_feedback=True),
        events,
        nominal_alpha=Decimal("0.2"),
        step_size=Decimal("0.15"),
        rolling_window=4,
    )
    assert report.unbounded_count >= 1
    assert any(step.set_kind == "whole_line" for step in report.steps)
    # Unbounded sets count as formally contained, while operational usability drops below 1.
    assert report.operational_usable_rate < Decimal("1")
    subgroups = dict(report.subgroup_inclusion)
    assert subgroups["pre_shift"] == Decimal("1")
    assert subgroups["post_shift"] < Decimal("1")
    # Rolling inclusion retains shock misses without resetting away failed history.
    assert any(step.rolling_inclusion < Decimal("1") for step in report.steps)


def test_q04_guarantee_card_validation_requires_theorem_for_non_empirical() -> None:
    with pytest.raises(ValidationError, match="theorem_reference"):
        _card(claim_type="marginal", theorem_reference=None)

    # Width clipping downgrades effective claim to empirical even without delayed feedback.
    t0 = datetime(2026, 1, 1, 9, 0, tzinfo=IST)
    ev = CalibrationForecastEvent(
        forecast_id="one",
        regime="calm",
        frozen_at=t0,
        revealed_at=t0 + timedelta(days=1),
        point_prediction=Decimal("10"),
        observed=Decimal("11"),
        base_radius=Decimal("2"),
    )
    clipped = run_delayed_feedback_aci_replay(_card(clips_widths=True), (ev,))
    assert clipped.effective_claim_type == "empirical"
    assert any("width clipping" in reason for reason in clipped.downgrade_reasons)

    # Overclaimed conditional guarantee on ACI is downgraded to empirical.
    overclaimed = run_delayed_feedback_aci_replay(_card(claim_type="conditional"), (ev,))
    assert overclaimed.effective_claim_type == "empirical"
    assert any("long-run" in reason for reason in overclaimed.downgrade_reasons)

    # Simultaneous freeze batch blocks forecast_id-order causal leakage on revealed_at==frozen_at.
    inst_a = CalibrationForecastEvent(
        forecast_id="a-inst",
        regime="calm",
        frozen_at=t0,
        revealed_at=t0,
        point_prediction=Decimal("10"),
        observed=Decimal("20"),
        base_radius=Decimal("2"),
    )
    inst_b = CalibrationForecastEvent(
        forecast_id="z-peer",
        regime="calm",
        frozen_at=t0,
        revealed_at=t0 + timedelta(days=1),
        point_prediction=Decimal("10"),
        observed=Decimal("11"),
        base_radius=Decimal("2"),
    )
    sim = run_delayed_feedback_aci_replay(_card(covers_delayed_feedback=True), (inst_a, inst_b))
    by_id = {step.forecast_id: step for step in sim.steps}
    assert "a-inst" not in by_id["z-peer"].calibration_label_ids
