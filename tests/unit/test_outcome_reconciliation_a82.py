"""Unit tests for Chapter 32.3 outcome reconciliation and restore fencing (A82)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sanjaya.autopilot.outcome_reconciliation import (
    ExternalEffectIntent,
    IntendedEffectCheck,
    OutcomeReconciliationCoordinator,
    OutcomeReconciliationError,
    verify_intended_effect_completion,
)


def test_a82_rejects_empty_report_and_incomplete_backup_despite_exit_code_zero() -> None:
    """Exit code 0 cannot pass empty report, missing backup object, or unbalanced ledger."""
    empty_report = verify_intended_effect_completion(
        IntendedEffectCheck(
            intent_id="rep-01",
            effect_kind="report",
            process_exit_code=0,
            accepted_generation=4,
            report_body_non_empty=False,
        )
    )
    assert empty_report.verified is False
    assert empty_report.disposition == "failed_verification"
    assert "empty_report_rejected" in empty_report.missing_or_failed_checks

    bad_backup = verify_intended_effect_completion(
        IntendedEffectCheck(
            intent_id="bkp-01",
            effect_kind="backup",
            process_exit_code=0,
            expected_backup_objects=("wal-001", "snapshot-manifest"),
            manifest_present_objects=("wal-001",),
            restore_verified=True,
        )
    )
    assert bad_backup.verified is False
    assert "backup_manifest_omits_objects:snapshot-manifest" in bad_backup.missing_or_failed_checks

    good_paper = verify_intended_effect_completion(
        IntendedEffectCheck(
            intent_id="paper-01",
            effect_kind="paper_event",
            process_exit_code=0,
            ledger_balanced=True,
            reconciled_state=True,
        )
    )
    assert good_paper.verified is True
    assert good_paper.disposition == "verified_completed"


def test_a82_lost_response_idempotent_vs_non_idempotent_and_restore_epoch_fencing() -> None:
    """Resolves lost responses cleanly and fences prior epoch across point-in-time restore."""
    coord = OutcomeReconciliationCoordinator(initial_deployment_epoch=1)

    # Case 1: Idempotent destination succeeds silently then loses ACK -> target inspection sees it!
    intent_idem = ExternalEffectIntent(
        intent_id="int-idem",
        business_idempotency_key="biz-upload-01",
        deployment_epoch=1,
        authority_generation=3,
        max_charge_inr=Decimal("25"),
        destination_id="object_store_archive",
        receiver_supports_idempotency=True,
    )
    coord.persist_intent(intent_idem)
    res_idem = coord.resolve_lost_response("int-idem", target_lookup_observed_settled=True)
    assert res_idem.disposition == "verified_already_delivered"
    assert res_idem.retry_permitted is False
    assert res_idem.blind_retry_blocked is True

    # Case 2: Non-idempotent destination loses ACK -> blocks blind retry & flags duplicate risk!
    intent_non = ExternalEffectIntent(
        intent_id="int-nonidem",
        business_idempotency_key="biz-alert-02",
        deployment_epoch=1,
        authority_generation=3,
        max_charge_inr=Decimal("5"),
        destination_id="legacy_webhook_no_idem",
        receiver_supports_idempotency=False,
    )
    coord.persist_intent(intent_non)
    res_non = coord.resolve_lost_response("int-nonidem", target_lookup_observed_settled=None)
    assert res_non.disposition == "suspended_residual_duplicate_risk"
    assert res_non.retry_permitted is False
    assert res_non.residual_duplicate_risk is True

    # Point-in-time restore: leave an in-flight intent active -> fence under fresh external epoch!
    inflight = ExternalEffectIntent(
        intent_id="int-gap",
        business_idempotency_key="biz-gap-03",
        deployment_epoch=1,
        authority_generation=3,
        max_charge_inr=Decimal("10"),
        destination_id="object_store_archive",
        receiver_supports_idempotency=True,
    )
    coord.persist_intent(inflight)
    coord.fence_after_restore(new_external_epoch=2)
    assert coord.dispatch_halted_for_restore is True
    assert 1 in coord.fenced_epochs

    # Dispatch remains blocked until int-gap is reconciled!
    with pytest.raises(OutcomeReconciliationError, match="unresolved"):
        coord.resume_dispatch_after_restore()

    coord.resolve_lost_response("int-gap", target_lookup_observed_settled=True)
    coord.resume_dispatch_after_restore()
    assert coord.dispatch_halted_for_restore is False

    # Reusing fenced epoch 1 is permanently blocked!
    with pytest.raises(OutcomeReconciliationError, match="fenced"):
        coord.persist_intent(
            ExternalEffectIntent(
                intent_id="int-old-epoch",
                business_idempotency_key="biz-04",
                deployment_epoch=1,
                authority_generation=3,
                max_charge_inr=Decimal("5"),
                destination_id="object_store_archive",
                receiver_supports_idempotency=True,
            )
        )
