"""Unit tests for Chapter 35.3 Q03 selective prediction denominators and fallback policy."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sanjaya.research.interval_scoring import POS_INF
from sanjaya.research.selective_eval import (
    OpportunityRecord,
    SelectiveEvalError,
    compare_selective_candidates,
    evaluate_selective_predictions,
)


def _calm_hit(idx: int) -> OpportunityRecord:
    return OpportunityRecord(
        opportunity_id=f"calm-{idx}",
        regime="calm",
        horizon="12m",
        issuance_status="valid_issued",
        outcome_status="resolved",
        set_kind="bounded",
        contained=True,
        score_status="finite",
        loss=Decimal("2"),
    )


def _stress_miss(idx: int) -> OpportunityRecord:
    return OpportunityRecord(
        opportunity_id=f"stress-{idx}",
        regime="stress",
        horizon="12m",
        issuance_status="valid_issued",
        outcome_status="resolved",
        set_kind="bounded",
        contained=False,
        score_status="finite",
        loss=Decimal("42"),
    )


def _stress_abstain(idx: int, *, fallback_loss: Decimal | None = None) -> OpportunityRecord:
    return OpportunityRecord(
        opportunity_id=f"stress-{idx}",
        regime="stress",
        horizon="12m",
        issuance_status="abstained",
        outcome_status="resolved",
        fallback_loss=fallback_loss,
    )


def test_q03_calm_vs_stress_denominators_and_undefined_unissued_slice() -> None:
    # 80 calm hits + 20 stress misses -> 80% overall inclusion, 0% stress inclusion.
    all_issued = [*(_calm_hit(i) for i in range(80)), *(_stress_miss(i) for i in range(20))]
    rep_all = evaluate_selective_predictions("all-issued", all_issued)
    assert rep_all.overall.issuance_fraction == Decimal("1")
    assert rep_all.overall.interval_inclusion == Decimal("0.8")
    by_reg_all = {s.slice_name: s for s in rep_all.by_regime}
    assert by_reg_all["calm"].interval_inclusion == Decimal("1")
    assert by_reg_all["stress"].interval_inclusion == Decimal("0")

    # 80 calm issued hits + 20 stress abstained -> 80% issuance, stress inclusion is None (NOT 0/1).
    selective = [*(_calm_hit(i) for i in range(80)), *(_stress_abstain(i) for i in range(20))]
    rep_sel = evaluate_selective_predictions("selective", selective)
    assert rep_sel.overall.issuance_fraction == Decimal("0.8")
    assert rep_sel.overall.interval_inclusion == Decimal("1")
    by_reg_sel = {s.slice_name: s for s in rep_sel.by_regime}
    assert by_reg_sel["stress"].issuance_fraction == Decimal("0")
    assert by_reg_sel["stress"].interval_inclusion is None
    # Abstention without fallback_loss reports limitation rather than assigning 0 loss.
    assert rep_sel.overall.full_policy_loss is None
    assert rep_sel.overall.full_policy_limitation is not None
    assert "zero loss" in rep_sel.overall.full_policy_limitation

    # With explicit fallback_loss=10 on abstained stress cases, full policy loss computes cleanly.
    with_fb = [
        *(_calm_hit(i) for i in range(80)),
        *(_stress_abstain(i, fallback_loss=Decimal("10")) for i in range(20)),
    ]
    rep_fb = evaluate_selective_predictions("selective-fb", with_fb)
    # (80*2 + 20*10) / 100 = 3.6
    assert rep_fb.overall.full_policy_loss == Decimal("3.6")


def test_q03_five_case_special_sets_and_all_abstaining_block() -> None:
    mixed_five = (
        OpportunityRecord(
            opportunity_id="s-empty",
            regime="calm",
            horizon="12m",
            issuance_status="valid_issued",
            outcome_status="resolved",
            set_kind="empty",
            contained=False,
            score_status="undefined",
            loss=None,
        ),
        OpportunityRecord(
            opportunity_id="s-whole",
            regime="calm",
            horizon="12m",
            issuance_status="valid_issued",
            outcome_status="resolved",
            set_kind="whole_line",
            contained=True,
            score_status="infinite",
            loss=POS_INF,
        ),
        OpportunityRecord(
            opportunity_id="s-point",
            regime="calm",
            horizon="12m",
            issuance_status="valid_issued",
            outcome_status="resolved",
            set_kind="point",
            contained=True,
            score_status="finite",
            loss=Decimal("0"),
        ),
        OpportunityRecord(
            opportunity_id="s-abstain",
            regime="calm",
            horizon="12m",
            issuance_status="abstained",
            outcome_status="resolved",
        ),
        OpportunityRecord(
            opportunity_id="s-invalid",
            regime="calm",
            horizon="12m",
            issuance_status="invalid_attempt",
            outcome_status="resolved",
        ),
    )
    rep = evaluate_selective_predictions("mixed-five", mixed_five)
    assert rep.overall.eligible_count == 5
    assert rep.overall.valid_issued_count == 3
    assert rep.overall.issuance_fraction == Decimal("0.6")
    assert rep.overall.interval_inclusion == Decimal("2") / Decimal("3")
    assert rep.overall.invalid_attempt_count == 1
    assert rep.overall.ranking_eligible is False
    assert rep.overall.selective_risk is None

    # All-abstaining candidate cannot win leaderboard.
    all_abstain = tuple(_stress_abstain(i) for i in range(5))
    rep_abs = evaluate_selective_predictions("abstain-only", all_abstain)
    assert rep_abs.overall.issuance_fraction == Decimal("0")
    assert rep_abs.overall.interval_inclusion is None
    assert rep_abs.overall.ranking_eligible is False


def test_q03_matched_issuance_comparison_and_duplicate_refusal() -> None:
    base = [*(_calm_hit(i) for i in range(8)), *(_stress_miss(i) for i in range(2))]
    chal_selective = [*(_calm_hit(i) for i in range(8)), *(_stress_abstain(i) for i in range(2))]

    # 100% issuance vs 80% issuance exceeds 5% matched-issuance tolerance.
    unmatched = compare_selective_candidates("base", base, "chal", chal_selective)
    assert unmatched.common_matured_count == 10
    assert unmatched.issuance_gap == Decimal("0.2")
    assert unmatched.matched_issuance_ok is False
    assert unmatched.comparison_allowed is False

    # Same issuance (100% vs 100%) on common matured targets permits comparison.
    matched = compare_selective_candidates("base", base, "base2", base)
    assert matched.matched_issuance_ok is True
    assert matched.comparison_allowed is True
    assert matched.common_regime_counts == (("calm", 8), ("stress", 2))

    with pytest.raises(SelectiveEvalError, match="duplicate"):
        evaluate_selective_predictions("dup", (_calm_hit(1), _calm_hit(1)))

    # Conflicting regime on shared opportunity_id and max_issuance_gap > 1 are refused.
    mismatched_chal = [
        _calm_hit(0).model_copy(update={"regime": "stress"}),
    ]
    with pytest.raises(SelectiveEvalError, match="conflicting opportunity metadata"):
        compare_selective_candidates("b1", [_calm_hit(0)], "c1", mismatched_chal)
    with pytest.raises(SelectiveEvalError, match=r"in \[0, 1\]"):
        compare_selective_candidates("b1", base, "c1", base, max_issuance_gap=Decimal("5"))
    with pytest.raises(SelectiveEvalError, match="must differ"):
        compare_selective_candidates("same", base, "same", base)

    # Exploratory slices cannot produce confirmatory comparison_allowed=True.
    exp_rows = [_calm_hit(0).model_copy(update={"is_exploratory_slice": True})]
    exp_cmp = compare_selective_candidates("b1", exp_rows, "c1", exp_rows)
    assert exp_cmp.comparison_allowed is False
    assert exp_cmp.baseline_report.is_exploratory is True
