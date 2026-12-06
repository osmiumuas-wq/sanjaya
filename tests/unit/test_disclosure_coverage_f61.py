"""Unit tests for Chapter 31.2 disclosure coverage and missingness (F61)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from sanjaya.ingest.exchange.disclosure_coverage import (
    DisclosureCoverageError,
    DisclosureRule,
    IssuerReportingPattern,
    ObservedDisclosure,
    PeriodSpec,
    SourceStatusEvent,
    build_expected_calendar,
    evaluate_disclosure_coverage,
)


def _lodr_q_rule() -> DisclosureRule:
    return DisclosureRule(
        rule_id="SEBI-LODR-33-Q",
        disclosure_type="quarterly_results",
        frequency="quarterly",
        due_days_after_period_end=45,
        primary_legal_source="SEBI (LODR) Regulations, 2015, Reg 33(3)(a)",
        effective_from=date(2015, 12, 1),
        required_fields=("revenue", "pat"),
    )


def test_sector_outage_frequency_change_and_issuer_omission_are_separated() -> None:
    """Separates whole-sector outage, legitimate frequency change, and unexplained omission."""
    rule = _lodr_q_rule()
    issuers = (
        IssuerReportingPattern(
            entity_id="IT-1",
            sector="IT",
            active_frequency="quarterly",
        ),
        IssuerReportingPattern(
            entity_id="IT-2",
            sector="IT",
            active_frequency="quarterly",
        ),
        IssuerReportingPattern(
            entity_id="SME-1",
            sector="Manufacturing",
            active_frequency="semi_annual",
            frequency_changed_on=date(2025, 4, 1),
            frequency_change_evidence="BSE SME migration circular 2025-03-28",
        ),
        IssuerReportingPattern(
            entity_id="IND-1",
            sector="Manufacturing",
            active_frequency="quarterly",
        ),
    )
    periods = (
        PeriodSpec(period_key="Q1FY26", period_end=date(2025, 6, 30), cadence="quarterly"),
        PeriodSpec(period_key="Q2FY26", period_end=date(2025, 9, 30), cadence="quarterly"),
    )
    # Default calendar omits superseded quarterly slots for semi-annual SME-1.
    default_cal = build_expected_calendar([rule], issuers, periods, source_id="exchange-feed")
    assert all(slot.entity_id != "SME-1" for slot in default_cal)

    # Explicit cadence-transition audit retains legacy slots and marks SME-1 ceased_reporting.
    calendar = build_expected_calendar(
        [rule],
        issuers,
        periods,
        source_id="exchange-feed",
        include_superseded_cadences=True,
    )

    # Whole IT sector affected by vendor outage on evaluation date 2025-09-15;
    # Q2FY26 ends 2025-09-30 -> due 2025-11-14 -> not_yet_due (explicitly right-censored).
    # IND-1 has no Q1FY26 filing and no outage -> unresolved (data_quality_only=True).
    incidents = (
        SourceStatusEvent(
            source_id="exchange-feed",
            sector_scope="IT",
            kind="outage",
            started_at=datetime(2025, 8, 10, 0, 0, tzinfo=UTC),
            ended_at=datetime(2025, 9, 20, 0, 0, tzinfo=UTC),
            evidence_ref="incident-ticket-409",
        ),
    )

    report = evaluate_disclosure_coverage(
        calendar,
        observed=(),
        issuers=issuers,
        source_incidents=incidents,
        as_of=date(2025, 9, 15),
    )

    q1_by_entity = {c.entity_id: c for c in report.classifications if c.period_key == "Q1FY26"}
    assert q1_by_entity["IT-1"].status == "source_outage"
    assert q1_by_entity["IT-2"].status == "source_outage"
    assert report.sector_outages_detected == ("IT",)

    assert q1_by_entity["SME-1"].status == "ceased_reporting"
    assert "legitimately changed" in q1_by_entity["SME-1"].detail

    assert q1_by_entity["IND-1"].status == "unresolved"
    assert q1_by_entity["IND-1"].data_quality_only is True
    assert q1_by_entity["IND-1"].primary_legal_source == rule.primary_legal_source
    assert q1_by_entity["IND-1"].rule_effective_from == rule.effective_from

    # Q2FY26 items for active quarterly issuers are not_yet_due and explicitly right-censored.
    q2_ind = [
        c for c in report.classifications if c.period_key == "Q2FY26" and c.entity_id == "IND-1"
    ]
    assert all(c.status == "not_yet_due" and c.is_right_censored for c in q2_ind)
    assert all(c.censoring_assumption == report.censoring_assumption for c in q2_ind)
    assert report.right_censored_count == 6  # 3 quarterly issuers * 2 fields


def test_coverage_by_entity_period_field_licence_and_extraction_failure() -> None:
    """Computes entity/period/field coverage and distinguishes licence vs extraction failures."""
    rule = _lodr_q_rule()
    issuers = (
        IssuerReportingPattern(entity_id="A", sector="Auto", active_frequency="quarterly"),
        IssuerReportingPattern(entity_id="B", sector="Auto", active_frequency="quarterly"),
        IssuerReportingPattern(entity_id="C", sector="Pharma", active_frequency="quarterly"),
    )
    periods = (PeriodSpec(period_key="Q1FY26", period_end=date(2025, 6, 30), cadence="quarterly"),)
    calendar = build_expected_calendar([rule], issuers, periods, source_id="feed-1")

    observed = (
        # A has full extraction.
        ObservedDisclosure(
            entity_id="A",
            source_id="feed-1",
            disclosure_type="quarterly_results",
            period_key="Q1FY26",
            observed_at=datetime(2025, 8, 1, 10, 0, tzinfo=UTC),
            extracted_fields=("revenue", "pat"),
        ),
        # B arrived but failed PAT extraction.
        ObservedDisclosure(
            entity_id="B",
            source_id="feed-1",
            disclosure_type="quarterly_results",
            period_key="Q1FY26",
            observed_at=datetime(2025, 8, 2, 10, 0, tzinfo=UTC),
            extracted_fields=("revenue",),
            extraction_error="OCR table cell corrupted on page 4",
        ),
    )
    incidents = (
        SourceStatusEvent(
            source_id="feed-1",
            sector_scope="Pharma",
            kind="unavailable_under_licence",
            started_at=datetime(2025, 1, 1, 0, 0, tzinfo=UTC),
            evidence_ref="vendor-entitlement-tier-check",
        ),
    )

    report = evaluate_disclosure_coverage(
        calendar,
        observed,
        issuers=issuers,
        source_incidents=incidents,
        as_of=date(2025, 9, 1),
    )

    by_key = {(c.entity_id, c.field_name): c for c in report.classifications}
    assert by_key[("A", "revenue")].status == "present"
    assert by_key[("B", "revenue")].status == "present"
    assert by_key[("B", "pat")].status == "extraction_failure"
    assert by_key[("C", "revenue")].status == "unavailable_under_licence"

    assert report.entity_coverage["A"] == Decimal("1")
    assert report.entity_coverage["B"] == Decimal("0.5")
    assert report.entity_coverage["C"] == Decimal("0")
    assert report.period_coverage["Q1FY26"] == Decimal("0.5")
    # revenue present for 2/3, pat present for 1/3
    assert report.field_coverage["revenue"] == Decimal("2") / Decimal("3")
    assert report.field_coverage["pat"] == Decimal("1") / Decimal("3")

    with pytest.raises(DisclosureCoverageError, match="censoring_assumption"):
        evaluate_disclosure_coverage(
            calendar,
            observed,
            issuers=issuers,
            as_of=date(2025, 9, 1),
            censoring_assumption="   ",
        )

    # Report coverage maps are immutable, and datetime-as-date on as_of is refused.
    with pytest.raises(TypeError):
        report.entity_coverage["A"] = Decimal("0")  # type: ignore[index]
    with pytest.raises(DisclosureCoverageError, match="calendar date"):
        evaluate_disclosure_coverage(
            calendar,
            observed,
            issuers=issuers,
            as_of=datetime(2025, 9, 1, 0, 0, tzinfo=UTC),
        )

    # Future cessation must NOT leak backward into an earlier point-in-time as_of view.
    future_delist = (
        IssuerReportingPattern(
            entity_id="DEL-1",
            sector="Auto",
            active_frequency="quarterly",
            ceased_reporting_on=date(2025, 9, 1),
            ceased_reporting_reason="Voluntary delisting effective 2025-09-01",
        ),
    )
    fut_periods = (
        PeriodSpec(period_key="Q2FY26", period_end=date(2025, 9, 30), cadence="quarterly"),
    )
    fut_cal = build_expected_calendar([rule], future_delist, fut_periods, source_id="feed-1")
    pit_rep = evaluate_disclosure_coverage(
        fut_cal,
        observed=(),
        issuers=future_delist,
        as_of=date(2025, 8, 1),
    )
    assert all(c.status == "not_yet_due" and c.is_right_censored for c in pit_rep.classifications)

    # A brand-new outage started AFTER a slot's due_on cannot retroactively excuse an old omission.
    late_outage = (
        SourceStatusEvent(
            source_id="feed-1",
            sector_scope="Auto",
            kind="outage",
            started_at=datetime(2025, 9, 10, 0, 0, tzinfo=UTC),
            evidence_ref="late-outage-999",
        ),
    )
    old_omission_rep = evaluate_disclosure_coverage(
        calendar[:1],
        observed=(),
        issuers=issuers,
        source_incidents=late_outage,
        as_of=date(2025, 9, 15),
    )
    assert all(c.status == "unresolved" for c in old_omission_rep.classifications)
