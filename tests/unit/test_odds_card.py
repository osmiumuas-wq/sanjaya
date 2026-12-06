"""Tests for Engine E11 deterministic OddsCard composer and division gates."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.odds.odds_card import (
    AnalogEstimate,
    ModelEstimate,
    OddsCardInput,
    SimulationEstimate,
    TrackRecordEstimate,
    build_odds_card,
)

SNAP = "a" * 64


def _ts() -> datetime:
    return datetime(2026, 12, 4, 12, 10, tzinfo=UTC)


def _base_input(**overrides: object) -> OddsCardInput:
    payload: dict[str, object] = {
        "card_id": "OC-2026-12-04-0001",
        "symbol": "TCS",
        "division": "compounders",
        "playbook_id": "Q1",
        "as_of": _ts(),
        "snapshot_digest": SNAP,
        "horizon_years": 3,
        "hurdle_rate_cagr": Decimal("0.12"),
        "reserve_yield_cagr": Decimal("0.07"),
        "conviction_grade": "A",
        "margin_of_safety": Decimal("0.30"),
        "disagreement_threshold": Decimal("0.08"),
        "analogs": AnalogEstimate(
            total_observations=200,
            effective_sample_size=120,
            expected_return_cagr=Decimal("0.16"),
            lower_80_cagr=Decimal("0.09"),
            upper_80_cagr=Decimal("0.22"),
            prob_loss=Decimal("0.10"),
        ),
        "simulation": SimulationEstimate(
            path_count=10000,
            expected_return_cagr=Decimal("0.15"),
            lower_80_cagr=Decimal("0.08"),
            upper_80_cagr=Decimal("0.21"),
        ),
        "model_view": ModelEstimate(
            prob_beats_benchmark=Decimal("0.65"),
            expected_return_cagr=Decimal("0.14"),
            lower_80_cagr=Decimal("0.085"),
            upper_80_cagr=Decimal("0.195"),
        ),
        "track_record": TrackRecordEstimate(
            scored_card_count=40,
            trailing_brier=Decimal("0.20"),
            baseline_brier=Decimal("0.25"),
        ),
    }
    payload.update(overrides)
    return OddsCardInput.model_validate(payload)


def test_favourable_compounder_card_combines_precision_weights() -> None:
    card = build_odds_card(_base_input())
    assert card.is_investment_advice is False
    assert card.disagreement_widened is False
    assert card.verdict == "favourable"
    assert card.eligible_for_risk_kernel is True
    assert card.paper_only is False
    assert card.combined_expected_cagr >= Decimal("0.14")
    assert card.combined_lower_80_cagr > Decimal("0.07")


def test_insufficient_analogs_blocks_value_but_permits_high_mos_a_compounder() -> None:
    sparse_analogs = AnalogEstimate(
        total_observations=25,
        effective_sample_size=18,
        expected_return_cagr=Decimal("0.16"),
        lower_80_cagr=Decimal("0.09"),
        upper_80_cagr=Decimal("0.22"),
        prob_loss=Decimal("0.12"),
    )
    value_card = build_odds_card(
        _base_input(
            division="value",
            analogs=sparse_analogs,
            margin_of_safety=Decimal("0.45"),
        )
    )
    assert value_card.verdict == "insufficient_evidence"
    assert value_card.eligible_for_risk_kernel is False

    compounder_card = build_odds_card(
        _base_input(
            division="compounders",
            conviction_grade="A",
            analogs=sparse_analogs,
            margin_of_safety=Decimal("0.35"),
        )
    )
    assert compounder_card.verdict == "insufficient_evidence"
    assert compounder_card.eligible_for_risk_kernel is True
    assert compounder_card.paper_only is False

    low_mos_compounder = build_odds_card(
        _base_input(
            division="compounders",
            conviction_grade="A",
            analogs=sparse_analogs,
            margin_of_safety=Decimal("0.34"),
        )
    )
    assert low_mos_compounder.eligible_for_risk_kernel is False


def test_disagreement_widening_coin_flip_and_unfavourable_blocking() -> None:
    # Moderate dispersion (>0.08, <=0.16) widens intervals -> forces coin_flip instead of favourable
    disagree = build_odds_card(
        _base_input(
            division="value",
            conviction_grade="B",
            analogs=AnalogEstimate(
                total_observations=120,
                effective_sample_size=60,
                expected_return_cagr=Decimal("0.20"),
                lower_80_cagr=Decimal("0.12"),
                upper_80_cagr=Decimal("0.28"),
                prob_loss=Decimal("0.05"),
            ),
            model_view=ModelEstimate(
                prob_beats_benchmark=Decimal("0.55"),
                expected_return_cagr=Decimal("0.10"),
                lower_80_cagr=Decimal("0.08"),
                upper_80_cagr=Decimal("0.12"),
            ),
        )
    )
    assert disagree.disagreement_widened is True
    assert disagree.verdict == "coin_flip"
    assert disagree.eligible_for_risk_kernel is True
    assert disagree.paper_only is True

    # Expected return below reserve yield -> unfavourable & blocked
    unfav = build_odds_card(
        _base_input(
            analogs=AnalogEstimate(
                total_observations=100,
                effective_sample_size=50,
                expected_return_cagr=Decimal("0.04"),
                lower_80_cagr=Decimal("-0.02"),
                upper_80_cagr=Decimal("0.09"),
                prob_loss=Decimal("0.35"),
            ),
            simulation=SimulationEstimate(
                path_count=10000,
                expected_return_cagr=Decimal("0.05"),
                lower_80_cagr=Decimal("-0.01"),
                upper_80_cagr=Decimal("0.10"),
            ),
            model_view=ModelEstimate(
                prob_beats_benchmark=Decimal("0.30"),
                expected_return_cagr=Decimal("0.05"),
                lower_80_cagr=Decimal("0.00"),
                upper_80_cagr=Decimal("0.09"),
            ),
        )
    )
    assert unfav.verdict == "unfavourable"
    assert unfav.eligible_for_risk_kernel is False

    # Invalid reserve yield exceeding hurdle is rejected at input validation
    with pytest.raises(ValidationError):
        _base_input(reserve_yield_cagr=Decimal("0.15"), hurdle_rate_cagr=Decimal("0.12"))


def test_unfavourable_precedes_insufficient_evidence_and_uses_quantized_verdict() -> None:
    """Negative excess return over reserve blocks even sparse grade-A compounders."""
    sparse_unfavourable = build_odds_card(
        _base_input(
            division="compounders",
            conviction_grade="A",
            margin_of_safety=Decimal("0.45"),
            analogs=AnalogEstimate(
                total_observations=25,
                effective_sample_size=10,
                expected_return_cagr=Decimal("0.04"),
                lower_80_cagr=Decimal("-0.02"),
                upper_80_cagr=Decimal("0.09"),
                prob_loss=Decimal("0.35"),
            ),
            simulation=SimulationEstimate(
                path_count=10000,
                expected_return_cagr=Decimal("0.05"),
                lower_80_cagr=Decimal("-0.01"),
                upper_80_cagr=Decimal("0.09"),
            ),
            model_view=ModelEstimate(
                prob_beats_benchmark=Decimal("0.30"),
                expected_return_cagr=Decimal("0.05"),
                lower_80_cagr=Decimal("0.00"),
                upper_80_cagr=Decimal("0.09"),
            ),
        )
    )
    assert sparse_unfavourable.verdict == "unfavourable"
    assert sparse_unfavourable.eligible_for_risk_kernel is False

    # Boundary where raw mean (~0.1199999) rounds to 0.120000 at 6 decimals:
    # quantized verdict matches stored combined_expected_cagr == 0.120000 -> favourable.
    boundary = build_odds_card(
        _base_input(
            track_record=TrackRecordEstimate(
                scored_card_count=0,
                trailing_brier=Decimal("0.25"),
                baseline_brier=Decimal("0.25"),
            ),
            analogs=AnalogEstimate(
                total_observations=100,
                effective_sample_size=60,
                expected_return_cagr=Decimal("0.12"),
                lower_80_cagr=Decimal("0.08"),
                upper_80_cagr=Decimal("0.16"),
                prob_loss=Decimal("0.10"),
            ),
            simulation=SimulationEstimate(
                path_count=10000,
                expected_return_cagr=Decimal("0.1199999"),
                lower_80_cagr=Decimal("0.08"),
                upper_80_cagr=Decimal("0.16"),
            ),
            model_view=ModelEstimate(
                prob_beats_benchmark=Decimal("0.55"),
                expected_return_cagr=Decimal("0.12"),
                lower_80_cagr=Decimal("0.08"),
                upper_80_cagr=Decimal("0.16"),
            ),
        )
    )
    assert boundary.combined_expected_cagr == Decimal("0.120000")
    assert boundary.verdict == "favourable"
