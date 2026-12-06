"""Tests for the 12-article Buffett Constitution purchase and exit evaluator."""

from __future__ import annotations

from decimal import Decimal

from sanjaya.decision.constitution import (
    ExitProposal,
    PurchaseCandidate,
    evaluate_exit_constitution,
    evaluate_purchase_constitution,
)


def _clean_candidate(**overrides: object) -> PurchaseCandidate:
    payload: dict[str, object] = {
        "symbol": "TCS",
        "division": "compounders",
        "instrument_class": "cash_equity",
        "has_thesis_card": True,
        "circle_of_competence_eligible": True,
        "moat_grade": "wide",
        "management_grade": "A",
        "integrity_red_flag": False,
        "promoter_pledge_pct": Decimal("0"),
        "related_party_txn_pct_rev": Decimal("1.5"),
        "current_price_inr": Decimal("3400.00"),
        "buy_below_price_inr": Decimal("3500.00"),
        "margin_of_safety": Decimal("0.28"),
        "post_trade_company_weight_cost": Decimal("0.10"),
        "post_trade_sector_weight": Decimal("0.25"),
        "post_trade_group_weight": Decimal("0.12"),
        "used_leverage": False,
    }
    payload.update(overrides)
    return PurchaseCandidate.model_validate(payload)


def test_clean_compounder_purchase_passes_and_emits_rpt_warning() -> None:
    clean = _clean_candidate(related_party_txn_pct_rev=Decimal("6.2"))
    verdict = evaluate_purchase_constitution(clean)
    assert verdict.permitted is True
    assert verdict.violated_articles == ()
    assert verdict.is_investment_advice is False
    assert "Article_4_3:related_party_txn_above_5pct_rev" in verdict.warnings


def test_purchase_rejects_pledge_concentration_mos_leverage_and_derivatives() -> None:
    bad = _clean_candidate(
        has_thesis_card=False,
        circle_of_competence_eligible=False,
        integrity_red_flag=True,
        promoter_pledge_pct=Decimal("12.5"),
        current_price_inr=Decimal("3600.00"),
        margin_of_safety=Decimal("0.18"),
        post_trade_company_weight_cost=Decimal("0.16"),
        post_trade_sector_weight=Decimal("0.36"),
        post_trade_group_weight=Decimal("0.22"),
        used_leverage=True,
        instrument_class="futures",
    )
    verdict = evaluate_purchase_constitution(bad)
    assert verdict.permitted is False
    violations = set(verdict.violated_articles)
    assert "Article_1:missing_thesis_card" in violations
    assert "Article_2:outside_circle_of_competence" in violations
    assert "Article_4:integrity_red_flag" in violations
    assert "Article_4_3:promoter_pledge_above_10pct" in violations
    assert "Article_6:price_above_buy_below" in violations
    assert "Article_6:insufficient_margin_of_safety" in violations
    assert "Article_8:company_weight_above_15pct" in violations
    assert "Article_8:sector_weight_above_35pct" in violations
    assert "Article_8:group_weight_above_20pct" in violations
    assert "Article_9:leverage_forbidden" in violations
    assert "Article_9_14_8:excluded_instrument:futures" in violations

    # Value division requires >= 40% margin of safety
    value_low_mos = _clean_candidate(
        division="value",
        moat_grade="none",
        management_grade="B",
        margin_of_safety=Decimal("0.35"),
    )
    val_verdict = evaluate_purchase_constitution(value_low_mos)
    assert val_verdict.permitted is False
    assert "Article_6:insufficient_margin_of_safety" in val_verdict.violated_articles


def test_exit_enforces_article_11_and_panic_protocol_compounder_shield() -> None:
    assert (
        evaluate_exit_constitution(
            ExitProposal(symbol="TCS", division="compounders", reason="X1_broken_thesis")
        ).permitted
        is True
    )
    for bad_reason in ("price_fell_only", "price_rose_only", "stop_loss", "time_exit"):
        verdict = evaluate_exit_constitution(
            ExitProposal(
                symbol="TCS",
                division="compounders",
                reason=bad_reason,  # type: ignore[arg-type]
            )
        )
        assert verdict.permitted is False

    # During Panic Protocol, compounder exits other than X1/X2 are blocked (15.8).
    panic_x3 = evaluate_exit_constitution(
        ExitProposal(
            symbol="TCS",
            division="compounders",
            reason="X3_gross_overvaluation",
            panic_protocol_active=True,
        )
    )
    assert panic_x3.permitted is False
    assert (
        "PanicProtocol_15_8:compounder_exit_blocked_during_panic:X3_gross_overvaluation"
        in panic_x3.violated_articles
    )
    assert (
        evaluate_exit_constitution(
            ExitProposal(
                symbol="TCS",
                division="compounders",
                reason="X2_forensic_red_flag",
                panic_protocol_active=True,
            )
        ).permitted
        is True
    )
