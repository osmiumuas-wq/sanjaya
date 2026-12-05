"""Tests for T1.3 offline annual report segmentation, unit normalisation and diffs."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.annual_report import (
    AnnualReportError,
    DisclosedAmount,
    PageText,
    accept_annual_report,
    diff_risk_sections,
    parse_annual_report,
    score_gold_annotation,
)
from sanjaya.ingest.exchange.eod import IST
from sanjaya.ingest.exchange.filings import FilingMetadata
from sanjaya.secmaster import (
    LifecycleEvent,
    NamePeriod,
    Security,
    SecurityMaster,
    SymbolPeriod,
)
from sanjaya.time_machine import TimeMachine

ISIN = "INE002A01018"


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


def _sample_pages(*, unit_scale: str = "crores", adverse: bool = False) -> list[PageText]:
    opinion_line = (
        "In our adverse opinion the inventory records were unverified."
        if adverse
        else "The statements give a true and fair view."
    )
    amount_text = "500.0" if unit_scale == "lakhs" else "5.0"
    return [
        PageText(
            page=1,
            text="Management Discussion and Analysis\nCapacity expansion completed cleanly.",
            unit_scale=unit_scale,  # type: ignore[arg-type]
        ),
        PageText(
            page=2,
            text=(
                "Independent Auditor's Report\n"
                f"{opinion_line}\n"
                "Emphasis of Matter: tax demand pending adjudication.\n"
                "CARO (vii)(a): undisputed statutory dues deposited cleanly."
            ),
            unit_scale=unit_scale,  # type: ignore[arg-type]
        ),
        PageText(
            page=3,
            text=(
                "Related Party Transactions\n"
                f"- Loans to promoter entity: INR {amount_text}\n"
                "Contingent Liabilities\n"
            ),
            is_ocr_scan=True,
            unit_scale=unit_scale,  # type: ignore[arg-type]
        ),
        PageText(
            page=4,
            text=("Contingent Liabilities\n- Disputed GST demand: Rs. 2.5"),
            unit_scale="crores",
        ),
        PageText(
            page=5,
            text=(
                "Risks and Concerns\n"
                "- Raw material import concentration.\n"
                "- FX volatility on export book."
            ),
            unit_scale=unit_scale,  # type: ignore[arg-type]
        ),
    ]


def test_parse_annual_report_normalises_changed_units_and_caro() -> None:
    report_lakhs = parse_annual_report(
        "ar-fy25",
        _sample_pages(unit_scale="lakhs"),
        provenance="synthetic-annual-fy25",
        reuse_rights="synthetic-internal-test",
    )
    report_crores = parse_annual_report(
        "ar-fy26",
        _sample_pages(unit_scale="crores"),
        provenance="synthetic-annual-fy26",
        reuse_rights="synthetic-internal-test",
    )
    assert report_lakhs.ocr_pages == 1
    assert report_lakhs.audit_opinion == "unqualified"
    assert report_lakhs.emphasis_of_matter is True
    assert len(report_lakhs.caro_clauses) == 1

    rpt_fy25 = next(a for a in report_lakhs.disclosed_amounts if a.category == "related_party")
    rpt_fy26 = next(a for a in report_crores.disclosed_amounts if a.category == "related_party")
    assert rpt_fy25.raw_amount == Decimal("500.0")
    assert rpt_fy26.raw_amount == Decimal("5.0")
    # 500 lakhs == 5 crores == 5,00,00,000 INR despite changed unit scale across years.
    assert rpt_fy25.inr_amount == rpt_fy26.inr_amount == Decimal("50000000")


def test_yoy_risk_diff_and_gold_annotation_scorer() -> None:
    fy25 = parse_annual_report(
        "ar-fy25",
        _sample_pages(),
        provenance="p1",
        reuse_rights="r1",
    )
    pages26 = _sample_pages()
    pages26[-1] = PageText(
        page=5,
        text=(
            "Risks and Concerns\n"
            "- Raw material import concentration.\n"
            "- New carbon border tariff exposure."
        ),
    )
    fy26 = parse_annual_report("ar-fy26", pages26, provenance="p2", reuse_rights="r2")
    diff = diff_risk_sections(fy25, fy26)
    assert diff.added == ("New carbon border tariff exposure.",)
    assert diff.removed == ("FX volatility on export book.",)
    assert diff.unchanged == ("Raw material import concentration.",)

    gold = (
        DisclosedAmount(
            category="related_party",
            label="Loans to promoter entity",
            page=3,
            raw_amount=Decimal("5.0"),
            unit_scale="crores",
            inr_amount=Decimal("50000000"),
        ),
        DisclosedAmount(
            category="contingent_liability",
            label="Disputed GST demand",
            page=4,
            raw_amount=Decimal("2.5"),
            unit_scale="crores",
            inr_amount=Decimal("25000000"),
        ),
    )
    full = score_gold_annotation(fy26.disclosed_amounts, gold)
    assert full.numeric_agreement == Decimal("1")
    assert full.localisation_rate == Decimal("1")
    assert full.coverage == Decimal("1")

    abstained = score_gold_annotation(
        fy26.disclosed_amounts,
        gold,
        abstained_labels=("Disputed GST demand",),
    )
    assert abstained.abstained_items == 1
    assert abstained.coverage == Decimal("0.5")


def test_accept_annual_report_quarantines_adverse_opinion(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    store = ObjectStore(root)
    master = _master()
    machine = TimeMachine()

    diss = datetime(2026, 8, 10, 17, 0, tzinfo=IST)
    obs = diss + timedelta(minutes=5)
    meta = FilingMetadata(
        filing_id="ar-2026-adv",
        exchange="NSE",
        isin=ISIN,
        category="annual_report",
        filing_format="pdf",
        title="Annual Report FY26",
        disseminated_at=diss,
        observed_at=obs,
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
        security_master_reference="synthetic-master-v1",
    )
    _, parsed, snap = accept_annual_report(
        store,
        machine,
        _sample_pages(adverse=True),
        meta,
        master=master,
        committed_at=obs,
        provenance="nse-annual",
        reuse_rights="synthetic-internal",
    )
    assert parsed.audit_opinion == "adverse"
    assert machine.as_of(obs + timedelta(minutes=1), mode="public").facts == ()
    assert len(machine.as_of(obs + timedelta(minutes=1), mode="observed").facts) == 1
    assert snap.sequence == 1

    with pytest.raises(AnnualReportError, match="provenance"):
        parse_annual_report("x", _sample_pages(), provenance=" ", reuse_rights="r")
    with pytest.raises(AnnualReportError, match="increasing"):
        parse_annual_report(
            "x",
            [PageText(page=2, text="a"), PageText(page=1, text="b")],
            provenance="p",
            reuse_rights="r",
        )


def test_annual_report_hardening_sparse_pages_negated_opinion_and_gold_validation() -> None:
    # Blank filing_id is rejected.
    with pytest.raises(AnnualReportError, match="filing_id"):
        parse_annual_report("   ", _sample_pages(), provenance="p", reuse_rights="r")

    # Sparse pages [1, 99999, 100000] do not fabricate missing pages or hang.
    sparse = [
        PageText(page=1, text="Management Discussion and Analysis\nSteady year."),
        PageText(
            page=99_999,
            text=(
                "Independent Auditor's Report\n"
                "The financial statements do not\ngive a true and fair view.\n"
            ),
            unit_scale="crores",
        ),
        PageText(
            page=100_000,
            text=("Related Party Transactions\n- Loan to affiliate: INR 3.0\n"),
            unit_scale="crores",
        ),
    ]
    parsed = parse_annual_report("ar-sparse", sparse, provenance="p", reuse_rights="r")
    mda = next(s for s in parsed.sections if s.kind == "management_discussion")
    assert mda.start_page == 1
    assert mda.end_page == 1
    # Negated "do not give a true and fair view" must classify as adverse, never unqualified.
    assert parsed.audit_opinion == "adverse"
    assert len(parsed.disclosed_amounts) == 1
    assert parsed.disclosed_amounts[0].page == 100_000

    # Gold annotation scorer rejects empty or duplicate gold labels.
    with pytest.raises(AnnualReportError, match="cannot be empty"):
        score_gold_annotation(parsed.disclosed_amounts, ())

    dup_item = DisclosedAmount(
        category="related_party",
        label="Loan to affiliate",
        page=100_000,
        raw_amount=Decimal("3.0"),
        unit_scale="crores",
        inr_amount=Decimal("30000000"),
    )
    with pytest.raises(AnnualReportError, match="duplicate"):
        score_gold_annotation(parsed.disclosed_amounts, (dup_item, dup_item))
