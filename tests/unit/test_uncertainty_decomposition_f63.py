"""Unit tests for Chapter 31.3 uncertainty decomposition (F63)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.research.uncertainty_decomposition import (
    JointInputDraw,
    RegimeHorizonForecast,
    ScenarioRange,
    SeparatedUncertaintyRecord,
    UncertaintyComponent,
    UncertaintyDecompositionError,
    evaluate_uncertainty_by_regime_horizon,
    propagate_correlated_uncertainty,
)


def _simple_equity_value(inputs: Mapping[str, Decimal]) -> Decimal:
    # Equity value = 1000 * (1 + rev_growth) * operating_margin * 10
    return (
        Decimal("1000")
        * (Decimal("1") + inputs["rev_growth"])
        * inputs["op_margin"]
        * Decimal("10")
    )


def test_f63_margin_dominated_valuation_and_correlated_revenue_margin_shocks() -> None:
    """Identifies dominant margin input and exposes risk amplification under correlated shocks."""
    # Case 1: Valuation dominated by one uncertain operating margin assumption (huge margin swing,
    # tiny revenue swing).
    margin_dominated_draws = (
        JointInputDraw(
            draw_id="d1",
            inputs={"rev_growth": Decimal("0.09"), "op_margin": Decimal("0.08")},
        ),
        JointInputDraw(
            draw_id="d2",
            inputs={"rev_growth": Decimal("0.10"), "op_margin": Decimal("0.15")},
        ),
        JointInputDraw(
            draw_id="d3",
            inputs={"rev_growth": Decimal("0.11"), "op_margin": Decimal("0.22")},
        ),
    )
    dom_rep = propagate_correlated_uncertainty(
        subject_id="VAL-MARGIN-DOM",
        draws=margin_dominated_draws,
        model_fn=_simple_equity_value,
        ranking_assumptions=("One-at-a-time swings around sample means over 3 paired draws",),
    )
    assert dom_rep.ranking[0].input_name == "op_margin"
    assert dom_rep.ranking[0].rank == 1
    assert dom_rep.ranking[0].swing_share > Decimal("0.85")

    # Case 2: Positively correlated revenue and margin shocks (both fall in downturns, both rise
    # in booms) -> true joint standard deviation strictly exceeds independent-marginal baseline!
    correlated_draws = (
        JointInputDraw(
            draw_id="c1",
            inputs={"rev_growth": Decimal("-0.20"), "op_margin": Decimal("0.08")},
        ),
        JointInputDraw(
            draw_id="c2",
            inputs={"rev_growth": Decimal("-0.10"), "op_margin": Decimal("0.11")},
        ),
        JointInputDraw(
            draw_id="c3",
            inputs={"rev_growth": Decimal("0.10"), "op_margin": Decimal("0.17")},
        ),
        JointInputDraw(
            draw_id="c4",
            inputs={"rev_growth": Decimal("0.20"), "op_margin": Decimal("0.20")},
        ),
    )
    corr_rep = propagate_correlated_uncertainty(
        subject_id="VAL-CORR",
        draws=correlated_draws,
        model_fn=_simple_equity_value,
        ranking_assumptions=("Paired downturn/boom draws preserving positive revenue-margin rho",),
    )
    assert corr_rep.joint_std > corr_rep.independent_std
    assert corr_rep.dependence_std_ratio is not None
    assert corr_rep.dependence_std_ratio > Decimal("1.2")

    # Independent multiplicative draws f(x, y) = x * y must report dependence_std_ratio == 1
    # (no false correlation attribution from nonlinear interaction variance).
    indep_mult_draws = (
        JointInputDraw(draw_id="m1", inputs={"x": Decimal("-1"), "y": Decimal("-1")}),
        JointInputDraw(draw_id="m2", inputs={"x": Decimal("-1"), "y": Decimal("1")}),
        JointInputDraw(draw_id="m3", inputs={"x": Decimal("1"), "y": Decimal("-1")}),
        JointInputDraw(draw_id="m4", inputs={"x": Decimal("1"), "y": Decimal("1")}),
    )
    with pytest.raises(TypeError):
        indep_mult_draws[0].inputs["x"] = Decimal("99")  # type: ignore[index]
    mult_rep = propagate_correlated_uncertainty(
        subject_id="VAL-INDEP-MULT",
        draws=indep_mult_draws,
        model_fn=lambda inp: inp["x"] * inp["y"],
        ranking_assumptions=("Independent 2x2 multiplicative shock grid",),
    )
    assert mult_rep.joint_std == Decimal("1")
    assert mult_rep.independent_std == Decimal("1")
    assert mult_rep.dependence_std_ratio == Decimal("1")


def test_f63_four_way_separation_scenario_label_and_distribution_shift_coverage() -> None:
    """Enforces scenario-range labelling and compares calm vs shift coverage and abstention."""
    # Unjustified scenario distribution CANNOT be labelled probabilistic_interval.
    with pytest.raises(ValidationError, match="scenario_range"):
        ScenarioRange(
            low=Decimal("80"),
            high=Decimal("140"),
            empirically_justified_distribution=False,
            range_label="probabilistic_interval",
            assumption_note="Expert judgement stress range",
        )

    rec = SeparatedUncertaintyRecord(
        subject_id="ISS-ABC",
        unit="INR_per_share",
        measurement=UncertaintyComponent(
            source_kind="measurement",
            low=Decimal("99"),
            point=Decimal("100"),
            high=Decimal("101"),
            evidence_basis="Audited Ind AS filing rounding tolerance",
        ),
        estimation=UncertaintyComponent(
            source_kind="estimation",
            low=Decimal("92"),
            point=Decimal("100"),
            high=Decimal("108"),
            evidence_basis="Bootstrap standard error over 10-year margin history",
        ),
        model_disagreement=UncertaintyComponent(
            source_kind="model_disagreement",
            low=Decimal("95"),
            point=Decimal("100"),
            high=Decimal("112"),
            evidence_basis="DCF vs owner-earnings multiple spread",
        ),
        scenario_assumptions=ScenarioRange(
            low=Decimal("65"),
            high=Decimal("130"),
            empirically_justified_distribution=False,
            range_label="scenario_range",
            assumption_note="Unestimated regulatory tariff stress scenario",
        ),
    )
    assert rec.scenario_assumptions.range_label == "scenario_range"
    assert rec.measurement.width == Decimal("2")

    # Deliberate distribution shift reduces empirical coverage in shift regime vs calm regime.
    eval_records = (
        RegimeHorizonForecast(
            opportunity_id="c1",
            regime="calm",
            horizon_label="1y",
            abstained=False,
            lower=Decimal("90"),
            upper=Decimal("110"),
            realised=Decimal("102"),
        ),
        RegimeHorizonForecast(
            opportunity_id="c2",
            regime="calm",
            horizon_label="1y",
            abstained=False,
            lower=Decimal("90"),
            upper=Decimal("110"),
            realised=Decimal("95"),
        ),
        RegimeHorizonForecast(
            opportunity_id="s1",
            regime="distribution_shift",
            horizon_label="1y",
            abstained=False,
            lower=Decimal("90"),
            upper=Decimal("110"),
            realised=Decimal("70"),
        ),
        RegimeHorizonForecast(
            opportunity_id="s2",
            regime="distribution_shift",
            horizon_label="1y",
            abstained=True,
            realised=Decimal("65"),
        ),
    )
    cov_rep = evaluate_uncertainty_by_regime_horizon(
        eval_records,
        method_name="aci_conformal_v1",
        uses_conformal_time_series=True,
        dependence_assumptions=(
            "Non-exchangeable time series; adaptive conformal inference tracks drift"
        ),
    )
    calm = cov_rep.slices[("calm", "1y")]
    shift = cov_rep.slices[("distribution_shift", "1y")]
    assert calm.empirical_coverage == Decimal("1")
    assert calm.abstention_rate == Decimal("0")
    assert shift.empirical_coverage == Decimal("0")
    assert shift.abstention_rate == Decimal("0.5")

    # Conformal time-series evaluation without dependence_assumptions is refused.
    with pytest.raises(UncertaintyDecompositionError, match="dependence_assumptions"):
        evaluate_uncertainty_by_regime_horizon(
            eval_records,
            method_name="aci_conformal_v1",
            uses_conformal_time_series=True,
            dependence_assumptions="   ",
        )
