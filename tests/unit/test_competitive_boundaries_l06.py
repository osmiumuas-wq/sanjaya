"""Unit tests for Chapter 34.2 competitive boundaries and group exposure (L06)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.engines.competitive_boundaries import (
    MarketBoundaryDefinition,
    MarketClaim,
    assess_competitive_boundary,
)


def test_l06_missing_denominator_produces_unresolved_claim() -> None:
    """Missing denominator yields an explicitly unresolved verdict instead of false comfort."""
    claim = MarketClaim(
        boundary=MarketBoundaryDefinition(
            claim_id="l06-missing-denom",
            product="Regional carbonated drinks",
            geography="Tamil Nadu district towns",
            period="FY2026",
            denominator_label=None,
            denominator_value=None,
            company_relevant_revenue=Decimal("120"),
            group_exposure_label="Group beverage revenue",
            evidence_availability="missing_denominator",
        )
    )
    rep = assess_competitive_boundary(claim)
    assert rep.status == "unresolved"
    assert rep.denominator_stated is False
    assert "missing_denominator_or_unavailable_evidence" in rep.reasons


def test_l06_unchanged_national_share_cannot_dismiss_local_market_entrant() -> None:
    """Flat national share cannot dismiss an aggressive entrant inside the relevant local market."""
    claim = MarketClaim(
        boundary=MarketBoundaryDefinition(
            claim_id="l06-local-entrant",
            product="Decorative paints mid-tier",
            geography="Kerala & Coastal Karnataka",
            period="FY2026",
            denominator_label="Regional dealer sell-in INR crore",
            denominator_value=Decimal("2000"),
            company_relevant_revenue=Decimal("600"),
            entrant_relevant_revenue=Decimal("260"),
            group_exposure_label="Consolidated paints revenue",
            evidence_availability="observed",
        ),
        national_share_unchanged=True,
        local_market_entrant_observed=True,
        dismisses_local_entrant_on_national_share=True,
    )
    rep = assess_competitive_boundary(claim)
    assert rep.national_share_fallacy_blocked is True
    assert rep.status == "contested_relevant_market"
    assert rep.relevant_market_company_share == Decimal("0.3")
    assert rep.relevant_market_entrant_share == Decimal("0.13")
    assert "unchanged_national_share_cannot_dismiss_local_entrant" in rep.reasons


def test_l06_one_percent_product_cannot_justify_group_growth_without_explicit_bridge() -> None:
    """A popular 1% revenue product requires an explicit contribution bridge for group growth."""
    base_boundary = MarketBoundaryDefinition(
        claim_id="l06-group-bridge",
        product="Hero viral snack SKU",
        geography="Pan-India urban",
        period="FY2026",
        denominator_label="Group consolidated FMCG revenue INR crore",
        denominator_value=Decimal("10000"),
        company_relevant_revenue=Decimal("100"),
        group_exposure_label="Consolidated FMCG revenue",
        evidence_availability="observed",
    )

    # 1% of revenue growing at 80% contributes only 0.008 (0.8 percentage points) -> claiming 12%
    # group growth without bridging the other 99% of segments stays unresolved!
    unbridged = MarketClaim(
        boundary=base_boundary,
        product_share_of_group_revenue=Decimal("0.01"),
        product_growth_rate=Decimal("0.80"),
        claimed_group_growth_rate=Decimal("0.12"),
        claimed_material_group_growth_driver=True,
    )
    unbridged_rep = assess_competitive_boundary(unbridged)
    assert unbridged_rep.status == "unresolved"
    assert unbridged_rep.product_growth_contribution == Decimal("0.008")
    assert unbridged_rep.group_growth_gap_without_bridge == Decimal("0.112")
    assert unbridged_rep.bridge_reconciled is False
    assert "missing_explicit_group_contribution_bridge" in unbridged_rep.reasons

    # Supplying the explicit contribution bridge (0.112 from core 99% portfolio) reconciles the
    # arithmetic while truthfully marking the 1% SKU resolved_immaterial as a group driver!
    bridged = MarketClaim(
        boundary=base_boundary,
        product_share_of_group_revenue=Decimal("0.01"),
        product_growth_rate=Decimal("0.80"),
        claimed_group_growth_rate=Decimal("0.12"),
        group_bridge_remaining_segments_contribution=Decimal("0.112"),
        claimed_material_group_growth_driver=True,
    )
    bridged_rep = assess_competitive_boundary(bridged)
    assert bridged_rep.bridge_reconciled is True
    assert bridged_rep.status == "resolved_immaterial"


def test_l06_rejects_company_revenue_above_denominator() -> None:
    """Company revenue exceeding the stated market denominator fails validation immediately."""
    with pytest.raises(ValidationError, match="exceed market denominator_value"):
        MarketBoundaryDefinition(
            claim_id="l06-bad-share",
            product="Cement",
            geography="Gujarat",
            period="FY2026",
            denominator_label="Regional demand INR crore",
            denominator_value=Decimal("500"),
            company_relevant_revenue=Decimal("600"),
            evidence_availability="observed",
        )
