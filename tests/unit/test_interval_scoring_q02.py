"""Unit tests for Chapter 35.2 Q02 unweighted interval scoring and special sets."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.research.interval_scoring import (
    POS_INF,
    IntervalPrediction,
    IntervalScoringError,
    aggregate_interval_scores,
    score_interval,
)


def _pred(
    prediction_id: str,
    *,
    lower: Decimal | None = Decimal("9"),
    upper: Decimal | None = Decimal("11"),
    alpha: Decimal = Decimal("0.2"),
    set_kind: str = "bounded",
    unit: str = "INR_crore",
    output_kind: str = "probability_interval",
    scale_normaliser: Decimal | None = None,
    normalised_unit: str | None = None,
) -> IntervalPrediction:
    return IntervalPrediction(
        prediction_id=prediction_id,
        output_kind=output_kind,  # type: ignore[arg-type]
        set_kind=set_kind,  # type: ignore[arg-type]
        alpha=alpha,
        lower=lower,
        upper=upper,
        unit=unit,
        model_version="m1",
        calibration_version="cal-v1",
        scale_normaliser=scale_normaliser,
        normalised_unit=normalised_unit,
    )


def test_q02_documented_hit_width_and_both_tail_miss_oracles() -> None:
    narrow = _pred("narrow", lower=Decimal("9"), upper=Decimal("11"), alpha=Decimal("0.2"))
    wide = _pred("wide", lower=Decimal("0"), upper=Decimal("20"), alpha=Decimal("0.2"))
    assert narrow.lower_tail_probability == Decimal("0.1")
    assert narrow.upper_tail_probability == Decimal("0.9")

    # Outcome 10: [9,11] scores 2 and [0,20] scores 20 despite both containing 10.
    r_narrow = score_interval(narrow, Decimal("10"))
    r_wide = score_interval(wide, Decimal("10"))
    assert r_narrow.contained is True
    assert r_narrow.width == Decimal("2")
    assert r_narrow.raw_score == Decimal("2")
    assert r_wide.contained is True
    assert r_wide.width == Decimal("20")
    assert r_wide.raw_score == Decimal("20")

    # Upper-tail miss (outcome 15) and lower-tail miss (outcome 5) both score 42.
    r_upper = score_interval(narrow, Decimal("15"))
    r_lower = score_interval(narrow, Decimal("5"))
    assert r_upper.contained is False
    assert r_upper.raw_score == Decimal("42")
    assert r_lower.contained is False
    assert r_lower.raw_score == Decimal("42")


def test_q02_point_empty_whole_line_and_ranking_preconditions() -> None:
    point_hit = score_interval(
        _pred("p-hit", lower=Decimal("10"), upper=Decimal("10"), set_kind="point"),
        Decimal("10"),
    )
    assert point_hit.contained is True
    assert point_hit.width == Decimal("0")
    assert point_hit.raw_score == Decimal("0")
    assert point_hit.score_status == "finite"

    empty_res = score_interval(
        _pred("empty", lower=None, upper=None, set_kind="empty"),
        Decimal("10"),
    )
    assert empty_res.contained is False
    assert empty_res.width is None
    assert empty_res.raw_score is None
    assert empty_res.score_status == "undefined"

    whole_res = score_interval(
        _pred("whole", lower=None, upper=None, set_kind="whole_line"),
        Decimal("10"),
    )
    assert whole_res.contained is True
    assert whole_res.width == POS_INF
    assert whole_res.raw_score == POS_INF
    assert whole_res.score_status == "infinite"

    # Mixed 3 valid-issued fixture (empty + whole_line + point_hit) + 1 invalid attempt:
    # inclusion is 2/3, undefined blocks scalar ranking (cannot delete undefined to win).
    mixed_agg = aggregate_interval_scores(
        (empty_res, whole_res, point_hit),
        invalid_attempt_count=1,
    )
    assert mixed_agg.total_evaluated == 3
    assert mixed_agg.contained_count == 2
    assert mixed_agg.inclusion_rate == Decimal("2") / Decimal("3")
    assert mixed_agg.undefined_score_count == 1
    assert mixed_agg.infinite_score_count == 1
    assert mixed_agg.invalid_attempt_count == 1
    assert mixed_agg.ranking_eligible is False
    assert mixed_agg.mean_interval_score is None

    # Retaining infinite loss without undefined sets preserves +Infinity mean score.
    inf_agg = aggregate_interval_scores((whole_res, point_hit))
    assert inf_agg.ranking_eligible is True
    assert inf_agg.mean_interval_score == POS_INF
    assert inf_agg.mean_width == POS_INF


def test_q02_validation_refusals_and_unit_comparability() -> None:
    # Percentage confidence (80) cannot be confused for alpha (0.2).
    with pytest.raises(ValidationError, match="percentage confidence"):
        _pred("bad-alpha-80", alpha=Decimal("80"))
    with pytest.raises(ValidationError, match="miscoverage fraction"):
        _pred("bad-alpha-0", alpha=Decimal("0"))
    with pytest.raises(ValidationError, match="reversed interval bounds"):
        _pred("reversed", lower=Decimal("12"), upper=Decimal("8"))
    with pytest.raises(ValidationError, match="finite"):
        _pred("nan-lower", lower=Decimal("NaN"), upper=Decimal("10"))
    with pytest.raises(IntervalScoringError, match="finite"):
        score_interval(_pred("ok"), Decimal("NaN"))
    with pytest.raises(IntervalScoringError, match="scenario_range"):
        score_interval(_pred("scen", output_kind="scenario_range"), Decimal("10"))

    # Summing incomparable units without declared normalisation is refused.
    r_inr = score_interval(
        _pred("inr", unit="INR_crore", scale_normaliser=Decimal("100"), normalised_unit="scaled"),
        Decimal("10"),
    )
    r_pct = score_interval(
        _pred("pct", unit="percent", scale_normaliser=Decimal("10"), normalised_unit="scaled"),
        Decimal("10"),
    )
    with pytest.raises(IntervalScoringError, match="incomparable units"):
        aggregate_interval_scores((r_inr, r_pct), use_normalised=False)

    # With declared outcome-independent normalisation to a common unit, aggregation succeeds.
    norm_agg = aggregate_interval_scores((r_inr, r_pct), use_normalised=True)
    assert norm_agg.unit == "scaled"
    assert norm_agg.used_normalised_scores is True
    assert norm_agg.ranking_eligible is True
    assert norm_agg.mean_interval_score == Decimal("0.11")
    # Normalised mean_width averages normalised widths (2/100 + 2/10)/2 = 0.11, never raw units!
    assert norm_agg.mean_width == Decimal("0.11")

    with pytest.raises(IntervalScoringError, match="non-negative integer"):
        aggregate_interval_scores((r_inr,), invalid_attempt_count=1.5)  # type: ignore[arg-type]
