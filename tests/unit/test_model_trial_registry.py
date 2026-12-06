"""Tests for Law 4 ModelTrialRegistry and Brier-skill calibration engine."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from sanjaya.models.trial_registry import (
    ModelRegistryError,
    ModelTrialRegistry,
    ModelTrialSpec,
    ScoredPrediction,
)

DIGEST = "d" * 64


def _ts(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, 12, 0, tzinfo=UTC)


def _spec(trial_id: str) -> ModelTrialSpec:
    return ModelTrialSpec(
        trial_id=trial_id,
        model_family="gradient_boosted_ranker",
        version="1.0.0",
        feature_manifest_digest=DIGEST,
        training_cutoff_at=_ts(2025, 12, 31),
        registered_at=_ts(2026, 1, 2),
        hypothesis_ref="hyp:quality_compounder_v1",
    )


def test_law4_unregistered_and_pre_cutoff_predictions_rejected() -> None:
    registry = ModelTrialRegistry()
    spec = _spec("TRIAL_A")
    registry.register_trial(spec)

    with pytest.raises(ModelRegistryError):
        registry.register_trial(spec)

    with pytest.raises(ModelRegistryError):
        registry.record_prediction(
            ScoredPrediction(
                prediction_id="P_UNREG",
                trial_id="MISSING_TRIAL",
                predicted_prob=Decimal("0.7"),
                realised_outcome=1,
                predicted_at=_ts(2026, 2, 1),
                resolved_at=_ts(2026, 5, 1),
            )
        )

    with pytest.raises(ModelRegistryError):
        registry.record_prediction(
            ScoredPrediction(
                prediction_id="P_LEAK",
                trial_id="TRIAL_A",
                predicted_prob=Decimal("0.8"),
                realised_outcome=1,
                predicted_at=_ts(2025, 11, 15),  # before training_cutoff_at
                resolved_at=_ts(2026, 1, 10),
            )
        )


def test_exact_brier_skill_score_and_ece_calibration() -> None:
    registry = ModelTrialRegistry()
    registry.register_trial(_spec("TRIAL_CAL"))

    rows = [
        ("P1", Decimal("0.90"), 1),
        ("P2", Decimal("0.80"), 1),
        ("P3", Decimal("0.10"), 0),
        ("P4", Decimal("0.20"), 0),
    ]
    for pid, prob, outcome in rows:
        registry.record_prediction(
            ScoredPrediction(
                prediction_id=pid,
                trial_id="TRIAL_CAL",
                predicted_prob=prob,
                realised_outcome=outcome,  # type: ignore[arg-type]
                predicted_at=_ts(2026, 1, 15),
                resolved_at=_ts(2026, 4, 15),
            )
        )

    summary = registry.evaluate_calibration("TRIAL_CAL", num_bins=5)
    # brier = (0.01 + 0.04 + 0.01 + 0.04) / 4 = 0.025
    # empirical = 0.5 -> baseline = 0.25 -> BSS = 1 - 0.025/0.25 = 0.9
    # bins (width 0.2):
    #   [0.0,0.2): P3(0.10->0) => |0.10 - 0| = 0.10 (1/4)
    #   [0.2,0.4): P4(0.20->0) => |0.20 - 0| = 0.20 (1/4)
    #   [0.8,1.0]: P1(0.90->1), P2(0.80->1) => |0.85 - 1| = 0.15 (2/4)
    # ece = 0.25*0.10 + 0.25*0.20 + 0.50*0.15 = 0.15
    assert summary.sample_count == 4
    assert summary.brier_score == Decimal("0.025000")
    assert summary.baseline_brier == Decimal("0.250000")
    assert summary.brier_skill_score == Decimal("0.900000")
    assert summary.ece == Decimal("0.150000")
    assert summary.mean_predicted == Decimal("0.500000")
    assert summary.empirical_rate == Decimal("0.500000")


def test_two_consecutive_negative_quarters_demote_trial_from_voting() -> None:
    registry = ModelTrialRegistry()
    registry.register_trial(_spec("ALPHA"))
    registry.register_trial(_spec("BETA"))
    registry.register_trial(_spec("GAMMA"))

    weights = registry.compute_brier_skill_weights(
        {
            "ALPHA": (Decimal("0.10"), Decimal("0.20")),  # avg +0.15
            "BETA": (Decimal("-0.02"), Decimal("-0.05")),  # two negative -> demoted
            "GAMMA": (Decimal("-0.05"), Decimal("0.15")),  # avg +0.05 -> active
        }
    )
    by_id = {w.trial_id: w for w in weights}
    assert by_id["BETA"].voting_eligible is False
    assert by_id["BETA"].weight == Decimal("0.000000")
    assert by_id["ALPHA"].voting_eligible is True
    assert by_id["GAMMA"].voting_eligible is True
    assert by_id["ALPHA"].weight == Decimal("0.750000")
    assert by_id["GAMMA"].weight == Decimal("0.250000")
    assert sum((w.weight for w in weights), Decimal("0")) == Decimal("1.000000")


def test_law4_blocks_pre_registration_predictions_bad_bins_and_float_bss() -> None:
    registry = ModelTrialRegistry()
    registry.register_trial(_spec("ALPHA"))

    # Prediction after training_cutoff_at (2025-12-31) but before registered_at (2026-01-02).
    with pytest.raises(ModelRegistryError, match="registered_at"):
        registry.record_prediction(
            ScoredPrediction(
                prediction_id="P_EARLY",
                trial_id="ALPHA",
                predicted_prob=Decimal("0.7"),
                realised_outcome=1,
                predicted_at=_ts(2026, 1, 1),
                resolved_at=_ts(2026, 4, 1),
            )
        )

    registry.record_prediction(
        ScoredPrediction(
            prediction_id="P_OK",
            trial_id="ALPHA",
            predicted_prob=Decimal("0.7"),
            realised_outcome=1,
            predicted_at=_ts(2026, 1, 10),
            resolved_at=_ts(2026, 4, 1),
        )
    )
    with pytest.raises(ModelRegistryError, match="num_bins"):
        registry.evaluate_calibration("ALPHA", num_bins=True)

    with pytest.raises(ModelRegistryError, match="duplicate trial_id"):
        registry.compute_brier_skill_weights(
            {
                "ALPHA": (Decimal("0.1"), Decimal("0.1")),
                " ALPHA ": (Decimal("0.2"), Decimal("0.2")),
            }
        )

    with pytest.raises(ModelRegistryError, match="non-finite BSS Decimal"):
        registry.compute_brier_skill_weights(
            {"ALPHA": (0.1, Decimal("0.1"))}  # type: ignore[dict-item]
        )
