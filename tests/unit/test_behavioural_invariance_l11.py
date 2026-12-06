"""Unit tests for Chapter 34.3 behavioural invariance and reviewer variation (L11)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.research.behavioural_invariance import (
    BehaviouralInvarianceError,
    CosmeticFrame,
    EconomicCore,
    MaskedDossierVariant,
    OwnerOverrideRecord,
    ReviewerJudgementObservation,
    apply_owner_override,
    evaluate_cosmetic_invariance,
    evaluate_reviewer_variation_and_accuracy,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def test_l11_cosmetic_masking_invariance_and_substantive_override_new_case() -> None:
    """Cosmetic labels/order/anchors keep valuation invariant; constraint change opens new case."""
    core = EconomicCore(
        case_id="case-ind-01",
        cash_inr=Decimal("250"),
        tax_rate=Decimal("0.25"),
        ownership_share=Decimal("1.0"),
        signed_cap_inr=Decimal("500000"),
        expected_cash_flow_inr=Decimal("120"),
    )
    variants = (
        MaskedDossierVariant(
            variant_id="v-baseline",
            economic_core=core,
            cosmetic_frame=CosmeticFrame(
                frame_id="fr-1",
                display_name="SYNTH-ALPHA",
                presentation_order=1,
                acquisition_anchor_inr=Decimal("90"),
                windfall_label="regular_earnings",
            ),
            evaluated_value_inr=Decimal("1150.0000"),
        ),
        MaskedDossierVariant(
            variant_id="v-reframed-windfall",
            economic_core=core,
            cosmetic_frame=CosmeticFrame(
                frame_id="fr-2",
                display_name="MASKED-ISSUER-99",
                presentation_order=7,
                acquisition_anchor_inr=Decimal("2500"),
                windfall_label="windfall_bonus",
            ),
            evaluated_value_inr=Decimal("1150.00005"),
        ),
    )
    rep = evaluate_cosmetic_invariance(Decimal("1150"), variants, tolerance_inr=Decimal("0.001"))
    assert rep.invariant is True
    assert rep.deviant_variant_ids == ()

    # Changing substantive tax rate across variants refuses silently mixing under one case!
    mutated_core = core.model_copy(update={"tax_rate": Decimal("0.30")})
    with pytest.raises(BehaviouralInvarianceError, match="requires new case"):
        evaluate_cosmetic_invariance(
            Decimal("1150"),
            (
                variants[0],
                variants[1].model_copy(update={"economic_core": mutated_core}),
            ),
        )

    # Substantive owner override requires a new case_id while preserving the original reason & case.
    with pytest.raises(ValidationError, match="new_case_id"):
        OwnerOverrideRecord(
            override_id="ov-bad",
            case_id="case-ind-01",
            reason="Lower cap requested",
            recorded_at=T0,
            substantive_constraint_changed=True,
        )
    handled = apply_owner_override(
        OwnerOverrideRecord(
            override_id="ov-01",
            case_id="case-ind-01",
            reason="Reduce mandate cap after sector concentration review",
            recorded_at=T0,
            substantive_constraint_changed=True,
            new_case_id="case-ind-01-rev2",
        )
    )
    assert handled.requires_new_case is True
    assert handled.active_case_id == "case-ind-01-rev2"
    assert handled.original_case_preserved is True


def test_l11_shared_unit_error_fails_independent_accuracy_even_when_all_reviewers_agree() -> None:
    """Measures within/between variation and fails shared unit errors despite 100% consensus."""
    # Unanimous agreement on 1000 INR crore when independent oracle is 100 INR crore (10x unit bug!)
    shared_error_obs = (
        ReviewerJudgementObservation(
            observation_id="o1",
            reviewer_id="rev-A",
            repeat_round=1,
            randomisation_seed=11,
            estimated_value_inr=Decimal("1000"),
        ),
        ReviewerJudgementObservation(
            observation_id="o2",
            reviewer_id="rev-A",
            repeat_round=2,
            randomisation_seed=22,
            estimated_value_inr=Decimal("1000"),
        ),
        ReviewerJudgementObservation(
            observation_id="o3",
            reviewer_id="rev-B",
            repeat_round=1,
            randomisation_seed=33,
            estimated_value_inr=Decimal("1000"),
        ),
    )
    err_rep = evaluate_reviewer_variation_and_accuracy(
        shared_error_obs,
        independent_oracle_value_inr=Decimal("100"),
    )
    assert err_rep.within_reviewer_max_spread == Decimal("0")
    assert err_rep.between_reviewer_spread == Decimal("0")
    assert err_rep.consensus_agreement is True
    assert err_rep.max_oracle_error_inr == Decimal("900")
    assert err_rep.independent_accuracy_passed is False
    assert "shared_error_failed_independent_accuracy" in err_rep.failure_reasons

    # Non-zero within-reviewer noise is also surfaced explicitly.
    noisy_obs = (
        shared_error_obs[0].model_copy(update={"estimated_value_inr": Decimal("100")}),
        shared_error_obs[1].model_copy(update={"estimated_value_inr": Decimal("112")}),
    )
    noisy_rep = evaluate_reviewer_variation_and_accuracy(
        noisy_obs,
        independent_oracle_value_inr=Decimal("105"),
    )
    assert noisy_rep.within_reviewer_spreads["rev-A"] == Decimal("12")
    assert "excessive_within_reviewer_variation" in noisy_rep.failure_reasons
