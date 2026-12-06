"""L11 behavioural invariance, reviewer variation, and independent accuracy checks."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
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
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class BehaviouralInvarianceError(ValueError):
    """Invalid invariance comparison, constraint mutation, or independent accuracy check."""


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise BehaviouralInvarianceError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise BehaviouralInvarianceError(f"{name} cannot be negative")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class EconomicCore(_Record):
    """Substantive immutable economic terms kept invariant under cosmetic reframing."""

    case_id: Ref
    cash_inr: FiniteDecimal
    tax_rate: UnitDecimal
    ownership_share: UnitDecimal
    signed_cap_inr: NonNegativeDecimal
    expected_cash_flow_inr: FiniteDecimal

    def core_sha256(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return sha256(payload.encode("utf-8")).hexdigest()


class CosmeticFrame(_Record):
    """Cosmetic framing attributes (names, display ordering, cost anchor, windfall label)."""

    frame_id: Ref
    display_name: Ref
    presentation_order: StrictInt = Field(ge=0)
    acquisition_anchor_inr: FiniteDecimal | None = None
    windfall_label: Ref | None = None


class MaskedDossierVariant(_Record):
    """One masked dossier variant pairing the fixed EconomicCore with a CosmeticFrame."""

    variant_id: Ref
    economic_core: EconomicCore
    cosmetic_frame: CosmeticFrame
    evaluated_value_inr: FiniteDecimal


class OwnerOverrideRecord(_Record):
    """Owner override audit entry tracking whether substantive constraints changed."""

    override_id: Ref
    case_id: Ref
    reason: Ref
    recorded_at: Clock
    substantive_constraint_changed: StrictBool
    new_case_id: Ref | None = None

    @model_validator(mode="after")
    def _validate_new_case_requirement(self) -> Self:
        if self.substantive_constraint_changed and self.new_case_id is None:
            raise ValueError("substantive constraint change requires an explicit new_case_id")
        if not self.substantive_constraint_changed and self.new_case_id == self.case_id:
            raise ValueError("new_case_id cannot equal original case_id")
        return self


class ReviewerJudgementObservation(_Record):
    """One observation from a reviewer on a randomised repeated presentation of one dossier."""

    observation_id: Ref
    reviewer_id: Ref
    repeat_round: StrictInt = Field(ge=1)
    randomisation_seed: StrictInt
    estimated_value_inr: FiniteDecimal


@dataclass(frozen=True)
class CosmeticInvarianceReport:
    """Verifies invariance of economic valuations when cosmetic framing varies."""

    case_id: str
    variant_count: int
    baseline_value_inr: Decimal
    max_deviation_inr: Decimal
    tolerance_inr: Decimal
    invariant: bool
    economic_core_sha256: str
    deviant_variant_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.case_id.strip():
            raise BehaviouralInvarianceError("case_id cannot be empty")
        _check_finite(self.baseline_value_inr, "baseline_value_inr")
        _check_finite(self.max_deviation_inr, "max_deviation_inr", non_negative=True)
        _check_finite(self.tolerance_inr, "tolerance_inr", non_negative=True)
        if not isinstance(self.invariant, bool):
            raise BehaviouralInvarianceError("invariant must be bool")
        object.__setattr__(self, "deviant_variant_ids", tuple(self.deviant_variant_ids))


@dataclass(frozen=True)
class OverrideHandlingResult:
    """Outcome of recording an owner override on a frozen economic case."""

    override_id: str
    original_case_id: str
    override_reason: str
    substantive_constraint_changed: bool
    requires_new_case: bool
    active_case_id: str
    original_case_preserved: bool


@dataclass(frozen=True)
class ReviewerVariationAndAccuracyReport:
    """Separates within-reviewer repeatability, between-reviewer consensus, and oracle accuracy."""

    observation_count: int
    reviewer_count: int
    independent_oracle_value_inr: Decimal
    within_reviewer_spreads: Mapping[str, Decimal]
    within_reviewer_max_spread: Decimal
    between_reviewer_spread: Decimal
    consensus_agreement: bool
    max_oracle_error_inr: Decimal
    independent_accuracy_passed: bool
    failure_reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        _check_finite(self.independent_oracle_value_inr, "independent_oracle_value_inr")
        _check_finite(
            self.within_reviewer_max_spread, "within_reviewer_max_spread", non_negative=True
        )
        _check_finite(self.between_reviewer_spread, "between_reviewer_spread", non_negative=True)
        _check_finite(self.max_oracle_error_inr, "max_oracle_error_inr", non_negative=True)
        frozen_within = dict(self.within_reviewer_spreads)
        for rev_id, val in frozen_within.items():
            _check_finite(val, f"within_reviewer_spreads[{rev_id!r}]", non_negative=True)
        object.__setattr__(self, "within_reviewer_spreads", MappingProxyType(frozen_within))
        object.__setattr__(self, "failure_reasons", tuple(self.failure_reasons))


def evaluate_cosmetic_invariance(
    baseline_value_inr: Decimal,
    variants: Sequence[MaskedDossierVariant],
    *,
    tolerance_inr: Decimal = Decimal("0.0001"),
) -> CosmeticInvarianceReport:
    """Verify economic outputs stay invariant across masked names, orders, anchors, and labels."""
    _check_finite(baseline_value_inr, "baseline_value_inr")
    _check_finite(tolerance_inr, "tolerance_inr", non_negative=True)
    if not variants:
        raise BehaviouralInvarianceError("variants cannot be empty")
    val_vars = [MaskedDossierVariant.model_validate(v) for v in variants]
    if len({v.variant_id for v in val_vars}) != len(val_vars):
        raise BehaviouralInvarianceError("duplicate variant_id in variants")

    core_hashes = {v.economic_core.core_sha256() for v in val_vars}
    if len(core_hashes) != 1:
        raise BehaviouralInvarianceError(
            "substantive EconomicCore differs across variants; constraint change requires new case"
        )
    case_id = val_vars[0].economic_core.case_id
    core_digest = next(iter(core_hashes))

    with localcontext(_CTX):
        deviations = [
            (v.variant_id, abs(v.evaluated_value_inr - baseline_value_inr)) for v in val_vars
        ]
        max_dev = max((d for _vid, d in deviations), default=ZERO)
        deviant_ids = tuple(vid for vid, d in deviations if d > tolerance_inr)

    return CosmeticInvarianceReport(
        case_id=case_id,
        variant_count=len(val_vars),
        baseline_value_inr=baseline_value_inr,
        max_deviation_inr=max_dev,
        tolerance_inr=tolerance_inr,
        invariant=(len(deviant_ids) == 0),
        economic_core_sha256=core_digest,
        deviant_variant_ids=deviant_ids,
    )


def apply_owner_override(override: OwnerOverrideRecord) -> OverrideHandlingResult:
    """Record an owner override while routing substantive constraint changes to a new case."""
    override = OwnerOverrideRecord.model_validate(override)
    if override.substantive_constraint_changed:
        assert_new = override.new_case_id
        if assert_new is None:
            raise BehaviouralInvarianceError("substantive constraint change requires new_case_id")
        return OverrideHandlingResult(
            override_id=override.override_id,
            original_case_id=override.case_id,
            override_reason=override.reason,
            substantive_constraint_changed=True,
            requires_new_case=True,
            active_case_id=assert_new,
            original_case_preserved=True,
        )
    return OverrideHandlingResult(
        override_id=override.override_id,
        original_case_id=override.case_id,
        override_reason=override.reason,
        substantive_constraint_changed=False,
        requires_new_case=False,
        active_case_id=override.case_id,
        original_case_preserved=True,
    )


def evaluate_reviewer_variation_and_accuracy(
    observations: Sequence[ReviewerJudgementObservation],
    *,
    independent_oracle_value_inr: Decimal,
    agreement_tolerance_inr: Decimal = Decimal("0.01"),
    accuracy_tolerance_inr: Decimal = Decimal("0.01"),
) -> ReviewerVariationAndAccuracyReport:
    """Measure within/between-reviewer repeatability and fail shared errors against oracle."""
    _check_finite(independent_oracle_value_inr, "independent_oracle_value_inr")
    _check_finite(agreement_tolerance_inr, "agreement_tolerance_inr", non_negative=True)
    _check_finite(accuracy_tolerance_inr, "accuracy_tolerance_inr", non_negative=True)
    if not observations:
        raise BehaviouralInvarianceError("observations cannot be empty")
    val_obs = [ReviewerJudgementObservation.model_validate(o) for o in observations]
    if len({o.observation_id for o in val_obs}) != len(val_obs):
        raise BehaviouralInvarianceError("duplicate observation_id in observations")

    by_reviewer: dict[str, list[Decimal]] = {}
    for obs in val_obs:
        by_reviewer.setdefault(obs.reviewer_id, []).append(obs.estimated_value_inr)

    with localcontext(_CTX):
        within_spreads: dict[str, Decimal] = {}
        reviewer_means: list[Decimal] = []
        for rev_id, vals in sorted(by_reviewer.items()):
            within_spreads[rev_id] = max(vals) - min(vals)
            reviewer_means.append(sum(vals, ZERO) / Decimal(len(vals)))

        within_max = max(within_spreads.values(), default=ZERO)
        between_spread = (
            max(reviewer_means) - min(reviewer_means) if len(reviewer_means) >= 2 else ZERO
        )
        consensus_agreement = (
            within_max <= agreement_tolerance_inr and between_spread <= agreement_tolerance_inr
        )
        max_oracle_error = max(
            abs(o.estimated_value_inr - independent_oracle_value_inr) for o in val_obs
        )
        oracle_passed = max_oracle_error <= accuracy_tolerance_inr

    reasons: list[str] = []
    if within_max > agreement_tolerance_inr:
        reasons.append("excessive_within_reviewer_variation")
    if between_spread > agreement_tolerance_inr:
        reasons.append("excessive_between_reviewer_variation")
    if not oracle_passed:
        reasons.append("shared_error_failed_independent_accuracy")

    return ReviewerVariationAndAccuracyReport(
        observation_count=len(val_obs),
        reviewer_count=len(by_reviewer),
        independent_oracle_value_inr=independent_oracle_value_inr,
        within_reviewer_spreads=within_spreads,
        within_reviewer_max_spread=within_max,
        between_reviewer_spread=between_spread,
        consensus_agreement=consensus_agreement,
        max_oracle_error_inr=max_oracle_error,
        independent_accuracy_passed=oracle_passed,
        failure_reasons=tuple(reasons),
    )
