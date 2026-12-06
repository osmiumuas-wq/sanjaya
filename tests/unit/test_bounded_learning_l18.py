"""Unit tests for Chapter 34.4 obligation SLIs, readiness, and bounded learning (L18)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.autopilot.bounded_learning_sli import (
    BoundedLearningPrediction,
    DistributionShiftAction,
    ObligationOutcomeRecord,
    evaluate_obligation_slis,
    evaluate_process_readiness,
    reconcile_post_effect_crash,
    respond_to_distribution_shift,
    score_bounded_learning_predictions,
)


def test_l18_obligation_slis_reconcile_excluded_and_stale_filings_fail_readiness() -> None:
    """Exposes excluded/missing obligations honestly and fails readiness on stale filings."""
    sli = evaluate_obligation_slis(
        (
            ObligationOutcomeRecord(obligation_id="ob-1", status="verified_usable"),
            ObligationOutcomeRecord(obligation_id="ob-2", status="verified_usable"),
            ObligationOutcomeRecord(obligation_id="ob-3", status="late"),
            ObligationOutcomeRecord(obligation_id="ob-4", status="missing_evidence"),
            ObligationOutcomeRecord(obligation_id="ob-5", status="correct_abstention"),
            ObligationOutcomeRecord(
                obligation_id="ob-6",
                status="recovered",
                receipt_id="rcpt-recover-01",
            ),
            ObligationOutcomeRecord(
                obligation_id="ob-7",
                status="excluded_cancelled",
                excluded_reason="Issuer suspended under exchange circular",
            ),
        )
    )
    assert sli.scheduled_total == 7
    assert sli.eligible_count == 6
    assert sli.excluded_or_cancelled_count == 1
    assert sli.denominator_reconciled is True
    assert sli.uptime_hides_missing_work is False
    assert sli.verified_usable_rate == Decimal("2") / Decimal("6")
    assert sli.usable_or_abstention_rate == Decimal("3") / Decimal("6")
    assert sli.missing_evidence_rate == Decimal("1") / Decimal("6")

    # Running process with stale filings MUST fail readiness!
    stale_verdict = evaluate_process_readiness(
        process_running=True,
        filing_age_hours=Decimal("72"),
        max_filing_staleness_hours=Decimal("24"),
    )
    assert stale_verdict.process_running is True
    assert stale_verdict.filings_stale is True
    assert stale_verdict.ready is False
    assert stale_verdict.reason == "stale_filings_fail_readiness"


def test_l18_post_effect_crash_distribution_shift_and_unscored_missing_labels() -> None:
    """Enforces ambiguous-effect recovery, non-mutating shift challengers, and unscored gaps."""
    crash = reconcile_post_effect_crash(
        effect_id="eff-ledger-write-01",
        external_effect_dispatched=True,
        receipt_recorded=False,
    )
    assert crash.route == "ambiguous_effect_reconciliation"
    assert crash.blind_redispatch_permitted is False
    assert crash.reconciliation_required is True

    shift = respond_to_distribution_shift(
        alert_id="drift-alert-2026-q4",
        challenger_justified=True,
        challenger_id="sandbox-challenger-v2",
    )
    assert shift.investigation_opened is True
    assert shift.sandbox_challenger_registered is True
    assert shift.production_model_replaced is False
    assert shift.constitution_modified is False
    assert shift.order_authority_granted is False
    with pytest.raises(Exception, match="constitution"):
        DistributionShiftAction(
            alert_id="bad",
            investigation_opened=True,
            sandbox_challenger_registered=False,
            challenger_id=None,
            production_model_replaced=False,
            constitution_modified=True,
            order_authority_granted=False,
        )

    # Missing labels remain unscored (never counted as successful predictions)!
    score_rep = score_bounded_learning_predictions(
        (
            BoundedLearningPrediction(
                prediction_id="p1",
                label_present=True,
                predicted_correct=True,
            ),
            BoundedLearningPrediction(
                prediction_id="p2",
                label_present=True,
                predicted_correct=False,
            ),
            BoundedLearningPrediction(
                prediction_id="p3",
                label_present=False,
            ),
        )
    )
    assert score_rep.total_predictions == 3
    assert score_rep.scored_count == 2
    assert score_rep.unscored_count == 1
    assert score_rep.scored_accuracy == Decimal("0.5")
    assert score_rep.unscored_counted_as_successful is False

    with pytest.raises(ValidationError, match="missing label"):
        BoundedLearningPrediction(
            prediction_id="p-bad",
            label_present=False,
            predicted_correct=True,
        )
