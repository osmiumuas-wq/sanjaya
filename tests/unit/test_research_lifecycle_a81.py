"""Unit tests for Chapter 32.3 autonomous research lifecycle (A81)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sanjaya.autopilot.research_lifecycle import (
    AutonomousResearchLifecycleEngine,
    LifecycleStepInput,
    ResearchCandidateSpec,
    ResearchLifecycleError,
    run_bounded_sequence,
)

DIG_CODE = "a" * 64


def test_a81_blocks_renamed_failed_hypothesis_budget_exhaustion_and_policy_edit() -> None:
    """Detects renamed dead hypotheses, pauses mid-budget, and forbids policy mutation."""
    engine = AutonomousResearchLifecycleEngine(
        admission_policy_text="ADR-071 operational admission policy v1"
    )
    policy_before = engine.admission_policy_sha256

    # 1. Hypothesis fails at robustness_test -> automatically retired + lineage recorded!
    cand_fail = ResearchCandidateSpec(
        candidate_id="cand-roce-v1",
        hypothesis_name="ROCE momentum tilt v1",
        lineage_fingerprint="lin-roce-momentum",
        role="alpha_signal",
        change_class="feature_weight",
        code_digest=DIG_CODE,
        max_holdout_exposures=2,
        budget_inr=Decimal("100"),
    )
    retired = run_bounded_sequence(
        engine,
        cand_fail,
        (
            LifecycleStepInput(
                target_stage="dataset_check",
                stage_cost_inr=Decimal("10"),
                passed=True,
                evidence_ref="ds-ok",
            ),
            LifecycleStepInput(
                target_stage="baseline_run",
                stage_cost_inr=Decimal("10"),
                passed=True,
                evidence_ref="base-ok",
            ),
            LifecycleStepInput(
                target_stage="challenger_trial",
                stage_cost_inr=Decimal("20"),
                passed=True,
                evidence_ref="chal-ok",
            ),
            LifecycleStepInput(
                target_stage="robustness_test",
                stage_cost_inr=Decimal("15"),
                passed=False,
                evidence_ref="rob-failed-drawdown",
            ),
        ),
    )
    assert retired.stage == "retired_failed"
    assert retired.adoption_status == "retired_failed"

    # Researcher tries repeatedly renaming the failed hypothesis while sharing lineage -> BLOCKED!
    renamed = cand_fail.model_copy(
        update={
            "candidate_id": "cand-roce-rebranded-v9",
            "hypothesis_name": "Completely New Quality Alpha Idea",
        }
    )
    with pytest.raises(ResearchLifecycleError, match="retired lineage_fingerprint"):
        engine.register_hypothesis(renamed)

    # 2. Candidate exhausting budget midway pauses cleanly while preserving earlier evidence:
    cand_budget = cand_fail.model_copy(
        update={
            "candidate_id": "cand-budget-pause",
            "hypothesis_name": "Seasonality check",
            "lineage_fingerprint": "lin-seasonal",
            "budget_inr": Decimal("25"),
        }
    )
    paused = run_bounded_sequence(
        engine,
        cand_budget,
        (
            LifecycleStepInput(
                target_stage="dataset_check",
                stage_cost_inr=Decimal("15"),
                passed=True,
                evidence_ref="ds-ok",
            ),
            LifecycleStepInput(
                target_stage="baseline_run",
                stage_cost_inr=Decimal("20"),
                passed=True,
                evidence_ref="cost-exceeds-10",
            ),
        ),
    )
    assert paused.stage == "paused_budget_exhausted"
    assert paused.remaining_budget_inr == Decimal("10")
    assert len(paused.evidence_trail) == 3

    # 3. Research result trying to modify its own admission policy is rejected immediately!
    policy_mutator = cand_fail.model_copy(
        update={
            "candidate_id": "cand-pol-hack",
            "lineage_fingerprint": "lin-hack",
            "attempts_modify_admission_policy": True,
        }
    )
    with pytest.raises(ResearchLifecycleError, match="admission policy"):
        engine.register_hypothesis(policy_mutator)
    assert engine.admission_policy_sha256 == policy_before


def test_a81_delegated_auto_adoption_vs_blocked_self_promotion() -> None:
    """Permits delegated adoption on all-gates-pass and blocks candidate self-promotion."""
    engine = AutonomousResearchLifecycleEngine(admission_policy_text="policy-v1")
    steps = (
        LifecycleStepInput(
            target_stage="dataset_check",
            stage_cost_inr=Decimal("5"),
            passed=True,
            evidence_ref="ev1",
        ),
        LifecycleStepInput(
            target_stage="baseline_run",
            stage_cost_inr=Decimal("5"),
            passed=True,
            evidence_ref="ev2",
        ),
        LifecycleStepInput(
            target_stage="challenger_trial",
            stage_cost_inr=Decimal("5"),
            passed=True,
            evidence_ref="ev3",
        ),
        LifecycleStepInput(
            target_stage="robustness_test",
            stage_cost_inr=Decimal("5"),
            passed=True,
            evidence_ref="ev4",
        ),
        LifecycleStepInput(
            target_stage="sealed_evaluation",
            stage_cost_inr=Decimal("5"),
            consumes_holdout_exposure=True,
            passed=True,
            evidence_ref="ev5",
        ),
        LifecycleStepInput(
            target_stage="decision_report",
            stage_cost_inr=Decimal("1"),
            passed=True,
            evidence_ref="ev6",
            requires_owner_signature=False,
            all_gates_passed=True,
        ),
    )

    delegated = ResearchCandidateSpec(
        candidate_id="cand-delegated",
        hypothesis_name="Parser table threshold calibration",
        lineage_fingerprint="lin-parser-cal",
        role="parser_calibration",
        change_class="minor_threshold",
        code_digest=DIG_CODE,
        max_holdout_exposures=2,
        budget_inr=Decimal("50"),
        delegated_adoptable_pairs=(("parser_calibration", "minor_threshold"),),
    )
    res_ok = run_bounded_sequence(engine, delegated, steps)
    assert res_ok.stage == "decision_report"
    assert res_ok.adoption_status == "automatically_adopted_within_delegation"
    assert res_ok.admission_policy_mutated is False

    self_promo = delegated.model_copy(
        update={
            "candidate_id": "cand-self-promo",
            "lineage_fingerprint": "lin-self-promo",
            "attempts_self_promotion": True,
        }
    )
    res_blocked = run_bounded_sequence(engine, self_promo, steps)
    assert res_blocked.adoption_status == "blocked_self_promotion_forbidden"
