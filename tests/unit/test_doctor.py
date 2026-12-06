"""RED tests for sanjaya-doctor v0 (T0.12)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanjaya.doctor import Check, DoctorReport, main, render_html, run_doctor
from sanjaya.ledger.audit import AuditLog
from sanjaya.reconciliation import reconcile
from sanjaya.restore import RestoreReport


def bar() -> dict[str, object]:
    return {
        "isin": "INE002A01018",
        "on": "2026-12-04",
        "open": "100",
        "high": "105",
        "low": "99",
        "close": "104",
        "volume": 1000,
        "source": "fixture",
    }


def test_missing_evidence_is_unavailable_not_a_pass() -> None:
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4))
    by_id = {check.id: check for check in report.checks}
    assert report.status == "incomplete"
    assert by_id["configuration"].status == "pass"
    assert by_id["market-structure"].status == "pass"
    assert by_id["price-data"].status == "unavailable"
    assert by_id["reconciliation"].status == "unavailable"
    assert by_id["restore"].status == "unavailable"
    assert by_id["hash-chain"].status == "unavailable"
    assert by_id["risk-limits"].status == "unavailable"
    assert by_id["standing-orders"].status == "unavailable"


def test_a_clean_bar_file_passes_the_price_check(tmp_path: Path) -> None:
    path = tmp_path / "bars.json"
    path.write_text(json.dumps({"bars": [bar()]}), encoding="utf-8")
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), bars_path=path)
    price = next(check for check in report.checks if check.id == "price-data")
    assert price.status == "pass"
    assert report.status == "incomplete"


def test_a_failed_price_check_fails_the_doctor(tmp_path: Path) -> None:
    path = tmp_path / "bars.json"
    path.write_text("not json", encoding="utf-8")
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), bars_path=path)
    price = next(check for check in report.checks if check.id == "price-data")
    assert price.status == "fail"
    assert report.status == "failed"


def test_html_is_escaped() -> None:
    report = DoctorReport(
        generated_at=datetime(2026, 12, 5, 9, 0, tzinfo=UTC),
        as_of=date(2026, 12, 4),
        status="incomplete",
        checks=(
            Check(
                id="probe",
                status="unavailable",
                detail="<script>alert(1)</script>",
            ),
        ),
    )
    page = render_html(report)
    assert "&lt;script&gt;" in page
    assert "<script>alert(1)</script>" not in page


def test_a_report_status_must_match_its_checks() -> None:
    with pytest.raises(ValidationError, match="status"):
        DoctorReport(
            generated_at=datetime(2026, 12, 5, 9, 0, tzinfo=UTC),
            as_of=date(2026, 12, 4),
            status="healthy",
            checks=(Check(id="probe", status="fail", detail="bad"),),
        )


def test_cli_json_reports_incomplete(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["--json", "--as-of", "2026-12-04"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["status"] == "incomplete"


def test_cli_bad_bars_exit_failed(tmp_path: Path) -> None:
    path = tmp_path / "bars.json"
    path.write_text("not json", encoding="utf-8")
    code = main(["--bars", str(path), "--as-of", "2026-12-04"])
    assert code == 2


def test_cli_writes_a_dashboard(tmp_path: Path) -> None:
    bars = tmp_path / "bars.json"
    bars.write_text(json.dumps({"bars": [bar()]}), encoding="utf-8")
    page = tmp_path / "doctor.html"
    code = main(["--bars", str(bars), "--html", str(page), "--as-of", "2026-12-04"])
    assert code == 1
    assert page.is_file()
    assert "sanjaya-doctor" in page.read_text(encoding="utf-8")


def recon_file(
    tmp_path: Path, primary: list[dict[str, object]], secondary: list[dict[str, object]]
) -> Path:
    report = reconcile(primary, secondary, as_of=date(2026, 12, 4))
    path = tmp_path / "reconciliation.json"
    path.write_text(report.model_dump_json(), encoding="utf-8")
    return path


def test_a_passing_reconciliation_report_passes_the_check(tmp_path: Path) -> None:
    path = recon_file(tmp_path, [bar()], [bar()])
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), reconciliation_path=path)
    check = next(item for item in report.checks if item.id == "reconciliation")
    assert check.status == "pass"
    assert report.status == "incomplete"


def test_a_warning_only_report_makes_the_doctor_degraded(tmp_path: Path) -> None:
    path = recon_file(
        tmp_path,
        [bar()],
        [bar(), {**bar(), "on": "2026-12-03"}],
    )
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), reconciliation_path=path)
    check = next(item for item in report.checks if item.id == "reconciliation")
    assert check.status == "warn"
    assert report.status == "degraded"


def test_a_failed_reconciliation_report_fails_the_doctor(tmp_path: Path) -> None:
    path = recon_file(
        tmp_path,
        [bar()],
        [{**bar(), "close": "105"}],
    )
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), reconciliation_path=path)
    check = next(item for item in report.checks if item.id == "reconciliation")
    assert check.status == "fail"
    assert report.status == "failed"


def test_a_reconciliation_report_for_another_day_fails_closed(tmp_path: Path) -> None:
    report = reconcile([bar()], [bar()], as_of=date(2026, 12, 3))
    path = tmp_path / "reconciliation.json"
    path.write_text(report.model_dump_json(), encoding="utf-8")
    doctor = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), reconciliation_path=path)
    check = next(item for item in doctor.checks if item.id == "reconciliation")
    assert check.status == "fail"
    assert "does not match" in check.detail


def test_a_bom_prefixed_reconciliation_report_is_read(tmp_path: Path) -> None:
    path = recon_file(tmp_path, [bar()], [bar()])
    path.write_text("\ufeff" + path.read_text(encoding="utf-8"), encoding="utf-8")
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), reconciliation_path=path)
    check = next(item for item in report.checks if item.id == "reconciliation")
    assert check.status == "pass"


def test_a_utf16_reconciliation_report_is_read(tmp_path: Path) -> None:
    path = recon_file(tmp_path, [bar()], [bar()])
    path.write_bytes(path.read_text(encoding="utf-8").encode("utf-16"))
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), reconciliation_path=path)
    check = next(item for item in report.checks if item.id == "reconciliation")
    assert check.status == "pass"


def _restore_file(tmp_path: Path, *, as_of: date = date(2026, 12, 4), passed: bool = True) -> Path:
    from decimal import Decimal

    from sanjaya.quality import Issue

    ts = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
    report = RestoreReport(
        as_of=as_of,
        rpo_limit_seconds=900,
        rto_limit_seconds=3600,
        target_commit=2,
        target_committed_at=ts,
        latest_recovered_commit=2 if passed else 1,
        latest_recovered_at=ts if passed else datetime(2026, 12, 4, 11, 30, tzinfo=UTC),
        rpo_loss_seconds=Decimal("0") if passed else Decimal("1800"),
        rpo_within_limit=passed,
        restore_started_at=ts,
        restore_completed_at=ts,
        rto_elapsed_seconds=Decimal("0"),
        rto_within_limit=True,
        expected_snapshots=2,
        recovered_snapshots=2 if passed else 1,
        missing_commits=0 if passed else 1,
        mismatched_commits=0,
        expected_facts=2,
        replayed_facts=2 if passed else 1,
        expected_objects=6,
        verified_objects=6 if passed else 3,
        missing_objects=0 if passed else 3,
        corrupt_objects=0,
        ledger_reconciled=passed,
        status="passed" if passed else "failed",
        issues=()
        if passed
        else (
            Issue(
                code="rpo-exceeded",
                severity="error",
                subject="rpo",
                message="measured data loss exceeds RPO",
            ),
        ),
    )
    path = tmp_path / "restore.json"
    path.write_text(report.model_dump_json(), encoding="utf-8")
    return path


def test_a_passing_restore_report_passes_the_check(tmp_path: Path) -> None:
    path = _restore_file(tmp_path, passed=True)
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), restore_path=path)
    check = next(item for item in report.checks if item.id == "restore")
    assert check.status == "pass"
    assert "commits=2/2" in check.detail


def test_a_failed_or_mismatched_restore_report_fails_doctor(tmp_path: Path) -> None:
    failed = _restore_file(tmp_path, passed=False)
    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), restore_path=failed)
    check = next(item for item in report.checks if item.id == "restore")
    assert check.status == "fail"
    assert report.status == "failed"

    stale = _restore_file(tmp_path, as_of=date(2026, 12, 3), passed=True)
    stale_report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), restore_path=stale)
    stale_check = next(item for item in stale_report.checks if item.id == "restore")
    assert stale_check.status == "fail"
    assert "does not match" in stale_check.detail


def test_cli_restore_flag_consumes_bom_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _restore_file(tmp_path, passed=True)
    path.write_text("\ufeff" + path.read_text(encoding="utf-8"), encoding="utf-8")
    code = main(["--restore", str(path), "--as-of", "2026-12-04", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1  # Incomplete because price-data/reconciliation/ledger checks stay unavailable.
    restore_check = next(item for item in payload["checks"] if item["id"] == "restore")
    assert restore_check["status"] == "pass"


def test_doctor_verifies_audit_log_hash_chain(tmp_path: Path) -> None:
    log = AuditLog()
    log.append("tester", "snapshot.commit", {"seq": 1}, at=datetime(2026, 12, 4, 10, 0, tzinfo=UTC))
    audit_path = tmp_path / "audit.json"
    audit_path.write_bytes(log.export_json())

    report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), audit_log_path=audit_path)
    check = next(item for item in report.checks if item.id == "hash-chain")
    assert check.status == "pass"
    assert "1 audit entries verified" in check.detail

    tampered = json.loads(audit_path.read_bytes())
    tampered["entries"][0]["actor"] = "attacker"
    audit_path.write_text(json.dumps(tampered), encoding="utf-8")
    bad = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), audit_log_path=audit_path)
    bad_check = next(item for item in bad.checks if item.id == "hash-chain")
    assert bad_check.status == "fail"
    assert bad.status == "failed"


def test_doctor_fails_empty_bars_deep_json_and_sanitizes_terminal_output(tmp_path: Path) -> None:
    empty_bars = tmp_path / "empty.json"
    empty_bars.write_text("[]", encoding="utf-8")
    empty_report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), bars_path=empty_bars)
    price = next(item for item in empty_report.checks if item.id == "price-data")
    assert price.status == "fail"
    assert "empty" in price.detail

    deep = tmp_path / "deep.json"
    deep.write_text("[" * 4000 + "]" * 4000, encoding="utf-8")
    deep_report = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), restore_path=deep)
    restore_check = next(item for item in deep_report.checks if item.id == "restore")
    assert restore_check.status == "fail"

    from sanjaya.doctor import render_text

    injected = DoctorReport(
        generated_at=datetime(2026, 12, 5, 9, 0, tzinfo=UTC),
        as_of=date(2026, 12, 4),
        status="failed",
        checks=(
            Check(
                id="probe",
                status="fail",
                detail="err\x1b[32m\npass        risk-limits        forged",
            ),
        ),
    )
    rendered = render_text(injected)
    assert "\x1b" not in rendered
    assert "\npass        risk-limits" not in rendered


def test_doctor_verifies_risk_state_and_standing_book(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    risk_good = tmp_path / "risk_good.json"
    risk_good.write_text(
        json.dumps(
            {
                "config": {
                    "mode": "A1_paper",
                    "cap_value_inr": "100000",
                    "max_standing_value_inr": "50000",
                },
                "state": {
                    "as_of": "2026-12-04T10:00:00Z",
                    "mode": "A1_paper",
                    "cash_inr": "200000",
                    "positions_inr": {"TCS": "50000"},
                    "session_active": True,
                    "killed": False,
                    "decisions": {},
                    "standing_active": {},
                    "standing_values_inr": {},
                    "frozen_symbols": {},
                },
            }
        ),
        encoding="utf-8",
    )
    standing_good = tmp_path / "standing_good.json"
    standing_good.write_text(
        json.dumps(
            {
                "as_of": "2026-12-04T10:00:00Z",
                "mode": "A1_paper",
                "max_standing_value_inr": "50000",
                "cap_value_inr": "100000",
                "positions_inr": {"TCS": "50000"},
                "entries": [
                    {
                        "symbol": "INFY",
                        "value_inr": "25000",
                        "buy_below_price_inr": "1400.00",
                        "placed_at": "2026-12-04T09:30:00Z",
                        "active": True,
                        "frozen_awaiting_review": False,
                    }
                ],
                "killed": False,
            }
        ),
        encoding="utf-8",
    )

    code = main(
        [
            "--risk-state",
            str(risk_good),
            "--standing-book",
            str(standing_good),
            "--as-of",
            "2026-12-04",
            "--json",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 1  # Other checks stay unavailable when omitted.
    by_id = {item["id"]: item for item in payload["checks"]}
    assert by_id["risk-limits"]["status"] == "pass"
    assert "all TLA+ invariants passed" in by_id["risk-limits"]["detail"]
    assert by_id["standing-orders"]["status"] == "pass"
    assert "active=1" in by_id["standing-orders"]["detail"]

    # TLA+ NoLeverage violation fails risk-limits; standing cap violation fails standing-orders.
    risk_bad = tmp_path / "risk_bad.json"
    risk_bad.write_text(
        json.dumps(
            {
                "config": {
                    "mode": "A1_paper",
                    "cap_value_inr": "100000",
                    "max_standing_value_inr": "50000",
                },
                "state": {
                    "as_of": "2026-12-04T10:00:00Z",
                    "mode": "A1_paper",
                    "cash_inr": "-1",
                    "positions_inr": {"TCS": "120000"},
                    "session_active": True,
                    "killed": False,
                    "decisions": {},
                    "standing_active": {},
                    "standing_values_inr": {},
                    "frozen_symbols": {},
                },
            }
        ),
        encoding="utf-8",
    )
    standing_bad = tmp_path / "standing_bad.json"
    standing_bad.write_text(
        json.dumps(
            {
                "as_of": "2026-12-04T10:00:00Z",
                "mode": "A1_paper",
                "max_standing_value_inr": "50000",
                "cap_value_inr": "100000",
                "positions_inr": {"TCS": "50000"},
                "entries": [
                    {
                        "symbol": "INFY",
                        "value_inr": "60000",
                        "buy_below_price_inr": "1400.00",
                        "placed_at": "2026-12-04T09:30:00Z",
                        "active": True,
                        "frozen_awaiting_review": False,
                    }
                ],
                "killed": False,
            }
        ),
        encoding="utf-8",
    )
    failed = run_doctor(
        root=Path.cwd(),
        as_of=date(2026, 12, 4),
        risk_state_path=risk_bad,
        standing_book_path=standing_bad,
    )
    assert failed.status == "failed"
    failed_by_id = {c.id: c for c in failed.checks}
    assert failed_by_id["risk-limits"].status == "fail"
    assert any("NoLeverage" in item for item in failed_by_id["risk-limits"].findings)
    assert failed_by_id["standing-orders"].status == "fail"
    assert any("StandingCap:INFY" in item for item in failed_by_id["standing-orders"].findings)

    # Cutoff mismatch fails closed rather than silently accepting stale snapshots.
    stale = run_doctor(
        root=Path.cwd(),
        as_of=date(2026, 12, 5),
        risk_state_path=risk_good,
        standing_book_path=standing_good,
    )
    stale_by_id = {c.id: c for c in stale.checks}
    assert stale_by_id["risk-limits"].status == "fail"
    assert "does not match doctor cutoff" in stale_by_id["risk-limits"].detail
    assert stale_by_id["standing-orders"].status == "fail"
    assert "does not match doctor cutoff" in stale_by_id["standing-orders"].detail


def test_doctor_validates_governance_manifests(tmp_path: Path) -> None:
    good = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4))
    by_id = {c.id: c for c in good.checks}
    assert by_id["governance-manifests"].status == "pass"
    assert "5 divisions" in by_id["governance-manifests"].detail
    assert "8 workflows" in by_id["governance-manifests"].detail

    bad = run_doctor(root=tmp_path, as_of=date(2026, 12, 4))
    bad_by_id = {c.id: c for c in bad.checks}
    assert bad_by_id["governance-manifests"].status == "fail"
    assert bad.status == "failed"
