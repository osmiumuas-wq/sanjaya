"""Law 4 model trial registry, Brier-skill calibration, and ensemble weighting (Ch. 11.3/12.8)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

_DEC_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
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
RefStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
ProbDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]


class ModelRegistryError(ValueError):
    """Raised on Law 4 registration, cutoff, or calibration invariant violations."""


def _q6(value: Decimal) -> Decimal:
    return value.quantize(_Q6, context=_DEC_CTX)


class ModelTrialSpec(BaseModel):
    """Preregistered model trial anchored to a bi-temporal feature manifest."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    trial_id: CleanStr
    model_family: CleanStr
    version: CleanStr
    feature_manifest_digest: Digest64
    training_cutoff_at: Clock
    registered_at: Clock
    hypothesis_ref: RefStr


class ScoredPrediction(BaseModel):
    """Resolved forward-only probability forecast tied to a registered trial."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prediction_id: CleanStr
    trial_id: CleanStr
    predicted_prob: ProbDecimal
    realised_outcome: Literal[0, 1]
    predicted_at: Clock
    resolved_at: Clock

    @field_validator("realised_outcome", mode="before")
    @classmethod
    def _reject_bool_outcome(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ModelRegistryError("realised_outcome must be integer 0 or 1, not bool")
        return value

    @model_validator(mode="after")
    def _validate_resolution_order(self) -> Self:
        if self.resolved_at < self.predicted_at:
            raise ModelRegistryError("resolved_at cannot precede predicted_at")
        return self


class CalibrationSummary(BaseModel):
    """Exact Decimal calibration metrics for a registered trial."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    trial_id: CleanStr
    sample_count: int = Field(ge=1)
    brier_score: Decimal
    baseline_brier: Decimal
    brier_skill_score: Decimal
    ece: Decimal
    mean_predicted: Decimal
    empirical_rate: Decimal


class EnsembleWeight(BaseModel):
    """Earned ensemble weight applying the Plan 12.8 two-quarter negative-skill gate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    trial_id: CleanStr
    weight: Decimal
    trailing_two_quarter_bss: tuple[Decimal, Decimal]
    voting_eligible: bool
    reason: str


class ModelTrialRegistry:
    """Law 4 registry requiring forward-only predictions after each trial's training cutoff."""

    def __init__(self) -> None:
        self._trials: dict[str, ModelTrialSpec] = {}
        self._predictions: dict[str, ScoredPrediction] = {}
        self._predictions_by_trial: dict[str, list[ScoredPrediction]] = defaultdict(list)

    def register_trial(self, spec: ModelTrialSpec) -> None:
        """Preregister a model trial; duplicate trial IDs are forbidden."""
        spec = ModelTrialSpec.model_validate(spec)
        if spec.trial_id in self._trials:
            raise ModelRegistryError(f"duplicate trial_id {spec.trial_id!r}")
        self._trials[spec.trial_id] = spec

    def record_prediction(self, pred: ScoredPrediction) -> None:
        """Record a post-cutoff resolved prediction for a registered trial."""
        pred = ScoredPrediction.model_validate(pred)
        spec = self._trials.get(pred.trial_id)
        if spec is None:
            raise ModelRegistryError(f"unregistered trial_id {pred.trial_id!r}")
        if pred.prediction_id in self._predictions:
            raise ModelRegistryError(f"duplicate prediction_id {pred.prediction_id!r}")
        if pred.predicted_at < spec.training_cutoff_at:
            raise ModelRegistryError(
                f"Law 4 violation: prediction {pred.prediction_id!r} precedes "
                f"training_cutoff_at for trial {pred.trial_id!r}"
            )
        if pred.predicted_at < spec.registered_at:
            raise ModelRegistryError(
                f"Law 4 violation: prediction {pred.prediction_id!r} precedes "
                f"registered_at for trial {pred.trial_id!r}"
            )
        self._predictions[pred.prediction_id] = pred
        self._predictions_by_trial[pred.trial_id].append(pred)

    def evaluate_calibration(
        self,
        trial_id: str,
        *,
        num_bins: int = 5,
    ) -> CalibrationSummary:
        """Compute Brier score, baseline Brier, Brier skill score, and equal-width ECE."""
        clean_id = trial_id.strip()
        if clean_id not in self._trials:
            raise ModelRegistryError(f"unregistered trial_id {trial_id!r}")
        if isinstance(num_bins, bool) or not isinstance(num_bins, int) or num_bins < 1:
            raise ModelRegistryError("num_bins must be integer >= 1")
        preds = self._predictions_by_trial.get(clean_id, [])
        if not preds:
            raise ModelRegistryError(f"trial {clean_id!r} has no resolved predictions")

        with localcontext(_DEC_CTX):
            count = Decimal(len(preds))
            brier = (
                sum(
                    ((p.predicted_prob - Decimal(p.realised_outcome)) ** 2 for p in preds),
                    _ZERO,
                )
                / count
            )
            mean_pred = sum((p.predicted_prob for p in preds), _ZERO) / count
            empirical_rate = sum((Decimal(p.realised_outcome) for p in preds), _ZERO) / count
            baseline = empirical_rate * (_ONE - empirical_rate)
            bss = (_ONE - (brier / baseline)) if baseline > _ZERO else _ZERO

            bins: list[list[ScoredPrediction]] = [[] for _ in range(num_bins)]
            for pred in preds:
                idx = min(int(pred.predicted_prob * Decimal(num_bins)), num_bins - 1)
                bins[idx].append(pred)

            ece = _ZERO
            for bucket in bins:
                if not bucket:
                    continue
                b_len = Decimal(len(bucket))
                b_pred = sum((item.predicted_prob for item in bucket), _ZERO) / b_len
                b_emp = sum((Decimal(item.realised_outcome) for item in bucket), _ZERO) / b_len
                ece += (b_len / count) * abs(b_pred - b_emp)

            return CalibrationSummary(
                trial_id=clean_id,
                sample_count=len(preds),
                brier_score=_q6(brier),
                baseline_brier=_q6(baseline),
                brier_skill_score=_q6(bss),
                ece=_q6(ece),
                mean_predicted=_q6(mean_pred),
                empirical_rate=_q6(empirical_rate),
            )

    def compute_brier_skill_weights(
        self,
        trailing_quarters: Mapping[str, tuple[Decimal, Decimal]],
    ) -> tuple[EnsembleWeight, ...]:
        """Weight registered trials by trailing Brier skill, demoting two negative quarters."""
        if not trailing_quarters:
            raise ModelRegistryError("trailing_quarters must not be empty")

        parsed: dict[str, tuple[Decimal, Decimal, bool, Decimal, str]] = {}
        total_positive = _ZERO
        with localcontext(_DEC_CTX):
            for raw_id in sorted(trailing_quarters):
                clean_id = raw_id.strip()
                if clean_id not in self._trials:
                    raise ModelRegistryError(f"unregistered trial_id {raw_id!r}")
                if clean_id in parsed:
                    raise ModelRegistryError(f"duplicate trial_id {clean_id!r}")
                q1, q2 = trailing_quarters[raw_id]
                if (
                    not isinstance(q1, Decimal)
                    or not isinstance(q2, Decimal)
                    or not q1.is_finite()
                    or not q2.is_finite()
                ):
                    raise ModelRegistryError(f"non-finite BSS Decimal for trial {clean_id!r}")

                if q1 < _ZERO and q2 < _ZERO:
                    eligible = False
                    score = _ZERO
                    reason = "demoted: negative Brier skill for two consecutive quarters"
                else:
                    eligible = True
                    avg = (q1 + q2) / _TWO
                    if avg > _ZERO:
                        score = avg
                        total_positive += score
                        reason = "active positive trailing Brier skill"
                    else:
                        score = _ZERO
                        reason = "eligible but non-positive trailing average Brier skill"

                parsed[clean_id] = (q1, q2, eligible, score, reason)

        weights_map: dict[str, Decimal] = {}
        with localcontext(_DEC_CTX):
            if total_positive > _ZERO:
                best_id = max(
                    (tid for tid, item in parsed.items() if item[3] > _ZERO),
                    key=lambda tid: (parsed[tid][3], tid),
                )
                allocated = _ZERO
                for tid, (_, _, _, score, _) in parsed.items():
                    w = _q6(score / total_positive) if score > _ZERO else _ZERO.quantize(_Q6)
                    weights_map[tid] = w
                    allocated += w
                residual = _ONE.quantize(_Q6) - allocated
                if residual != _ZERO:
                    weights_map[best_id] = max(
                        _ZERO.quantize(_Q6), _q6(weights_map[best_id] + residual)
                    )
            else:
                for tid in parsed:
                    weights_map[tid] = _ZERO.quantize(_Q6)

        return tuple(
            EnsembleWeight(
                trial_id=tid,
                weight=weights_map[tid],
                trailing_two_quarter_bss=(parsed[tid][0], parsed[tid][1]),
                voting_eligible=parsed[tid][2],
                reason=parsed[tid][4],
            )
            for tid in sorted(parsed)
        )
