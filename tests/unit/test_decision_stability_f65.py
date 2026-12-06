"""Unit tests for Chapter 31.3 decision stability analysis (F65)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest

from sanjaya.execution.decision_stability import (
    DecisionStabilityContract,
    DecisionStabilityError,
    DecisionStabilityReport,
    SolverDecisionResult,
    UncertaintyAxis,
    evaluate_decision_stability,
)


def _contract(*, min_boundary_distance: Decimal = Decimal("0.05")) -> DecisionStabilityContract:
    return DecisionStabilityContract(
        analysis_id="stab-01",
        mandate_ref="mandate-v1-sec-4",
        axes=(
            UncertaintyAxis(
                input_name="discount_rate",
                category="valuation_input",
                baseline=Decimal("0.10"),
                min_value=Decimal("0.08"),
                max_value=Decimal("0.12"),
                scale=Decimal("0.01"),  # distance measured in percentage-point units
            ),
            UncertaintyAxis(
                input_name="impact_cost_bps",
                category="cost",
                baseline=Decimal("20"),
                min_value=Decimal("10"),
                max_value=Decimal("30"),
                scale=Decimal("10"),
            ),
        ),
        min_boundary_distance=min_boundary_distance,
        min_stability_fraction=Decimal("0.85"),
        grid_points_per_axis=9,
    )


def _always_valid(_pt: Mapping[str, Decimal], res: SolverDecisionResult) -> bool:
    return res.proposed_weight is None or res.proposed_weight <= Decimal("0.10")


def test_f65_unstable_tiny_perturbation_defers_while_stable_case_holds() -> None:
    """Tiny perturbation switching decision triggers defer; stable decision stays paper_buy."""
    contract = _contract(min_boundary_distance=Decimal("0.50"))

    # Case 1: Knife-edge unstable policy — a 0.002 shift in discount_rate (distance = 0.2 < 0.5)
    # switches paper_buy -> paper_hold!
    def _knife_edge_solver(pt: Mapping[str, Decimal]) -> SolverDecisionResult:
        if pt["discount_rate"] <= Decimal("0.102"):
            return SolverDecisionResult(
                solver_status="optimal",
                decision="paper_buy",
                proposed_weight=Decimal("0.05"),
            )
        return SolverDecisionResult(
            solver_status="optimal",
            decision="paper_hold",
            proposed_weight=Decimal("0.00"),
        )

    unstable_rep = evaluate_decision_stability(contract, _knife_edge_solver, _always_valid)
    assert unstable_rep.baseline_decision == "paper_buy"
    assert unstable_rep.is_stable is False
    assert unstable_rep.deferred_due_to_instability is True
    assert unstable_rep.final_governed_decision == "defer"
    assert unstable_rep.missed_baseline_opportunity is True
    assert unstable_rep.nearest_boundary_distance is not None
    assert unstable_rep.nearest_boundary_distance < Decimal("0.25")
    assert unstable_rep.switches[0].responsible_input == "discount_rate"
    assert unstable_rep.switches[0].from_decision == "paper_buy"
    assert unstable_rep.switches[0].to_decision == "paper_hold"

    # Case 2: Robust policy — stays paper_buy across the entire uncertainty set!
    def _robust_solver(_pt: Mapping[str, Decimal]) -> SolverDecisionResult:
        return SolverDecisionResult(
            solver_status="optimal",
            decision="paper_buy",
            proposed_weight=Decimal("0.05"),
        )

    stable_rep = evaluate_decision_stability(contract, _robust_solver, _always_valid)
    assert stable_rep.is_stable is True
    assert stable_rep.deferred_due_to_instability is False
    assert stable_rep.final_governed_decision == "paper_buy"
    assert stable_rep.stability_fraction == Decimal("1")
    assert stable_rep.nearest_boundary_distance is None
    assert stable_rep.switches == ()

    # Report maps are immutable.
    with pytest.raises(TypeError):
        stable_rep.decision_regions["paper_exit"] = 1  # type: ignore[index]


def test_f65_surfaces_solver_infeasibility_and_independent_constraint_rejection() -> None:
    """Explicitly surfaces infeasible/timeout solver states and rejects constraint violations."""
    contract = _contract()

    # Solver claims optimal but proposes 25% weight > 10% mandate cap -> rejected by verifier!
    def _violating_solver(_pt: Mapping[str, Decimal]) -> SolverDecisionResult:
        return SolverDecisionResult(
            solver_status="optimal",
            decision="paper_buy",
            proposed_weight=Decimal("0.25"),
        )

    viol_rep = evaluate_decision_stability(contract, _violating_solver, _always_valid)
    assert viol_rep.baseline_constraint_verified is False
    assert viol_rep.constraint_violation_count == 1
    assert viol_rep.final_governed_decision == "defer"

    # Solver returns infeasible at high discount rates -> explicitly counted & blocks stability!
    def _infeasible_at_tail(pt: Mapping[str, Decimal]) -> SolverDecisionResult:
        if pt["discount_rate"] > Decimal("0.115"):
            return SolverDecisionResult(solver_status="infeasible", detail="no feasible weights")
        return SolverDecisionResult(
            solver_status="optimal",
            decision="paper_buy",
            proposed_weight=Decimal("0.05"),
        )

    inf_rep = evaluate_decision_stability(contract, _infeasible_at_tail, _always_valid)
    assert inf_rep.solver_failure_counts["infeasible"] > 0
    assert inf_rep.is_stable is False
    assert inf_rep.final_governed_decision == "defer"

    # Diagonal multi-factor switch missed by 1D axis sweeps is caught in Step 3 and triggers defer.
    diag_contract = DecisionStabilityContract(
        analysis_id="stab-diag",
        mandate_ref="mandate-v1",
        axes=(
            UncertaintyAxis(
                input_name="x",
                category="valuation_input",
                baseline=Decimal("0"),
                min_value=Decimal("-1"),
                max_value=Decimal("1"),
            ),
            UncertaintyAxis(
                input_name="y",
                category="cost",
                baseline=Decimal("0"),
                min_value=Decimal("-1"),
                max_value=Decimal("1"),
            ),
        ),
        min_boundary_distance=Decimal("0.5"),
        min_stability_fraction=Decimal("0.85"),
        grid_points_per_axis=11,
    )

    def _diagonal_wedge(pt: Mapping[str, Decimal]) -> SolverDecisionResult:
        if (
            pt["x"] > Decimal("0")
            and pt["y"] > Decimal("0")
            and pt["x"] + pt["y"] <= Decimal("0.6")
        ):
            return SolverDecisionResult(solver_status="optimal", decision="paper_exit")
        return SolverDecisionResult(solver_status="optimal", decision="paper_buy")

    diag_rep = evaluate_decision_stability(diag_contract, _diagonal_wedge, _always_valid)
    assert diag_rep.nearest_boundary_distance is not None
    assert diag_rep.nearest_boundary_distance < Decimal("0.5")
    assert diag_rep.is_stable is False
    assert diag_rep.final_governed_decision == "defer"

    # Exhausted evaluation budget cannot certify is_stable=True.
    tiny_budget = diag_contract.model_copy(update={"max_evaluations": 10})
    budget_rep = evaluate_decision_stability(tiny_budget, _diagonal_wedge, _always_valid)
    assert budget_rep.is_stable is False
    assert budget_rep.final_governed_decision == "defer"

    # Non-paper decisions are strictly refused at construction.
    with pytest.raises(DecisionStabilityError, match="final_governed_decision"):
        DecisionStabilityReport(
            analysis_id="bad",
            mandate_ref="m",
            baseline_solver_status="optimal",
            baseline_decision="paper_buy",
            baseline_constraint_verified=True,
            final_governed_decision="execute_real_order",  # type: ignore[arg-type]
            is_stable=True,
            deferred_due_to_instability=False,
            missed_baseline_opportunity=False,
            evaluations_used=1,
            accepted_evaluations=1,
            constraint_violation_count=0,
            solver_failure_counts={"infeasible": 0, "timeout": 0, "inaccurate": 0},
            decision_regions={"paper_buy": 1},
            stability_fraction=Decimal("1"),
            nearest_boundary_distance=None,
            switches=(),
            detail="invalid",
        )
