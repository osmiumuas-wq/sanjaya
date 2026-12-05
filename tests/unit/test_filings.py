"""Tests for T1.1 corporate filings pipeline, triage and Chapter 30.4 quarantine."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from sanjaya.core.object_store import IntegrityError, ObjectStore
from sanjaya.ingest.exchange.eod import IST
from sanjaya.ingest.exchange.filings import (
    FilingError,
    FilingMetadata,
    accept_filing,
    archive_filing,
    check_filing_discrepancies,
    detect_filing_discrepancy,
    is_red_flag_category,
    restore_filing,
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


def _meta(
    filing_id: str = "nse-2026-001",
    *,
    category: str = "financial_results",
    filing_format: str = "xbrl",
    basis: str = "consolidated",
    audit_status: str = "unaudited",
    disseminated_at: datetime | None = None,
    observed_at: datetime | None = None,
    supersedes_filing_id: str | None = None,
    exchange: str = "NSE",
    isin: str = ISIN,
) -> FilingMetadata:
    diss = datetime(2026, 10, 24, 10, 0, tzinfo=IST) if disseminated_at is None else disseminated_at
    obs = diss + timedelta(minutes=12) if observed_at is None else observed_at
    return FilingMetadata(
        filing_id=filing_id,
        exchange=exchange,  # type: ignore[arg-type]
        isin=isin,
        category=category,  # type: ignore[arg-type]
        filing_format=filing_format,  # type: ignore[arg-type]
        title="Q2 FY27 Results",
        disseminated_at=diss,
        observed_at=obs,
        period_start=date(2026, 7, 1) if category == "financial_results" else None,
        period_end=date(2026, 9, 30) if category == "financial_results" else None,
        basis=basis,  # type: ignore[arg-type]
        audit_status=audit_status,  # type: ignore[arg-type]
        supersedes_filing_id=supersedes_filing_id,
        security_master_reference="synthetic-master-v1",
    )


def test_archive_restore_and_triage_classification(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    store = ObjectStore(root)
    master = _master()

    assert is_red_flag_category("auditor_change") is True
    assert is_red_flag_category("regulatory_order") is True
    assert is_red_flag_category("financial_results") is False

    payload = b"<xbrl>synthetic financial filing</xbrl>"
    meta = _meta("nse-res-1", category="auditor_change", filing_format="pdf")
    archived = archive_filing(store, payload, meta, master=master)
    retry = archive_filing(store, payload, meta, master=master)
    assert archived == retry
    assert archived.red_flag_triage is True

    restored_meta, restored_bytes, raw_sha = restore_filing(store, archived.receipt_ref.digest)
    assert restored_meta == meta
    assert restored_bytes == payload
    assert raw_sha == archived.raw_ref.digest

    # Corrupt raw object triggers checksum error on restore.
    raw_path = root / "sha256" / raw_sha[:2] / raw_sha
    raw_path.write_bytes(b"corrupted")
    with pytest.raises(IntegrityError):
        restore_filing(store, archived.receipt_ref.digest)


def test_archive_refuses_unknown_isin_and_unregistered_exchange(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    store = ObjectStore(root)
    master = _master()

    with pytest.raises(FilingError, match="no master history"):
        archive_filing(store, b"pdf", _meta(exchange="BSE"), master=master)

    # Valid ISIN format not registered in master.
    other = _meta(isin="INE009A01021")
    with pytest.raises(FilingError, match="unknown ISIN"):
        archive_filing(store, b"pdf", other, master=master)


def test_bitemporal_filing_acceptance_and_supersession(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    store = ObjectStore(root)
    master = _master()
    machine = TimeMachine()

    diss1 = datetime(2026, 10, 24, 10, 0, tzinfo=IST)
    obs1 = datetime(2026, 10, 24, 10, 12, tzinfo=IST)
    m1 = _meta("f-orig", disseminated_at=diss1, observed_at=obs1)
    a1 = archive_filing(store, b"<xbrl>v1</xbrl>", m1, master=master)
    snap1 = accept_filing(
        store,
        machine,
        a1.receipt_ref.digest,
        master=master,
        committed_at=obs1,
    )

    diss2 = datetime(2026, 10, 24, 11, 0, tzinfo=IST)
    obs2 = datetime(2026, 10, 24, 11, 20, tzinfo=IST)
    m2 = _meta(
        "f-corr",
        disseminated_at=diss2,
        observed_at=obs2,
        supersedes_filing_id="f-orig",
    )
    a2 = archive_filing(store, b"<xbrl>v2</xbrl>", m2, master=master)
    snap2 = accept_filing(
        store,
        machine,
        a2.receipt_ref.digest,
        master=master,
        committed_at=obs2,
        revision_of_source_id=snap1.accepted[0].source_id,
    )

    # 10:05 public sees original; observed sees neither.
    pub_1005 = machine.as_of(datetime(2026, 10, 24, 10, 5, tzinfo=IST), mode="public")
    obs_1005 = machine.as_of(datetime(2026, 10, 24, 10, 5, tzinfo=IST), mode="observed")
    assert len(pub_1005.facts) == 1
    assert json.loads(str(pub_1005.facts[0].value))["filing_id"] == "f-orig"
    assert obs_1005.facts == ()

    # 11:05 public sees correction; observed still sees original (snap2 commits at 11:20).
    pub_1105 = machine.as_of(datetime(2026, 10, 24, 11, 5, tzinfo=IST), mode="public")
    obs_1105 = machine.as_of(datetime(2026, 10, 24, 11, 5, tzinfo=IST), mode="observed")
    assert json.loads(str(pub_1105.facts[0].value))["filing_id"] == "f-corr"
    assert json.loads(str(obs_1105.facts[0].value))["filing_id"] == "f-orig"

    pub_1120 = machine.as_of(datetime(2026, 10, 24, 11, 20, tzinfo=IST), mode="public")
    obs_1120 = machine.as_of(datetime(2026, 10, 24, 11, 20, tzinfo=IST), mode="observed")
    assert json.loads(str(pub_1120.facts[0].value))["filing_id"] == "f-corr"
    assert json.loads(str(obs_1120.facts[0].value))["filing_id"] == "f-corr"

    # Reject duplicate registration or unknown revision parent.
    with pytest.raises(FilingError, match="already registered"):
        accept_filing(
            store,
            machine,
            a2.receipt_ref.digest,
            master=master,
            committed_at=obs2 + timedelta(minutes=1),
        )
    assert snap2.sequence == 2


def test_cross_format_carraro_conflict_and_quarantine(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    store = ObjectStore(root)
    master = _master()
    machine = TimeMachine()

    xbrl_bad = _meta("xbrl-orig", filing_format="xbrl", audit_status="audited")
    pdf_true = _meta("pdf-orig", filing_format="pdf", audit_status="unaudited")
    standalone = _meta(
        "xbrl-standalone",
        filing_format="xbrl",
        basis="standalone",
        audit_status="unaudited",
    )

    conflict = detect_filing_discrepancy(xbrl_bad, pdf_true)
    assert conflict is not None
    assert conflict.code == "audit-status-conflict"
    assert detect_filing_discrepancy(xbrl_bad, standalone) is None

    issues = check_filing_discrepancies((xbrl_bad, pdf_true))
    assert len(issues) == 1
    assert issues[0].code == "audit-status-conflict"

    # Quarantine the conflicting XBRL assertion: invisible in public reads, visible in observed.
    archived_bad = archive_filing(store, b"<xbrl>audited</xbrl>", xbrl_bad, master=master)
    snap_q = accept_filing(
        store,
        machine,
        archived_bad.receipt_ref.digest,
        master=master,
        committed_at=xbrl_bad.observed_at + timedelta(minutes=1),
        quarantined=True,
    )
    assert snap_q.sequence == 1
    pub = machine.as_of(xbrl_bad.observed_at + timedelta(minutes=5), mode="public")
    obs = machine.as_of(xbrl_bad.observed_at + timedelta(minutes=5), mode="observed")
    assert pub.facts == ()
    assert len(obs.facts) == 1
    obs_payload = json.loads(str(obs.facts[0].value))
    assert obs_payload["quarantined"] is True
    assert obs_payload["disseminated_at"]

    # Corrective XBRL explicitly superseding xbrl-orig resolves conflict against itself.
    xbrl_fixed = _meta(
        "xbrl-corr",
        filing_format="xbrl",
        audit_status="unaudited",
        disseminated_at=xbrl_bad.disseminated_at + timedelta(hours=1),
        supersedes_filing_id="xbrl-orig",
    )
    assert detect_filing_discrepancy(xbrl_bad, xbrl_fixed) is None
    assert detect_filing_discrepancy(xbrl_fixed, pdf_true) is None


def test_metadata_rejects_inverted_timestamps_and_self_supersession() -> None:
    diss = datetime(2026, 10, 24, 10, 0, tzinfo=IST)
    with pytest.raises(ValueError, match="observed_at"):
        FilingMetadata(
            filing_id="bad-1",
            exchange="NSE",
            isin=ISIN,
            category="board_outcome",
            filing_format="pdf",
            title="Board Meeting",
            disseminated_at=diss,
            observed_at=diss - timedelta(seconds=1),
            security_master_reference="m1",
        )
    with pytest.raises(ValueError, match="supersede itself"):
        _meta("same-id", supersedes_filing_id="same-id")
    with pytest.raises(ValueError, match="period_end"):
        FilingMetadata(
            filing_id="bad-2",
            exchange="NSE",
            isin=ISIN,
            category="financial_results",
            filing_format="xbrl",
            title="Results",
            disseminated_at=diss,
            observed_at=diss,
            period_start=date(2026, 9, 30),
            period_end=date(2026, 7, 1),
            security_master_reference="m1",
        )


def test_accept_filing_is_atomic_on_bad_inputs_and_uses_full_digest(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    store = ObjectStore(root)
    master = _master()
    machine = TimeMachine()

    # Delimiter injection in filing_id is rejected at model validation.
    with pytest.raises(ValueError, match="filing_id"):
        _meta("bad:id;inject")

    m1 = _meta("nse-atomic-1")
    a1 = archive_filing(store, b"<xbrl>v1</xbrl>", m1, master=master)
    before_digests = sorted(p.name for p in store.objects.rglob("*") if p.is_file())

    # Naive committed_at fails before creating any fact objects or registrations.
    with pytest.raises(FilingError, match="timezone-aware"):
        accept_filing(
            store,
            machine,
            a1.receipt_ref.digest,
            master=master,
            committed_at=datetime(2026, 10, 24, 10, 30),
        )
    assert sorted(p.name for p in store.objects.rglob("*") if p.is_file()) == before_digests
    assert machine.snapshots == ()

    # Unknown / uncommitted revision_of_source_id fails cleanly with zero orphaned objects.
    with pytest.raises(FilingError, match="not a committed snapshot version"):
        accept_filing(
            store,
            machine,
            a1.receipt_ref.digest,
            master=master,
            committed_at=m1.observed_at + timedelta(minutes=1),
            revision_of_source_id="filing:NSE:ghost:0000",
        )
    assert sorted(p.name for p in store.objects.rglob("*") if p.is_file()) == before_digests
    assert machine.snapshots == ()

    # Valid commit embeds the full 64-hex receipt_digest in source_id.
    snap = accept_filing(
        store,
        machine,
        a1.receipt_ref.digest,
        master=master,
        committed_at=m1.observed_at + timedelta(minutes=1),
    )
    assert snap.accepted[0].source_id.endswith(f":{a1.receipt_ref.digest}")


def test_discrepancy_handles_unknown_basis_and_rejects_backdated_supersession() -> None:
    xbrl_unknown_basis = _meta(
        "xbrl-u", filing_format="xbrl", basis="unknown", audit_status="audited"
    )
    pdf_cons = _meta("pdf-c", filing_format="pdf", basis="consolidated", audit_status="unaudited")
    issue = detect_filing_discrepancy(xbrl_unknown_basis, pdf_cons)
    assert issue is not None
    assert issue.code == "audit-status-conflict"

    # A filing with an earlier disseminated_at cannot suppress conflict by claiming supersession.
    earlier_claim = _meta(
        "xbrl-early",
        filing_format="xbrl",
        audit_status="audited",
        disseminated_at=pdf_cons.disseminated_at - timedelta(hours=2),
        supersedes_filing_id="pdf-c",
    )
    backdated_issue = detect_filing_discrepancy(earlier_claim, pdf_cons)
    assert backdated_issue is not None
    assert backdated_issue.code == "audit-status-conflict"
