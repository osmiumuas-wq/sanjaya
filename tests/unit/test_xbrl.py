"""Offline XBRL results parser tests for Nifty 500 Chapter 30.4 requirements (T1.2)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.eod import IST
from sanjaya.ingest.exchange.filings import FilingMetadata
from sanjaya.ingest.exchange.xbrl import (
    DEFAULT_IND_AS_BUNDLE,
    ParsedXbrlReport,
    PdfAssertion,
    TaxonomyBundle,
    XbrlError,
    accept_xbrl_results,
    check_income_consistency,
    compute_bundle_sha256,
    parse_xbrl_results,
    reconcile_xbrl_and_pdf_assertions,
)
from sanjaya.secmaster import (
    LifecycleEvent,
    NamePeriod,
    Security,
    SecurityMaster,
    SymbolPeriod,
)
from sanjaya.time_machine import TimeMachine

ISIN = "INE002A01018"

_SAMPLE_XBRL = b"""<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl
  xmlns:xbrli="http://www.xbrl.org/2003/instance"
  xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xmlns:link="http://www.xbrl.org/2003/linkbase"
  xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
  xmlns:nse="http://www.nseindia.com/xbrl/indas/2025">
  <link:schemaRef href="ind-as-2025.xsd"/>
  <xbrli:context id="ctx_q2">
    <xbrli:entity>
      <xbrli:identifier scheme="http://www.nseindia.com">SYNTH</xbrli:identifier>
    </xbrli:entity>
    <xbrli:period>
      <xbrli:startDate>2026-07-01</xbrli:startDate>
      <xbrli:endDate>2026-09-30</xbrli:endDate>
    </xbrli:period>
  </xbrli:context>
  <xbrli:context id="ctx_q2_seg">
    <xbrli:entity>
      <xbrli:identifier scheme="http://www.nseindia.com">SYNTH</xbrli:identifier>
      <xbrli:segment>
        <xbrldi:explicitMember dimension="nse:SegmentAxis">
          nse:ChemicalsMember
        </xbrldi:explicitMember>
        <xbrldi:typedMember dimension="nse:PlantAxis"><nse:Code>P01</nse:Code></xbrldi:typedMember>
      </xbrli:segment>
    </xbrli:entity>
    <xbrli:period>
      <xbrli:startDate>2026-07-01</xbrli:startDate>
      <xbrli:endDate>2026-09-30</xbrli:endDate>
    </xbrli:period>
  </xbrli:context>
  <xbrli:context id="ctx_ytd">
    <xbrli:entity>
      <xbrli:identifier scheme="http://www.nseindia.com">SYNTH</xbrli:identifier>
    </xbrli:entity>
    <xbrli:period>
      <xbrli:startDate>2026-04-01</xbrli:startDate>
      <xbrli:endDate>2026-09-30</xbrli:endDate>
    </xbrli:period>
  </xbrli:context>
  <xbrli:unit id="inr"><xbrli:measure>iso4217:INR</xbrli:measure></xbrli:unit>
  <xbrli:unit id="inr_per_share">
    <xbrli:divide>
      <xbrli:unitNumerator><xbrli:measure>iso4217:INR</xbrli:measure></xbrli:unitNumerator>
      <xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator>
    </xbrli:divide>
  </xbrli:unit>
  <nse:NatureOfReportStandaloneConsolidated contextRef="ctx_q2">
    Consolidated
  </nse:NatureOfReportStandaloneConsolidated>
  <nse:WhetherResultsAreAuditedOrUnaudited contextRef="ctx_q2">
    UnauditEd
  </nse:WhetherResultsAreAuditedOrUnaudited>
  <nse:RevenueFromOperations
    id="f_rev" contextRef="ctx_q2" unitRef="inr" scale="5" decimals="-5" xml:lang="en"
  >100.4</nse:RevenueFromOperations>
  <nse:OtherIncome
    id="f_oth" contextRef="ctx_q2" unitRef="inr" scale="5" decimals="-5"
  >0</nse:OtherIncome>
  <nse:TotalIncome
    id="f_tot" contextRef="ctx_q2" unitRef="inr" scale="5" decimals="-5"
  >100.4</nse:TotalIncome>
  <nse:OtherIncome id="f_nil_seg" contextRef="ctx_q2_seg" unitRef="inr" xsi:nil="true"/>
  <nse:RevenueFromOperations
    id="f_ytd" contextRef="ctx_ytd" unitRef="inr" scale="5" decimals="-5"
  >195.0</nse:RevenueFromOperations>
  <nse:BasicEarningsPerShare
    id="f_eps" contextRef="ctx_q2" unitRef="inr_per_share" decimals="2"
  >4.25</nse:BasicEarningsPerShare>
</xbrli:xbrl>
"""


def _master() -> SecurityMaster:
    return SecurityMaster(
        [
            Security(
                isin=ISIN,
                names=(NamePeriod(name="Synthetic Holdings Ltd", valid_from=date(2020, 1, 1)),),
                symbols=(
                    SymbolPeriod(
                        symbol="SYNTH",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2024, 1, 1),
                        valid_to=date(2026, 12, 31),
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2024, 1, 1)),
                ),
            )
        ]
    )


def _filing_meta(filing_id: str = "xbrl-1", *, supersedes: str | None = None) -> FilingMetadata:
    diss = datetime(2026, 10, 24, 10, 0, tzinfo=IST)
    return FilingMetadata(
        filing_id=filing_id,
        exchange="NSE",
        isin=ISIN,
        category="financial_results",
        filing_format="xbrl",
        title="Q2 FY27 Results",
        disseminated_at=diss,
        observed_at=diss + timedelta(minutes=10),
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        supersedes_filing_id=supersedes,
        security_master_reference="synthetic-master-v1",
    )


def test_parse_xbrl_preserves_periods_dimensions_units_nil_vs_zero() -> None:
    report = parse_xbrl_results(_SAMPLE_XBRL)
    assert report.bundle_id == DEFAULT_IND_AS_BUNDLE.bundle_id
    assert report.basis == "consolidated"
    assert report.audit_status == "unaudited"
    assert report.units == {"inr": "INR", "inr_per_share": "INR/shares"}
    assert report.issues == ()
    assert report.quarantined_facts == ()

    by_id = {fact.source_locator: fact for fact in report.clean_facts}
    rev = by_id["f_rev"]
    assert rev.period_span == "quarter"
    assert rev.unit == "INR"
    assert rev.scale == 5
    assert rev.decimals == -5
    assert rev.numeric_value == Decimal("10040000")
    assert rev.language == "en"

    # Zero value is distinct from xsi:nil="true".
    zero_other = by_id["f_oth"]
    assert zero_other.is_nil is False
    assert zero_other.numeric_value == Decimal("0")
    assert zero_other.raw_text == "0"

    nil_seg = by_id["f_nil_seg"]
    assert nil_seg.is_nil is True
    assert nil_seg.numeric_value is None
    assert len(nil_seg.dimensions) == 2
    assert nil_seg.dimensions[0].kind == "explicit"
    assert nil_seg.dimensions[1].kind == "typed"

    assert by_id["f_ytd"].period_span == "half_year"
    assert by_id["f_eps"].unit == "INR/shares"
    assert by_id["f_eps"].numeric_value == Decimal("4.25")
    assert check_income_consistency(report) == ()


def test_taxonomy_pin_and_xml_security_refusals() -> None:
    with pytest.raises(XbrlError, match="schema_sha256"):
        TaxonomyBundle(
            bundle_id="bad",
            version="1",
            allowed_namespaces=("http://www.nseindia.com/xbrl/indas/2025",),
            concept_map={},
            schema_sha256="0" * 64,
        )

    xxe = b'<!DOCTYPE x [ <!ENTITY bomb "boom"> ]><xbrli:xbrl/>'
    with pytest.raises(XbrlError, match="DOCTYPE"):
        parse_xbrl_results(xxe)

    unpinned = _SAMPLE_XBRL.replace(
        b"http://www.nseindia.com/xbrl/indas/2025",
        b"http://example.com/rogue/taxonomy",
    )
    with pytest.raises(XbrlError, match="unpinned taxonomy"):
        parse_xbrl_results(unpinned, strict_taxonomy=True)

    pinned_only = compute_bundle_sha256("custom", "1.0", ("http://example.com/rogue/taxonomy",), {})
    custom_bundle = TaxonomyBundle(
        bundle_id="custom",
        version="1.0",
        allowed_namespaces=("http://example.com/rogue/taxonomy",),
        concept_map={},
        schema_sha256=pinned_only,
    )
    parsed_non_strict = parse_xbrl_results(unpinned, bundle=custom_bundle, strict_taxonomy=False)
    assert isinstance(parsed_non_strict, ParsedXbrlReport)


def test_conflicting_duplicates_and_nil_vs_zero_are_quarantined() -> None:
    # Identical duplicate fact deduplicates cleanly.
    identical = _SAMPLE_XBRL.replace(
        b"</xbrli:xbrl>",
        (
            b'<nse:OtherIncome contextRef="ctx_q2" unitRef="inr" scale="5" '
            b'decimals="-5">0</nse:OtherIncome>\n</xbrli:xbrl>'
        ),
    )
    deduped = parse_xbrl_results(identical)
    assert deduped.issues == ()
    assert deduped.quarantined_facts == ()

    # Same identity with conflicting 0 vs nil quarantines both occurrences.
    conflict = _SAMPLE_XBRL.replace(
        b"</xbrli:xbrl>",
        b'<nse:OtherIncome contextRef="ctx_q2" unitRef="inr" xsi:nil="true"/>\n</xbrli:xbrl>',
    )
    quarantined_report = parse_xbrl_results(conflict)
    assert len(quarantined_report.quarantined_facts) == 2
    assert len(quarantined_report.issues) == 1
    assert quarantined_report.issues[0].code == "conflicting-duplicate-fact"
    assert all(
        fact.context_id != "ctx_q2" or fact.concept != "other_income"
        for fact in quarantined_report.clean_facts
    )


def test_rounding_tolerance_allows_rounding_and_catches_real_mismatch() -> None:
    # TotalIncome=101e5 with decimals=-6 allows +-500,000 (+50k +50k rounding margin).
    orig_tot = (
        b'<nse:TotalIncome\n    id="f_tot" contextRef="ctx_q2" unitRef="inr" '
        b'scale="5" decimals="-5"\n  >100.4</nse:TotalIncome>'
    )
    rounded_ok = _SAMPLE_XBRL.replace(
        orig_tot,
        (
            b'<nse:TotalIncome id="f_tot" contextRef="ctx_q2" unitRef="inr" '
            b'scale="5" decimals="-6">101.0</nse:TotalIncome>'
        ),
    )
    assert check_income_consistency(parse_xbrl_results(rounded_ok)) == ()

    bad_sum = _SAMPLE_XBRL.replace(
        orig_tot,
        (
            b'<nse:TotalIncome id="f_tot" contextRef="ctx_q2" unitRef="inr" '
            b'scale="5" decimals="-5">150.0</nse:TotalIncome>'
        ),
    )
    issues = check_income_consistency(parse_xbrl_results(bad_sum))
    assert len(issues) == 1
    assert issues[0].code == "rounding-inconsistent-total"


def test_carraro_xbrl_pdf_discrepancy_quarantines_and_resolves(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    store = ObjectStore(root)
    master = _master()
    machine = TimeMachine()

    # Original XBRL wrongly claims Audited while PDF says Unaudited.
    xbrl_audited = _SAMPLE_XBRL.replace(b"UnauditEd", b"Audited")
    pdf_unaudited = PdfAssertion(
        filing_id="pdf-q2",
        concept="revenue_from_operations",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        basis="consolidated",
        audit_status="unaudited",
        numeric_value=Decimal("10000000"),  # Rounded to crores (decimals=-6 tol 500k) -> ok.
        decimals=-6,
        page=3,
    )
    meta1 = _filing_meta("xbrl-orig")
    commit1 = meta1.observed_at + timedelta(minutes=1)
    _, parsed1, snap1 = accept_xbrl_results(
        store,
        machine,
        xbrl_audited,
        meta1,
        master=master,
        committed_at=commit1,
        pdf_assertion=pdf_unaudited,
    )
    cross1 = reconcile_xbrl_and_pdf_assertions(meta1, parsed1, pdf_unaudited)
    assert any(issue.code == "audit-status-conflict" for issue in cross1)

    # Quarantined filing is hidden from public reads and visible in observed reads.
    pub_before = machine.as_of(commit1 + timedelta(minutes=1), mode="public")
    obs_before = machine.as_of(commit1 + timedelta(minutes=1), mode="observed")
    assert pub_before.facts == ()
    assert json.loads(str(obs_before.facts[0].value))["quarantined"] is True

    # Corrective XBRL sets Unaudited and supersedes original snapshot.
    meta2 = FilingMetadata(
        filing_id="xbrl-corr",
        exchange="NSE",
        isin=ISIN,
        category="financial_results",
        filing_format="xbrl",
        title="Q2 FY27 Corrected Results",
        disseminated_at=meta1.disseminated_at + timedelta(hours=1),
        observed_at=meta1.observed_at + timedelta(hours=1),
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        supersedes_filing_id="xbrl-orig",
        security_master_reference="synthetic-master-v1",
    )
    commit2 = meta2.observed_at + timedelta(minutes=1)
    _, parsed2, snap2 = accept_xbrl_results(
        store,
        machine,
        _SAMPLE_XBRL,
        meta2,
        master=master,
        committed_at=commit2,
        pdf_assertion=pdf_unaudited,
        revision_of_source_id=snap1.accepted[0].source_id,
    )
    assert reconcile_xbrl_and_pdf_assertions(meta2, parsed2, pdf_unaudited) == ()
    pub_after = machine.as_of(commit2 + timedelta(minutes=1), mode="public")
    assert len(pub_after.facts) == 1
    assert json.loads(str(pub_after.facts[0].value))["filing_id"] == "xbrl-corr"
    assert snap2.sequence == 2

    # Materially divergent numeric PDF assertion raises xbrl-pdf-numeric-mismatch.
    pdf_diff_num = PdfAssertion(
        filing_id="pdf-q2-bad",
        concept="revenue_from_operations",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        basis="consolidated",
        audit_status="unaudited",
        numeric_value=Decimal("25000000"),
        decimals=-5,
        page=4,
    )
    mismatch = reconcile_xbrl_and_pdf_assertions(meta2, parsed2, pdf_diff_num)
    assert len(mismatch) == 1
    assert mismatch[0].code == "xbrl-pdf-numeric-mismatch"
