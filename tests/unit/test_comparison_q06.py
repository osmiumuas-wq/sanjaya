"""Unit tests for Chapter 35.6 Q06 ComparisonContract and dependence preservation."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from sanjaya.research.comparison import (
    ComparisonContract,
    ComparisonError,
    PairedObservation,
    ResourceUsage,
    evaluate_comparison,
)


def _contract(
    *,
    min_clusters: int = 5,
    delta: Decimal = Decimal("0.5"),
    non_inf: Decimal = Decimal("0.2"),
    max_cost_inr: Decimal | None = Decimal("500"),
) -> ComparisonContract:
    return ComparisonContract(
        comparison_id="cmp-e12-v2",
        baseline_id="base-v1",
        challenger_id="chal-v2",
        score_unit="interval_score",
        score_direction="lower_is_better",
        sampling_unit="business_group_horizon_cluster",
        block_design="non_overlapping_annual_blocks",
        min_independent_clusters=min_clusters,
        minimum_meaningful_effect=delta,
        non_inferiority_margin=non_inf,
        uncertainty_method="paired_cluster_bootstrap",
        confidence_level=Decimal("0.95"),
        max_cost_inr=max_cost_inr,
    )


def _obs(
    key: str,
    cluster: str,
    base: Decimal,
    chal: Decimal,
    *,
    day: date = date(2026, 3, 31),
    chal_day: date | None = None,
    deadline_id: str = "d1",
) -> PairedObservation:
    return PairedObservation(
        observation_key=key,
        outcome_cluster_id=cluster,
        baseline_target_date=day,
        challenger_target_date=day if chal_day is None else chal_day,
        deadline_id=deadline_id,
        baseline_loss=base,
        challenger_loss=chal,
    )


def test_q06_100x_duplication_and_multi_deadline_clustering_preserve_information() -> None:
    contract = _contract(min_clusters=6, delta=Decimal("0.5"), max_cost_inr=None)
    base_rows = [
        _obs(f"k-{i}", f"cluster-{i}", Decimal("10"), Decimal(str(8.5 - (i % 3) * 0.2)))
        for i in range(8)
    ]
    res_orig = evaluate_comparison(contract, base_rows, seed=42)

    # Duplicate every observation 100 times retaining identity & cluster membership.
    duplicated = base_rows * 100
    res_dup = evaluate_comparison(contract, duplicated, seed=42)

    assert res_dup.raw_row_count == 800
    assert res_dup.deduplicated_observation_count == 8
    assert res_dup.effective_cluster_count == res_orig.effective_cluster_count == 8
    assert res_dup.point_improvement == res_orig.point_improvement
    assert res_dup.lower_confidence_bound == res_orig.lower_confidence_bound
    assert res_dup.upper_confidence_bound == res_orig.upper_confidence_bound
    assert res_dup.admitted is True

    # Repeat 10 distinct deadlines on ONE outcome cluster -> remains 1 cluster (insufficient).
    ten_deadlines_one_cluster = [
        _obs(
            f"one-outcome-d{d}",
            "shared-outcome-1",
            Decimal("10"),
            Decimal("7"),
            deadline_id=f"d{d}",
        )
        for d in range(10)
    ]
    res_one = evaluate_comparison(contract, ten_deadlines_one_cluster, seed=42)
    assert res_one.deduplicated_observation_count == 10
    assert res_one.effective_cluster_count == 1
    assert res_one.decision == "insufficient_independent_clusters"
    assert res_one.admitted is False


def test_q06_mismatched_dates_tiny_benefit_below_delta_and_resource_gate() -> None:
    contract = _contract(min_clusters=5, delta=Decimal("0.5"), max_cost_inr=Decimal("100"))

    # Mismatched target dates are refused outright.
    bad_pair = _obs("bad-date", "c1", Decimal("10"), Decimal("8"), chal_day=date(2026, 6, 30))
    with pytest.raises(ComparisonError, match="mismatched target dates"):
        evaluate_comparison(contract, (bad_pair,))

    # Tiny statistically detectable benefit (0.10 > 0) below registered delta=0.5 fails materiality.
    tiny_rows = [_obs(f"t-{i}", f"c-{i}", Decimal("10.00"), Decimal("9.90")) for i in range(10)]
    res_tiny = evaluate_comparison(
        contract,
        tiny_rows,
        challenger_resources=ResourceUsage(cost_inr=Decimal("50")),
        seed=42,
    )
    assert res_tiny.lower_confidence_bound == Decimal("0.1")
    assert res_tiny.passes_superiority_materiality is False
    assert res_tiny.decision == "failed_materiality"
    assert res_tiny.admitted is False

    # Genuine large benefit exceeding delta=0.5 STILL blocked if resource cap (INR) fails.
    big_rows = [_obs(f"b-{i}", f"c-{i}", Decimal("10"), Decimal("8")) for i in range(10)]
    res_expensive = evaluate_comparison(
        contract,
        big_rows,
        challenger_resources=ResourceUsage(cost_inr=Decimal("250")),
        seed=42,
    )
    assert res_expensive.passes_superiority_materiality is True
    assert res_expensive.passes_resource_gate is False
    assert res_expensive.decision == "failed_resource_gate"
    assert res_expensive.admitted is False

    # Passing both materiality and resource gates admits the challenger.
    res_admit = evaluate_comparison(
        contract,
        big_rows,
        challenger_resources=ResourceUsage(cost_inr=Decimal("80")),
        seed=42,
    )
    assert res_admit.decision == "admitted_superior"
    assert res_admit.admitted is True


def test_q06_hardening_exact_decimal_bootstrap_and_duplicate_deadline_guard() -> None:
    # Exact Decimal bootstrap avoids float64 overflow to Infinity (no false admission!).
    huge_contract = _contract(
        min_clusters=4,
        delta=Decimal("1e350"),
        non_inf=Decimal("0.00000000014"),
        max_cost_inr=None,
    )
    huge_rows = [_obs(f"h-{i}", f"hc-{i}", Decimal("1e308"), Decimal("0")) for i in range(5)]
    res_huge = evaluate_comparison(huge_contract, huge_rows, seed=7)
    assert res_huge.admitted is False
    assert res_huge.decision == "failed_materiality"

    # No round(..., 10) upward bias falsely passing non-inferiority margin.
    tiny_neg = [_obs(f"n-{i}", f"nc-{i}", Decimal("0"), Decimal("0.00000000014")) for i in range(5)]
    res_ni = evaluate_comparison(huge_contract, tiny_neg, seed=7)
    assert res_ni.passes_non_inferiority is False
    assert res_ni.decision == "inconclusive"

    # Duplicate (outcome_cluster_id, deadline_id) under different observation_keys is refused.
    dup_deadline = (
        _obs("k1", "c1", Decimal("10"), Decimal("8"), deadline_id="d1"),
        _obs("k2", "c1", Decimal("10"), Decimal("8"), deadline_id="d1"),
    )
    with pytest.raises(ComparisonError, match="duplicate deadline_id"):
        evaluate_comparison(_contract(max_cost_inr=None), dup_deadline)
