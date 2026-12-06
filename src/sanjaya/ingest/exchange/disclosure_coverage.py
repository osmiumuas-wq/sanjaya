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
- Respects point-in-time ``as_of`` cutoffs strictly (never leaking future delistings,
  future frequency changes, or post-due-window source incidents backward in time).
- Reports exact coverage fractions by entity, period, and field, while explicitly marking
  pending items as right-censored with stated censoring assumptions.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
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

_ALL_STATUSES: frozenset[str] = frozenset(
    {
        "present",
        "not_yet_due",
        "source_outage",
        "unavailable_under_licence",
        "extraction_failure",
        "ceased_reporting",
        "unresolved",
    }
)
ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class DisclosureCoverageError(ValueError):
    """Invalid disclosure rule, calendar specification, or duplicate observation key."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_date_only(value: date, name: str) -> None:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise DisclosureCoverageError(f"{name} must be a calendar date, not datetime")


def _check_coverage_map(
    raw: Mapping[str, Decimal | None], name: str
) -> Mapping[str, Decimal | None]:
    copied: dict[str, Decimal | None] = dict(raw)
    for k, v in copied.items():
        if v is not None and (
            not isinstance(v, Decimal) or not v.is_finite() or v < ZERO or v > ONE
        ):
            raise DisclosureCoverageError(
                f"{name}[{k!r}] must be None or a finite Decimal in [0, 1]"
            )
    return MappingProxyType(copied)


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
    previous_frequency: ReportingFrequency | None = None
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
        if self.previous_frequency is not None and self.frequency_changed_on is None:
            raise ValueError("previous_frequency requires frequency_changed_on")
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

    @model_validator(mode="after")
    def _validate_slot(self) -> Self:
        if self.due_on <= self.period_end:
            raise ValueError("due_on must strictly follow period_end")
        if self.period_end < self.rule_effective_from:
            raise ValueError("period_end cannot precede rule_effective_from")
        if len(set(self.required_fields)) != len(self.required_fields):
            raise ValueError("required_fields must be unique")
        return self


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

    def __post_init__(self) -> None:
        if self.status not in _ALL_STATUSES:
            raise DisclosureCoverageError(f"invalid status: {self.status!r}")
        expected_dq = self.status != "present"
        if self.data_quality_only is not expected_dq:
            raise DisclosureCoverageError(
                f"status={self.status!r} requires data_quality_only={expected_dq}"
            )
        expected_censored = self.status == "not_yet_due"
        if self.is_right_censored is not expected_censored:
            raise DisclosureCoverageError(
                f"status={self.status!r} requires is_right_censored={expected_censored}"
            )
        has_assumption = self.censoring_assumption is not None and bool(
            self.censoring_assumption.strip()
        )
        if self.is_right_censored is not has_assumption:
            raise DisclosureCoverageError(
                "censoring_assumption must be set iff is_right_censored is True"
            )


@dataclass(frozen=True)
class DisclosureCoverageReport:
    """Coverage by entity, period, and field plus missingness and censoring summaries."""

    as_of: date
    censoring_assumption: str
    classifications: tuple[FieldCoverageClassification, ...]
    entity_coverage: Mapping[str, Decimal | None]
    period_coverage: Mapping[str, Decimal | None]
    field_coverage: Mapping[str, Decimal | None]
    status_counts: Mapping[ObservationStatus, int]
    right_censored_count: int
    sector_outages_detected: tuple[str, ...]

    def __post_init__(self) -> None:
        _check_date_only(self.as_of, "as_of")
        if not self.censoring_assumption.strip():
            raise DisclosureCoverageError("censoring_assumption cannot be empty")
        object.__setattr__(
            self, "entity_coverage", _check_coverage_map(self.entity_coverage, "entity_coverage")
        )
        object.__setattr__(
            self, "period_coverage", _check_coverage_map(self.period_coverage, "period_coverage")
        )
        object.__setattr__(
            self, "field_coverage", _check_coverage_map(self.field_coverage, "field_coverage")
        )
        counts: dict[ObservationStatus, int] = dict(self.status_counts)
        for k, v in counts.items():
            if k not in _ALL_STATUSES:
                raise DisclosureCoverageError(f"invalid status_counts key: {k!r}")
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise DisclosureCoverageError(f"invalid count for status {k!r}")
        object.__setattr__(self, "status_counts", MappingProxyType(counts))
        actual_censored = sum(1 for c in self.classifications if c.is_right_censored)
        if (
            isinstance(self.right_censored_count, bool)
            or self.right_censored_count != actual_censored
        ):
            raise DisclosureCoverageError("right_censored_count does not match classifications")


def build_expected_calendar(
    rules: Sequence[DisclosureRule],
    issuers: Sequence[IssuerReportingPattern],
    periods: Sequence[PeriodSpec],
    *,
    source_id: str,
    include_superseded_cadences: bool = False,
) -> tuple[ExpectedDisclosure, ...]:
    """Build an expected-disclosure calendar from verified rules and issuer patterns.

    Filters periods by each issuer's applicable reporting cadence (``active_frequency`` and
    optional ``previous_frequency`` prior to ``frequency_changed_on``) unless
    ``include_superseded_cadences=True`` is explicitly requested to audit cadence migrations.
    """
    clean_source = source_id.strip()
    if not clean_source or _CONTROL_RE.search(clean_source):
        raise DisclosureCoverageError("source_id must be a non-empty printable string")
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
    seen_slots: set[tuple[str, str, str]] = set()
    for issuer in validated_issuers:
        for period in validated_periods:
            if not include_superseded_cadences:
                if (
                    issuer.frequency_changed_on is not None
                    and period.period_end < issuer.frequency_changed_on
                ):
                    expected_cadence = issuer.previous_frequency or issuer.active_frequency
                else:
                    expected_cadence = issuer.active_frequency
                if period.cadence != expected_cadence:
                    continue

            for rule in validated_rules:
                if rule.frequency != period.cadence:
                    continue
                if period.period_end < rule.effective_from:
                    continue
                if rule.effective_until is not None and period.period_end > rule.effective_until:
                    continue
                slot_key = (issuer.entity_id, rule.disclosure_type, period.period_key)
                if slot_key in seen_slots:
                    raise DisclosureCoverageError(
                        f"overlapping disclosure rules emit duplicate slot {slot_key!r}"
                    )
                seen_slots.add(slot_key)
                calendar.append(
                    ExpectedDisclosure(
                        entity_id=issuer.entity_id,
                        sector=issuer.sector,
                        source_id=clean_source,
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


def _matching_source_incident(
    incidents: Sequence[SourceStatusEvent],
    *,
    source_id: str,
    sector: str,
    period_end: date,
    due_on: date,
    as_of: date,
) -> SourceStatusEvent | None:
    """Match verified incidents overlapping the slot's expected window [period_end, due_on].

    Never leaks incidents that started after ``as_of`` and never retroactively blames an old
    pre-incident omission (``due_on < started_at``) on a later outage. Deterministically
    prioritises ``unavailable_under_licence`` over ``outage`` when both overlap.
    """
    matched: list[SourceStatusEvent] = []
    for inc in incidents:
        if inc.source_id != source_id:
            continue
        if inc.sector_scope is not None and inc.sector_scope != sector:
            continue
        start_d = inc.started_at.date()
        end_d = inc.ended_at.date() if inc.ended_at is not None else None
        if start_d > as_of:
            continue
        if start_d <= due_on and (end_d is None or end_d >= period_end):
            matched.append(inc)
    if not matched:
        return None
    for inc in matched:
        if inc.kind == "unavailable_under_licence":
            return inc
    return matched[0]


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
    _check_date_only(as_of, "as_of")
    if not expected:
        raise DisclosureCoverageError("expected calendar cannot be empty")
    if not censoring_assumption.strip():
        raise DisclosureCoverageError("censoring_assumption must be explicitly stated")

    val_expected = [ExpectedDisclosure.model_validate(e) for e in expected]
    val_observed = [ObservedDisclosure.model_validate(o) for o in observed]
    val_incidents = [SourceStatusEvent.model_validate(s) for s in source_incidents]

    val_issuers: dict[str, IssuerReportingPattern] = {}
    for raw_issuer in issuers:
        iss = IssuerReportingPattern.model_validate(raw_issuer)
        if iss.entity_id in val_issuers:
            raise DisclosureCoverageError(f"duplicate entity_id in issuers: {iss.entity_id!r}")
        val_issuers[iss.entity_id] = iss

    exp_keys = [(e.entity_id, e.source_id, e.disclosure_type, e.period_key) for e in val_expected]
    if len(set(exp_keys)) != len(exp_keys):
        raise DisclosureCoverageError(
            "duplicate (entity_id, source_id, disclosure_type, period_key)"
        )

    obs_map: dict[tuple[str, str, str, str], ObservedDisclosure] = {}
    for o in val_observed:
        key = (o.entity_id, o.source_id, o.disclosure_type, o.period_key)
        if key in obs_map:
            raise DisclosureCoverageError(f"duplicate observed disclosure key {key!r}")
        obs_map[key] = o

    classifications: list[FieldCoverageClassification] = []
    sector_outages: set[str] = set()

    for slot in val_expected:
        issuer = val_issuers.get(slot.entity_id)
        if issuer is None:
            raise DisclosureCoverageError(
                f"expected slot entity_id {slot.entity_id!r} missing from issuers"
            )
        if issuer.sector != slot.sector:
            raise DisclosureCoverageError(
                f"sector mismatch for {slot.entity_id!r}: slot={slot.sector!r} vs "
                f"issuer={issuer.sector!r}"
            )

        obs = obs_map.get((slot.entity_id, slot.source_id, slot.disclosure_type, slot.period_key))
        # Strict point-in-time cutoff: observations received after as_of are not yet visible.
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

            # 1. Legitimate cessation or verified reporting-frequency transition KNOWN as of as_of.
            if (
                issuer.ceased_reporting_on is not None
                and issuer.ceased_reporting_on <= as_of
                and slot.period_end >= issuer.ceased_reporting_on
            ):
                status = "ceased_reporting"
                detail = (
                    f"ceased reporting on {issuer.ceased_reporting_on}: "
                    f"{issuer.ceased_reporting_reason}"
                )
            elif (
                issuer.frequency_changed_on is not None
                and issuer.frequency_changed_on <= as_of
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
            # 4. Active/due-window verified source outage or licence unavailability (ONLY when
            #    the filing was not already retrieved from the source).
            elif (
                visible_obs is None
                and (
                    incident := _matching_source_incident(
                        val_incidents,
                        source_id=slot.source_id,
                        sector=slot.sector,
                        period_end=slot.period_end,
                        due_on=slot.due_on,
                        as_of=as_of,
                    )
                )
                is not None
            ):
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
    status_counts: dict[ObservationStatus, int] = {}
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
