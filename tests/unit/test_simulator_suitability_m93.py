"""Unit tests for Chapter 33.3 simulator suitability by intended use (M93)."""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.backtest.simulator_suitability import (
    IssuerHistoryPanel,
    PanelObservation,
    SimulatorSuitabilityError,
    SimulatorValidityContract,
    build_block_bootstrap_challenger,
    build_circular_shift_negative_control,
    build_iid_shuffle_negative_control,
    evaluate_negative_control,
    evaluate_simulator_suitability,
)


def _make_contract(
    *,
    min_historical_periods: int = 12,
    output_interpretation: str = "joint_risk_probability",
) -> SimulatorValidityContract:
    return SimulatorValidityContract(
        simulator_id="flight-sim-v1",
        simulator_version="1.0.0",
        horizon_periods=4,
        regime="credit_tightening",
        population="nifty500_non_financial",
        output_interpretation=output_interpretation,  # type: ignore[arg-type]
        calibration_start=date(2016, 1, 1),
        calibration_end=date(2020, 12, 31),
        evaluation_start=date(2021, 1, 1),
        evaluation_end=date(2026, 12, 31),
        block_resampling_method="circular_block",
        block_length=8,
        min_historical_periods=min_historical_periods,
        challenger_paths=20,
    )


def _make_clustered_persistent_panel(
    *,
    n_periods: int = 16,
    n_issuers: int = 4,
    panel_id: str = "obs-clustered",
) -> IssuerHistoryPanel:
    """Construct a multi-issuer panel with persistent cycles and synchronised contractions."""
    # Persistent wave with a 4-period deep synchronised downturn across all issuers.
    base_rev = [
        Decimal("0.08"),
        Decimal("0.09"),
        Decimal("0.07"),
        Decimal("0.06"),
        Decimal("-0.08"),
        Decimal("-0.12"),
        Decimal("-0.10"),
        Decimal("-0.07"),
        Decimal("0.04"),
        Decimal("0.07"),
        Decimal("0.09"),
        Decimal("0.08"),
        Decimal("0.06"),
        Decimal("0.05"),
        Decimal("0.07"),
        Decimal("0.08"),
    ]
    base_margin = [
        Decimal("0.02"),
        Decimal("0.03"),
        Decimal("0.02"),
        Decimal("0.01"),
        Decimal("-0.04"),
        Decimal("-0.06"),
        Decimal("-0.05"),
        Decimal("-0.03"),
        Decimal("0.01"),
        Decimal("0.02"),
        Decimal("0.03"),
        Decimal("0.02"),
        Decimal("0.01"),
        Decimal("0.01"),
        Decimal("0.02"),
        Decimal("0.02"),
    ]
    obs: list[PanelObservation] = []
    start = date(2021, 3, 31)
    for t in range(n_periods):
        obs_date = start + timedelta(days=90 * t)
        for idx in range(n_issuers):
            jitter = Decimal(idx - 1) * Decimal("0.002")
            obs.append(
                PanelObservation(
                    issuer_id=f"ISS-{idx + 1}",
                    period_index=t,
                    observed_on=obs_date,
                    regime="credit_tightening",
                    revenue_growth=base_rev[t % len(base_rev)] + jitter,
                    margin_change=base_margin[t % len(base_margin)] + jitter / Decimal("2"),
                )
            )
    return IssuerHistoryPanel(panel_id=panel_id, observations=tuple(obs))


def test_marginal_only_simulator_fails_joint_risk_but_supports_hypothetical_stress() -> None:
    """A model matching marginals via independent i.i.d. draws cannot be admitted for joint risk."""
    contract = _make_contract(min_historical_periods=12)
    observed = _make_clustered_persistent_panel(n_periods=16, n_issuers=4)

    # Build 15 paths that preserve each marginal (revenue_growth and margin_change independently
    # shuffled across time and decoupled between revenue and margin) -> marginal matches,
    # persistence & cross-issuer clustering & joint contractions fail!
    rng = random.Random(77)  # noqa: S311
    rev_pool = [o.revenue_growth for o in observed.observations]
    margin_pool = [o.margin_change for o in observed.observations]
    issuers = observed.issuer_ids
    periods = observed.period_indices
    dates = {o.period_index: o.observed_on for o in observed.observations}

    marginal_only_paths: list[IssuerHistoryPanel] = []
    for k in range(15):
        r_draw = list(rev_pool)
        m_draw = list(margin_pool)
        rng.shuffle(r_draw)
        rng.shuffle(m_draw)
        rows = []
        pos = 0
        for p in periods:
            for issuer in issuers:
                rows.append(
                    PanelObservation(
                        issuer_id=issuer,
                        period_index=p,
                        observed_on=dates[p],
                        regime="credit_tightening",
                        revenue_growth=r_draw[pos],
                        margin_change=m_draw[pos],
                    )
                )
                pos += 1
        marginal_only_paths.append(
            IssuerHistoryPanel(panel_id=f"marginal-only-{k}", observations=tuple(rows))
        )

    report = evaluate_simulator_suitability(contract, observed, marginal_only_paths)
    assert report.marginal_passed is True
    assert report.persistence_passed is False
    assert report.shock_clustering_passed is False
    assert report.intended_use_statuses["marginal_distribution"] == "supported"
    assert report.intended_use_statuses["joint_risk_probability"] == "failed"
    assert report.intended_use_statuses["hypothetical_stress_scenario"] == "supported"
    assert report.declared_use_status == "failed"

    # Verdict mapping must be immutable (cannot tamper with failed verdict in place).
    with pytest.raises(TypeError):
        report.intended_use_statuses["joint_risk_probability"] = "supported"  # type: ignore[index]

    # Float seeds are refused.
    with pytest.raises(SimulatorSuitabilityError, match="non-negative integer"):
        build_circular_shift_negative_control(observed, seed=1.5)  # type: ignore[arg-type]

    # Simulated path leaking dates inside calibration window is refused.
    leaky_obs = tuple(
        o.model_copy(update={"observed_on": o.observed_on - timedelta(days=365 * 4)})
        for o in observed.observations
    )
    leaky_path = IssuerHistoryPanel(panel_id="leaky", observations=leaky_obs)
    with pytest.raises(SimulatorSuitabilityError, match="calibration window"):
        evaluate_simulator_suitability(contract, observed, (leaky_path,))


def test_circular_shift_negative_control_passes_while_destructive_iid_shuffle_is_rejected() -> None:
    """Circular shifts retain persistence and cut clustering; i.i.d. shuffles are rejected."""
    contract = _make_contract(min_historical_periods=12)
    observed = _make_clustered_persistent_panel(n_periods=16, n_issuers=4)

    circ_ctrl = build_circular_shift_negative_control(observed, seed=2026)
    circ_eval = evaluate_negative_control(
        observed, circ_ctrl, contract, control_kind="circular_shift"
    )
    assert circ_eval.valid_negative_control is True
    assert circ_eval.marginal_preserved is True
    assert circ_eval.persistence_preserved is True
    assert circ_eval.clustering_materially_reduced is True
    assert circ_eval.clustering_reduction >= contract.negative_control_clustering_reduction_min

    iid_ctrl = build_iid_shuffle_negative_control(observed, seed=2026)
    iid_eval = evaluate_negative_control(observed, iid_ctrl, contract, control_kind="iid_shuffle")
    assert iid_eval.persistence_preserved is False
    assert iid_eval.valid_negative_control is False
    assert "destroyed_within_issuer_persistence" in iid_eval.rejection_reasons

    # Passing an invalid negative control blocks joint-risk admission even for a good simulator.
    good_paths = build_block_bootstrap_challenger(observed, contract)
    blocked_report = evaluate_simulator_suitability(
        contract,
        observed,
        good_paths,
        negative_control_panel=iid_ctrl,
        negative_control_kind="iid_shuffle",
    )
    assert blocked_report.intended_use_statuses["joint_risk_probability"] == "insufficient_evidence"
    assert any(r.startswith("invalid_negative_control:") for r in blocked_report.failure_reasons)


def test_block_bootstrap_passes_suitability_and_extra_paths_cannot_inflate_history() -> None:
    """Joint block-bootstrap paths pass joint-risk suitability; small history stays insufficient."""
    contract = _make_contract(min_historical_periods=12)
    observed = _make_clustered_persistent_panel(n_periods=16, n_issuers=4)

    # A candidate that mirrors the common-time block bootstrap structure passes all checks.
    good_paths = build_block_bootstrap_challenger(observed, contract)
    pass_report = evaluate_simulator_suitability(contract, observed, good_paths)
    assert pass_report.marginal_passed is True
    assert pass_report.persistence_passed is True
    assert pass_report.shock_clustering_passed is True
    assert pass_report.joint_contraction_passed is True
    assert pass_report.negative_control.valid_negative_control is True
    assert pass_report.intended_use_statuses["joint_risk_probability"] == "supported"
    assert pass_report.historical_sample_size == 16

    # Short historical series (6 periods < 12 required): even 60 synthetic paths cannot
    # manufacture historical evidence -> insufficient_evidence for probability estimation.
    short_obs = _make_clustered_persistent_panel(n_periods=6, n_issuers=4, panel_id="short-obs")
    many_synthetic_paths = tuple(
        IssuerHistoryPanel(panel_id=f"synth-{i}", observations=short_obs.observations)
        for i in range(60)
    )
    short_report = evaluate_simulator_suitability(contract, short_obs, many_synthetic_paths)
    assert short_report.historical_sample_size == 6
    assert short_report.synthetic_path_count == 60
    assert short_report.intended_use_statuses["joint_risk_probability"] == "insufficient_evidence"
    assert short_report.intended_use_statuses["marginal_distribution"] == "insufficient_evidence"
    assert short_report.intended_use_statuses["hypothetical_stress_scenario"] == "supported"

    # Overlapping calibration and evaluation windows must be refused upfront.
    with pytest.raises(ValidationError, match="evaluation_start must strictly follow"):
        SimulatorValidityContract(
            simulator_id="bad-sim",
            simulator_version="0.1",
            horizon_periods=4,
            regime="credit_tightening",
            population="nifty500",
            output_interpretation="joint_risk_probability",
            calibration_start=date(2020, 1, 1),
            calibration_end=date(2022, 12, 31),
            evaluation_start=date(2022, 1, 1),
            evaluation_end=date(2024, 12, 31),
        )
