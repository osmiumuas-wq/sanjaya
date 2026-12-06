"""Unit tests for Chapter 33.2 M90 competing outcomes and missing-outcome bounds."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.research.competing_outcomes import (
    CaseFollowUp,
    CompetingOutcomeContract,
    CompetingOutcomeError,
    SensitivityScenario,
    compute_competing_incidence,
    compute_missing_outcome_bounds,
)

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def _contract() -> CompetingOutcomeContract:
    return CompetingOutcomeContract(
        estimand_id="est-3y-completion",
        estimand_description="3-year capex completion versus withdrawal competing incidence",
        entry_time_rule="board_announcement_dissemination_timestamp",
        at_risk_population="nifty_500_non_financial_capex_projects",
        terminal_events=("completed", "withdrawn", "other_competing"),
        horizon_days=1095,
    )


def _case(
    case_id: str,
    status: str,
    *,
    binary_outcome: bool | None = None,
) -> CaseFollowUp:
    return CaseFollowUp(
        case_id=case_id,
        entered_at=T0,
        last_verified_at=T0 + timedelta(days=365),
        status=status,  # type: ignore[arg-type]
        binary_outcome=binary_outcome,
    )


def test_m90_competing_risk_incidence_oracle_10_entered_6_withdrawn_4_completed() -> None:
    # Documented Chapter 33.2 / SQL fixture oracle: 6 withdrawn + 4 completed => 0.4, NOT 1.0!
    cases = (
        *(_case(f"c-{i}", "completed", binary_outcome=True) for i in range(4)),
        *(_case(f"w-{j}", "withdrawn", binary_outcome=False) for j in range(6)),
    )
    rep = compute_competing_incidence(_contract(), cases)
    assert rep.at_risk_count == 10
    assert rep.completion_incidence == Decimal("0.4")
    assert rep.withdrawal_incidence == Decimal("0.6")
    assert rep.total_terminal_incidence == Decimal("1")
    assert rep.completion_upper_bound == Decimal("0.4")


def test_m90_assumption_free_bounds_2_success_4_fail_4_missing_and_sensitivity_flip() -> None:
    # Documented Chapter 33.2 oracle: 2 successes, 4 failures, 4 missing mature -> [0.2, 0.6].
    # Threshold 0.5 remains unresolved; pending cases stay separate from missing mature cases.
    cases = (
        *(_case(f"ok-{i}", "completed", binary_outcome=True) for i in range(2)),
        *(_case(f"no-{j}", "withdrawn", binary_outcome=False) for j in range(4)),
        *(_case(f"miss-{k}", "unknown_ascertainment") for k in range(4)),
        _case("open-1", "still_open"),
    )
    scenarios = (
        SensitivityScenario(
            scenario_name="worst_case_missing_fail",
            assumed_missing_success_rate=Decimal("0"),
        ),
        SensitivityScenario(
            scenario_name="best_case_missing_succeed",
            assumed_missing_success_rate=Decimal("1"),
        ),
    )
    bounds = compute_missing_outcome_bounds(
        _contract(),
        cases,
        threshold=Decimal("0.5"),
        scenarios=scenarios,
    )
    assert bounds.cohort_size == 11
    assert bounds.pending_count == 1
    assert bounds.missing_mature_count == 4
    assert bounds.lower_bound == Decimal("0.2")
    assert bounds.upper_bound == Decimal("0.6")
    assert bounds.threshold_verdict == "unresolved"
    assert bounds.conclusion_changes_under_sensitivity is True

    by_name = {s.scenario_name: s for s in bounds.sensitivity_results}
    assert by_name["worst_case_missing_fail"].implied_proportion == Decimal("0.2")
    assert by_name["worst_case_missing_fail"].exceeds_threshold is False
    assert by_name["best_case_missing_succeed"].implied_proportion == Decimal("0.6")
    assert by_name["best_case_missing_succeed"].exceeds_threshold is True

    # Duplicate case_id is refused cleanly.
    with pytest.raises(CompetingOutcomeError, match="duplicate case_id"):
        compute_competing_incidence(
            _contract(), (_case("dup", "completed"), _case("dup", "completed"))
        )

    # Case past horizon_days cannot remain still_open, and unmatured case cannot be missing mature.
    expired_open = CaseFollowUp(
        case_id="expired-open",
        entered_at=T0,
        last_verified_at=T0 + timedelta(days=1095),
        status="still_open",
    )
    with pytest.raises(CompetingOutcomeError, match="still_open"):
        compute_missing_outcome_bounds(_contract(), (expired_open,), threshold=Decimal("0.5"))

    early_missing = _case("too-early-missing", "unknown_ascertainment")
    with pytest.raises(CompetingOutcomeError, match="unknown_ascertainment"):
        compute_missing_outcome_bounds(
            _contract(),
            (early_missing,),
            threshold=Decimal("0.5"),
            as_of=T0 + timedelta(days=400),
        )

    # Zero-missingness exact 0.50 resolves consistently as below_threshold (not exceeding 0.5).
    exact_half = (
        _case("h-1", "completed", binary_outcome=True),
        _case("h-2", "withdrawn", binary_outcome=False),
    )
    half_rep = compute_missing_outcome_bounds(_contract(), exact_half, threshold=Decimal("0.5"))
    assert half_rep.lower_bound == Decimal("0.5")
    assert half_rep.upper_bound == Decimal("0.5")
    assert half_rep.threshold_verdict == "below_threshold"
