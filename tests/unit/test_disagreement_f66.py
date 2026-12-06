"""Unit tests for Chapter 31.3 disagreement attribution (F66)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest

from sanjaya.odds.disagreement import (
    ModelSourceRef,
    ModelSubmission,
    attribute_disagreement,
    evaluate_disagreement_resolution,
)

W_ALPHA = "a" * 64
W_BETA = "b" * 64
W_GAMMA = "c" * 64


def _src(
    source_id: str,
    origin_id: str,
    value: Decimal,
    *,
    unit_scale: str = "crores",
    entity_id: str = "INE002A01018",
) -> ModelSourceRef:
    return ModelSourceRef(
        source_id=source_id,
        canonical_origin_id=origin_id,
        entity_id=entity_id,
        unit_scale=unit_scale,  # type: ignore[arg-type]
        raw_value=value,
    )


def _linear_common_recomputer(
    sub: ModelSubmission, common_inputs: Mapping[str, Decimal]
) -> Decimal:
    # Two valid economic assumptions keyed by parameter_signature on identical normalised revenue:
    # base_case=0.10 margin -> EV=10x NOPAT; conservative=0.08 margin -> EV=8x NOPAT.
    rev = common_inputs["rev-fy26"]
    if sub.parameter_signature == "conservative_margin_8pct":
        return rev * Decimal("0.08")
    return rev * Decimal("0.10")


def test_f66_shared_weights_duplicated_origins_conflicting_units_and_economic_assumptions() -> None:
    """Covers all four Plan 31.3 disagreement fixtures and maturity/coverage ensemble rules."""
    # Fixture 1 & 2: Two models sharing identical weights_sha256 under different names + consuming
    # two outlets that duplicate the SAME canonical_origin_id ("rev-fy26") -> no genuine
    # judgement gap, weights cluster deduplicated, duplicated source evidence exposed.
    alias_1 = ModelSubmission(
        model_id="committee-alpha-alias-1",
        weights_sha256=W_ALPHA,
        objective_id="intrinsic_value_inr",
        parameter_signature="base_margin_10pct",
        entity_id="INE002A01018",
        sources=(_src("news-outlet-1", "rev-fy26", Decimal("100"), unit_scale="crores"),),
        reported_prediction=Decimal("100000000"),
        matured_sample_count=30,
        coverage=Decimal("0.95"),
    )
    alias_2 = ModelSubmission(
        model_id="committee-alpha-alias-2",
        weights_sha256=W_ALPHA,
        objective_id="intrinsic_value_inr",
        parameter_signature="base_margin_10pct",
        entity_id="INE002A01018",
        sources=(_src("wire-syndicate-2", "rev-fy26", Decimal("10000"), unit_scale="lakhs"),),
        # Alias 2 mis-scaled lakhs as units in its reported prediction -> unit conflict resolved!
        reported_prediction=Decimal("1000"),
        matured_sample_count=30,
        coverage=Decimal("0.95"),
    )

    unit_rep = attribute_disagreement(
        [alias_1, alias_2],
        common_input_recomputer=_linear_common_recomputer,
    )
    assert unit_rep.shared_weights_groups == (
        ("committee-alpha-alias-1", "committee-alpha-alias-2"),
    )
    assert unit_rep.duplicated_source_evidence is True
    assert unit_rep.shared_origin_ids == ("rev-fy26",)
    assert "interpretation" in unit_rep.origins
    # On common normalised inputs, aliased models match exactly -> resolved, zero judgement gap!
    assert unit_rep.reported_spread > Decimal("10000")
    assert unit_rep.common_input_spread == Decimal("0")
    assert unit_rep.resolved_after_common_inputs is True
    assert unit_rep.genuine_judgement_disagreement is False
    assert unit_rep.ensemble_weights["committee-alpha-alias-1"] == Decimal("0.5")
    assert unit_rep.ensemble_weights["committee-alpha-alias-2"] == Decimal("0.5")

    # Fixture 3: Independent conservative model diverges genuinely on common inputs, while
    # under-matured challenger is gated out (weight=0); aliased cluster shares 0.5 total vs 0.5!
    conservative = ModelSubmission(
        model_id="committee-conservative",
        weights_sha256=W_BETA,
        objective_id="intrinsic_value_inr",
        parameter_signature="conservative_margin_8pct",
        entity_id="INE002A01018",
        sources=(_src("exchange-xbrl", "rev-fy26", Decimal("100"), unit_scale="crores"),),
        reported_prediction=Decimal("80000000"),
        matured_sample_count=35,
        coverage=Decimal("0.90"),
    )
    immature_challenger = ModelSubmission(
        model_id="committee-immature-gamma",
        weights_sha256=W_GAMMA,
        objective_id="downside_tail",
        parameter_signature="conservative_margin_8pct",
        entity_id="INE002A01018",
        sources=(_src("exchange-xbrl", "rev-fy26", Decimal("100"), unit_scale="crores"),),
        reported_prediction=Decimal("80000000"),
        matured_sample_count=5,
        coverage=Decimal("0.90"),
    )
    gen_rep = attribute_disagreement(
        [alias_1, alias_2, conservative, immature_challenger],
        common_input_recomputer=_linear_common_recomputer,
        min_matured_samples=20,
    )
    assert "model_parameters" in gen_rep.origins
    assert "objectives" in gen_rep.origins
    assert "genuine_prediction_difference" in gen_rep.origins
    assert gen_rep.genuine_judgement_disagreement is True
    assert gen_rep.ineligible_for_ensemble_ids == ("committee-immature-gamma",)
    assert gen_rep.ensemble_weights["committee-immature-gamma"] == Decimal("0")
    # Two eligible weight clusters (W_ALPHA and W_BETA) -> W_BETA gets 0.5, two W_ALPHA aliases
    # split 0.5 (0.25 each) so cloning W_ALPHA never drowns out W_BETA!
    assert gen_rep.ensemble_weights["committee-conservative"] == Decimal("0.5")
    assert gen_rep.ensemble_weights["committee-alpha-alias-1"] == Decimal("0.25")
    assert gen_rep.ensemble_weights["committee-alpha-alias-2"] == Decimal("0.25")

    with pytest.raises(TypeError):
        gen_rep.ensemble_weights["committee-conservative"] = Decimal("1")  # type: ignore[index]


def test_f66_entity_mismatch_and_resolution_impact_summary() -> None:
    """Flags entity_identity origin and measures calibration/effort gains after resolution."""
    m1 = ModelSubmission(
        model_id="m-ind",
        weights_sha256=W_ALPHA,
        objective_id="obj-1",
        parameter_signature="p1",
        entity_id="INE002A01018",
        sources=(_src("s1", "rev-fy26", Decimal("100"), entity_id="INE002A01018"),),
        reported_prediction=Decimal("10"),
        matured_sample_count=25,
        coverage=Decimal("0.9"),
    )
    m2 = ModelSubmission(
        model_id="m-wrong-entity",
        weights_sha256=W_BETA,
        objective_id="obj-1",
        parameter_signature="p1",
        entity_id="INE999Z01099",
        sources=(_src("s2", "rev-fy26", Decimal("100"), entity_id="INE999Z01099"),),
        reported_prediction=Decimal("10"),
        matured_sample_count=25,
        coverage=Decimal("0.9"),
    )
    rep = attribute_disagreement([m1, m2], common_input_recomputer=lambda _s, _i: Decimal("10"))
    assert "entity_identity" in rep.origins
    assert rep.entity_ids_seen == ("INE002A01018", "INE999Z01099")

    impact = evaluate_disagreement_resolution(
        pre_resolution_abs_errors=[Decimal("0.12"), Decimal("0.18")],
        post_resolution_abs_errors=[Decimal("0.04"), Decimal("0.06")],
        pre_review_minutes=Decimal("45"),
        post_review_minutes=Decimal("15"),
    )
    assert impact.improved_accuracy is True
    assert impact.reduced_review_effort is True
    assert impact.mae_improvement == Decimal("0.10")
    assert impact.review_minutes_saved == Decimal("30")


def test_f66_even_length_origin_median_and_ineligible_weight_invariant() -> None:
    """Even-length common-input observations average the two middle values without bias."""
    from sanjaya.odds.disagreement import DisagreementAttributionError, DisagreementReport

    seen_common: dict[str, Decimal] = {}

    def _capture_recomputer(sub: ModelSubmission, common_inputs: Mapping[str, Decimal]) -> Decimal:
        seen_common[sub.model_id] = common_inputs["rev-fy26"]
        return common_inputs["rev-fy26"]

    subs = [
        ModelSubmission(
            model_id="m-low",
            weights_sha256=W_ALPHA,
            objective_id="obj-1",
            parameter_signature="p1",
            entity_id="INE002A01018",
            sources=(_src("s1", "rev-fy26", Decimal("100"), unit_scale="units"),),
            reported_prediction=Decimal("100"),
            matured_sample_count=25,
            coverage=Decimal("0.9"),
        ),
        ModelSubmission(
            model_id="m-high",
            weights_sha256=W_BETA,
            objective_id="obj-1",
            parameter_signature="p1",
            entity_id="INE002A01018",
            sources=(_src("s2", "rev-fy26", Decimal("200"), unit_scale="units"),),
            reported_prediction=Decimal("200"),
            matured_sample_count=25,
            coverage=Decimal("0.9"),
        ),
    ]
    rep = attribute_disagreement(subs, common_input_recomputer=_capture_recomputer)
    assert seen_common["m-low"] == Decimal("150")
    assert seen_common["m-high"] == Decimal("150")
    assert rep.resolved_after_common_inputs is True

    with pytest.raises(DisagreementAttributionError, match="weight 0"):
        DisagreementReport(
            submission_count=2,
            entity_ids_seen=("INE002A01018",),
            unit_scales_seen=("units",),
            reported_spread=Decimal("0"),
            common_input_spread=Decimal("0"),
            reported_predictions={"m1": Decimal("1"), "m2": Decimal("1")},
            common_input_predictions={"m1": Decimal("1"), "m2": Decimal("1")},
            origins=(),
            shared_weights_groups=(),
            shared_origin_ids=(),
            duplicated_source_evidence=False,
            resolved_after_common_inputs=True,
            genuine_judgement_disagreement=False,
            ensemble_eligible=True,
            ensemble_prediction=Decimal("1"),
            ensemble_weights={"m1": Decimal("0.5"), "m2": Decimal("0.5")},
            ineligible_for_ensemble_ids=("m1",),
            detail="bad report",
        )
