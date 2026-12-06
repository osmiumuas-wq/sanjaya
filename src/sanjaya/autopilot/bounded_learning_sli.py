"""L18 obligation SLIs, stale-filing readiness fail, ambiguous-effect recovery, and learning."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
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

ObligationStatus = Literal[
    "verified_usable",
    "late",
    "missing_evidence",
    "correct_abstention",
    "recovered",
    "excluded_cancelled",
]
RecoveryRoute = Literal[
    "ambiguous_effect_reconciliation",
    "confirmed_with_receipt",
    "safe_pre_effect_retry",
]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class BoundedLearningError(ValueError):
    """SLI denominator leak, stale readiness, blind redispatch, or governance breach."""


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise BoundedLearningError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise BoundedLearningError(f"{name} cannot be negative")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class ObligationOutcomeRecord(_Record):
    """Scheduled obligation execution outcome including excluded/cancelled accounting."""

    obligation_id: Ref
    status: ObligationStatus
    receipt_id: Ref | None = None
    excluded_reason: Ref | None = None

    @model_validator(mode="after")
    def _validate_status_requirements(self) -> Self:
        if self.status == "excluded_cancelled" and self.excluded_reason is None:
            raise ValueError("excluded_cancelled obligation requires an explicit excluded_reason")
        if self.status == "recovered" and self.receipt_id is None:
            raise ValueError("recovered obligation requires a recovery receipt_id")
        return self


@dataclass(frozen=True)
class ObligationSLIReport:
    """Service-level indicators over eligible obligations with full excluded reconciliation."""

    scheduled_total: int
    eligible_count: int
    excluded_or_cancelled_count: int
    verified_usable_count: int
    late_count: int
    missing_evidence_count: int
    correct_abstention_count: int
    recovered_count: int
    verified_usable_rate: Decimal | None
    usable_or_abstention_rate: Decimal | None
    late_rate: Decimal | None
    missing_evidence_rate: Decimal | None
    recovery_rate: Decimal | None
    excluded_reasons: tuple[tuple[str, str], ...]
    denominator_reconciled: bool
    uptime_hides_missing_work: bool

    def __post_init__(self) -> None:
        if self.eligible_count + self.excluded_or_cancelled_count != self.scheduled_total:
            raise BoundedLearningError("scheduled_total must equal eligible + excluded_cancelled")
        if (
            self.verified_usable_count
            + self.late_count
            + self.missing_evidence_count
            + self.correct_abstention_count
            + self.recovered_count
            != self.eligible_count
        ):
            raise BoundedLearningError("eligible outcome breakdown does not sum to eligible_count")
        if not self.denominator_reconciled or self.uptime_hides_missing_work:
            raise BoundedLearningError("excluded and missing obligations cannot be hidden")
        object.__setattr__(self, "excluded_reasons", tuple(self.excluded_reasons))


def evaluate_obligation_slis(records: Sequence[ObligationOutcomeRecord]) -> ObligationSLIReport:
    """Compute SLIs over eligible obligations while reconciling excluded/cancelled rows."""
    if not records:
        raise BoundedLearningError("records cannot be empty")
    val_recs = [ObligationOutcomeRecord.model_validate(r) for r in records]
    if len({r.obligation_id for r in val_recs}) != len(val_recs):
        raise BoundedLearningError("duplicate obligation_id in records")

    excluded = [r for r in val_recs if r.status == "excluded_cancelled"]
    eligible = [r for r in val_recs if r.status != "excluded_cancelled"]

    v_cnt = sum(1 for r in eligible if r.status == "verified_usable")
    l_cnt = sum(1 for r in eligible if r.status == "late")
    m_cnt = sum(1 for r in eligible if r.status == "missing_evidence")
    a_cnt = sum(1 for r in eligible if r.status == "correct_abstention")
    r_cnt = sum(1 for r in eligible if r.status == "recovered")
    e_n = len(eligible)

    with localcontext(_CTX):
        if e_n > 0:
            den = Decimal(e_n)
            v_rate = Decimal(v_cnt) / den
            safe_rate = Decimal(v_cnt + a_cnt) / den
            l_rate = Decimal(l_cnt) / den
            m_rate = Decimal(m_cnt) / den
            rec_rate = Decimal(r_cnt) / den
        else:
            v_rate = safe_rate = l_rate = m_rate = rec_rate = None

    return ObligationSLIReport(
        scheduled_total=len(val_recs),
        eligible_count=e_n,
        excluded_or_cancelled_count=len(excluded),
        verified_usable_count=v_cnt,
        late_count=l_cnt,
        missing_evidence_count=m_cnt,
        correct_abstention_count=a_cnt,
        recovered_count=r_cnt,
        verified_usable_rate=v_rate,
        usable_or_abstention_rate=safe_rate,
        late_rate=l_rate,
        missing_evidence_rate=m_rate,
        recovery_rate=rec_rate,
        excluded_reasons=tuple((r.obligation_id, r.excluded_reason or "") for r in excluded),
        denominator_reconciled=True,
        uptime_hides_missing_work=False,
    )


@dataclass(frozen=True)
class ReadinessVerdict:
    """Process readiness gate failing closed when required filings are stale."""

    process_running: bool
    filing_age_hours: Decimal
    max_filing_staleness_hours: Decimal
    filings_stale: bool
    ready: bool
    reason: str


def evaluate_process_readiness(
    *,
    process_running: bool,
    filing_age_hours: Decimal,
    max_filing_staleness_hours: Decimal,
) -> ReadinessVerdict:
    """Fail readiness whenever filings exceed staleness threshold, even if process runs."""
    if not isinstance(process_running, bool):
        raise BoundedLearningError("process_running must be bool")
    _check_finite(filing_age_hours, "filing_age_hours", non_negative=True)
    _check_finite(max_filing_staleness_hours, "max_filing_staleness_hours", non_negative=True)
    stale = filing_age_hours > max_filing_staleness_hours
    ready = process_running and not stale
    if not process_running:
        reason = "process_not_running"
    elif stale:
        reason = "stale_filings_fail_readiness"
    else:
        reason = "ready_process_and_fresh_filings"
    return ReadinessVerdict(
        process_running=process_running,
        filing_age_hours=filing_age_hours,
        max_filing_staleness_hours=max_filing_staleness_hours,
        filings_stale=stale,
        ready=ready,
        reason=reason,
    )


@dataclass(frozen=True)
class PostEffectRecoveryVerdict:
    """Routes crash-after-effect-before-receipt into ambiguous reconciliation without redispatch."""

    effect_id: str
    external_effect_dispatched: bool
    receipt_recorded: bool
    route: RecoveryRoute
    blind_redispatch_permitted: bool
    reconciliation_required: bool

    def __post_init__(self) -> None:
        if (
            self.route == "ambiguous_effect_reconciliation"
            and self.blind_redispatch_permitted is not False
        ):
            raise BoundedLearningError(
                "ambiguous effect recovery can never permit blind redispatch"
            )


def reconcile_post_effect_crash(
    *,
    effect_id: str,
    external_effect_dispatched: bool,
    receipt_recorded: bool,
) -> PostEffectRecoveryVerdict:
    """Route crash-after-effect-before-receipt into ambiguous reconciliation."""
    if not effect_id.strip():
        raise BoundedLearningError("effect_id cannot be empty")
    if not isinstance(external_effect_dispatched, bool) or not isinstance(receipt_recorded, bool):
        raise BoundedLearningError("dispatch and receipt flags must be bool")
    if external_effect_dispatched and not receipt_recorded:
        return PostEffectRecoveryVerdict(
            effect_id=effect_id.strip(),
            external_effect_dispatched=True,
            receipt_recorded=False,
            route="ambiguous_effect_reconciliation",
            blind_redispatch_permitted=False,
            reconciliation_required=True,
        )
    if external_effect_dispatched and receipt_recorded:
        return PostEffectRecoveryVerdict(
            effect_id=effect_id.strip(),
            external_effect_dispatched=True,
            receipt_recorded=True,
            route="confirmed_with_receipt",
            blind_redispatch_permitted=False,
            reconciliation_required=False,
        )
    return PostEffectRecoveryVerdict(
        effect_id=effect_id.strip(),
        external_effect_dispatched=False,
        receipt_recorded=False,
        route="safe_pre_effect_retry",
        blind_redispatch_permitted=True,
        reconciliation_required=False,
    )


@dataclass(frozen=True)
class DistributionShiftAction:
    """Bounded operational response to distribution drift without mutating prod or constitution."""

    alert_id: str
    investigation_opened: bool
    sandbox_challenger_registered: bool
    challenger_id: str | None
    production_model_replaced: bool
    constitution_modified: bool
    order_authority_granted: bool

    def __post_init__(self) -> None:
        if (
            self.production_model_replaced is not False
            or self.constitution_modified is not False
            or self.order_authority_granted is not False
        ):
            raise BoundedLearningError(
                "distribution-shift alert cannot replace prod, edit constitution, or place orders"
            )


def respond_to_distribution_shift(
    *,
    alert_id: str,
    challenger_justified: bool,
    challenger_id: str | None = None,
) -> DistributionShiftAction:
    """Open an investigation and optional sandbox challenger strictly under governance bounds."""
    if not alert_id.strip():
        raise BoundedLearningError("alert_id cannot be empty")
    if not isinstance(challenger_justified, bool):
        raise BoundedLearningError("challenger_justified must be bool")
    clean_challenger: str | None = None
    if challenger_justified:
        if challenger_id is None or not challenger_id.strip():
            raise BoundedLearningError("challenger_justified=True requires challenger_id")
        clean_challenger = challenger_id.strip()
    return DistributionShiftAction(
        alert_id=alert_id.strip(),
        investigation_opened=True,
        sandbox_challenger_registered=challenger_justified,
        challenger_id=clean_challenger,
        production_model_replaced=False,
        constitution_modified=False,
        order_authority_granted=False,
    )


class BoundedLearningPrediction(_Record):
    """Prediction row separating missing labels from scored empirical accuracy."""

    prediction_id: Ref
    label_present: StrictBool
    predicted_correct: StrictBool | None = None

    @model_validator(mode="after")
    def _validate_label_presence(self) -> Self:
        if not self.label_present and self.predicted_correct is not None:
            raise ValueError("missing label prediction cannot carry predicted_correct")
        if self.label_present and self.predicted_correct is None:
            raise ValueError("present label prediction requires predicted_correct")
        return self


@dataclass(frozen=True)
class BoundedLearningScoreReport:
    """Accuracy summary keeping unlabelled rows strictly unscored."""

    total_predictions: int
    scored_count: int
    unscored_count: int
    correct_count: int
    incorrect_count: int
    scored_accuracy: Decimal | None
    unscored_counted_as_successful: bool

    def __post_init__(self) -> None:
        if self.unscored_counted_as_successful is not False:
            raise BoundedLearningError("missing labels can never count as successful predictions")
        if self.scored_count + self.unscored_count != self.total_predictions:
            raise BoundedLearningError("scored + unscored must equal total_predictions")


def score_bounded_learning_predictions(
    predictions: Sequence[BoundedLearningPrediction],
) -> BoundedLearningScoreReport:
    """Score verified-label predictions while leaving missing labels strictly unscored."""
    if not predictions:
        raise BoundedLearningError("predictions cannot be empty")
    val_preds = [BoundedLearningPrediction.model_validate(p) for p in predictions]
    if len({p.prediction_id for p in val_preds}) != len(val_preds):
        raise BoundedLearningError("duplicate prediction_id in predictions")

    scored = [p for p in val_preds if p.label_present]
    unscored_n = len(val_preds) - len(scored)
    correct_n = sum(1 for p in scored if p.predicted_correct is True)
    incorrect_n = len(scored) - correct_n

    with localcontext(_CTX):
        acc = (Decimal(correct_n) / Decimal(len(scored))) if scored else None

    return BoundedLearningScoreReport(
        total_predictions=len(val_preds),
        scored_count=len(scored),
        unscored_count=unscored_n,
        correct_count=correct_n,
        incorrect_count=incorrect_n,
        scored_accuracy=acc,
        unscored_counted_as_successful=False,
    )
