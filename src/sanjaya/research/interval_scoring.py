"""Raw central interval scoring, special sets and ranking eligibility (Chapter 35.2 / Q02).

Implements ADR-074 / Q02 (Gneiting & Raftery 2007; scoringutils weigh=FALSE convention):
- Unweighted interval score:
  ``IS = (upper - lower) + (2 / alpha) * (max(lower - y, 0) + max(y - upper, 0))``
- Rejects reversed bounds, NaN/Inf bounds, invalid alpha (including percentage confidence
  like 80 confused for alpha=0.2), and unnormalised cross-unit aggregation.
- Preserves formal empty sets (miss every finite outcome, undefined scalar loss),
  whole-line sets (contain every finite outcome, infinite width and raw score),
  point intervals ``[a, a]`` (width 0), and invalid-attempt counts separately.
- Blocks scalar-score ranking whenever any resolved issued output has an undefined score
  and retains infinite losses rather than deleting them.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

OutputKind = Literal["probability_interval", "scenario_range"]
IntervalSetKind = Literal["bounded", "point", "empty", "whole_line"]
ScalarScoreStatus = Literal["finite", "infinite", "undefined"]

ZERO = Decimal("0")
ONE = Decimal("1")
TWO = Decimal("2")
POS_INF = Decimal("Infinity")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


class IntervalScoringError(ValueError):
    """Invalid interval specification, alpha, outcome, or cross-unit aggregation."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


class IntervalPrediction(BaseModel):
    """One issued central interval prediction (or formal empty/whole-line set) under Q02."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    prediction_id: str = Field(min_length=1)
    output_kind: OutputKind = "probability_interval"
    set_kind: IntervalSetKind = "bounded"
    alpha: Decimal
    lower: Decimal | None = None
    upper: Decimal | None = None
    unit: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    calibration_version: str = Field(min_length=1)
    weighting: Literal["unweighted"] = "unweighted"
    scale_normaliser: Decimal | None = None
    normalised_unit: str | None = None

    @field_validator("prediction_id", "unit", "model_version", "calibration_version")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @field_validator("normalised_unit")
    @classmethod
    def _clean_optional_unit(cls, value: str | None) -> str | None:
        return None if value is None else _clean_text("normalised_unit", value)

    @property
    def lower_tail_probability(self) -> Decimal:
        """Nominal lower-tail quantile probability (alpha / 2)."""
        return self.alpha / TWO

    @property
    def upper_tail_probability(self) -> Decimal:
        """Nominal upper-tail quantile probability (1 - alpha / 2)."""
        return ONE - (self.alpha / TWO)

    @model_validator(mode="after")
    def _validate_interval_contract(self) -> Self:
        if not self.alpha.is_finite():
            raise ValueError("alpha must be finite")
        if self.alpha <= ZERO or self.alpha >= ONE:
            raise ValueError(
                "alpha must be a miscoverage fraction strictly in (0, 1); "
                "do not pass percentage confidence (e.g. 80 for alpha=0.2)"
            )
        if self.scale_normaliser is not None:
            if not self.scale_normaliser.is_finite() or self.scale_normaliser <= ZERO:
                raise ValueError("scale_normaliser must be finite and strictly positive")
            if self.normalised_unit is None:
                raise ValueError("normalised_unit is required when scale_normaliser is supplied")
        elif self.normalised_unit is not None:
            raise ValueError("scale_normaliser is required when normalised_unit is supplied")

        if self.set_kind in {"empty", "whole_line"}:
            if self.lower is not None or self.upper is not None:
                raise ValueError(f"set_kind={self.set_kind!r} must have lower=None and upper=None")
            return self

        if self.lower is None or self.upper is None:
            raise ValueError(f"set_kind={self.set_kind!r} requires finite lower and upper bounds")
        if not self.lower.is_finite() or not self.upper.is_finite():
            raise ValueError("bounded and point intervals require finite lower and upper bounds")
        if self.lower > self.upper:
            raise ValueError("reversed interval bounds: lower cannot exceed upper")
        if self.set_kind == "point" and self.lower != self.upper:
            raise ValueError("point interval requires lower == upper")
        return self


@dataclass(frozen=True)
class IntervalScoreResult:
    """Q02 unweighted interval score outcome for one resolved issued prediction."""

    prediction_id: str
    set_kind: IntervalSetKind
    alpha: Decimal
    unit: str
    normalised_unit: str | None
    observed: Decimal
    contained: bool
    width: Decimal | None
    raw_score: Decimal | None
    normalised_score: Decimal | None
    score_status: ScalarScoreStatus
    weighting: Literal["unweighted"] = "unweighted"
    detail: str = ""

    def __post_init__(self) -> None:
        if not self.observed.is_finite():
            raise IntervalScoringError("observed outcome must be finite")
        if self.score_status == "finite":
            if self.raw_score is None or not self.raw_score.is_finite():
                raise IntervalScoringError("finite score_status requires a finite raw_score")
        elif self.score_status == "infinite":
            if self.raw_score != POS_INF:
                raise IntervalScoringError("infinite score_status requires raw_score=+Infinity")
        elif self.score_status == "undefined" and self.raw_score is not None:
            raise IntervalScoringError("undefined score_status requires raw_score=None")


def score_interval(
    prediction: IntervalPrediction,
    observed: Decimal,
) -> IntervalScoreResult:
    """Compute the unweighted Q02 interval score for one resolved finite outcome."""
    if not observed.is_finite():
        raise IntervalScoringError("observed outcome must be finite")
    if prediction.output_kind != "probability_interval":
        raise IntervalScoringError(
            "scenario_range outputs cannot receive empirical interval scores without a "
            "probability_interval contract"
        )

    if prediction.set_kind == "empty":
        return IntervalScoreResult(
            prediction_id=prediction.prediction_id,
            set_kind="empty",
            alpha=prediction.alpha,
            unit=prediction.unit,
            normalised_unit=prediction.normalised_unit,
            observed=observed,
            contained=False,
            width=None,
            raw_score=None,
            normalised_score=None,
            score_status="undefined",
            detail="valid empty set misses every resolved outcome; scalar interval score undefined",
        )

    if prediction.set_kind == "whole_line":
        return IntervalScoreResult(
            prediction_id=prediction.prediction_id,
            set_kind="whole_line",
            alpha=prediction.alpha,
            unit=prediction.unit,
            normalised_unit=prediction.normalised_unit,
            observed=observed,
            contained=True,
            width=POS_INF,
            raw_score=POS_INF,
            normalised_score=POS_INF if prediction.scale_normaliser is not None else None,
            score_status="infinite",
            detail="whole-line set contains every finite outcome with infinite width and raw score",
        )

    if prediction.lower is None or prediction.upper is None:
        raise IntervalScoringError("bounded or point interval missing finite bounds")
    lower = prediction.lower
    upper = prediction.upper
    width = upper - lower
    lower_miss = max(lower - observed, ZERO)
    upper_miss = max(observed - upper, ZERO)
    penalty = (TWO / prediction.alpha) * (lower_miss + upper_miss)
    raw = width + penalty
    norm = raw / prediction.scale_normaliser if prediction.scale_normaliser is not None else None
    contained = lower <= observed <= upper
    return IntervalScoreResult(
        prediction_id=prediction.prediction_id,
        set_kind=prediction.set_kind,
        alpha=prediction.alpha,
        unit=prediction.unit,
        normalised_unit=prediction.normalised_unit,
        observed=observed,
        contained=contained,
        width=width,
        raw_score=raw,
        normalised_score=norm,
        score_status="finite",
        detail="hit" if contained else "miss",
    )


@dataclass(frozen=True)
class IntervalScoreAggregate:
    """Aggregate Q02 summary preserving special sets, invalid attempts and ranking eligibility."""

    unit: str
    used_normalised_scores: bool
    total_evaluated: int
    finite_score_count: int
    infinite_score_count: int
    undefined_score_count: int
    invalid_attempt_count: int
    contained_count: int
    inclusion_rate: Decimal | None
    mean_width: Decimal | None
    mean_interval_score: Decimal | None
    ranking_eligible: bool
    ranking_block_reason: str | None

    def __post_init__(self) -> None:
        if (
            self.finite_score_count + self.infinite_score_count + self.undefined_score_count
            != self.total_evaluated
        ):
            raise IntervalScoringError("score status counts must sum to total_evaluated")
        if self.invalid_attempt_count < 0:
            raise IntervalScoringError("invalid_attempt_count cannot be negative")
        if self.contained_count < 0 or self.contained_count > self.total_evaluated:
            raise IntervalScoringError("contained_count out of range")


def aggregate_interval_scores(
    results: Sequence[IntervalScoreResult],
    *,
    invalid_attempt_count: int = 0,
    use_normalised: bool = False,
) -> IntervalScoreAggregate:
    """Aggregate Q02 interval scores with strict unit comparability and ranking preconditions.

    Ranking requires defined scores for all resolved issued outputs, retains infinite losses,
    and never admits a candidate by dropping undefined outputs.
    """
    if isinstance(invalid_attempt_count, bool) or invalid_attempt_count < 0:
        raise IntervalScoringError("invalid_attempt_count must be a non-negative integer")

    total = len(results)
    if total == 0:
        return IntervalScoreAggregate(
            unit="none",
            used_normalised_scores=use_normalised,
            total_evaluated=0,
            finite_score_count=0,
            infinite_score_count=0,
            undefined_score_count=0,
            invalid_attempt_count=invalid_attempt_count,
            contained_count=0,
            inclusion_rate=None,
            mean_width=None,
            mean_interval_score=None,
            ranking_eligible=False,
            ranking_block_reason="no resolved issued forecasts to rank",
        )

    if use_normalised:
        if any(item.normalised_unit is None for item in results):
            raise IntervalScoringError(
                "all results must carry a declared normalised_unit when use_normalised=True"
            )
        units = {item.normalised_unit for item in results if item.normalised_unit is not None}
    else:
        units = {item.unit for item in results}
    if len(units) != 1:
        raise IntervalScoringError(
            f"cannot sum incomparable units without declared normalisation: {sorted(units)}"
        )
    common_unit = next(iter(units))

    finite_scores: list[Decimal] = []
    finite_widths: list[Decimal] = []
    infinite_count = 0
    undefined_count = 0
    contained_count = 0

    for item in results:
        if item.contained:
            contained_count += 1
        if item.score_status == "undefined":
            undefined_count += 1
            continue
        if item.score_status == "infinite":
            infinite_count += 1
            continue
        chosen = item.normalised_score if use_normalised else item.raw_score
        if chosen is None:
            raise IntervalScoringError(f"missing scalar score on {item.prediction_id}")
        finite_scores.append(chosen)
        if item.width is not None:
            finite_widths.append(item.width)

    inclusion_rate = Decimal(contained_count) / Decimal(total)

    if undefined_count > 0:
        return IntervalScoreAggregate(
            unit=common_unit,
            used_normalised_scores=use_normalised,
            total_evaluated=total,
            finite_score_count=len(finite_scores),
            infinite_score_count=infinite_count,
            undefined_score_count=undefined_count,
            invalid_attempt_count=invalid_attempt_count,
            contained_count=contained_count,
            inclusion_rate=inclusion_rate,
            mean_width=None,
            mean_interval_score=None,
            ranking_eligible=False,
            ranking_block_reason=(
                f"{undefined_count} resolved issued output(s) have undefined scalar score; "
                "cannot rank by deleting undefined outputs"
            ),
        )

    if infinite_count > 0:
        return IntervalScoreAggregate(
            unit=common_unit,
            used_normalised_scores=use_normalised,
            total_evaluated=total,
            finite_score_count=len(finite_scores),
            infinite_score_count=infinite_count,
            undefined_score_count=0,
            invalid_attempt_count=invalid_attempt_count,
            contained_count=contained_count,
            inclusion_rate=inclusion_rate,
            mean_width=POS_INF,
            mean_interval_score=POS_INF,
            ranking_eligible=True,
            ranking_block_reason=None,
        )

    mean_score = sum(finite_scores, ZERO) / Decimal(total)
    mean_width = sum(finite_widths, ZERO) / Decimal(total)
    return IntervalScoreAggregate(
        unit=common_unit,
        used_normalised_scores=use_normalised,
        total_evaluated=total,
        finite_score_count=len(finite_scores),
        infinite_score_count=0,
        undefined_score_count=0,
        invalid_attempt_count=invalid_attempt_count,
        contained_count=contained_count,
        inclusion_rate=inclusion_rate,
        mean_width=mean_width,
        mean_interval_score=mean_score,
        ranking_eligible=True,
        ranking_block_reason=None,
    )
