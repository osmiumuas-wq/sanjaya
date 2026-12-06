"""L06 relevant-market boundaries, local-entrant guards, and group-exposure bridges."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

EvidenceAvailability = Literal[
    "observed",
    "partial",
    "missing_denominator",
    "missing_local_market_data",
    "unavailable",
]
ClaimStatus = Literal[
    "resolved_material",
    "resolved_immaterial",
    "unresolved",
    "contested_relevant_market",
]

ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class CompetitiveBoundaryError(ValueError):
    """Invalid competitive boundary specification or non-finite arithmetic input."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class MarketBoundaryDefinition(_Record):
    """Explicit scope of a competitive claim: product, geography, period, denominator, exposure."""

    claim_id: Ref
    product: Ref
    geography: Ref
    period: Ref
    denominator_label: Ref | None = None
    denominator_value: PositiveDecimal | None = None
    company_relevant_revenue: NonNegativeDecimal | None = None
    entrant_relevant_revenue: NonNegativeDecimal | None = None
    group_exposure_label: Ref | None = None
    evidence_availability: EvidenceAvailability

    @model_validator(mode="after")
    def _validate_consistency(self) -> Self:
        if self.evidence_availability == "missing_denominator" and (
            self.denominator_value is not None
        ):
            raise ValueError(
                "denominator_value cannot be set when evidence_availability='missing_denominator'"
            )
        if (
            self.denominator_value is not None
            and self.company_relevant_revenue is not None
            and self.company_relevant_revenue > self.denominator_value
        ):
            raise ValueError("company_relevant_revenue cannot exceed market denominator_value")
        return self


class MarketClaim(_Record):
    """Competitive or group-growth claim evaluated against explicit boundaries and bridges."""

    boundary: MarketBoundaryDefinition
    national_share_unchanged: StrictBool = False
    local_market_entrant_observed: StrictBool = False
    dismisses_local_entrant_on_national_share: StrictBool = False
    product_share_of_group_revenue: UnitDecimal | None = None
    product_growth_rate: FiniteDecimal | None = None
    claimed_group_growth_rate: FiniteDecimal | None = None
    group_bridge_remaining_segments_contribution: FiniteDecimal | None = None
    claimed_material_group_growth_driver: StrictBool = False


@dataclass(frozen=True)
class BoundaryAssessment:
    """Audit-ready verdict on relevant-market scope, local competition, and group contribution."""

    claim_id: str
    status: ClaimStatus
    product: str
    geography: str
    period: str
    denominator_stated: bool
    group_exposure_label: str | None
    group_exposure_share: Decimal | None
    evidence_availability: EvidenceAvailability
    national_share_fallacy_blocked: bool
    relevant_market_company_share: Decimal | None
    relevant_market_entrant_share: Decimal | None
    product_growth_contribution: Decimal | None
    group_growth_gap_without_bridge: Decimal | None
    bridge_reconciled: bool | None
    reasons: tuple[str, ...]


def assess_competitive_boundary(
    claim: MarketClaim,
    *,
    tolerance: Decimal = Decimal("0.0005"),
    materiality_threshold: Decimal = Decimal("0.02"),
) -> BoundaryAssessment:
    """Assess whether a competitive claim has valid boundaries, local-market safety, and bridges."""
    claim = MarketClaim.model_validate(claim)
    if not isinstance(tolerance, Decimal) or not tolerance.is_finite() or tolerance < ZERO:
        raise CompetitiveBoundaryError("tolerance must be a finite non-negative Decimal")
    if (
        not isinstance(materiality_threshold, Decimal)
        or not materiality_threshold.is_finite()
        or materiality_threshold < ZERO
        or materiality_threshold > ONE
    ):
        raise CompetitiveBoundaryError("materiality_threshold must lie in [0, 1]")

    b = claim.boundary
    reasons: list[str] = []
    denominator_stated = (
        b.denominator_label is not None
        and b.denominator_value is not None
        and b.evidence_availability not in {"missing_denominator", "unavailable"}
    )
    if not denominator_stated:
        reasons.append("missing_denominator_or_unavailable_evidence")

    national_fallacy_blocked = False
    if claim.local_market_entrant_observed and (
        claim.national_share_unchanged or claim.dismisses_local_entrant_on_national_share
    ):
        national_fallacy_blocked = True
        reasons.append("unchanged_national_share_cannot_dismiss_local_entrant")

    with localcontext(_CTX):
        comp_share: Decimal | None = None
        entrant_share: Decimal | None = None
        if denominator_stated and b.denominator_value is not None:
            if b.company_relevant_revenue is not None:
                comp_share = b.company_relevant_revenue / b.denominator_value
            if b.entrant_relevant_revenue is not None:
                entrant_share = b.entrant_relevant_revenue / b.denominator_value

        product_contrib: Decimal | None = None
        gap_without_bridge: Decimal | None = None
        bridge_reconciled: bool | None = None
        bridge_blocked = False

        if claim.product_share_of_group_revenue is not None and (
            claim.product_growth_rate is not None
        ):
            product_contrib = claim.product_share_of_group_revenue * claim.product_growth_rate
            if claim.claimed_group_growth_rate is not None:
                gap_without_bridge = claim.claimed_group_growth_rate - product_contrib
                if claim.group_bridge_remaining_segments_contribution is None:
                    if claim.claimed_material_group_growth_driver or abs(gap_without_bridge) > (
                        tolerance
                    ):
                        bridge_reconciled = False
                        bridge_blocked = True
                        reasons.append("missing_explicit_group_contribution_bridge")
                    else:
                        bridge_reconciled = True
                else:
                    reconciled_total = (
                        product_contrib + claim.group_bridge_remaining_segments_contribution
                    )
                    if abs(reconciled_total - claim.claimed_group_growth_rate) <= tolerance:
                        bridge_reconciled = True
                    else:
                        bridge_reconciled = False
                        bridge_blocked = True
                        reasons.append("group_contribution_bridge_mismatch")
        elif claim.claimed_material_group_growth_driver:
            bridge_blocked = True
            bridge_reconciled = False
            reasons.append("missing_product_share_or_growth_for_group_claim")

    if not denominator_stated or b.evidence_availability == "missing_local_market_data":
        status: ClaimStatus = "unresolved"
    elif national_fallacy_blocked:
        status = "contested_relevant_market"
    elif bridge_blocked:
        status = "unresolved"
    elif (
        claim.product_share_of_group_revenue is not None
        and claim.product_share_of_group_revenue < materiality_threshold
        and (product_contrib is None or abs(product_contrib) < materiality_threshold)
    ):
        status = "resolved_immaterial"
        reasons.append("product_share_and_contribution_below_materiality_threshold")
    else:
        status = "resolved_material"

    return BoundaryAssessment(
        claim_id=b.claim_id,
        status=status,
        product=b.product,
        geography=b.geography,
        period=b.period,
        denominator_stated=denominator_stated,
        group_exposure_label=b.group_exposure_label,
        group_exposure_share=claim.product_share_of_group_revenue,
        evidence_availability=b.evidence_availability,
        national_share_fallacy_blocked=national_fallacy_blocked,
        relevant_market_company_share=comp_share,
        relevant_market_entrant_share=entrant_share,
        product_growth_contribution=product_contrib,
        group_growth_gap_without_bridge=gap_without_bridge,
        bridge_reconciled=bridge_reconciled,
        reasons=tuple(reasons),
    )
