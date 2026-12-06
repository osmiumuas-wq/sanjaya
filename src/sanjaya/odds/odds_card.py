"""Engine E11: deterministic Odds Card composer and division eligibility gates (Plan E11)."""

from __future__ import annotations

from datetime import UTC
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

_DEC_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
_MIN_VAR = Decimal("0.0001")
_CAL_FLOOR = Decimal("0.25")
_CAL_CAP = Decimal("1.25")
_MIN_EFFECTIVE_ANALOGS = 30
_COMPOUNDER_INSUFF_MOS = Decimal("0.35")
_Q6 = Decimal("0.000001")

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Digest64 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]
PositiveUnitDecimal = Annotated[Decimal, Field(gt=0, le=1, allow_inf_nan=False)]
MosDecimal = Annotated[Decimal, Field(ge=0, lt=1, allow_inf_nan=False)]

DivisionName = Literal["compounders", "value", "workouts", "factors"]
ConvictionGrade = Literal["A", "B", "C"]
OddsVerdict = Literal["favourable", "coin_flip", "unfavourable", "insufficient_evidence"]


class OddsCardError(ValueError):
    """Raised when OddsCard inputs violate quantile ordering, sample, or hurdle bounds."""


def _q6(value: Decimal) -> Decimal:
    return value.quantize(_Q6, context=_DEC_CTX)


class AnalogEstimate(BaseModel):
    """Point-in-time historical analog estimate with effective sample size."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_observations: StrictInt = Field(ge=0)
    effective_sample_size: StrictInt = Field(ge=0)
    expected_return_cagr: FiniteDecimal
    lower_80_cagr: FiniteDecimal
    upper_80_cagr: FiniteDecimal
    prob_loss: UnitDecimal

    @model_validator(mode="after")
    def _validate_bounds(self) -> Self:
        if self.effective_sample_size > self.total_observations:
            raise OddsCardError("effective_sample_size cannot exceed total_observations")
        if not (self.lower_80_cagr <= self.expected_return_cagr <= self.upper_80_cagr):
            raise OddsCardError("analog interval must satisfy lower_80 <= expected <= upper_80")
        return self


class SimulationEstimate(BaseModel):
    """Regime-conditioned block-bootstrap return distribution estimate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    path_count: StrictInt = Field(ge=1000)
    expected_return_cagr: FiniteDecimal
    lower_80_cagr: FiniteDecimal
    upper_80_cagr: FiniteDecimal

    @model_validator(mode="after")
    def _validate_bounds(self) -> Self:
        if not (self.lower_80_cagr <= self.expected_return_cagr <= self.upper_80_cagr):
            raise OddsCardError("simulation interval must satisfy lower_80 <= expected <= upper_80")
        return self


class ModelEstimate(BaseModel):
    """Ensemble model return and conformal-interval estimate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prob_beats_benchmark: UnitDecimal
    expected_return_cagr: FiniteDecimal
    lower_80_cagr: FiniteDecimal
    upper_80_cagr: FiniteDecimal

    @model_validator(mode="after")
    def _validate_bounds(self) -> Self:
        if not (self.lower_80_cagr <= self.expected_return_cagr <= self.upper_80_cagr):
            raise OddsCardError("model interval must satisfy lower_80 <= expected <= upper_80")
        return self


class TrackRecordEstimate(BaseModel):
    """Historical calibration track record governing model-view influence."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scored_card_count: StrictInt = Field(ge=0)
    trailing_brier: UnitDecimal
    baseline_brier: PositiveUnitDecimal


class OddsCardInput(BaseModel):
    """Four-source evidence input for generating a deterministic Plan E11 OddsCard."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    card_id: CleanStr
    symbol: CleanStr
    division: DivisionName
    playbook_id: CleanStr
    as_of: Clock
    snapshot_digest: Digest64
    horizon_years: StrictInt = Field(ge=1)
    hurdle_rate_cagr: PositiveDecimal
    reserve_yield_cagr: NonNegativeDecimal
    conviction_grade: ConvictionGrade
    margin_of_safety: MosDecimal
    disagreement_threshold: PositiveDecimal = Decimal("0.08")
    analogs: AnalogEstimate
    simulation: SimulationEstimate
    model_view: ModelEstimate
    track_record: TrackRecordEstimate

    @model_validator(mode="after")
    def _validate_rates(self) -> Self:
        if self.reserve_yield_cagr > self.hurdle_rate_cagr:
            raise OddsCardError("reserve_yield_cagr cannot exceed hurdle_rate_cagr")
        return self


class OddsCard(BaseModel):
    """Ledgered E11 odds card governing downstream Risk Kernel eligibility."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    card_id: CleanStr
    symbol: CleanStr
    division: DivisionName
    as_of: Clock
    snapshot_digest: Digest64
    combined_expected_cagr: Decimal
    combined_lower_80_cagr: Decimal
    combined_upper_80_cagr: Decimal
    estimate_dispersion: Decimal
    disagreement_widened: bool
    verdict: OddsVerdict
    eligible_for_risk_kernel: bool
    paper_only: bool
    eligibility_reason: str
    is_investment_advice: Literal[False] = False


def build_odds_card(inputs: OddsCardInput) -> OddsCard:
    """Combine analog, simulation, model, and track-record inputs per Plan E11 rules."""
    inputs = OddsCardInput.model_validate(inputs)

    with localcontext(_DEC_CTX):
        w_analog = _ONE / max(
            (inputs.analogs.upper_80_cagr - inputs.analogs.lower_80_cagr) ** 2, _MIN_VAR
        )
        w_sim = _ONE / max(
            (inputs.simulation.upper_80_cagr - inputs.simulation.lower_80_cagr) ** 2,
            _MIN_VAR,
        )
        w_model = _ONE / max(
            (inputs.model_view.upper_80_cagr - inputs.model_view.lower_80_cagr) ** 2,
            _MIN_VAR,
        )
        if inputs.track_record.scored_card_count > 0:
            raw_scale = _ONE + (
                (inputs.track_record.baseline_brier - inputs.track_record.trailing_brier)
                / inputs.track_record.baseline_brier
            )
            cal_scale = max(_CAL_FLOOR, min(_CAL_CAP, raw_scale))
            w_model *= cal_scale

        total_w = w_analog + w_sim + w_model
        combined_expected = (
            w_analog * inputs.analogs.expected_return_cagr
            + w_sim * inputs.simulation.expected_return_cagr
            + w_model * inputs.model_view.expected_return_cagr
        ) / total_w
        combined_lower = (
            w_analog * inputs.analogs.lower_80_cagr
            + w_sim * inputs.simulation.lower_80_cagr
            + w_model * inputs.model_view.lower_80_cagr
        ) / total_w
        combined_upper = (
            w_analog * inputs.analogs.upper_80_cagr
            + w_sim * inputs.simulation.upper_80_cagr
            + w_model * inputs.model_view.upper_80_cagr
        ) / total_w

        expectations = (
            inputs.analogs.expected_return_cagr,
            inputs.simulation.expected_return_cagr,
            inputs.model_view.expected_return_cagr,
        )
        dispersion = max(expectations) - min(expectations)
        dispersion_q = _q6(dispersion)
        widened = dispersion_q > inputs.disagreement_threshold
        if widened:
            half_pad = dispersion / _TWO
            combined_lower -= half_pad
            combined_upper += half_pad

        combined_expected_q = _q6(combined_expected)
        combined_lower_q = _q6(combined_lower)
        combined_upper_q = _q6(combined_upper)

        if combined_expected_q < inputs.reserve_yield_cagr:
            verdict: OddsVerdict = "unfavourable"
        elif (
            inputs.analogs.effective_sample_size < _MIN_EFFECTIVE_ANALOGS
            or dispersion_q > inputs.disagreement_threshold * _TWO
        ):
            verdict = "insufficient_evidence"
        elif (
            combined_expected_q >= inputs.hurdle_rate_cagr
            and combined_lower_q > inputs.reserve_yield_cagr
            and not widened
        ):
            verdict = "favourable"
        else:
            verdict = "coin_flip"

        if verdict == "favourable":
            eligible = True
            paper_only = False
            reason = "favourable: combined return beats hurdle and lower 80% exceeds reserve yield"
        elif verdict == "unfavourable":
            eligible = False
            paper_only = False
            reason = "blocked: expected return sits below reserve yield"
        elif verdict == "coin_flip":
            if inputs.division == "compounders" and inputs.conviction_grade == "A":
                eligible = True
                paper_only = False
                reason = "permitted: coin-flip compounder backed by grade-A conviction"
            else:
                eligible = True
                paper_only = True
                reason = f"paper only: coin-flip verdict in {inputs.division}"
        else:
            if (
                inputs.division == "compounders"
                and inputs.conviction_grade == "A"
                and inputs.margin_of_safety >= _COMPOUNDER_INSUFF_MOS
            ):
                eligible = True
                paper_only = False
                reason = (
                    "permitted: insufficient-evidence compounder passes with grade-A "
                    "conviction and >=35% margin of safety"
                )
            else:
                eligible = False
                paper_only = False
                reason = (
                    "blocked: insufficient effective analogs (<30) or severe estimate disagreement"
                )

    return OddsCard(
        card_id=inputs.card_id,
        symbol=inputs.symbol,
        division=inputs.division,
        as_of=inputs.as_of,
        snapshot_digest=inputs.snapshot_digest,
        combined_expected_cagr=combined_expected_q,
        combined_lower_80_cagr=combined_lower_q,
        combined_upper_80_cagr=combined_upper_q,
        estimate_dispersion=dispersion_q,
        disagreement_widened=widened,
        verdict=verdict,
        eligible_for_risk_kernel=eligible,
        paper_only=paper_only,
        eligibility_reason=reason,
    )
