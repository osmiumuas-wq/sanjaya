"""Disclosure coverage calendar and missingness classification (Chapter 31.2 / F61).

Implements capability 61 (ADR-070):
- Derives an expected-disclosure calendar from verified applicable legal rules (each
  carrying its ``primary_legal_source`` and ``effective_from`` date) and each issuer's
  observed reporting pattern.
- Classifies every missing observation into the exact six-state taxonomy:
  ``not_yet_due``, ``source_outage``, ``unavailable_under_licence``,
  ``extraction_failure``, ``ceased_reporting``, or ``unresolved``.
- Keeps every missing report explicitly labelled as a data-quality observation
  (``data_quality_only=True``) until independent evidence supports a further inference.
- Distinguishes a whole-sector vendor outage, a legitimately changed reporting frequency,
  and an unexplained issuer omission cleanly.
- Reports exact coverage fractions by entity, period, and field, while explicitly marking
  pending items as right-censored with stated censoring assumptions.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, timedelta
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

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
ReportingFrequency = Literal["quarterly", "semi_annual", "annual"]
MissingnessStatus = Literal[
    "not_yet_due",
    "source_outage",
    "unavailable_under_licence",
    "extraction_failure",
    "ceased_reporting",
    "unresolved",
]
ObservationStatus = Literal["present"] | MissingnessStatus
SourceIncidentKind = Literal["outage", "unavailable_under_licence"]

ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class DisclosureCoverageError(ValueError):
    """Invalid disclosure rule, calendar specification, or duplicate observation key."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class DisclosureRule(_Record):
    """Verified legal disclosure obligation with primary source and effective date."""

    rule_id: Ref
    disclosure_type: Ref
    frequency: ReportingFrequency
    due_days_after_period_end: Annotated[StrictInt, Field(ge=1, le=365)]
    primary_legal_source: Ref
    effective_from: date
    effective_until: date | None = None
    required_fields: tuple[Ref, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_rule(self) -> Self:
        if self.effective_until is not None and self.effective_until < self.effective_from:
            raise ValueError("effective_until cannot precede effective_from")
        if len(set(self.required_fields)) != len(self.required_fields):
            raise ValueError("required_fields must be unique")
        return self


class IssuerReportingPattern(_Record):
    """Observed reporting pattern, legitimate frequency changes, or cessation evidence."""

    entity_id: Ref
    sector: Ref
    active_frequency: ReportingFrequency
    frequency_changed_on: date | None = None
    frequency_change_evidence: Ref | None = None
    ceased_reporting_on: date | None = None
    ceased_reporting_reason: Ref | None = None

    @model_validator(mode="after")
    def _validate_pattern(self) -> Self:
        if (self.frequency_changed_on is None) != (self.frequency_change_evidence is None):
            raise ValueError(
                "frequency_changed_on and frequency_change_evidence must be provided together"
            )
        if (self.ceased_reporting_on is None) != (self.ceased_reporting_reason is None):
            raise ValueError(
                "ceased_reporting_on and ceased_reporting_reason must be provided together"
            )
        return self


class PeriodSpec(_Record):
    """Reporting period candidate evaluated against applicable rules and issuer patterns."""

    period_key: Ref
    period_end: date
    cadence: ReportingFrequency


class ExpectedDisclosure(_Record):
    """One expected filing slot on the disclosure calendar with legal provenance."""

    entity_id: Ref
    sector: Ref
    source_id: Ref
    disclosure_type: Ref
    period_key: Ref
    period_end: date
    due_on: date
    cadence: ReportingFrequency
    rule_id: Ref
    primary_legal_source: Ref
    rule_effective_from: date
    required_fields: tuple[Ref, ...] = Field(min_length=1)


class ObservedDisclosure(_Record):
    """Observed filing arrival and extracted fields (or explicit extraction failure)."""

    entity_id: Ref
    source_id: Ref
    disclosure_type: Ref
    period_key: Ref
    observed_at: Clock
    extracted_fields: tuple[Ref, ...] = ()
    extraction_error: Ref | None = None

    @model_validator(mode="after")
    def _unique_fields(self) -> Self:
        if len(set(self.extracted_fields)) != len(self.extracted_fields):
            raise ValueError("extracted_fields must be unique")
        return self


class SourceStatusEvent(_Record):
    """Verified source outage or licence unavailability window."""

    source_id: Ref
    sector_scope: Ref | None = None
    kind: SourceIncidentKind
    started_at: Clock
    ended_at: Clock | None = None
    evidence_ref: Ref

    @model_validator(mode="after")
    def _validate_window(self) -> Self:
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("ended_at cannot precede started_at")
        return self


@dataclass(frozen=True)
class FieldCoverageClassification:
    """Single entity-period-field observation status with provenance and censoring metadata."""

    entity_id: str
    sector: str
    period_key: str
    disclosure_type: str
    field_name: str
    due_on: date
    primary_legal_source: str
    rule_effective_from: date
    status: ObservationStatus
    data_quality_only: bool
    is_right_censored: bool
    censoring_assumption: str | None
    detail: str


@dataclass(frozen=True)
class DisclosureCoverageReport:
    """Coverage by entity, period, and field plus missingness and censoring summaries."""

    as_of: date
    censoring_assumption: str
    classifications: tuple[FieldCoverageClassification, ...]
    entity_coverage: dict[str, Decimal | None]
    period_coverage: dict[str, Decimal | None]
    field_coverage: dict[str, Decimal | None]
    status_counts: dict[str, int]
    right_censored_count: int
    sector_outages_detected: tuple[str, ...]


def build_expected_calendar(
    rules: Sequence[DisclosureRule],
    issuers: Sequence[IssuerReportingPattern],
    periods: Sequence[PeriodSpec],
    *,
    source_id: str,
) -> tuple[ExpectedDisclosure, ...]:
    """Build an expected-disclosure calendar from verified rules and issuer patterns."""
    if not rules or not issuers or not periods:
        raise DisclosureCoverageError("rules, issuers, and periods must all be non-empty")
    validated_rules = [DisclosureRule.model_validate(r) for r in rules]
    validated_issuers = [IssuerReportingPattern.model_validate(i) for i in issuers]
    validated_periods = [PeriodSpec.model_validate(p) for p in periods]

    if len({r.rule_id for r in validated_rules}) != len(validated_rules):
        raise DisclosureCoverageError("duplicate rule_id")
    if len({i.entity_id for i in validated_issuers}) != len(validated_issuers):
        raise DisclosureCoverageError("duplicate entity_id")
    if len({(p.period_key, p.cadence) for p in validated_periods}) != len(validated_periods):
        raise DisclosureCoverageError("duplicate (period_key, cadence)")

    calendar: list[ExpectedDisclosure] = []
    for issuer in validated_issuers:
        for period in validated_periods:
            for rule in validated_rules:
                if rule.frequency != period.cadence:
                    continue
                if period.period_end < rule.effective_from:
                    continue
                if rule.effective_until is not None and period.period_end > rule.effective_until:
                    continue
                # If the issuer legitimately switched away from this cadence before period_end,
                # do not emit an active expectation unless it matches active_frequency; we
                # still allow callers to pass legacy expected slots explicitly if auditing
                # transitions, or emit a slot that will be classified as ceased_reporting.
                calendar.append(
                    ExpectedDisclosure(
                        entity_id=issuer.entity_id,
                        sector=issuer.sector,
                        source_id=source_id,
                        disclosure_type=rule.disclosure_type,
                        period_key=period.period_key,
                        period_end=period.period_end,
                        due_on=period.period_end + timedelta(days=rule.due_days_after_period_end),
                        cadence=period.cadence,
                        rule_id=rule.rule_id,
                        primary_legal_source=rule.primary_legal_source,
                        rule_effective_from=rule.effective_from,
                        required_fields=rule.required_fields,
                    )
                )
    return tuple(calendar)


def _active_source_incident(
    incidents: Sequence[SourceStatusEvent],
    *,
    source_id: str,
    sector: str,
    as_of: date,
) -> SourceStatusEvent | None:
    for inc in incidents:
        if inc.source_id != source_id:
            continue
        if inc.sector_scope is not None and inc.sector_scope != sector:
            continue
        start_d = inc.started_at.date()
        end_d = inc.ended_at.date() if inc.ended_at is not None else None
        if start_d <= as_of and (end_d is None or as_of <= end_d):
            return inc
    return None


def _coverage_ratio(items: Sequence[FieldCoverageClassification]) -> Decimal | None:
    eligible = [c for c in items if c.status not in {"not_yet_due", "ceased_reporting"}]
    if not eligible:
        return None
    present = sum(1 for c in eligible if c.status == "present")
    with localcontext(_CTX):
        return Decimal(present) / Decimal(len(eligible))


def evaluate_disclosure_coverage(
    expected: Sequence[ExpectedDisclosure],
    observed: Sequence[ObservedDisclosure],
    *,
    issuers: Sequence[IssuerReportingPattern],
    source_incidents: Sequence[SourceStatusEvent] = (),
    as_of: date,
    censoring_assumption: str = (
        "Administrative right-censoring at as_of for disclosures not yet due; "
        "missing past-due disclosures remain data-quality observations unless "
        "independently verified."
    ),
) -> DisclosureCoverageReport:
    """Classify disclosure presence and missingness and compute entity/period/field coverage."""
    if not expected:
        raise DisclosureCoverageError("expected calendar cannot be empty")
    if not censoring_assumption.strip():
        raise DisclosureCoverageError("censoring_assumption must be explicitly stated")

    val_expected = [ExpectedDisclosure.model_validate(e) for e in expected]
    val_observed = [ObservedDisclosure.model_validate(o) for o in observed]
    val_issuers = {i.entity_id: IssuerReportingPattern.model_validate(i) for i in issuers}
    val_incidents = [SourceStatusEvent.model_validate(s) for s in source_incidents]

    exp_keys = [(e.entity_id, e.disclosure_type, e.period_key) for e in val_expected]
    if len(set(exp_keys)) != len(exp_keys):
        raise DisclosureCoverageError("duplicate (entity_id, disclosure_type, period_key)")

    obs_map: dict[tuple[str, str, str], ObservedDisclosure] = {}
    for o in val_observed:
        key = (o.entity_id, o.disclosure_type, o.period_key)
        if key in obs_map:
            raise DisclosureCoverageError(f"duplicate observed disclosure key {key!r}")
        obs_map[key] = o

    classifications: list[FieldCoverageClassification] = []
    sector_outages: set[str] = set()

    for slot in val_expected:
        issuer = val_issuers.get(slot.entity_id)
        obs = obs_map.get((slot.entity_id, slot.disclosure_type, slot.period_key))
        # Respect point-in-time cutoff: observations received after as_of are not yet visible.
        visible_obs = obs if (obs is not None and obs.observed_at.date() <= as_of) else None

        for field_name in slot.required_fields:
            if visible_obs is not None and field_name in visible_obs.extracted_fields:
                classifications.append(
                    FieldCoverageClassification(
                        entity_id=slot.entity_id,
                        sector=slot.sector,
                        period_key=slot.period_key,
                        disclosure_type=slot.disclosure_type,
                        field_name=field_name,
                        due_on=slot.due_on,
                        primary_legal_source=slot.primary_legal_source,
                        rule_effective_from=slot.rule_effective_from,
                        status="present",
                        data_quality_only=False,
                        is_right_censored=False,
                        censoring_assumption=None,
                        detail="observed and extracted",
                    )
                )
                continue

            status: MissingnessStatus
            detail: str
            is_censored = False

            # 1. Legitimate cessation or verified reporting-frequency transition.
            if (
                issuer is not None
                and issuer.ceased_reporting_on is not None
                and slot.period_end >= issuer.ceased_reporting_on
            ):
                status = "ceased_reporting"
                detail = (
                    f"ceased reporting on {issuer.ceased_reporting_on}: "
                    f"{issuer.ceased_reporting_reason}"
                )
            elif (
                issuer is not None
                and issuer.frequency_changed_on is not None
                and slot.period_end >= issuer.frequency_changed_on
                and slot.cadence != issuer.active_frequency
            ):
                status = "ceased_reporting"
                detail = (
                    f"reporting frequency legitimately changed to {issuer.active_frequency} "
                    f"on {issuer.frequency_changed_on} ({issuer.frequency_change_evidence})"
                )
            # 2. Not yet due -> explicitly right-censored.
            elif as_of < slot.due_on:
                status = "not_yet_due"
                is_censored = True
                detail = f"due on {slot.due_on} (as_of={as_of})"
            # 3. Extraction failure on an observed filing.
            elif visible_obs is not None and visible_obs.extraction_error is not None:
                status = "extraction_failure"
                detail = f"extraction error: {visible_obs.extraction_error}"
            # 4. Active verified source outage or licence unavailability.
            elif (
                incident := _active_source_incident(
                    val_incidents,
                    source_id=slot.source_id,
                    sector=slot.sector,
                    as_of=as_of,
                )
            ) is not None:
                if incident.kind == "outage":
                    status = "source_outage"
                    sector_outages.add(slot.sector)
                else:
                    status = "unavailable_under_licence"
                detail = f"{incident.kind} ({incident.evidence_ref})"
            # 5. Otherwise unresolved data-quality observation (never jumps to adverse inference).
            else:
                status = "unresolved"
                detail = (
                    "past due with no verified outage, licence block, extraction error, or "
                    "cessation; data-quality observation pending further evidence"
                )

            classifications.append(
                FieldCoverageClassification(
                    entity_id=slot.entity_id,
                    sector=slot.sector,
                    period_key=slot.period_key,
                    disclosure_type=slot.disclosure_type,
                    field_name=field_name,
                    due_on=slot.due_on,
                    primary_legal_source=slot.primary_legal_source,
                    rule_effective_from=slot.rule_effective_from,
                    status=status,
                    data_quality_only=True,
                    is_right_censored=is_censored,
                    censoring_assumption=censoring_assumption if is_censored else None,
                    detail=detail,
                )
            )

    by_entity: dict[str, list[FieldCoverageClassification]] = {}
    by_period: dict[str, list[FieldCoverageClassification]] = {}
    by_field: dict[str, list[FieldCoverageClassification]] = {}
    status_counts: dict[str, int] = {}
    right_censored_count = 0

    for item in classifications:
        by_entity.setdefault(item.entity_id, []).append(item)
        by_period.setdefault(item.period_key, []).append(item)
        by_field.setdefault(item.field_name, []).append(item)
        status_counts[item.status] = status_counts.get(item.status, 0) + 1
        if item.is_right_censored:
            right_censored_count += 1

    return DisclosureCoverageReport(
        as_of=as_of,
        censoring_assumption=censoring_assumption,
        classifications=tuple(classifications),
        entity_coverage={k: _coverage_ratio(v) for k, v in sorted(by_entity.items())},
        period_coverage={k: _coverage_ratio(v) for k, v in sorted(by_period.items())},
        field_coverage={k: _coverage_ratio(v) for k, v in sorted(by_field.items())},
        status_counts=status_counts,
        right_censored_count=right_censored_count,
        sector_outages_detected=tuple(sorted(sector_outages)),
    )
