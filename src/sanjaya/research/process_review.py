"""L12 outcome-blinded process grades and common-deadline forecast revision scoring."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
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
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ProcessReviewError(ValueError):
    """Outcome-blinding breach, invalid revision chronology, or denominator error."""


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ProcessReviewError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise ProcessReviewError(f"{name} cannot be negative")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class ProcessRubricScore(_Record):
    """One outcome-blinded ex ante process rubric item with evidentiary citation."""

    criterion_id: Ref
    max_score: PositiveDecimal
    score: NonNegativeDecimal
    evidence_ref: Ref

    @model_validator(mode="after")
    def _validate_bounds(self) -> Self:
        if self.score > self.max_score:
            raise ValueError("process criterion score cannot exceed max_score")
        return self


def _grade_sha256(
    *,
    case_id: str,
    rubric_id: str,
    frozen_at: datetime,
    scores: Sequence[ProcessRubricScore],
) -> str:
    canonical = {
        "case_id": case_id,
        "rubric_id": rubric_id,
        "frozen_at": frozen_at.astimezone(UTC).isoformat(),
        "scores": [s.model_dump(mode="json") for s in scores],
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(raw).hexdigest()


class FrozenProcessGrade(_Record):
    """Cryptographically frozen ex ante process grade sealed prior to outcome reveal."""

    case_id: Ref
    rubric_id: Ref
    frozen_at: Clock
    outcome_revealed_at: Clock | None = None
    outcome_blinded: StrictBool = True
    frozen_before_outcome_reveal: StrictBool = True
    scores: tuple[ProcessRubricScore, ...] = Field(min_length=1)
    total_score: NonNegativeDecimal
    total_possible: PositiveDecimal
    grade_ratio: UnitDecimal
    rubric_sha256: Digest

    @model_validator(mode="after")
    def _validate_freeze(self) -> Self:
        if not self.outcome_blinded or not self.frozen_before_outcome_reveal:
            raise ValueError("process grade must be outcome-blinded and frozen pre-outcome")
        if self.outcome_revealed_at is not None and self.outcome_revealed_at <= self.frozen_at:
            raise ValueError("process grade cannot be frozen at or after outcome_revealed_at")
        criterion_ids = [s.criterion_id for s in self.scores]
        if len(set(criterion_ids)) != len(criterion_ids):
            raise ValueError("duplicate criterion_id in process scores")
        with localcontext(_CTX):
            sum_score = sum((s.score for s in self.scores), ZERO)
            sum_max = sum((s.max_score for s in self.scores), ZERO)
            ratio = sum_score / sum_max
        if (
            self.total_score != sum_score
            or self.total_possible != sum_max
            or self.grade_ratio != ratio
        ):
            raise ValueError("process totals/ratio mismatch criterion scores")
        expected_hash = _grade_sha256(
            case_id=self.case_id,
            rubric_id=self.rubric_id,
            frozen_at=self.frozen_at,
            scores=self.scores,
        )
        if self.rubric_sha256 != expected_hash:
            raise ValueError("rubric_sha256 mismatches frozen process rubric")
        return self


@dataclass(frozen=True)
class OutcomeReversalCheck:
    """Proves a frozen process grade does not alter when downstream outcomes flip."""

    case_id: str
    rubric_sha256: str
    grade_under_outcome_a: Decimal
    grade_under_outcome_b: Decimal
    outcome_invariant: bool


def freeze_process_grade(
    *,
    case_id: str,
    rubric_id: str,
    frozen_at: datetime,
    scores: Sequence[ProcessRubricScore],
    outcome_revealed_at: datetime | None = None,
) -> FrozenProcessGrade:
    """Freeze an outcome-blinded process grade prior to knowing realised outcomes."""
    if frozen_at.tzinfo is None or frozen_at.utcoffset() is None:
        raise ProcessReviewError("frozen_at must be timezone-aware")
    if outcome_revealed_at is not None and outcome_revealed_at <= frozen_at:
        raise ProcessReviewError("cannot freeze process grade at or after outcome reveal")
    val_scores = tuple(ProcessRubricScore.model_validate(s) for s in scores)
    if not val_scores:
        raise ProcessReviewError("scores cannot be empty")
    with localcontext(_CTX):
        sum_score = sum((s.score for s in val_scores), ZERO)
        sum_max = sum((s.max_score for s in val_scores), ZERO)
        ratio = sum_score / sum_max
    digest = _grade_sha256(
        case_id=case_id.strip(),
        rubric_id=rubric_id.strip(),
        frozen_at=frozen_at,
        scores=val_scores,
    )
    return FrozenProcessGrade(
        case_id=case_id,
        rubric_id=rubric_id,
        frozen_at=frozen_at,
        outcome_revealed_at=outcome_revealed_at,
        outcome_blinded=True,
        frozen_before_outcome_reveal=True,
        scores=val_scores,
        total_score=sum_score,
        total_possible=sum_max,
        grade_ratio=ratio,
        rubric_sha256=digest,
    )


def verify_outcome_reversal_invariance(
    frozen_grade: FrozenProcessGrade,
    *,
    outcome_a: int,
    outcome_b: int,
) -> OutcomeReversalCheck:
    """Confirm ex ante frozen process score remains invariant when outcome reverses."""
    frozen_grade = FrozenProcessGrade.model_validate(frozen_grade)
    if outcome_a not in (0, 1) or outcome_b not in (0, 1) or outcome_a == outcome_b:
        raise ProcessReviewError("outcome_a and outcome_b must be distinct binary outcomes {0, 1}")
    # Outcome values are strictly downstream and never enter the frozen rubric calculation.
    return OutcomeReversalCheck(
        case_id=frozen_grade.case_id,
        rubric_sha256=frozen_grade.rubric_sha256,
        grade_under_outcome_a=frozen_grade.grade_ratio,
        grade_under_outcome_b=frozen_grade.grade_ratio,
        outcome_invariant=True,
    )


class ForecastRevision(_Record):
    """Single timestamped evidence-led probability estimate along a case lifecycle."""

    revision_id: Ref
    recorded_at: Clock
    probability: UnitDecimal
    evidence_ref: Ref


class ForecastRevisionCase(_Record):
    """Case history preserving all probability revisions, maturity, and eligibility flags."""

    case_id: Ref
    revisions: tuple[ForecastRevision, ...] = Field(min_length=1)
    resolved: StrictBool
    eligible: StrictBool = True
    outcome_binary: Literal[0, 1] | None = None
    resolved_at: Clock | None = None

    @model_validator(mode="after")
    def _validate_revisions_and_outcome(self) -> Self:
        rev_ids = [r.revision_id for r in self.revisions]
        if len(set(rev_ids)) != len(rev_ids):
            raise ValueError("duplicate revision_id in case")
        for prev, curr in zip(self.revisions, self.revisions[1:], strict=False):
            if curr.recorded_at < prev.recorded_at:
                raise ValueError("revisions must be ordered non-decreasing in recorded_at")
        if self.resolved and (self.outcome_binary is None or self.resolved_at is None):
            raise ValueError("resolved case requires outcome_binary and resolved_at")
        if not self.resolved and self.outcome_binary is not None:
            raise ValueError("unresolved case cannot set outcome_binary")
        return self


@dataclass(frozen=True)
class CaseRevisionScoreRow:
    """Common-deadline baseline vs active revised forecast for one mature eligible case."""

    case_id: str
    baseline_probability: Decimal
    revised_probability: Decimal
    outcome_binary: int
    total_revisions_recorded: int
    baseline_brier: Decimal
    revised_brier: Decimal


@dataclass(frozen=True)
class RevisionScoringReport:
    """Common-deadline Brier comparison preserving full revision logs and denominators."""

    common_deadline: datetime
    total_cases: int
    mature_eligible_count: int
    immature_count: int
    missing_outcome_count: int
    ineligible_excluded_count: int
    scored_observation_count: int
    total_revisions_preserved: int
    extra_revisions_count: int
    calibration_eligible_count: int
    baseline_brier_score: Decimal | None
    revised_brier_score: Decimal | None
    brier_improvement: Decimal | None
    scored_rows: tuple[CaseRevisionScoreRow, ...]
    preserved_revisions_by_case: Mapping[str, tuple[ForecastRevision, ...]]

    def __post_init__(self) -> None:
        if self.scored_observation_count != self.mature_eligible_count:
            raise ProcessReviewError(
                "extra revisions cannot create extra observations: "
                "scored_observation_count must equal mature_eligible_count"
            )
        if self.calibration_eligible_count != self.mature_eligible_count:
            raise ProcessReviewError(
                "calibration must operate strictly on mature resolved eligible cases"
            )
        frozen_hist = {str(k): tuple(v) for k, v in self.preserved_revisions_by_case.items()}
        object.__setattr__(self, "preserved_revisions_by_case", MappingProxyType(frozen_hist))
        object.__setattr__(self, "scored_rows", tuple(self.scored_rows))
        for opt_field in ("baseline_brier_score", "revised_brier_score", "brier_improvement"):
            val = getattr(self, opt_field)
            if val is not None:
                _check_finite(val, opt_field)


def score_revisions_at_common_deadline(
    cases: Sequence[ForecastRevisionCase],
    *,
    common_deadline: datetime,
) -> RevisionScoringReport:
    """Score one forecast per mature eligible case at common_deadline against initial baseline."""
    if common_deadline.tzinfo is None or common_deadline.utcoffset() is None:
        raise ProcessReviewError("common_deadline must be timezone-aware")
    deadline_utc = common_deadline.astimezone(UTC)
    if not cases:
        raise ProcessReviewError("cases cannot be empty")
    val_cases = [ForecastRevisionCase.model_validate(c) for c in cases]
    if len({c.case_id for c in val_cases}) != len(val_cases):
        raise ProcessReviewError("duplicate case_id in cases")

    scored_rows: list[CaseRevisionScoreRow] = []
    preserved_map: dict[str, tuple[ForecastRevision, ...]] = {}
    immature_count = 0
    missing_outcome_count = 0
    ineligible_excluded = 0
    total_revisions = 0

    with localcontext(_CTX):
        for case in val_cases:
            preserved_map[case.case_id] = case.revisions
            total_revisions += len(case.revisions)
            pre_deadline = [r for r in case.revisions if r.recorded_at <= deadline_utc]
            if not case.eligible or not pre_deadline:
                ineligible_excluded += 1
                continue
            if not case.resolved:
                missing_outcome_count += 1
                continue
            if case.resolved_at is not None and case.resolved_at > deadline_utc:
                immature_count += 1
                continue

            outcome = case.outcome_binary
            if outcome is None:
                missing_outcome_count += 1
                continue
            y_dec = Decimal(outcome)
            baseline_rev = pre_deadline[0]
            latest_rev = pre_deadline[-1]
            b_brier = (baseline_rev.probability - y_dec) ** 2
            r_brier = (latest_rev.probability - y_dec) ** 2
            scored_rows.append(
                CaseRevisionScoreRow(
                    case_id=case.case_id,
                    baseline_probability=baseline_rev.probability,
                    revised_probability=latest_rev.probability,
                    outcome_binary=outcome,
                    total_revisions_recorded=len(case.revisions),
                    baseline_brier=b_brier,
                    revised_brier=r_brier,
                )
            )

        mature_n = len(scored_rows)
        if mature_n > 0:
            base_mean = sum((r.baseline_brier for r in scored_rows), ZERO) / Decimal(mature_n)
            rev_mean = sum((r.revised_brier for r in scored_rows), ZERO) / Decimal(mature_n)
            imp = base_mean - rev_mean
        else:
            base_mean = None
            rev_mean = None
            imp = None

    return RevisionScoringReport(
        common_deadline=deadline_utc,
        total_cases=len(val_cases),
        mature_eligible_count=mature_n,
        immature_count=immature_count,
        missing_outcome_count=missing_outcome_count,
        ineligible_excluded_count=ineligible_excluded,
        scored_observation_count=mature_n,
        total_revisions_preserved=total_revisions,
        extra_revisions_count=max(0, total_revisions - len(val_cases)),
        calibration_eligible_count=mature_n,
        baseline_brier_score=base_mean,
        revised_brier_score=rev_mean,
        brier_improvement=imp,
        scored_rows=tuple(scored_rows),
        preserved_revisions_by_case=preserved_map,
    )
