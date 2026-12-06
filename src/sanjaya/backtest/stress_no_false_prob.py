"""L17 out-of-support joint stress testing without fabricated rare-event probabilities."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictBool,
    StrictInt,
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
RateDecimal = Annotated[Decimal, Field(gt=-1, allow_inf_nan=False)]
FrozenDecimalMap = Annotated[
    Mapping[Ref, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[Ref, FiniteDecimal]),
]

ProbabilityStatus = Literal["unestimated", "separately_validated"]
CurriculumEvidenceKind = Literal["measured_empirical_frequency", "hypothetical_stress_example"]

ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class StressContractError(ValueError):
    """Illegal probability fabrication from stress scenarios or invalid stress inputs."""


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise StressContractError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise StressContractError(f"{name} cannot be negative")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class HypotheticalJointShock(_Record):
    """Predeclared out-of-support joint shock leaving rare-event probability unestimated."""

    shock_id: Ref
    predeclared_before_run: StrictBool = True
    beyond_calibration_support: StrictBool = True
    assumptions: tuple[Ref, ...] = Field(min_length=1)
    factor_shocks: FrozenDecimalMap
    horizon_years: StrictInt = Field(ge=1)
    cumulative_inflation_rate: RateDecimal
    separately_validated_probability_evidence: Ref | None = None
    validated_probability: UnitDecimal | None = None

    @model_validator(mode="after")
    def _validate_stress_contract(self) -> Self:
        if not self.predeclared_before_run:
            raise ValueError("stress shock must be predeclared prior to run")
        if not self.beyond_calibration_support:
            raise ValueError("L17 out-of-support stress requires beyond_calibration_support=True")
        if not self.factor_shocks:
            raise ValueError("factor_shocks cannot be empty")
        has_ev = self.separately_validated_probability_evidence is not None
        has_prob = self.validated_probability is not None
        if has_ev != has_prob:
            raise ValueError(
                "validated_probability requires separately_validated_probability_evidence"
            )
        return self


class PositionFactorExposure(_Record):
    """Single cash-equity exposure mapped to stress factors."""

    exposure_id: Ref
    entity_id: Ref
    notional_inr: PositiveDecimal
    factor_sensitivities: FrozenDecimalMap


class StressClaimRule(_Record):
    """Testable portfolio or issuer survival claim evaluated under the joint shock."""

    claim_id: Ref
    description: Ref
    max_tolerable_nominal_loss_inr: NonNegativeDecimal | None = None
    max_tolerable_real_loss_pct: UnitDecimal | None = None

    @model_validator(mode="after")
    def _at_least_one_bound(self) -> Self:
        if self.max_tolerable_nominal_loss_inr is None and self.max_tolerable_real_loss_pct is None:
            raise ValueError("stress claim must declare a nominal or real loss bound")
        return self


@dataclass(frozen=True)
class OutOfSupportStressReport:
    """Stress outcome pairing horizon & purchasing-power losses without fabricated odds."""

    shock_id: str
    assumptions: tuple[str, ...]
    total_notional_exposure_inr: Decimal
    nominal_loss_inr: Decimal
    real_loss_inr: Decimal
    real_loss_pct: Decimal
    horizon_years: int
    cumulative_inflation_rate: Decimal
    path_volatility: Decimal
    probability_status: ProbabilityStatus
    estimated_probability: Decimal | None
    broken_claim_ids: tuple[str, ...]
    surviving_claim_ids: tuple[str, ...]
    beyond_calibration_support: bool

    def __post_init__(self) -> None:
        if self.beyond_calibration_support is not True:
            raise StressContractError("beyond_calibration_support must remain True")
        if self.probability_status == "unestimated" and self.estimated_probability is not None:
            raise StressContractError("unestimated stress cannot report a probability number")
        object.__setattr__(self, "assumptions", tuple(self.assumptions))
        object.__setattr__(self, "broken_claim_ids", tuple(self.broken_claim_ids))
        object.__setattr__(self, "surviving_claim_ids", tuple(self.surviving_claim_ids))


@dataclass(frozen=True)
class CurriculumExerciseClassification:
    """Explicit separation between measured empirical frequencies and invented stress examples."""

    exercise_id: str
    kind: CurriculumEvidenceKind
    sample_count: int | None
    observation_window: str | None
    licensed_source_ref: str | None
    scenario_shock_id: str | None
    frequency_estimate: Decimal | None
    carries_measured_frequency: bool


def evaluate_out_of_support_stress(
    shock: HypotheticalJointShock,
    exposures: Sequence[PositionFactorExposure],
    claims: Sequence[StressClaimRule],
    *,
    path_volatility: Decimal,
    attempt_infer_probability_from_scenario: bool = False,
) -> OutOfSupportStressReport:
    """Apply an out-of-support joint shock, break failing claims, and withhold fake odds."""
    if attempt_infer_probability_from_scenario:
        raise StressContractError(
            "rare-event probability cannot be inferred or estimated from an "
            "invented stress scenario"
        )
    shock = HypotheticalJointShock.model_validate(shock)
    _check_finite(path_volatility, "path_volatility", non_negative=True)
    if not exposures:
        raise StressContractError("exposures cannot be empty")
    if not claims:
        raise StressContractError("claims cannot be empty")
    val_exp = [PositionFactorExposure.model_validate(e) for e in exposures]
    val_claims = [StressClaimRule.model_validate(c) for c in claims]
    if len({e.exposure_id for e in val_exp}) != len(val_exp):
        raise StressContractError("duplicate exposure_id")
    if len({c.claim_id for c in val_claims}) != len(val_claims):
        raise StressContractError("duplicate claim_id")

    with localcontext(_CTX):
        total_notional = sum((e.notional_inr for e in val_exp), ZERO)
        total_pnl = ZERO
        for exp in val_exp:
            shock_ret = sum(
                (
                    sens * shock.factor_shocks.get(factor, ZERO)
                    for factor, sens in exp.factor_sensitivities.items()
                ),
                ZERO,
            )
            total_pnl += exp.notional_inr * shock_ret

        nominal_loss = max(ZERO, -total_pnl)
        nominal_end = max(ZERO, total_notional - nominal_loss)
        real_end = nominal_end / (ONE + shock.cumulative_inflation_rate)
        real_loss = max(ZERO, total_notional - real_end)
        real_loss_pct = real_loss / total_notional

    broken: list[str] = []
    surviving: list[str] = []
    for cl in val_claims:
        breached = False
        if (
            cl.max_tolerable_nominal_loss_inr is not None
            and nominal_loss > cl.max_tolerable_nominal_loss_inr
        ):
            breached = True
        if (
            cl.max_tolerable_real_loss_pct is not None
            and real_loss_pct > cl.max_tolerable_real_loss_pct
        ):
            breached = True
        if breached:
            broken.append(cl.claim_id)
        else:
            surviving.append(cl.claim_id)

    prob_status: ProbabilityStatus = (
        "separately_validated"
        if shock.separately_validated_probability_evidence is not None
        else "unestimated"
    )
    return OutOfSupportStressReport(
        shock_id=shock.shock_id,
        assumptions=shock.assumptions,
        total_notional_exposure_inr=total_notional,
        nominal_loss_inr=nominal_loss,
        real_loss_inr=real_loss,
        real_loss_pct=real_loss_pct,
        horizon_years=shock.horizon_years,
        cumulative_inflation_rate=shock.cumulative_inflation_rate,
        path_volatility=path_volatility,
        probability_status=prob_status,
        estimated_probability=shock.validated_probability,
        broken_claim_ids=tuple(broken),
        surviving_claim_ids=tuple(surviving),
        beyond_calibration_support=True,
    )


def classify_curriculum_evidence(
    *,
    exercise_id: str,
    kind: CurriculumEvidenceKind,
    sample_count: int | None = None,
    observation_window: str | None = None,
    licensed_source_ref: str | None = None,
    scenario_shock_id: str | None = None,
    proposed_frequency_estimate: Decimal | None = None,
) -> CurriculumExerciseClassification:
    """Enforce sharp separation between measured empirical frequencies and invented scenarios."""
    if not exercise_id.strip():
        raise StressContractError("exercise_id cannot be empty")
    if kind == "hypothetical_stress_example":
        if proposed_frequency_estimate is not None:
            raise StressContractError(
                "hypothetical stress examples cannot carry a frequency estimate"
            )
        if not scenario_shock_id or not scenario_shock_id.strip():
            raise StressContractError("hypothetical_stress_example requires scenario_shock_id")
        return CurriculumExerciseClassification(
            exercise_id=exercise_id.strip(),
            kind=kind,
            sample_count=None,
            observation_window=None,
            licensed_source_ref=None,
            scenario_shock_id=scenario_shock_id.strip(),
            frequency_estimate=None,
            carries_measured_frequency=False,
        )

    if (
        sample_count is None
        or isinstance(sample_count, bool)
        or sample_count < 1
        or not observation_window
        or not observation_window.strip()
        or not licensed_source_ref
        or not licensed_source_ref.strip()
        or proposed_frequency_estimate is None
    ):
        raise StressContractError(
            "measured_empirical_frequency requires positive sample_count, "
            "observation_window, licensed_source_ref, and proposed_frequency_estimate"
        )
    _check_finite(proposed_frequency_estimate, "proposed_frequency_estimate", non_negative=True)
    return CurriculumExerciseClassification(
        exercise_id=exercise_id.strip(),
        kind=kind,
        sample_count=sample_count,
        observation_window=observation_window.strip(),
        licensed_source_ref=licensed_source_ref.strip(),
        scenario_shock_id=None,
        frequency_estimate=proposed_frequency_estimate,
        carries_measured_frequency=True,
    )
