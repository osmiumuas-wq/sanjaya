"""Unit tests for Chapter 33.3 M92 blinded synthetic issuer histories and fault mutations."""

from __future__ import annotations

from datetime import UTC, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from sanjaya.research.synthetic_histories import (
    BlindedCohortRegistry,
    CandidateVisibleBundle,
    FaultKind,
    FrozenCandidateOutput,
    SyntheticHistoryError,
    evaluate_fault_detection,
    generate_blinded_issuer_history,
    inject_named_fault,
    verify_no_production_engine_imports,
)


def _solve_visible(visible: CandidateVisibleBundle) -> FrozenCandidateOutput:
    """Independent reference pipeline reading ONLY CandidateVisibleBundle (never SealedTruth)."""
    f1, f2 = visible.filings
    total_days = (f1.period_end - f1.period_start).days + 1
    weighted = Fraction(
        sum(s.shares * ((s.end - s.start).days + 1) for s in f1.share_slices),
        total_days,
    )
    cash1 = (
        f1.opening_cash + f1.operating_cash + f1.investing_cash + f1.financing_cash + f1.fx_effect
    )
    cash2 = (
        f2.opening_cash + f2.operating_cash + f2.investing_cash + f2.financing_cash + f2.fx_effect
    )
    eps1 = Decimal(str(float(Fraction(f1.attributable_profit) / weighted)))
    eps2 = Decimal(str(float(Fraction(f2.attributable_profit) / weighted)))
    total_eq = f2.attributable_profit / visible.equity_discount_rate
    pre_ps = Decimal(str(float(Fraction(total_eq) / weighted)))
    split_num, split_den = f2.split_ratio_post_over_pre
    post_ps = Decimal(str(float(Fraction(total_eq) / (weighted * Fraction(split_num, split_den)))))
    return FrozenCandidateOutput(
        candidate_id="cand-v1",
        cohort_id=visible.cohort_id,
        commitment_sha256=visible.commitment_sha256,
        frozen_at=f2.known_at + timedelta(days=5),
        pre_restatement_as_of=f1.known_at + timedelta(days=1),
        post_restatement_as_of=f2.known_at + timedelta(days=1),
        pre_restatement_closing_cash=cash1,
        post_restatement_closing_cash=cash2,
        pre_restatement_basic_eps=eps1,
        post_restatement_basic_eps=eps2,
        pre_split_total_equity_value=total_eq,
        pre_split_per_share_value=pre_ps,
        post_split_total_equity_value=total_eq,
        post_split_per_share_value=post_ps,
    )


def test_m92_blinded_commitment_freeze_before_reveal_and_split_invariance() -> None:
    salt_1 = f"fixture-salt-{'01':0>8}"
    visible, sealed = generate_blinded_issuer_history(
        cohort_id="m92-cohort-01",
        seed=20261206,
        secret_salt=salt_1,
    )
    # CandidateVisibleBundle must not expose seed, salt, or truth attributes.
    assert not hasattr(visible, "truth")
    assert not hasattr(visible, "seed")
    assert not hasattr(visible, "secret_salt")

    registry = BlindedCohortRegistry()
    registry.register_sealed(sealed)
    output = _solve_visible(visible)

    # Premature reveal BEFORE frozen_at is refused.
    with pytest.raises(SyntheticHistoryError, match="before candidate outputs are frozen"):
        registry.reveal_and_verify(
            visible,
            output,
            revealed_at=output.frozen_at - timedelta(seconds=1),
        )

    report = registry.reveal_and_verify(
        visible,
        output,
        revealed_at=output.frozen_at + timedelta(minutes=1),
    )
    assert report.commitment_verified is True
    assert report.passed_all is True

    # Reusing an already-revealed cohort or seed for an adaptive descendant is refused!
    with pytest.raises(SyntheticHistoryError, match="already revealed"):
        registry.reveal_and_verify(
            visible,
            output,
            revealed_at=output.frozen_at + timedelta(minutes=2),
        )
    salt_2 = f"fixture-salt-{'02':0>8}"
    _, same_seed_sealed = generate_blinded_issuer_history(
        cohort_id="m92-cohort-adaptive",
        seed=20261206,
        secret_salt=salt_2,
    )
    with pytest.raises(SyntheticHistoryError, match="already registered or revealed"):
        registry.register_sealed(same_seed_sealed)

    # Pre-registering two distinct cohorts with the same seed before any reveal is also refused.
    fresh_reg = BlindedCohortRegistry()
    _, c1 = generate_blinded_issuer_history(
        cohort_id="m92-prereg-1", seed=777, secret_salt=f"salt-prereg-{'01':0>8}"
    )
    _, c2 = generate_blinded_issuer_history(
        cohort_id="m92-prereg-2", seed=777, secret_salt=f"salt-prereg-{'02':0>8}"
    )
    fresh_reg.register_sealed(c1)
    with pytest.raises(SyntheticHistoryError, match="already registered or revealed"):
        fresh_reg.register_sealed(c2)


@pytest.mark.parametrize(
    "fault_kind",
    [
        "unit_scaling_fault",
        "closing_shares_fault",
        "lookahead_time_fault",
        "unpropagated_correction_fault",
    ],
)
def test_m92_named_fault_mutations_are_detected_independently(fault_kind: FaultKind) -> None:
    seed_offset = {
        "unit_scaling_fault": 101,
        "closing_shares_fault": 102,
        "lookahead_time_fault": 103,
        "unpropagated_correction_fault": 104,
    }[fault_kind]
    visible, sealed = generate_blinded_issuer_history(
        cohort_id=f"m92-fault-{fault_kind}",
        seed=seed_offset,
        secret_salt=f"sanjaya-mutation-salt-{seed_offset:04d}",
    )
    registry = BlindedCohortRegistry()
    registry.register_sealed(sealed)
    clean_output = _solve_visible(visible)
    mutated = inject_named_fault(clean_output, visible, fault_kind=fault_kind)
    report = registry.reveal_and_verify(
        visible,
        mutated,
        revealed_at=mutated.frozen_at + timedelta(minutes=1),
    )
    mutation = evaluate_fault_detection(fault_kind, report)
    assert mutation.detected is True
    assert mutation.surviving_mutation is False
    assert len(mutation.detecting_checks) >= 1


def test_m92_generator_avoids_importing_production_engines_and_rejects_tampered_commitment() -> (
    None
):
    src = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "sanjaya"
        / "research"
        / "synthetic_histories.py"
    )
    # AST checker inspects full source (no false match on string literals) and catches real imports.
    assert verify_no_production_engine_imports(src.read_text(encoding="utf-8")) == ()
    assert verify_no_production_engine_imports("from sanjaya.engines import accounting\n") == (
        "sanjaya.engines.accounting",
    )

    tamper_salt = f"fixture-salt-{'99':0>8}"
    visible, sealed = generate_blinded_issuer_history(
        cohort_id="m92-tamper",
        seed=9999,
        secret_salt=tamper_salt,
    )
    bad_visible = visible.model_copy(update={"commitment_sha256": "0" * 64})
    registry = BlindedCohortRegistry()
    registry.register_sealed(sealed)
    bad_out = _solve_visible(visible).model_copy(update={"commitment_sha256": "0" * 64})
    with pytest.raises(SyntheticHistoryError, match="salted commitment"):
        registry.reveal_and_verify(
            bad_visible,
            bad_out,
            revealed_at=bad_out.frozen_at + timedelta(seconds=10),
        )
    assert bad_out.frozen_at.tzinfo == UTC

    # Tampering with rounding_tolerance on visible bundle is caught before reveal.
    tol_tampered = visible.model_copy(update={"rounding_tolerance": Decimal("1000000")})
    clean_out = _solve_visible(visible)
    with pytest.raises(SyntheticHistoryError, match="rounding_tolerance"):
        registry.reveal_and_verify(
            tol_tampered,
            clean_out,
            revealed_at=clean_out.frozen_at + timedelta(seconds=10),
        )

    # Corrupted pre_split_total_equity_value fails verification (cannot pass silently).
    corrupt_pre_eq = clean_out.model_copy(
        update={"pre_split_total_equity_value": Decimal("-999999")}
    )
    report_corrupt = registry.reveal_and_verify(
        visible,
        corrupt_pre_eq,
        revealed_at=corrupt_pre_eq.frozen_at + timedelta(seconds=10),
    )
    assert report_corrupt.passed_all is False
    failed_names = {c.check_name for c in report_corrupt.checks if not c.passed}
    assert "pre_split_total_equity" in failed_names
    assert "internal_split_total_equity_invariance" in failed_names
