"""Unit tests for Chapter 31.4 change-impact paired replay experiments (F70)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sanjaya.research.change_impact import (
    ChangeImpactError,
    ChangeImpactExperiment,
    ChangeImpactRegistry,
    PairedReplayRow,
)

DIG_1 = "1" * 64
DIG_2 = "2" * 64


def test_f70_parser_sdk_timeout_and_prompt_language_tradeoff_fixtures() -> None:
    """Covers all three Plan 31.4 fixtures and keeps failed candidates in the trial registry."""
    reg = ChangeImpactRegistry()

    # Fixture 1: Parser upgrade changes a unit multiplier -> critical accounting score drops.
    parser_exp = ChangeImpactExperiment(
        experiment_id="exp-parser-mult",
        cohort_id="cohort-parser-1",
        changed_component="parser",
        incumbent_version="xbrl-v1.0",
        challenger_version="xbrl-v1.1",
        challenger_digest=DIG_1,
        target_slice="nse_xbrl",
        min_target_improvement=Decimal("0.01"),
        critical_non_inferiority_margin=Decimal("0.01"),
        max_cost_increase_inr=Decimal("10"),
        max_timeout_rate_increase=Decimal("0.02"),
        rollback_plan_ref="rollback-xbrl-v1.0",
        rollback_verified=True,
    )
    parser_rows = (
        PairedReplayRow(
            row_id="p-1",
            slice_name="nse_xbrl",
            incumbent_score=Decimal("0.98"),
            challenger_score=Decimal("0.99"),
            incumbent_critical_metric=Decimal("1.00"),
            challenger_critical_metric=Decimal("0.70"),  # unit multiplier bug breaks accuracy!
            incumbent_cost_inr=Decimal("2"),
            challenger_cost_inr=Decimal("2"),
            incumbent_timed_out=False,
            challenger_timed_out=False,
            component_touched=True,
        ),
    )
    p_rep = reg.evaluate_paired_replay(parser_exp, parser_rows)
    assert p_rep.admitted is False
    assert p_rep.non_inferiority_passed is False
    assert "non_inferiority_failed:nse_xbrl" in p_rep.rejection_reasons

    # Fixture 2: SDK upgrade alters timeout behaviour above max_timeout_rate_increase.
    sdk_exp = ChangeImpactExperiment(
        experiment_id="exp-sdk-timeout",
        cohort_id="cohort-sdk-1",
        changed_component="dependency",
        incumbent_version="sdk-1.0",
        challenger_version="sdk-1.1",
        challenger_digest=DIG_1,
        target_slice="all_docs",
        min_target_improvement=Decimal("0"),
        critical_non_inferiority_margin=Decimal("0.05"),
        max_cost_increase_inr=Decimal("10"),
        max_timeout_rate_increase=Decimal("0.05"),
        rollback_plan_ref="rollback-sdk-1.0",
        rollback_verified=True,
    )
    sdk_rows = (
        PairedReplayRow(
            row_id="s-1",
            slice_name="all_docs",
            incumbent_score=Decimal("0.90"),
            challenger_score=Decimal("0.90"),
            incumbent_critical_metric=Decimal("1.0"),
            challenger_critical_metric=Decimal("1.0"),
            incumbent_cost_inr=Decimal("1"),
            challenger_cost_inr=Decimal("1"),
            incumbent_timed_out=False,
            challenger_timed_out=True,
            component_touched=True,
        ),
        PairedReplayRow(
            row_id="s-2",
            slice_name="all_docs",
            incumbent_score=Decimal("0.90"),
            challenger_score=Decimal("0.90"),
            incumbent_critical_metric=Decimal("1.0"),
            challenger_critical_metric=Decimal("1.0"),
            incumbent_cost_inr=Decimal("1"),
            challenger_cost_inr=Decimal("1"),
            incumbent_timed_out=False,
            challenger_timed_out=False,
            component_touched=False,
        ),
    )
    s_rep = reg.evaluate_paired_replay(sdk_exp, sdk_rows)
    assert s_rep.admitted is False
    assert s_rep.timeout_gate_passed is False
    assert s_rep.timeout_rate_delta == Decimal("0.5")

    # Fixture 3: Prompt upgrade improves "english" slice while degrading "hindi" slice below NI!
    prompt_exp = ChangeImpactExperiment(
        experiment_id="exp-prompt-lang",
        cohort_id="cohort-prompt-1",
        changed_component="prompt",
        incumbent_version="prompt-v1",
        challenger_version="prompt-v2",
        challenger_digest=DIG_1,
        target_slice="english",
        min_target_improvement=Decimal("0.05"),
        critical_non_inferiority_margin=Decimal("0.02"),
        max_cost_increase_inr=Decimal("5"),
        max_timeout_rate_increase=Decimal("0.02"),
        rollback_plan_ref="rollback-prompt-v1",
        rollback_verified=True,
    )
    prompt_rows = (
        PairedReplayRow(
            row_id="en-1",
            slice_name="english",
            incumbent_score=Decimal("0.80"),
            challenger_score=Decimal("0.90"),
            incumbent_critical_metric=Decimal("0.95"),
            challenger_critical_metric=Decimal("0.97"),
            incumbent_cost_inr=Decimal("3"),
            challenger_cost_inr=Decimal("3"),
            incumbent_timed_out=False,
            challenger_timed_out=False,
            component_touched=True,
        ),
        PairedReplayRow(
            row_id="hi-1",
            slice_name="hindi",
            incumbent_score=Decimal("0.82"),
            challenger_score=Decimal("0.70"),
            incumbent_critical_metric=Decimal("0.92"),
            challenger_critical_metric=Decimal("0.80"),  # drops 0.12 > 0.02 margin!
            incumbent_cost_inr=Decimal("3"),
            challenger_cost_inr=Decimal("3"),
            incumbent_timed_out=False,
            challenger_timed_out=False,
            component_touched=True,
        ),
    )
    pr_rep = reg.evaluate_paired_replay(prompt_exp, prompt_rows)
    assert pr_rep.target_improvement_passed is True
    assert pr_rep.non_inferiority_passed is False
    assert pr_rep.admitted is False
    assert "non_inferiority_failed:hindi" in pr_rep.rejection_reasons
    # Failed candidates stay permanently in the trial registry!
    assert len(reg.trials) == 3


def test_f70_post_disclosure_cohort_reuse_and_unexplained_diff_attribution() -> None:
    """Modified candidates require fresh cohorts; disclosed rows stay exploratory only."""
    reg = ChangeImpactRegistry()
    exp1 = ChangeImpactExperiment(
        experiment_id="exp-clean-1",
        cohort_id="cohort-sealed-A",
        changed_component="model",
        incumbent_version="m1",
        challenger_version="m2",
        challenger_digest=DIG_1,
        target_slice="core",
        min_target_improvement=Decimal("0.02"),
        critical_non_inferiority_margin=Decimal("0.01"),
        max_cost_increase_inr=Decimal("5"),
        max_timeout_rate_increase=Decimal("0.01"),
        rollback_plan_ref="rollback-m1",
        rollback_verified=True,
    )
    rows = (
        PairedReplayRow(
            row_id="r-1",
            slice_name="core",
            incumbent_score=Decimal("0.80"),
            challenger_score=Decimal("0.85"),
            incumbent_critical_metric=Decimal("0.95"),
            challenger_critical_metric=Decimal("0.96"),
            incumbent_cost_inr=Decimal("4"),
            challenger_cost_inr=Decimal("4"),
            incumbent_timed_out=False,
            challenger_timed_out=False,
            component_touched=True,
        ),
    )
    rep1 = reg.evaluate_paired_replay(exp1, rows)
    assert rep1.evaluation_mode == "confirmatory"
    assert rep1.admitted is True

    # Modified candidate trying confirmatory replay on already-disclosed cohort-sealed-A is refused!
    modified_exp = exp1.model_copy(
        update={"experiment_id": "exp-tweaked-v2", "challenger_digest": DIG_2}
    )
    with pytest.raises(ChangeImpactError, match="already disclosed"):
        reg.evaluate_paired_replay(modified_exp, rows)

    # Disclosed rows may only be inspected in exploratory_only mode (never admitted).
    exp_rep = reg.evaluate_paired_replay(modified_exp, rows, allow_exploratory=True)
    assert exp_rep.evaluation_mode == "exploratory_only"
    assert exp_rep.admitted is False

    # Confirmatory evaluation on a FRESH cohort with an untouched-component diff flags unexplained!
    fresh_exp = modified_exp.model_copy(
        update={"experiment_id": "exp-fresh-B", "cohort_id": "cohort-sealed-B"}
    )
    unexpl_rows = (rows[0].model_copy(update={"row_id": "u-1", "component_touched": False}),)
    fresh_rep = reg.evaluate_paired_replay(fresh_exp, unexpl_rows)
    assert fresh_rep.no_unexplained_diffs is False
    assert fresh_rep.unexplained_diff_row_ids == ("u-1",)
    assert fresh_rep.admitted is False


def test_f70_target_slice_typo_does_not_burn_sealed_cohort() -> None:
    """A failing target_slice lookup must raise before sealing the cohort digest."""
    reg = ChangeImpactRegistry()
    bad_slice_exp = ChangeImpactExperiment(
        experiment_id="exp-typo",
        cohort_id="cohort-preserved",
        changed_component="parser",
        incumbent_version="v1",
        challenger_version="v2",
        challenger_digest=DIG_1,
        target_slice="missing_slice",
        min_target_improvement=Decimal("0.01"),
        critical_non_inferiority_margin=Decimal("0.01"),
        max_cost_increase_inr=Decimal("5"),
        max_timeout_rate_increase=Decimal("0.01"),
        rollback_plan_ref="rollback-v1",
        rollback_verified=True,
    )
    rows = (
        PairedReplayRow(
            row_id="p-1",
            slice_name="core",
            incumbent_score=Decimal("0.80"),
            challenger_score=Decimal("0.85"),
            incumbent_critical_metric=Decimal("0.95"),
            challenger_critical_metric=Decimal("0.96"),
            incumbent_cost_inr=Decimal("2"),
            challenger_cost_inr=Decimal("2"),
            incumbent_timed_out=False,
            challenger_timed_out=False,
            component_touched=True,
        ),
    )
    with pytest.raises(ChangeImpactError, match="absent from replay cohort"):
        reg.evaluate_paired_replay(bad_slice_exp, rows)

    valid_exp = bad_slice_exp.model_copy(
        update={"experiment_id": "exp-valid", "target_slice": "core"}
    )
    rep = reg.evaluate_paired_replay(valid_exp, rows)
    assert rep.evaluation_mode == "confirmatory"
    assert rep.admitted is True
