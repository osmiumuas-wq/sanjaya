"""L07 thesis-to-driver traceability, repricing invariance, and versioned revisions."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, ClassVar, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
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
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
FrozenDecimalMap = Annotated[
    Mapping[Ref, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, FiniteDecimal]),
]

PriceMechanismKind = Literal[
    "equity_issuance",
    "collateral_haircut",
    "refinancing_spread",
    "supplier_credit",
    "acquisition_currency",
]

ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ThesisTraceError(ValueError):
    """Invalid thesis claim lineage, non-finite forecast, or version conflict."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class PriceSensitiveMechanism(_Record):
    """Explicit, evidenced dependency through which market price affects a labelled scenario."""

    mechanism_id: Ref
    kind: PriceMechanismKind
    trigger_price_at_or_below_inr: PositiveDecimal
    cash_flow_multiplier: Annotated[Decimal, Field(gt=0, le=2, allow_inf_nan=False)]
    evidence_ref: Ref


class TestableClaimNode(_Record):
    """One narrative claim anchored to driver, horizon, observable, and disconfirming event."""

    __test__: ClassVar[bool] = False
    claim_id: Ref
    narrative_summary: Ref
    driver: Ref
    horizon: Ref
    observation: Ref
    disconfirming_event: Ref
    evidence_refs: tuple[Ref, ...] = Field(min_length=1)
    price_sensitive_mechanism: PriceSensitiveMechanism | None = None


class NarrativeCashFlowProposal(_Record):
    """Proposed narrative update attempting to alter projected cash flows."""

    proposal_id: Ref
    target_claim_id: Ref | None = None
    narrative_paragraph: Ref
    proposed_cash_flows: tuple[FiniteDecimal, ...] = Field(min_length=1)
    evidence_refs: tuple[Ref, ...] = ()
    driver: Ref | None = None
    horizon: Ref | None = None
    observation: Ref | None = None
    disconfirming_event: Ref | None = None


class AdverseEvidenceEvent(_Record):
    """Dated adverse evidence evaluated against a predeclared disconfirming event."""

    event_id: Ref
    claim_id: Ref
    observed_at: Clock
    evidence_ref: Ref
    accepted: StrictBool
    summary: Ref


def _compute_margin_of_safety(intrinsic_inr: Decimal, price_inr: Decimal) -> Decimal:
    with localcontext(_CTX):
        return (intrinsic_inr - price_inr) / intrinsic_inr


def _snapshot_digest(
    *,
    thesis_id: str,
    version: int,
    recorded_at: datetime,
    claims: Sequence[TestableClaimNode],
    operating_forecasts: Mapping[str, Decimal],
    projected_cash_flows: Sequence[Decimal],
    intrinsic_value_per_share_inr: Decimal,
    market_price_per_share_inr: Decimal,
) -> str:
    canonical = {
        "thesis_id": thesis_id,
        "version": version,
        "recorded_at": recorded_at.astimezone(UTC).isoformat(),
        "claims": [c.model_dump(mode="json") for c in claims],
        "operating_forecasts": {k: str(v) for k, v in sorted(operating_forecasts.items())},
        "projected_cash_flows": [str(x) for x in projected_cash_flows],
        "intrinsic_value_per_share_inr": str(intrinsic_value_per_share_inr),
        "market_price_per_share_inr": str(market_price_per_share_inr),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


class ThesisSnapshot(_Record):
    """Immutable versioned thesis snapshot binding claims to independent operating forecasts."""

    thesis_id: Ref
    version: StrictInt = Field(ge=1)
    recorded_at: Clock
    claims: tuple[TestableClaimNode, ...] = Field(min_length=1)
    operating_forecasts: FrozenDecimalMap
    projected_cash_flows: tuple[FiniteDecimal, ...] = Field(min_length=1)
    intrinsic_value_per_share_inr: PositiveDecimal
    market_price_per_share_inr: PositiveDecimal
    margin_of_safety: FiniteDecimal
    active_price_mechanism_scenarios: Mapping[Ref, tuple[FiniteDecimal, ...]] = Field(
        default_factory=lambda: MappingProxyType({})
    )
    revision_reason: Ref
    prior_version_sha256: str | None = None
    snapshot_sha256: str

    @model_validator(mode="after")
    def _validate_snapshot(self) -> Self:
        claim_ids = [c.claim_id for c in self.claims]
        if len(set(claim_ids)) != len(claim_ids):
            raise ValueError("duplicate claim_id in ThesisSnapshot")
        if not self.operating_forecasts:
            raise ValueError("operating_forecasts cannot be empty")
        expected_mos = _compute_margin_of_safety(
            self.intrinsic_value_per_share_inr,
            self.market_price_per_share_inr,
        )
        if self.margin_of_safety != expected_mos:
            raise ValueError("margin_of_safety mismatches intrinsic_value and market_price")
        expected_digest = _snapshot_digest(
            thesis_id=self.thesis_id,
            version=self.version,
            recorded_at=self.recorded_at,
            claims=self.claims,
            operating_forecasts=self.operating_forecasts,
            projected_cash_flows=self.projected_cash_flows,
            intrinsic_value_per_share_inr=self.intrinsic_value_per_share_inr,
            market_price_per_share_inr=self.market_price_per_share_inr,
        )
        if self.snapshot_sha256 != expected_digest:
            raise ValueError("snapshot_sha256 mismatches snapshot contents")
        frozen_scen = MappingProxyType(
            {k: tuple(v) for k, v in self.active_price_mechanism_scenarios.items()}
        )
        object.__setattr__(self, "active_price_mechanism_scenarios", frozen_scen)
        return self


@dataclass(frozen=True)
class NarrativeRevisionVerdict:
    """Outcome of testing a proposed narrative edit against traceability and evidence rules."""

    proposal_id: str
    accepted: bool
    cash_flows_unchanged: bool
    resulting_cash_flows: tuple[Decimal, ...]
    reason: str


@dataclass(frozen=True)
class RepriceResult:
    """Result of repricing a thesis at a new market price without mutating independent forecasts."""

    previous_snapshot: ThesisSnapshot
    repriced_snapshot: ThesisSnapshot
    operating_forecasts_unchanged: bool
    base_cash_flows_unchanged: bool
    margin_of_safety_before: Decimal
    margin_of_safety_after: Decimal
    triggered_price_mechanisms: tuple[str, ...]
    mechanism_evidence_refs: tuple[str, ...]


def create_thesis_snapshot(
    *,
    thesis_id: str,
    recorded_at: datetime,
    claims: Sequence[TestableClaimNode],
    operating_forecasts: Mapping[str, Decimal],
    projected_cash_flows: Sequence[Decimal],
    intrinsic_value_per_share_inr: Decimal,
    market_price_per_share_inr: Decimal,
    revision_reason: str = "initial_registered_thesis",
    version: int = 1,
    prior_version_sha256: str | None = None,
    active_price_mechanism_scenarios: Mapping[str, tuple[Decimal, ...]] | None = None,
) -> ThesisSnapshot:
    """Construct a verified immutable ``ThesisSnapshot`` with exact margin-of-safety & digest."""
    if recorded_at.tzinfo is None or recorded_at.utcoffset() is None:
        raise ThesisTraceError("recorded_at must be timezone-aware")
    val_claims = tuple(TestableClaimNode.model_validate(c) for c in claims)
    op_map = MappingProxyType(dict(operating_forecasts))
    cf_tuple = tuple(projected_cash_flows)
    mos = _compute_margin_of_safety(intrinsic_value_per_share_inr, market_price_per_share_inr)
    digest = _snapshot_digest(
        thesis_id=thesis_id.strip(),
        version=version,
        recorded_at=recorded_at,
        claims=val_claims,
        operating_forecasts=op_map,
        projected_cash_flows=cf_tuple,
        intrinsic_value_per_share_inr=intrinsic_value_per_share_inr,
        market_price_per_share_inr=market_price_per_share_inr,
    )
    return ThesisSnapshot(
        thesis_id=thesis_id,
        version=version,
        recorded_at=recorded_at,
        claims=val_claims,
        operating_forecasts=op_map,
        projected_cash_flows=cf_tuple,
        intrinsic_value_per_share_inr=intrinsic_value_per_share_inr,
        market_price_per_share_inr=market_price_per_share_inr,
        margin_of_safety=mos,
        active_price_mechanism_scenarios=(
            MappingProxyType(dict(active_price_mechanism_scenarios))
            if active_price_mechanism_scenarios
            else MappingProxyType({})
        ),
        revision_reason=revision_reason,
        prior_version_sha256=prior_version_sha256,
        snapshot_sha256=digest,
    )


def reprice_thesis_snapshot(
    snapshot: ThesisSnapshot,
    *,
    new_market_price_inr: Decimal,
    repriced_at: datetime,
) -> RepriceResult:
    """Reprice a thesis while keeping independent operating forecasts & base cash flows fixed."""
    snapshot = ThesisSnapshot.model_validate(snapshot)
    if (
        not isinstance(new_market_price_inr, Decimal)
        or not new_market_price_inr.is_finite()
        or new_market_price_inr <= Decimal("0")
    ):
        raise ThesisTraceError("new_market_price_inr must be a strictly positive Decimal")

    triggered: list[str] = []
    evidence_refs: list[str] = []
    mechanisms_scenarios: dict[str, tuple[Decimal, ...]] = {}
    with localcontext(_CTX):
        for claim in snapshot.claims:
            mech = claim.price_sensitive_mechanism
            if mech is not None and new_market_price_inr <= mech.trigger_price_at_or_below_inr:
                triggered.append(mech.mechanism_id)
                evidence_refs.append(mech.evidence_ref)
                scen_key = f"price_mechanism:{mech.mechanism_id}"
                mechanisms_scenarios[scen_key] = tuple(
                    cf * mech.cash_flow_multiplier for cf in snapshot.projected_cash_flows
                )

    repriced = create_thesis_snapshot(
        thesis_id=snapshot.thesis_id,
        recorded_at=repriced_at,
        claims=snapshot.claims,
        operating_forecasts=snapshot.operating_forecasts,
        projected_cash_flows=snapshot.projected_cash_flows,
        intrinsic_value_per_share_inr=snapshot.intrinsic_value_per_share_inr,
        market_price_per_share_inr=new_market_price_inr,
        revision_reason=f"market_repricing_to_{new_market_price_inr}",
        version=snapshot.version,
        prior_version_sha256=snapshot.prior_version_sha256,
        active_price_mechanism_scenarios=mechanisms_scenarios,
    )
    return RepriceResult(
        previous_snapshot=snapshot,
        repriced_snapshot=repriced,
        operating_forecasts_unchanged=(
            repriced.operating_forecasts == snapshot.operating_forecasts
        ),
        base_cash_flows_unchanged=(repriced.projected_cash_flows == snapshot.projected_cash_flows),
        margin_of_safety_before=snapshot.margin_of_safety,
        margin_of_safety_after=repriced.margin_of_safety,
        triggered_price_mechanisms=tuple(triggered),
        mechanism_evidence_refs=tuple(evidence_refs),
    )


def evaluate_narrative_cash_flow_proposal(
    snapshot: ThesisSnapshot,
    proposal: NarrativeCashFlowProposal,
) -> NarrativeRevisionVerdict:
    """Block any narrative revision lacking evidenced, traceable driver/horizon/observation."""
    snapshot = ThesisSnapshot.model_validate(snapshot)
    proposal = NarrativeCashFlowProposal.model_validate(proposal)
    known_claims = {c.claim_id for c in snapshot.claims}

    if not proposal.evidence_refs:
        return NarrativeRevisionVerdict(
            proposal_id=proposal.proposal_id,
            accepted=False,
            cash_flows_unchanged=True,
            resulting_cash_flows=snapshot.projected_cash_flows,
            reason="unsupported_narrative_cannot_change_cash_flows",
        )
    if (
        proposal.target_claim_id is None
        or proposal.target_claim_id not in known_claims
        or not proposal.driver
        or not proposal.horizon
        or not proposal.observation
        or not proposal.disconfirming_event
    ):
        return NarrativeRevisionVerdict(
            proposal_id=proposal.proposal_id,
            accepted=False,
            cash_flows_unchanged=True,
            resulting_cash_flows=snapshot.projected_cash_flows,
            reason="incomplete_driver_horizon_observation_traceability",
        )
    return NarrativeRevisionVerdict(
        proposal_id=proposal.proposal_id,
        accepted=True,
        cash_flows_unchanged=(proposal.proposed_cash_flows == snapshot.projected_cash_flows),
        resulting_cash_flows=proposal.proposed_cash_flows,
        reason="evidenced_driver_traceable_revision_accepted",
    )


class ThesisVersionLedger:
    """Append-only version history supporting adverse-evidence revisions and full prior replay."""

    def __init__(self, initial_snapshot: ThesisSnapshot) -> None:
        snap = ThesisSnapshot.model_validate(initial_snapshot)
        if snap.version != 1:
            raise ThesisTraceError("initial snapshot version must be 1")
        self._versions: list[ThesisSnapshot] = [snap]
        self._events: list[AdverseEvidenceEvent] = []

    @property
    def current(self) -> ThesisSnapshot:
        return self._versions[-1]

    @property
    def version_count(self) -> int:
        return len(self._versions)

    @property
    def adverse_events(self) -> tuple[AdverseEvidenceEvent, ...]:
        return tuple(self._events)

    def replay_version(self, version: int) -> ThesisSnapshot:
        """Return an exact past or current snapshot version for faithful historical replay."""
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ThesisTraceError("version must be an integer >= 1")
        if version > len(self._versions):
            raise ThesisTraceError(f"thesis version {version} does not exist")
        return self._versions[version - 1]

    def process_adverse_evidence(
        self,
        event: AdverseEvidenceEvent,
        *,
        revised_claims: Sequence[TestableClaimNode] | None = None,
        revised_operating_forecasts: Mapping[str, Decimal] | None = None,
        revised_projected_cash_flows: Sequence[Decimal] | None = None,
        revised_intrinsic_value_per_share_inr: Decimal | None = None,
    ) -> ThesisSnapshot:
        """Open a new thesis version when accepted adverse evidence disconfirms a claim."""
        event = AdverseEvidenceEvent.model_validate(event)
        prev = self._versions[-1]
        if event.claim_id not in {c.claim_id for c in prev.claims}:
            raise ThesisTraceError(f"unknown claim_id {event.claim_id!r} in active thesis")
        if event.observed_at < prev.recorded_at:
            raise ThesisTraceError("adverse evidence observed_at cannot precede current version")

        self._events.append(event)
        if not event.accepted:
            return prev

        new_version = create_thesis_snapshot(
            thesis_id=prev.thesis_id,
            recorded_at=event.observed_at,
            claims=revised_claims if revised_claims is not None else prev.claims,
            operating_forecasts=(
                revised_operating_forecasts
                if revised_operating_forecasts is not None
                else prev.operating_forecasts
            ),
            projected_cash_flows=(
                revised_projected_cash_flows
                if revised_projected_cash_flows is not None
                else prev.projected_cash_flows
            ),
            intrinsic_value_per_share_inr=(
                revised_intrinsic_value_per_share_inr
                if revised_intrinsic_value_per_share_inr is not None
                else prev.intrinsic_value_per_share_inr
            ),
            market_price_per_share_inr=prev.market_price_per_share_inr,
            revision_reason=f"adverse_evidence:{event.event_id}:{event.evidence_ref}",
            version=prev.version + 1,
            prior_version_sha256=prev.snapshot_sha256,
        )
        self._versions.append(new_version)
        return new_version
