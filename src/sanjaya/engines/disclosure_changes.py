"""Semantic disclosure changes between comparable filing versions (Chapter 31.2 / F60).

Implements capability 60 (ADR-070):
- Aligns reporting periods, currencies, units, and reporting scope (consolidated vs
  standalone) before comparing numeric facts across filing versions.
- Detects structured semantic differences across all seven mandated categories:
  accounting scope, segment definitions, audit qualifications, related-party categories,
  contingent liabilities, units, and omitted or restated metrics.
- Links every difference to its old and new fact IDs and page numbers with an explicit
  matching rationale.
- Preserves identical facts when a table moves to another page (no false value alert).
- Blocks growth calculations whenever reporting scope changes (consolidated <->
  standalone) or period/currency alignment fails.
- Evaluates predicted differences against annotated revisions, reporting false alerts per
  document, missed material changes, and reviewer time.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

ReportingScope = Literal["consolidated", "standalone"]
PeriodKind = Literal["quarter", "half_year", "nine_months", "annual"]
UnitScale = Literal["units", "thousands", "lakhs", "crores"]
AuditOpinion = Literal["unmodified", "qualified", "adverse", "disclaimer", "unaudited"]
ComparisonKind = Literal["revision", "period_over_period"]
ChangeKind = Literal[
    "accounting_scope_changed",
    "period_kind_mismatch",
    "currency_mismatch",
    "segment_definition_changed",
    "audit_qualification_changed",
    "related_party_category_changed",
    "contingent_liability_changed",
    "unit_scale_changed",
    "metric_omitted",
    "metric_value_changed",
]
Severity = Literal["critical", "high", "medium", "info"]

_VALID_COMPARISON_KINDS: frozenset[str] = frozenset({"revision", "period_over_period"})
SCALE_MULTIPLIERS: Mapping[UnitScale, Decimal] = MappingProxyType(
    {
        "units": Decimal("1"),
        "thousands": Decimal("1000"),
        "lakhs": Decimal("100000"),
        "crores": Decimal("10000000"),
    }
)
ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class DisclosureComparisonError(ValueError):
    """Incompatible entities or invalid disclosure snapshot/annotation payload."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_non_bool_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise DisclosureComparisonError(f"{name} must be an integer >= {minimum}")


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DisclosureComparisonError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise DisclosureComparisonError(f"{name} cannot be negative")


class FactAnchor(_Record):
    """Structured non-metric disclosure item anchored to a fact ID and page number."""

    key: Ref
    fact_id: Ref
    page_number: Annotated[StrictInt, Field(ge=1, le=50_000)]
    summary: Ref


class DisclosedMetric(_Record):
    """Numeric disclosure fact with explicit unit scale, currency, fact ID, and page."""

    metric_key: Ref
    fact_id: Ref
    page_number: Annotated[StrictInt, Field(ge=1, le=50_000)]
    value: FiniteDecimal
    unit_scale: UnitScale
    currency: Ref = "INR"

    @property
    def normalised_value(self) -> Decimal:
        with localcontext(_CTX):
            return self.value * SCALE_MULTIPLIERS[self.unit_scale]


class SegmentDefinition(_Record):
    """Reported operating-segment scope anchored to a fact ID and page number."""

    segment_key: Ref
    fact_id: Ref
    page_number: Annotated[StrictInt, Field(ge=1, le=50_000)]
    included_activities: tuple[Ref, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_activities(self) -> Self:
        if len(set(self.included_activities)) != len(self.included_activities):
            raise ValueError("included_activities must not contain duplicates")
        return self


class FilingDisclosureSnapshot(_Record):
    """Comparable structured view of one filing version for semantic differencing."""

    filing_id: Ref
    entity_id: Ref
    period_start: date
    period_end: date
    period_kind: PeriodKind
    reporting_scope: ReportingScope
    currency: Ref = "INR"
    default_unit_scale: UnitScale = "crores"
    scope_fact_id: Ref
    scope_page_number: Annotated[StrictInt, Field(ge=1, le=50_000)]
    audit_opinion: AuditOpinion
    audit_fact_id: Ref
    audit_page_number: Annotated[StrictInt, Field(ge=1, le=50_000)]
    audit_qualification_clauses: tuple[FactAnchor, ...] = ()
    metrics: tuple[DisclosedMetric, ...] = ()
    segments: tuple[SegmentDefinition, ...] = ()
    related_party_categories: tuple[FactAnchor, ...] = ()
    contingent_liabilities: tuple[DisclosedMetric, ...] = ()

    @model_validator(mode="after")
    def _validate_snapshot(self) -> Self:
        if self.period_end < self.period_start:
            raise ValueError("period_end cannot precede period_start")
        _require_unique([m.metric_key for m in self.metrics], "metric_key")
        _require_unique([s.segment_key for s in self.segments], "segment_key")
        _require_unique([c.key for c in self.audit_qualification_clauses], "audit clause key")
        _require_unique(
            [r.key for r in self.related_party_categories], "related-party category key"
        )
        _require_unique(
            [c.metric_key for c in self.contingent_liabilities], "contingent liability key"
        )
        return self


def _require_unique(keys: Sequence[str], label: str) -> None:
    if len(set(keys)) != len(keys):
        raise ValueError(f"duplicate {label} in filing snapshot")


@dataclass(frozen=True)
class DisclosureDifference:
    """One structured semantic difference linking old and new facts/pages and rationale."""

    change_kind: ChangeKind
    item_key: str
    severity: Severity
    old_fact_id: str | None
    old_page: int | None
    new_fact_id: str | None
    new_page: int | None
    rationale: str
    blocks_growth_calculation: bool = False

    def __post_init__(self) -> None:
        if not self.item_key.strip() or not self.rationale.strip():
            raise DisclosureComparisonError("item_key and rationale cannot be empty")
        if (self.old_fact_id is None) != (self.old_page is None):
            raise DisclosureComparisonError("old_fact_id and old_page must be paired")
        if (self.new_fact_id is None) != (self.new_page is None):
            raise DisclosureComparisonError("new_fact_id and new_page must be paired")
        if self.old_fact_id is None and self.new_fact_id is None:
            raise DisclosureComparisonError("difference must link at least one old or new anchor")
        if self.old_page is not None:
            _check_non_bool_int(self.old_page, "old_page", minimum=1)
        if self.new_page is not None:
            _check_non_bool_int(self.new_page, "new_page", minimum=1)
        if not isinstance(self.blocks_growth_calculation, bool):
            raise DisclosureComparisonError("blocks_growth_calculation must be bool")


@dataclass(frozen=True)
class RelocatedUnchangedFact:
    """Fact whose table moved to a different page while preserving its normalised value."""

    item_key: str
    old_fact_id: str
    old_page: int
    new_fact_id: str
    new_page: int
    normalised_value: Decimal

    def __post_init__(self) -> None:
        if (
            not self.item_key.strip()
            or not self.old_fact_id.strip()
            or not self.new_fact_id.strip()
        ):
            raise DisclosureComparisonError("relocated fact identifiers cannot be empty")
        _check_non_bool_int(self.old_page, "old_page", minimum=1)
        _check_non_bool_int(self.new_page, "new_page", minimum=1)
        if self.old_page == self.new_page:
            raise DisclosureComparisonError("relocated fact must move to a different page")
        _check_finite(self.normalised_value, "normalised_value")


@dataclass(frozen=True)
class DisclosureDiffReport:
    """Complete semantic diff between two comparable filing versions."""

    entity_id: str
    old_filing_id: str
    new_filing_id: str
    comparison_kind: ComparisonKind
    growth_calculation_permitted: bool
    growth_block_reasons: tuple[str, ...]
    differences: tuple[DisclosureDifference, ...]
    relocated_unchanged_facts: tuple[RelocatedUnchangedFact, ...]
    metric_growth_rates: Mapping[str, Decimal | None]

    def __post_init__(self) -> None:
        if self.comparison_kind not in _VALID_COMPARISON_KINDS:
            raise DisclosureComparisonError(f"invalid comparison_kind: {self.comparison_kind!r}")
        frozen_rates: dict[str, Decimal | None] = dict(self.metric_growth_rates)
        for key, val in frozen_rates.items():
            if val is not None:
                _check_finite(val, f"metric_growth_rates[{key!r}]")
        object.__setattr__(self, "metric_growth_rates", MappingProxyType(frozen_rates))

        has_blocking_diff = any(d.blocks_growth_calculation for d in self.differences)
        if self.growth_calculation_permitted and (self.growth_block_reasons or has_blocking_diff):
            raise DisclosureComparisonError(
                "growth_calculation_permitted cannot be True when blocking reasons or diffs exist"
            )
        if not self.growth_calculation_permitted and frozen_rates:
            raise DisclosureComparisonError(
                "metric_growth_rates must be empty when growth_calculation_permitted is False"
            )


class AnnotatedMaterialChange(_Record):
    """Gold-annotated material change expected in one document pair."""

    document_id: Ref
    change_kind: ChangeKind
    item_key: Ref


class DocumentDiffEvaluationInput(_Record):
    """One evaluated document pair with its reviewer time in seconds."""

    document_id: Ref
    predicted_keys: tuple[tuple[ChangeKind, Ref], ...]
    gold_changes: tuple[AnnotatedMaterialChange, ...]
    reviewer_seconds: NonNegativeDecimal

    @model_validator(mode="after")
    def _validate_doc_alignment(self) -> Self:
        gold_pairs: set[tuple[str, str]] = set()
        for g in self.gold_changes:
            if g.document_id != self.document_id:
                raise ValueError(
                    f"gold change document_id {g.document_id!r} != {self.document_id!r}"
                )
            pair = (g.change_kind, g.item_key)
            if pair in gold_pairs:
                raise ValueError(f"duplicate gold annotation {pair!r} in {self.document_id!r}")
            gold_pairs.add(pair)
        return self


@dataclass(frozen=True)
class DisclosureEvalSummary:
    """Aggregate benchmark metrics across annotated filing revisions."""

    document_count: int
    matched_material_changes: int
    missed_material_changes: int
    false_alert_count: int
    false_alerts_per_document: Decimal
    total_reviewer_seconds: Decimal
    mean_reviewer_seconds_per_document: Decimal

    def __post_init__(self) -> None:
        _check_non_bool_int(self.document_count, "document_count", minimum=1)
        _check_non_bool_int(self.matched_material_changes, "matched_material_changes", minimum=0)
        _check_non_bool_int(self.missed_material_changes, "missed_material_changes", minimum=0)
        _check_non_bool_int(self.false_alert_count, "false_alert_count", minimum=0)
        _check_finite(
            self.false_alerts_per_document, "false_alerts_per_document", non_negative=True
        )
        _check_finite(self.total_reviewer_seconds, "total_reviewer_seconds", non_negative=True)
        _check_finite(
            self.mean_reviewer_seconds_per_document,
            "mean_reviewer_seconds_per_document",
            non_negative=True,
        )


def compare_filing_versions(
    old_filing: FilingDisclosureSnapshot,
    new_filing: FilingDisclosureSnapshot,
    *,
    comparison_kind: ComparisonKind = "revision",
    value_tolerance: Decimal = ZERO,
) -> DisclosureDiffReport:
    """Compare two filing versions after aligning scope, period kind, currency, and units."""
    if comparison_kind not in _VALID_COMPARISON_KINDS:
        raise DisclosureComparisonError(f"invalid comparison_kind: {comparison_kind!r}")
    old_filing = FilingDisclosureSnapshot.model_validate(old_filing)
    new_filing = FilingDisclosureSnapshot.model_validate(new_filing)
    _check_finite(value_tolerance, "value_tolerance", non_negative=True)
    if old_filing.entity_id != new_filing.entity_id:
        raise DisclosureComparisonError(
            f"cannot compare different entities: {old_filing.entity_id!r} vs "
            f"{new_filing.entity_id!r}"
        )

    diffs: list[DisclosureDifference] = []
    relocated: list[RelocatedUnchangedFact] = []
    growth_block_reasons: list[str] = []

    # 1. Reporting scope alignment (consolidated <-> standalone blocks growth calculation).
    if old_filing.reporting_scope != new_filing.reporting_scope:
        reason = (
            f"reporting scope changed from {old_filing.reporting_scope} to "
            f"{new_filing.reporting_scope}; direct growth comparison is invalid"
        )
        growth_block_reasons.append("reporting_scope_changed")
        diffs.append(
            DisclosureDifference(
                change_kind="accounting_scope_changed",
                item_key="reporting_scope",
                severity="critical",
                old_fact_id=old_filing.scope_fact_id,
                old_page=old_filing.scope_page_number,
                new_fact_id=new_filing.scope_fact_id,
                new_page=new_filing.scope_page_number,
                rationale=reason,
                blocks_growth_calculation=True,
            )
        )

    # 2. Period kind, period order, and currency alignment.
    if old_filing.period_kind != new_filing.period_kind:
        growth_block_reasons.append("period_kind_mismatch")
        diffs.append(
            DisclosureDifference(
                change_kind="period_kind_mismatch",
                item_key="period_kind",
                severity="critical",
                old_fact_id=old_filing.scope_fact_id,
                old_page=old_filing.scope_page_number,
                new_fact_id=new_filing.scope_fact_id,
                new_page=new_filing.scope_page_number,
                rationale=(
                    f"period kind mismatch: {old_filing.period_kind} vs {new_filing.period_kind}"
                ),
                blocks_growth_calculation=True,
            )
        )
    if comparison_kind == "revision" and (
        old_filing.period_start != new_filing.period_start
        or old_filing.period_end != new_filing.period_end
    ):
        growth_block_reasons.append("revision_period_mismatch")
        diffs.append(
            DisclosureDifference(
                change_kind="period_kind_mismatch",
                item_key="period_dates",
                severity="critical",
                old_fact_id=old_filing.scope_fact_id,
                old_page=old_filing.scope_page_number,
                new_fact_id=new_filing.scope_fact_id,
                new_page=new_filing.scope_page_number,
                rationale=(
                    f"revision dates do not align: "
                    f"{old_filing.period_start}..{old_filing.period_end} vs "
                    f"{new_filing.period_start}..{new_filing.period_end}"
                ),
                blocks_growth_calculation=True,
            )
        )
    if comparison_kind == "period_over_period" and new_filing.period_end <= old_filing.period_end:
        growth_block_reasons.append("period_order_not_increasing")
        diffs.append(
            DisclosureDifference(
                change_kind="period_kind_mismatch",
                item_key="period_order",
                severity="critical",
                old_fact_id=old_filing.scope_fact_id,
                old_page=old_filing.scope_page_number,
                new_fact_id=new_filing.scope_fact_id,
                new_page=new_filing.scope_page_number,
                rationale=(
                    f"period_over_period requires new period_end ({new_filing.period_end}) > "
                    f"old period_end ({old_filing.period_end})"
                ),
                blocks_growth_calculation=True,
            )
        )
    if old_filing.currency != new_filing.currency:
        growth_block_reasons.append("currency_mismatch")
        diffs.append(
            DisclosureDifference(
                change_kind="currency_mismatch",
                item_key="currency",
                severity="critical",
                old_fact_id=old_filing.scope_fact_id,
                old_page=old_filing.scope_page_number,
                new_fact_id=new_filing.scope_fact_id,
                new_page=new_filing.scope_page_number,
                rationale=f"currency changed from {old_filing.currency} to {new_filing.currency}",
                blocks_growth_calculation=True,
            )
        )

    # 3. Default unit scale change.
    if old_filing.default_unit_scale != new_filing.default_unit_scale:
        diffs.append(
            DisclosureDifference(
                change_kind="unit_scale_changed",
                item_key="default_unit_scale",
                severity="medium",
                old_fact_id=old_filing.scope_fact_id,
                old_page=old_filing.scope_page_number,
                new_fact_id=new_filing.scope_fact_id,
                new_page=new_filing.scope_page_number,
                rationale=(
                    f"filing default unit scale changed from {old_filing.default_unit_scale} "
                    f"to {new_filing.default_unit_scale}"
                ),
            )
        )

    # 4. Audit opinion and qualification clauses.
    if old_filing.audit_opinion != new_filing.audit_opinion:
        diffs.append(
            DisclosureDifference(
                change_kind="audit_qualification_changed",
                item_key="audit_opinion",
                severity="critical",
                old_fact_id=old_filing.audit_fact_id,
                old_page=old_filing.audit_page_number,
                new_fact_id=new_filing.audit_fact_id,
                new_page=new_filing.audit_page_number,
                rationale=(
                    f"audit opinion changed from {old_filing.audit_opinion} to "
                    f"{new_filing.audit_opinion}"
                ),
            )
        )
    _diff_anchors(
        old_filing.audit_qualification_clauses,
        new_filing.audit_qualification_clauses,
        change_kind="audit_qualification_changed",
        severity="high",
        diffs=diffs,
    )

    # 5. Segment definitions.
    old_segs = {s.segment_key: s for s in old_filing.segments}
    new_segs = {s.segment_key: s for s in new_filing.segments}
    for key in sorted(set(old_segs) | set(new_segs)):
        o_seg = old_segs.get(key)
        n_seg = new_segs.get(key)
        if o_seg is not None and n_seg is None:
            diffs.append(
                DisclosureDifference(
                    change_kind="segment_definition_changed",
                    item_key=key,
                    severity="high",
                    old_fact_id=o_seg.fact_id,
                    old_page=o_seg.page_number,
                    new_fact_id=None,
                    new_page=None,
                    rationale=f"segment {key!r} removed in newer filing version",
                )
            )
        elif o_seg is None and n_seg is not None:
            diffs.append(
                DisclosureDifference(
                    change_kind="segment_definition_changed",
                    item_key=key,
                    severity="medium",
                    old_fact_id=None,
                    old_page=None,
                    new_fact_id=n_seg.fact_id,
                    new_page=n_seg.page_number,
                    rationale=f"segment {key!r} added in newer filing version",
                )
            )
        elif (
            o_seg is not None
            and n_seg is not None
            and set(o_seg.included_activities) != set(n_seg.included_activities)
        ):
            diffs.append(
                DisclosureDifference(
                    change_kind="segment_definition_changed",
                    item_key=key,
                    severity="high",
                    old_fact_id=o_seg.fact_id,
                    old_page=o_seg.page_number,
                    new_fact_id=n_seg.fact_id,
                    new_page=n_seg.page_number,
                    rationale=(
                        f"segment {key!r} composition changed from "
                        f"{sorted(o_seg.included_activities)} to "
                        f"{sorted(n_seg.included_activities)}"
                    ),
                )
            )

    # 6. Related-party categories.
    _diff_anchors(
        old_filing.related_party_categories,
        new_filing.related_party_categories,
        change_kind="related_party_category_changed",
        severity="high",
        diffs=diffs,
    )

    # 7 & 8. Contingent liabilities and core metrics (recording any per-metric currency block).
    filing_aligned = not growth_block_reasons
    _diff_metrics(
        old_filing.contingent_liabilities,
        new_filing.contingent_liabilities,
        value_change_kind="contingent_liability_changed",
        omitted_kind="contingent_liability_changed",
        value_tolerance=value_tolerance,
        comparable_values=filing_aligned,
        diffs=diffs,
        relocated=relocated,
        growth_block_reasons=growth_block_reasons,
    )
    _diff_metrics(
        old_filing.metrics,
        new_filing.metrics,
        value_change_kind="metric_value_changed",
        omitted_kind="metric_omitted",
        value_tolerance=value_tolerance,
        comparable_values=filing_aligned,
        diffs=diffs,
        relocated=relocated,
        growth_block_reasons=growth_block_reasons,
    )

    growth_permitted = not growth_block_reasons and not any(
        d.blocks_growth_calculation for d in diffs
    )
    growth_rates: dict[str, Decimal | None] = {}
    if growth_permitted:
        old_m = {m.metric_key: m for m in old_filing.metrics}
        new_m = {m.metric_key: m for m in new_filing.metrics}
        with localcontext(_CTX):
            for key in sorted(set(old_m) & set(new_m)):
                om, nm = old_m[key], new_m[key]
                ov = om.normalised_value
                nv = nm.normalised_value
                growth_rates[key] = None if ov == ZERO else (nv - ov) / abs(ov)

    return DisclosureDiffReport(
        entity_id=old_filing.entity_id,
        old_filing_id=old_filing.filing_id,
        new_filing_id=new_filing.filing_id,
        comparison_kind=comparison_kind,
        growth_calculation_permitted=growth_permitted,
        growth_block_reasons=tuple(growth_block_reasons),
        differences=tuple(diffs),
        relocated_unchanged_facts=tuple(relocated),
        metric_growth_rates=growth_rates,
    )


def _diff_anchors(
    old_items: Sequence[FactAnchor],
    new_items: Sequence[FactAnchor],
    *,
    change_kind: ChangeKind,
    severity: Severity,
    diffs: list[DisclosureDifference],
) -> None:
    old_map = {a.key: a for a in old_items}
    new_map = {a.key: a for a in new_items}
    for key in sorted(set(old_map) | set(new_map)):
        o = old_map.get(key)
        n = new_map.get(key)
        if o is not None and n is None:
            diffs.append(
                DisclosureDifference(
                    change_kind=change_kind,
                    item_key=key,
                    severity=severity,
                    old_fact_id=o.fact_id,
                    old_page=o.page_number,
                    new_fact_id=None,
                    new_page=None,
                    rationale=f"{key!r} present in prior version was omitted in new version",
                )
            )
        elif o is None and n is not None:
            diffs.append(
                DisclosureDifference(
                    change_kind=change_kind,
                    item_key=key,
                    severity=severity,
                    old_fact_id=None,
                    old_page=None,
                    new_fact_id=n.fact_id,
                    new_page=n.page_number,
                    rationale=f"new disclosure {key!r} added: {n.summary}",
                )
            )
        elif o is not None and n is not None and o.summary != n.summary:
            diffs.append(
                DisclosureDifference(
                    change_kind=change_kind,
                    item_key=key,
                    severity=severity,
                    old_fact_id=o.fact_id,
                    old_page=o.page_number,
                    new_fact_id=n.fact_id,
                    new_page=n.page_number,
                    rationale=f"{key!r} changed from {o.summary!r} to {n.summary!r}",
                )
            )


def _diff_metrics(
    old_metrics: Sequence[DisclosedMetric],
    new_metrics: Sequence[DisclosedMetric],
    *,
    value_change_kind: ChangeKind,
    omitted_kind: ChangeKind,
    value_tolerance: Decimal,
    comparable_values: bool,
    diffs: list[DisclosureDifference],
    relocated: list[RelocatedUnchangedFact],
    growth_block_reasons: list[str],
) -> None:
    old_map = {m.metric_key: m for m in old_metrics}
    new_map = {m.metric_key: m for m in new_metrics}
    for key in sorted(set(old_map) | set(new_map)):
        o = old_map.get(key)
        n = new_map.get(key)
        if o is not None and n is None:
            diffs.append(
                DisclosureDifference(
                    change_kind=omitted_kind,
                    item_key=key,
                    severity="high",
                    old_fact_id=o.fact_id,
                    old_page=o.page_number,
                    new_fact_id=None,
                    new_page=None,
                    rationale=f"metric {key!r} omitted in newer filing version",
                )
            )
        elif o is None and n is not None:
            if value_change_kind == "contingent_liability_changed":
                diffs.append(
                    DisclosureDifference(
                        change_kind=value_change_kind,
                        item_key=key,
                        severity="high",
                        old_fact_id=None,
                        old_page=None,
                        new_fact_id=n.fact_id,
                        new_page=n.page_number,
                        rationale=(
                            f"new contingent liability {key!r} disclosed "
                            f"({n.value} {n.unit_scale} {n.currency})"
                        ),
                    )
                )
        elif o is not None and n is not None:
            if o.currency != n.currency:
                growth_block_reasons.append(f"metric_currency_mismatch:{key}")
                diffs.append(
                    DisclosureDifference(
                        change_kind="currency_mismatch",
                        item_key=key,
                        severity="critical",
                        old_fact_id=o.fact_id,
                        old_page=o.page_number,
                        new_fact_id=n.fact_id,
                        new_page=n.page_number,
                        rationale=f"metric {key!r} currency changed {o.currency} -> {n.currency}",
                        blocks_growth_calculation=True,
                    )
                )
                continue
            if o.unit_scale != n.unit_scale:
                diffs.append(
                    DisclosureDifference(
                        change_kind="unit_scale_changed",
                        item_key=key,
                        severity="medium",
                        old_fact_id=o.fact_id,
                        old_page=o.page_number,
                        new_fact_id=n.fact_id,
                        new_page=n.page_number,
                        rationale=(
                            f"metric {key!r} unit scale changed from {o.unit_scale} to "
                            f"{n.unit_scale}"
                        ),
                    )
                )
            if not comparable_values:
                continue
            ov = o.normalised_value
            nv = n.normalised_value
            with localcontext(_CTX):
                exceeds_tol = abs(nv - ov) > value_tolerance
            if exceeds_tol:
                diffs.append(
                    DisclosureDifference(
                        change_kind=value_change_kind,
                        item_key=key,
                        severity="high",
                        old_fact_id=o.fact_id,
                        old_page=o.page_number,
                        new_fact_id=n.fact_id,
                        new_page=n.page_number,
                        rationale=(
                            f"normalised value for {key!r} changed from {ov} to {nv} ({o.currency})"
                        ),
                    )
                )
            elif o.page_number != n.page_number:
                relocated.append(
                    RelocatedUnchangedFact(
                        item_key=key,
                        old_fact_id=o.fact_id,
                        old_page=o.page_number,
                        new_fact_id=n.fact_id,
                        new_page=n.page_number,
                        normalised_value=nv,
                    )
                )


def evaluate_disclosure_diff_annotations(
    documents: Sequence[DocumentDiffEvaluationInput],
) -> DisclosureEvalSummary:
    """Evaluate semantic-diff predictions against annotated revisions."""
    if not documents:
        raise DisclosureComparisonError("documents cannot be empty")
    validated = [DocumentDiffEvaluationInput.model_validate(d) for d in documents]
    if len({d.document_id for d in validated}) != len(validated):
        raise DisclosureComparisonError("duplicate document_id in evaluation batch")

    matched = 0
    missed = 0
    false_alerts = 0
    total_time = ZERO

    with localcontext(_CTX):
        for doc in validated:
            pred_counts: Counter[tuple[ChangeKind, str]] = Counter(doc.predicted_keys)
            gold_set: set[tuple[ChangeKind, str]] = {
                (g.change_kind, g.item_key) for g in doc.gold_changes
            }
            doc_matched = sum(1 for key in gold_set if pred_counts[key] > 0)
            matched += doc_matched
            missed += len(gold_set) - doc_matched
            # Count every unaligned alert AND every duplicate emission beyond 1 as a false alert.
            false_alerts += sum(pred_counts.values()) - doc_matched
            total_time += doc.reviewer_seconds

        n_docs = Decimal(len(validated))
        return DisclosureEvalSummary(
            document_count=len(validated),
            matched_material_changes=matched,
            missed_material_changes=missed,
            false_alert_count=false_alerts,
            false_alerts_per_document=Decimal(false_alerts) / n_docs,
            total_reviewer_seconds=total_time,
            mean_reviewer_seconds_per_document=total_time / n_docs,
        )
