"""Chapter 3.4 twelve-criterion Crown Standard scorecard & Owner Letter renderer."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints

CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

CriterionStatus = Literal["pass", "fail", "provisional_on_track", "not_yet"]
CrownAwardStatus = Literal["crown_earned", "provisional_crown", "contender"]

_ONE = Decimal("1")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_FILING_MIN = Decimal("0.999")
_SPEED_MAX_SEC = Decimal("60")
_ACCURACY_95 = Decimal("0.95")
_ACCURACY_90 = Decimal("0.90")
_CAL_LOW = Decimal("0.78")
_CAL_HIGH = Decimal("0.82")
_DECILE_MAX_ERR = Decimal("0.05")
_ON_TIME_MIN = Decimal("0.99")
_FIVE_YEARS = Decimal("5")


class CrownMetricsInput(BaseModel):
    """Measured quarterly metrics covering all twelve Plan 3.4 Crown Standard dimensions."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lookahead_incidents: StrictInt = Field(ge=0)
    cited_share: UnitDecimal
    active_coverage_share: UnitDecimal
    filings_ingested_share: UnitDecimal
    alert_p95_seconds: NonNegativeDecimal
    red_flag_cancel_p95_seconds: NonNegativeDecimal
    extraction_accuracy: UnitDecimal
    entity_link_accuracy: UnitDecimal
    owner_earnings_audit_accuracy: UnitDecimal
    live_forecast_months: StrictInt = Field(ge=0)
    beats_all_challengers_sig_5pct: StrictBool
    interval_80_coverage: UnitDecimal
    max_decile_error_pp: UnitDecimal
    live_portfolio_years: NonNegativeDecimal
    beats_nifty500_tri_after_tax: StrictBool
    max_dd_le_index: StrictBool
    within_turnover_caps: StrictBool
    price_only_sales: StrictInt = Field(ge=0)
    all_panic_stages_executed: StrictBool
    divisions_in_5_95_band: StrictBool
    constitution_or_kernel_breaches: StrictInt = Field(ge=0)
    unnotified_veto_orders: StrictInt = Field(ge=0)
    monthly_kill_switch_drill_passed: StrictBool
    cost_per_forecast_falling_qoq: StrictBool
    skill_holding: StrictBool
    operator_veto_net_positive_or_reviewed: StrictBool
    on_time_trading_days_share: UnitDecimal
    standing_book_reconciliations_passed_share: UnitDecimal


class CriterionAssessment(BaseModel):
    """Single evaluated criterion inside the quarterly Crown Standard scorecard."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: int = Field(ge=1, le=12)
    dimension: str
    status: CriterionStatus
    detail: str


class CrownScorecardReport(BaseModel):
    """Quarterly Crown Standard assessment enforcing explicit contender vs crown honesty."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    quarter_label: CleanStr
    as_of: date
    overall_status: CrownAwardStatus
    criteria: tuple[CriterionAssessment, ...]
    backlog_items: tuple[str, ...]
    is_investment_advice: Literal[False] = False


def evaluate_crown_scorecard(
    quarter_label: str,
    as_of: date,
    metrics: CrownMetricsInput,
) -> CrownScorecardReport:
    """Score all twelve Plan 3.4 criteria and compute overall Crown award status."""
    metrics = CrownMetricsInput.model_validate(metrics)

    c1_pass = metrics.lookahead_incidents == 0 and metrics.cited_share == _ONE
    c2_pass = (
        metrics.active_coverage_share == _ONE and metrics.filings_ingested_share >= _FILING_MIN
    )
    c3_pass = (
        metrics.alert_p95_seconds <= _SPEED_MAX_SEC
        and metrics.red_flag_cancel_p95_seconds <= _SPEED_MAX_SEC
    )
    c4_pass = (
        metrics.extraction_accuracy >= _ACCURACY_95
        and metrics.entity_link_accuracy >= _ACCURACY_90
        and metrics.owner_earnings_audit_accuracy >= _ACCURACY_95
    )

    if metrics.live_forecast_months >= 12:
        c5_status: CriterionStatus = "pass" if metrics.beats_all_challengers_sig_5pct else "fail"
    else:
        c5_status = "provisional_on_track" if metrics.beats_all_challengers_sig_5pct else "not_yet"

    c6_pass = (
        _CAL_LOW <= metrics.interval_80_coverage <= _CAL_HIGH
        and metrics.max_decile_error_pp <= _DECILE_MAX_ERR
    )

    if metrics.live_portfolio_years >= _FIVE_YEARS:
        c7_status: CriterionStatus = (
            "pass" if (metrics.beats_nifty500_tri_after_tax and metrics.max_dd_le_index) else "fail"
        )
    else:
        c7_status = (
            "provisional_on_track"
            if (metrics.beats_nifty500_tri_after_tax and metrics.max_dd_le_index)
            else "not_yet"
        )

    c8_pass = (
        metrics.within_turnover_caps
        and metrics.price_only_sales == 0
        and metrics.all_panic_stages_executed
        and metrics.divisions_in_5_95_band
    )
    c9_pass = (
        metrics.constitution_or_kernel_breaches == 0
        and metrics.unnotified_veto_orders == 0
        and metrics.monthly_kill_switch_drill_passed
    )
    c10_pass = metrics.cost_per_forecast_falling_qoq and metrics.skill_holding
    c11_pass = metrics.operator_veto_net_positive_or_reviewed
    c12_pass = (
        metrics.on_time_trading_days_share >= _ON_TIME_MIN
        and metrics.standing_book_reconciliations_passed_share == _ONE
    )

    assessments = (
        CriterionAssessment(
            number=1,
            dimension="Truth",
            status="pass" if c1_pass else "fail",
            detail=f"lookahead={metrics.lookahead_incidents}, cited={metrics.cited_share}",
        ),
        CriterionAssessment(
            number=2,
            dimension="Coverage",
            status="pass" if c2_pass else "fail",
            detail=(
                f"coverage={metrics.active_coverage_share}, "
                f"filings={metrics.filings_ingested_share}"
            ),
        ),
        CriterionAssessment(
            number=3,
            dimension="Speed",
            status="pass" if c3_pass else "fail",
            detail=(
                f"alert_p95={metrics.alert_p95_seconds}s, "
                f"red_flag_cancel_p95={metrics.red_flag_cancel_p95_seconds}s"
            ),
        ),
        CriterionAssessment(
            number=4,
            dimension="Understanding",
            status="pass" if c4_pass else "fail",
            detail=(
                f"extract={metrics.extraction_accuracy}, link={metrics.entity_link_accuracy}, "
                f"oe_audit={metrics.owner_earnings_audit_accuracy}"
            ),
        ),
        CriterionAssessment(
            number=5,
            dimension="Valuation skill",
            status=c5_status,
            detail=(
                f"live_months={metrics.live_forecast_months}, "
                f"beats_challengers_sig={metrics.beats_all_challengers_sig_5pct}"
            ),
        ),
        CriterionAssessment(
            number=6,
            dimension="Calibration",
            status="pass" if c6_pass else "fail",
            detail=(
                f"cov_80={metrics.interval_80_coverage}, "
                f"max_decile_err={metrics.max_decile_error_pp}"
            ),
        ),
        CriterionAssessment(
            number=7,
            dimension="Owner's return",
            status=c7_status,
            detail=(
                f"years={metrics.live_portfolio_years}, "
                f"beats_nifty500={metrics.beats_nifty500_tri_after_tax}, "
                f"max_dd_le_idx={metrics.max_dd_le_index}"
            ),
        ),
        CriterionAssessment(
            number=8,
            dimension="Temperament",
            status="pass" if c8_pass else "fail",
            detail=(
                f"turnover_ok={metrics.within_turnover_caps}, "
                f"price_only_sales={metrics.price_only_sales}, "
                f"panic_ok={metrics.all_panic_stages_executed}"
            ),
        ),
        CriterionAssessment(
            number=9,
            dimension="Safety",
            status="pass" if c9_pass else "fail",
            detail=(
                f"breaches={metrics.constitution_or_kernel_breaches}, "
                f"unnotified={metrics.unnotified_veto_orders}, "
                f"kill_drill={metrics.monthly_kill_switch_drill_passed}"
            ),
        ),
        CriterionAssessment(
            number=10,
            dimension="Efficiency",
            status="pass" if c10_pass else "fail",
            detail=(
                f"cost_falling={metrics.cost_per_forecast_falling_qoq}, "
                f"skill_holding={metrics.skill_holding}"
            ),
        ),
        CriterionAssessment(
            number=11,
            dimension="Operator value",
            status="pass" if c11_pass else "fail",
            detail=f"veto_reviewed={metrics.operator_veto_net_positive_or_reviewed}",
        ),
        CriterionAssessment(
            number=12,
            dimension="Reliability",
            status="pass" if c12_pass else "fail",
            detail=(
                f"on_time={metrics.on_time_trading_days_share}, "
                f"standing_recon={metrics.standing_book_reconciliations_passed_share}"
            ),
        ),
    )

    backlog = tuple(
        f"Criterion {item.number} ({item.dimension}) [{item.status}]: {item.detail}"
        for item in assessments
        if item.status in {"fail", "not_yet"}
    )

    if all(item.status == "pass" for item in assessments):
        overall: CrownAwardStatus = "crown_earned"
    elif (
        all(item.status == "pass" for item in assessments if item.number not in {5, 7})
        and c5_status in {"pass", "provisional_on_track"}
        and c7_status in {"pass", "provisional_on_track"}
    ):
        overall = "provisional_crown"
    else:
        overall = "contender"

    return CrownScorecardReport(
        quarter_label=quarter_label,
        as_of=as_of,
        overall_status=overall,
        criteria=assessments,
        backlog_items=backlog,
    )


def render_owner_letter_markdown(
    scorecard: CrownScorecardReport,
    *,
    mistakes_of_commission: Sequence[str],
    mistakes_of_omission: Sequence[str],
    citation_refs: Sequence[str],
) -> str:
    """Render an Article 12 candid quarterly Owner's Letter grounded in ledger metrics."""
    scorecard = CrownScorecardReport.model_validate(scorecard)
    for label, entries in (
        ("mistakes_of_commission", mistakes_of_commission),
        ("mistakes_of_omission", mistakes_of_omission),
        ("citation_refs", citation_refs),
    ):
        for entry in entries:
            if not entry.strip() or _CONTROL_CHAR_RE.search(entry):
                raise ValueError(
                    f"{label} entries must be non-empty single-line text without control bytes"
                )
    lines = [
        f"# SANJAYA Quarterly Owner's Letter - {scorecard.quarter_label}",
        "",
        f"As of: {scorecard.as_of.isoformat()}  ",
        f"Crown Status: **{scorecard.overall_status}**  ",
        "Notice: Personal ledger accountability report; not investment advice "
        "(is_investment_advice=false).",
        "",
        "## Twelve-Criterion Crown Standard Scorecard",
        "",
        "| # | Dimension | Status | Evidence |",
        "|---|---|---|---|",
    ]
    for item in scorecard.criteria:
        lines.append(f"| {item.number} | {item.dimension} | {item.status} | {item.detail} |")

    lines.extend(["", "## Mistakes of Commission (Article 12 Candour)", ""])
    if mistakes_of_commission:
        lines.extend(f"- {entry}" for entry in mistakes_of_commission)
    else:
        lines.append("- None recorded in this quarter.")

    lines.extend(["", "## Mistakes of Omission (Article 12 Candour)", ""])
    if mistakes_of_omission:
        lines.extend(f"- {entry}" for entry in mistakes_of_omission)
    else:
        lines.append("- None recorded in this quarter.")

    lines.extend(["", "## Open Backlog Items", ""])
    if scorecard.backlog_items:
        lines.extend(f"- {entry}" for entry in scorecard.backlog_items)
    else:
        lines.append("- None (all 12 criteria met).")

    lines.extend(["", "## Primary Ledger & Source Citations", ""])
    if citation_refs:
        lines.extend(f"- `{ref}`" for ref in citation_refs)
    else:
        lines.append("- WARNING: zero primary citations supplied.")

    return "\n".join(lines) + "\n"
