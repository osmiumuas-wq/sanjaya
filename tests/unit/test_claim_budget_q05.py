"""Unit tests for Chapter 35.5 Q05 ClaimFamily, Holm oracle and atomic budget receipts."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from sanjaya.ingest.exchange.eod import IST
from sanjaya.research.claim_budget import (
    BudgetExhaustedError,
    ClaimBudgetError,
    ClaimBudgetLedger,
    ClaimFamily,
    PlannedReadout,
    holm_adjust,
    independent_null_fwer,
)


def _family(
    family_id: str = "fam-1",
    *,
    root_ancestry_id: str = "anc-e12",
    error_target: Decimal = Decimal("0.05"),
    readouts: tuple[PlannedReadout, ...] | None = None,
) -> ClaimFamily:
    planned = (
        readouts
        if readouts is not None
        else (
            PlannedReadout(
                look_id="final",
                alpha_allocation=error_target,
                description="Fixed prospective readout",
            ),
        )
    )
    return ClaimFamily(
        family_id=family_id,
        root_ancestry_id=root_ancestry_id,
        candidate_ids=("cand-v1",),
        claims=("a", "b", "c"),
        endpoints=("interval_score",),
        horizons=("12m",),
        slices=("overall",),
        error_target=error_target,
        minimum_meaningful_effect=Decimal("0.02"),
        planned_readouts=planned,
        stopping_rule="fixed_single_readout",
    )


def test_q05_holm_full_vector_oracle_permuted_missing_and_independent_null_fwer() -> None:
    fam = _family()
    # Permuted input order: b=0.03, a=0.01, c=0.04 -> adjusted a=0.03, b=0.06, c=0.06.
    outcomes = holm_adjust(
        fam,
        {"b": Decimal("0.03"), "a": Decimal("0.01"), "c": Decimal("0.04")},
    )
    by_id = {item.claim_id: item for item in outcomes}
    assert by_id["a"].adjusted_p_value == Decimal("0.03")
    assert by_id["a"].rejected is True
    assert by_id["b"].adjusted_p_value == Decimal("0.06")
    assert by_id["b"].rejected is False
    assert by_id["c"].adjusted_p_value == Decimal("0.06")
    assert by_id["c"].rejected is False

    # Missing endpoint stays inside frozen family (m=3) as conservative p=1; never shrinks m to 2.
    missing_out = holm_adjust(fam, {"a": Decimal("0.01"), "b": None, "c": Decimal("0.04")})
    missing_by_id = {item.claim_id: item for item in missing_out}
    assert missing_by_id["a"].adjusted_p_value == Decimal("0.03")
    assert missing_by_id["b"].was_missing_conservative is True
    assert missing_by_id["b"].adjusted_p_value == Decimal("1")
    assert missing_by_id["c"].adjusted_p_value == Decimal("0.08")

    # Exploratory slice/claim cannot retroactively enter frozen family.
    with pytest.raises(ClaimBudgetError, match="exploratory/unregistered"):
        holm_adjust(fam, {"a": Decimal("0.01"), "post_hoc_slice": Decimal("0.001")})

    # Two independent true-null tests at 5% have FWER = 9.75% (0.0975).
    assert independent_null_fwer(Decimal("0.05"), 2) == Decimal("0.0975")


def test_q05_idempotent_receipts_restarts_renamed_descendants_and_exhaustion(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "budget_ledger.json"
    t0 = datetime(2026, 6, 1, 12, 0, tzinfo=IST)

    fam_orig = _family(
        "fam-orig",
        root_ancestry_id="anc-shared",
        error_target=Decimal("0.05"),
        readouts=(
            PlannedReadout(look_id="look-1", alpha_allocation=Decimal("0.02"), description="L1"),
            PlannedReadout(look_id="look-2", alpha_allocation=Decimal("0.03"), description="L2"),
        ),
    )
    ledger = ClaimBudgetLedger(state_file)
    ledger.register_family(fam_orig)

    p_vals = {"a": Decimal("0.005"), "b": Decimal("0.03"), "c": Decimal("0.04")}
    r1 = ledger.disclose_readout("fam-orig", look_id="look-1", raw_p_values=p_vals, disclosed_at=t0)
    assert r1.validity == "confirmatory"
    assert ledger.remaining_budget("anc-shared") == Decimal("0.03")

    # Worker restart + retried disclosure returns exact receipt without double charge.
    restarted = ClaimBudgetLedger(state_file)
    r1_retry = restarted.disclose_readout(
        "fam-orig",
        look_id="look-1",
        raw_p_values=p_vals,
        disclosed_at=t0 + timedelta(minutes=5),
    )
    assert r1_retry == r1
    assert restarted.remaining_budget("anc-shared") == Decimal("0.03")

    # Conflicting manifest for an already-disclosed (family, look) is rejected.
    with pytest.raises(ClaimBudgetError, match="conflicting claim manifest"):
        restarted.disclose_readout(
            "fam-orig",
            look_id="look-1",
            raw_p_values={"a": Decimal("0.001"), "b": Decimal("0.03"), "c": Decimal("0.04")},
            disclosed_at=t0 + timedelta(minutes=6),
        )

    # Renamed descendant sharing root_ancestry_id CANNOT reset spent budget and fails if exhausted.
    fam_renamed = _family(
        "fam-renamed-v2",
        root_ancestry_id="anc-shared",
        error_target=Decimal("0.05"),
        readouts=(
            PlannedReadout(look_id="try-reset", alpha_allocation=Decimal("0.04"), description="R"),
        ),
    )
    restarted.register_family(fam_renamed)
    with pytest.raises(BudgetExhaustedError, match=r"only 0\.03 remaining"):
        restarted.disclose_readout(
            "fam-renamed-v2",
            look_id="try-reset",
            raw_p_values=p_vals,
            disclosed_at=t0 + timedelta(days=1),
        )

    # Passive dashboard look influencing adaptation downgrades next look to exploratory.
    restarted.record_exposure(
        "fam-orig",
        kind="passive_dashboard",
        recorded_at=t0 + timedelta(days=2),
        influenced_adaptation=True,
        note="Operator inspected intermediate dashboard and tuned hyperparameters",
    )
    r2 = restarted.disclose_readout(
        "fam-orig",
        look_id="look-2",
        raw_p_values=p_vals,
        disclosed_at=t0 + timedelta(days=3),
    )
    assert r2.validity == "exploratory_only"
    assert restarted.remaining_budget("anc-shared") == Decimal("0.00")

    # Safety suspension acts immediately without waiting for inferential budget.
    susp = restarted.trigger_safety_suspension(
        target_id="cand-v1",
        suspended_at=t0 + timedelta(days=4),
        reason="Data feed corruption detected",
    )
    assert susp.waited_for_inference is False
    # Safety suspensions persist across restarts.
    reloaded = ClaimBudgetLedger(state_file)
    assert len(reloaded.suspensions) == 1
    assert reloaded.suspensions[0].target_id == "cand-v1"

    # Numerically equivalent Decimal scale ("0.0050" vs "0.005") matches idempotent receipt cleanly.
    r1_equiv = reloaded.disclose_readout(
        "fam-orig",
        look_id="look-1",
        raw_p_values={"a": Decimal("0.0050"), "b": Decimal("0.030"), "c": Decimal("0.040")},
        disclosed_at=t0 + timedelta(days=5),
    )
    assert r1_equiv == r1

    # Retrying with an extra unregistered exploratory claim is rejected (not silently ignored).
    with pytest.raises(ClaimBudgetError, match="exploratory/unregistered"):
        reloaded.disclose_readout(
            "fam-orig",
            look_id="look-1",
            raw_p_values={**p_vals, "sneaky_slice": Decimal("0.0001")},
            disclosed_at=t0 + timedelta(days=5),
        )

    # Tampered state file with Infinity budget or altered spent amount fails closed on load.
    bad_file = tmp_path / "tampered.json"
    bad_file.write_text(
        state_file.read_text(encoding="utf-8").replace('"0.05"', '"Infinity"', 1),
        encoding="utf-8",
    )
    with pytest.raises(ClaimBudgetError, match="invalid ancestry budget"):
        ClaimBudgetLedger(bad_file)
