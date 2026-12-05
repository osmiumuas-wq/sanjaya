"""RED tests for sanjaya-doctor v0 (T0.12)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanjaya.doctor import Check, DoctorReport, main, render_html, run_doctor
from sanjaya.reconciliation import reconcile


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
