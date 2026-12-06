"""Unit tests for Chapter 34.3 out-of-support joint stress without fake odds (L17)."""

from __future__ import annotations

from decimal import Decimal
from types import MappingProxyType

import pytest
from pydantic import ValidationError

from sanjaya.backtest.stress_no_false_prob import (
    HypotheticalJointShock,
    PositionFactorExposure,
    StressClaimRule,
    StressContractError,
    classify_curriculum_evidence,
    evaluate_out_of_support_stress,
)


def test_l17_joint_shock_breaks_claims_reports_real_loss_and_withholds_probability() -> None:
    """Reports assumptions, exposure, broken claims, purchasing-power loss, and path volatility."""
    shock = HypotheticalJointShock(
        shock_id="joint-rate-credit-freeze",
        assumptions=(
            "Parallel sovereign yield +250 bps shock",
            "NBFC wholesale funding spread +400 bps and cyclical margin compression",
        ),
        factor_shocks=MappingProxyType(
            {"equity_beta": Decimal("-0.30"), "funding_spread": Decimal("-0.10")}
        ),
        horizon_years=3,
        cumulative_inflation_rate=Decimal("0.20"),
    )
    exposures = (
        PositionFactorExposure(
            exposure_id="pos-1",
            entity_id="CO-CYC",
            notional_inr=Decimal("1000"),
            factor_sensitivities=MappingProxyType(
                {"equity_beta": Decimal("1.0"), "funding_spread": Decimal("1.0")}
            ),
        ),
    )
    claims = (
        StressClaimRule(
            claim_id="cl-max-nominal-drawdown-250",
            description="Portfolio nominal loss stays <= Rs 250",
            max_tolerable_nominal_loss_inr=Decimal("250"),
        ),
        StressClaimRule(
            claim_id="cl-solvency-buffer-800",
            description="Portfolio nominal loss stays <= Rs 800",
            max_tolerable_nominal_loss_inr=Decimal("800"),
        ),
    )
    rep = evaluate_out_of_support_stress(
        shock,
        exposures,
        claims,
        path_volatility=Decimal("0.28"),
    )
    # Shock causes -40% nominal loss (400 INR); nominal_end=600 -> real_end=600/1.2=500 -> 50% real!
    assert rep.nominal_loss_inr == Decimal("400.0")
    assert rep.real_loss_inr == Decimal("500.0")
    assert rep.real_loss_pct == Decimal("0.5")
    assert rep.horizon_years == 3
    assert rep.path_volatility == Decimal("0.28")
    assert rep.broken_claim_ids == ("cl-max-nominal-drawdown-250",)
    assert rep.surviving_claim_ids == ("cl-solvency-buffer-800",)
    assert rep.probability_status == "unestimated"
    assert rep.estimated_probability is None

    # Refuses inventing probability from the scenario itself!
    with pytest.raises(StressContractError, match="invented stress scenario"):
        evaluate_out_of_support_stress(
            shock,
            exposures,
            claims,
            path_volatility=Decimal("0.28"),
            attempt_infer_probability_from_scenario=True,
        )

    # Refuses attaching validated_probability without separately_validated_probability_evidence!
    with pytest.raises(ValidationError, match="separately_validated_probability_evidence"):
        HypotheticalJointShock(
            shock_id="bad-prob",
            assumptions=("Invented tail",),
            factor_shocks=MappingProxyType({"equity_beta": Decimal("-0.5")}),
            horizon_years=2,
            cumulative_inflation_rate=Decimal("0.1"),
            validated_probability=Decimal("0.01"),
        )


def test_l17_curriculum_distinguishes_measured_frequencies_from_stress_examples() -> None:
    """Curriculum separator rejects frequency labels on stress exercises and verifies empirical."""
    measured = classify_curriculum_evidence(
        exercise_id="ex-nse-drawdowns-1999-2025",
        kind="measured_empirical_frequency",
        sample_count=6500,
        observation_window="1999-01-01 to 2025-12-31",
        licensed_source_ref="nse-index-total-return-archive",
        proposed_frequency_estimate=Decimal("0.032"),
    )
    assert measured.carries_measured_frequency is True
    assert measured.frequency_estimate == Decimal("0.032")

    stress_ex = classify_curriculum_evidence(
        exercise_id="ex-synthetic-stagflation",
        kind="hypothetical_stress_example",
        scenario_shock_id="joint-rate-credit-freeze",
    )
    assert stress_ex.carries_measured_frequency is False
    assert stress_ex.frequency_estimate is None

    with pytest.raises(StressContractError, match="cannot carry a frequency estimate"):
        classify_curriculum_evidence(
            exercise_id="ex-bad-stress",
            kind="hypothetical_stress_example",
            scenario_shock_id="joint-rate-credit-freeze",
            proposed_frequency_estimate=Decimal("0.02"),
        )
