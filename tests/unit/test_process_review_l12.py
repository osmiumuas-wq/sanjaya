"""Unit tests for Chapter 34.3 outcome-blinded process review and revisions (L12)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.research.process_review import (
    ForecastRevision,
    ForecastRevisionCase,
    ProcessReviewError,
    ProcessRubricScore,
    freeze_process_grade,
    score_revisions_at_common_deadline,
    verify_outcome_reversal_invariance,
)

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def test_l12_frozen_process_grade_is_invariant_to_outcome_reversal() -> None:
    """Reversing downstream outcomes leaves the ex ante frozen process grade unchanged."""
    grade = freeze_process_grade(
        case_id="case-l12-01",
        rubric_id="rubric-checklist-v1",
        frozen_at=T0,
        scores=(
            ProcessRubricScore(
                criterion_id="unit_scale_verified",
                max_score=Decimal("5"),
                score=Decimal("5"),
                evidence_ref="xbrl-reconciled-01",
            ),
            ProcessRubricScore(
                criterion_id="disconfirming_event_declared",
                max_score=Decimal("5"),
                score=Decimal("4"),
                evidence_ref="thesis-l07-node",
            ),
        ),
        outcome_revealed_at=T0 + timedelta(days=180),
    )
    check = verify_outcome_reversal_invariance(grade, outcome_a=1, outcome_b=0)
    assert check.outcome_invariant is True
    assert check.grade_under_outcome_a == Decimal("0.9")
    assert check.grade_under_outcome_b == Decimal("0.9")

    # Attempting to freeze AFTER outcome reveal is rejected immediately!
    with pytest.raises(ProcessReviewError, match="after outcome reveal"):
        freeze_process_grade(
            case_id="case-late",
            rubric_id="rubric-v1",
            frozen_at=T0 + timedelta(days=10),
            outcome_revealed_at=T0,
            scores=(
                ProcessRubricScore(
                    criterion_id="c1",
                    max_score=Decimal("5"),
                    score=Decimal("5"),
                    evidence_ref="ref",
                ),
            ),
        )


def test_l12_common_deadline_scoring_earns_no_extra_observations_and_discloses_denominators() -> (
    None
):
    """Extra revisions earn zero extra sample weight; immature & missing cases are disclosed."""
    deadline = T0 + timedelta(days=90)
    mature_multi_rev = ForecastRevisionCase(
        case_id="case-mature-multi",
        revisions=(
            ForecastRevision(
                revision_id="r1-initial",
                recorded_at=T0,
                probability=Decimal("0.40"),
                evidence_ref="init-model",
            ),
            ForecastRevision(
                revision_id="r2-filing",
                recorded_at=T0 + timedelta(days=30),
                probability=Decimal("0.70"),
                evidence_ref="q3-xbrl",
            ),
            ForecastRevision(
                revision_id="r3-guidance",
                recorded_at=T0 + timedelta(days=60),
                probability=Decimal("0.80"),
                evidence_ref="investor-call",
            ),
            # Post-deadline revision preserved in archive, ignored at common_deadline!
            ForecastRevision(
                revision_id="r4-post-deadline",
                recorded_at=deadline + timedelta(days=5),
                probability=Decimal("0.99"),
                evidence_ref="post-deadline-update",
            ),
        ),
        resolved=True,
        eligible=True,
        outcome_binary=1,
        resolved_at=deadline - timedelta(days=5),
    )
    missing_case = ForecastRevisionCase(
        case_id="case-missing",
        revisions=(
            ForecastRevision(
                revision_id="m1",
                recorded_at=T0,
                probability=Decimal("0.50"),
                evidence_ref="init",
            ),
        ),
        resolved=False,
        eligible=True,
        outcome_binary=None,
    )
    immature_case = ForecastRevisionCase(
        case_id="case-immature",
        revisions=(
            ForecastRevision(
                revision_id="i1",
                recorded_at=T0,
                probability=Decimal("0.60"),
                evidence_ref="init",
            ),
        ),
        resolved=True,
        eligible=True,
        outcome_binary=0,
        resolved_at=deadline + timedelta(days=20),
    )

    rep = score_revisions_at_common_deadline(
        (mature_multi_rev, missing_case, immature_case),
        common_deadline=deadline,
    )
    # 3 total cases, 1 mature eligible, 1 missing, 1 immature -> scored count MUST equal 1!
    assert rep.total_cases == 3
    assert rep.mature_eligible_count == 1
    assert rep.missing_outcome_count == 1
    assert rep.immature_count == 1
    assert rep.scored_observation_count == 1
    assert rep.calibration_eligible_count == 1
    assert rep.total_revisions_preserved == 6
    assert rep.extra_revisions_count == 3
    assert len(rep.preserved_revisions_by_case["case-mature-multi"]) == 4

    # Baseline 0.40 vs y=1 -> Brier (0.60)^2 = 0.36; revised r3 0.80 -> (0.20)^2 = 0.04!
    assert rep.baseline_brier_score == Decimal("0.36")
    assert rep.revised_brier_score == Decimal("0.04")
    assert rep.brier_improvement == Decimal("0.32")
