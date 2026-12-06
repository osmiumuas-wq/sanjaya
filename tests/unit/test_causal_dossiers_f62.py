"""Unit tests for Chapter 31.3 causal assumption dossiers (F62)."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.research.causal_dossiers import (
    CausalAnalysisRegistration,
    CausalDossierError,
    CausalGraph,
    CausalObservation,
    check_backdoor_identification,
    evaluate_causal_dossier,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def _synthetic_common_cause_dataset(n: int = 80) -> tuple[CausalObservation, ...]:
    """Generate data where common cause Z drives BOTH T and Y (true effect T -> Y is 0)."""
    rng = random.Random(20261206)  # noqa: S311
    obs: list[CausalObservation] = []
    for idx in range(n):
        z = Decimal(str(round(rng.gauss(0.0, 2.0), 4)))
        e_t = Decimal(str(round(rng.gauss(0.0, 1.0), 4)))
        e_y = Decimal(str(round(rng.gauss(0.0, 0.2), 4)))
        # Z drives BOTH T and Y -> strong spurious naive correlation, true T->Y = 0!
        t_val = Decimal("1.5") * z + e_t
        y_val = Decimal("2.0") * z + e_y
        placebo = Decimal(str(round(rng.gauss(0.0, 1.0), 4)))
        # Pre-treatment outcome depends on Z (baseline) plus noise, NOT on T.
        pre_y = Decimal("1.2") * z + Decimal(str(round(rng.gauss(0.0, 0.2), 4)))
        obs.append(
            CausalObservation(
                obs_id=f"obs-{idx}",
                values={"Z": z, "T": t_val, "Y": y_val},
                placebo_treatment=placebo,
                pre_treatment_outcome=pre_y,
            )
        )
    return tuple(obs)


def test_f62_common_cause_confounding_placebo_and_pre_treatment_refutations() -> None:
    """Naive correlation implies false effect; backdoor adjustment recovers ~0 and controls pass."""
    primary_dag = CausalGraph(
        graph_id="dag-observed-confounder",
        version=1,
        description="Observed macro demand Z confounds capex T and margin Y",
        nodes=("Z", "T", "Y"),
        edges=(("Z", "T"), ("Z", "Y"), ("T", "Y")),
    )
    unmeasured_dag = CausalGraph(
        graph_id="dag-unobserved-confounder",
        version=1,
        description="Unobserved promoter quality U confounds T and Y",
        nodes=("Z", "U", "T", "Y"),
        edges=(("Z", "T"), ("Z", "Y"), ("U", "T"), ("U", "Y"), ("T", "Y")),
        unobserved_nodes=("U",),
    )
    no_confounder_dag = CausalGraph(
        graph_id="dag-no-confounder",
        version=1,
        description="Alternative plausible graph assuming Z does not affect Y directly",
        nodes=("Z", "T", "Y"),
        edges=(("Z", "T"), ("T", "Y")),
    )

    reg = CausalAnalysisRegistration(
        dossier_id="dossier-capex-margin-v1",
        version=1,
        registered_at=T0,
        treatment="T",
        outcome="Y",
        estimand_description="ATE of capex expansion T on operating margin Y",
        primary_graph=primary_dag,
        alternative_graphs=(unmeasured_dag, no_confounder_dag),
        proposed_adjustment_set=("Z",),
        confounder_assumptions=("Macro cycle Z is observed prior to T and Y",),
        treatment_timing_rule="T measured at FY-start; Y measured at FY-end; pre_Y at prior FY",
    )
    data = _synthetic_common_cause_dataset(80)

    report = evaluate_causal_dossier(
        reg,
        data,
        evaluated_at=T0 + timedelta(minutes=5),
        alternative_adjustment_sets={"dag-no-confounder": ()},
    )

    # Naive slope is strongly positive (~0.9+) due to common cause Z, while backdoor-adjusted is ~0!
    assert report.primary_estimate.identification_status == "identified"
    assert report.primary_estimate.naive_estimate > Decimal("0.8")
    assert report.primary_estimate.adjusted_estimate is not None
    assert abs(report.primary_estimate.adjusted_estimate) < Decimal("0.1")

    # Unobserved-confounder DAG MUST receive status="unidentified" with unblocked path exposed!
    unid = report.alternative_estimates["dag-unobserved-confounder"]
    assert unid.identification_status == "unidentified"
    assert unid.adjusted_estimate is None
    assert ("T", "U", "Y") in unid.unblocked_backdoor_paths

    # Primary (adjusting Z -> ~0) vs no-confounder DAG (no adjustment -> ~0.9): spread > 0.8!
    assert report.magnitude_spread_across_graphs is not None
    assert report.magnitude_spread_across_graphs > Decimal("0.8")

    # Placebo treatment and pre-treatment outcome negative controls both pass, while residual
    # identification uncertainty remains explicitly documented.
    assert report.placebo_control.tested is True
    assert report.placebo_control.passed is True
    assert report.pre_treatment_control.tested is True
    assert report.pre_treatment_control.passed is True
    assert (
        "residual identification uncertainty" in report.residual_identification_uncertainty.lower()
    )

    # Alternative estimates map is immutable.
    with pytest.raises(TypeError):
        report.alternative_estimates["injected"] = report.primary_estimate  # type: ignore[index]


def test_f62_rejects_cycles_post_hoc_evaluation_and_post_treatment_conditioning() -> None:
    """Rejects cyclic graphs, evaluation before registration, and conditioning on mediators."""
    with pytest.raises(ValidationError, match="cycle"):
        CausalGraph(
            graph_id="cyclic",
            version=1,
            description="Invalid cycle",
            nodes=("A", "B"),
            edges=(("A", "B"), ("B", "A")),
        )

    # Conditioning on a mediator M (descendant of T) must be marked unidentified.
    mediator_dag = CausalGraph(
        graph_id="dag-mediator",
        version=1,
        description="T -> M -> Y",
        nodes=("T", "M", "Y"),
        edges=(("T", "M"), ("M", "Y")),
    )
    reg = CausalAnalysisRegistration(
        dossier_id="dossier-med",
        version=1,
        registered_at=T0,
        treatment="T",
        outcome="Y",
        estimand_description="Total effect of T on Y",
        primary_graph=mediator_dag,
        proposed_adjustment_set=("M",),
        confounder_assumptions=("Incorrectly proposes conditioning on mediator M",),
        treatment_timing_rule="T before M before Y",
    )
    obs = tuple(
        CausalObservation(
            obs_id=f"r-{i}",
            values={"T": Decimal(i), "M": Decimal(i * 2), "Y": Decimal(i * 3)},
        )
        for i in range(1, 6)
    )

    # Evaluating BEFORE registration is refused!
    with pytest.raises(CausalDossierError, match="registered before"):
        evaluate_causal_dossier(reg, obs, evaluated_at=T0 - timedelta(seconds=1))

    med_rep = evaluate_causal_dossier(reg, obs, evaluated_at=T0 + timedelta(seconds=1))
    assert med_rep.primary_estimate.identification_status == "unidentified"
    assert "descendant" in med_rep.primary_estimate.rationale

    # Missing treatment/outcome cannot silently return "identified".
    status, _, _ = check_backdoor_identification(
        mediator_dag, treatment="UNKNOWN", outcome="Y", adjustment_set=()
    )
    assert status == "unidentified"

    # Frozen CausalObservation.values cannot be mutated in place.
    with pytest.raises(TypeError):
        obs[0].values["T"] = Decimal("999")  # type: ignore[index]

    # Mean-centered L2-scaled OLS stays exact on shifted large-scale values (1e14 + i).
    simple_dag = CausalGraph(
        graph_id="dag-simple",
        version=1,
        description="T -> Y",
        nodes=("T", "Y"),
        edges=(("T", "Y"),),
    )
    reg_shift = CausalAnalysisRegistration(
        dossier_id="dossier-shift",
        version=1,
        registered_at=T0,
        treatment="T",
        outcome="Y",
        estimand_description="Exact slope under large offset",
        primary_graph=simple_dag,
        confounder_assumptions=("No unobserved confounders",),
        treatment_timing_rule="T precedes Y",
    )
    shifted_obs = tuple(
        CausalObservation(
            obs_id=f"s-{i}",
            values={"T": Decimal("100000000000000") + Decimal(i), "Y": Decimal(2 * i)},
        )
        for i in range(1, 6)
    )
    shift_rep = evaluate_causal_dossier(
        reg_shift, shifted_obs, evaluated_at=T0 + timedelta(seconds=1)
    )
    assert shift_rep.primary_estimate.adjusted_estimate is not None
    assert abs(shift_rep.primary_estimate.adjusted_estimate - Decimal("2")) < Decimal("1e-20")

    # Unknown alternative graph key in alternative_adjustment_sets raises CausalDossierError.
    with pytest.raises(CausalDossierError, match="unknown alternative graph"):
        evaluate_causal_dossier(
            reg_shift,
            shifted_obs,
            evaluated_at=T0 + timedelta(seconds=1),
            alternative_adjustment_sets={"NON_EXISTENT": ()},
        )
