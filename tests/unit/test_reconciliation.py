"""RED tests for the two-source EOD reconciliation core (T0.14)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from sanjaya.doctor import run_doctor
from sanjaya.reconciliation import main, reconcile


def bar(
    *,
    on: str = "2026-12-04",
    close: str = "104",
    volume: int = 1000,
    isin: str = "INE002A01018",
    high: str = "105",
    low: str = "99",
    open: str = "100",
) -> dict[str, object]:
    return {
        "isin": isin,
        "on": on,
        "open": open,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
        "source": "fixture",
    }


def report(**overrides: object):
    from sanjaya.reconciliation import ReconciliationReport

    data: dict[str, object] = {
        "as_of": date(2026, 12, 4),
        "tolerance": Decimal("0.0005"),
        "threshold": Decimal("0.995"),
        "fields": ("open", "high", "low", "close", "volume"),
        "primary_rows": 1,
        "secondary_rows": 1,
        "denominator": 1,
        "reconciled": 1,
        "missing_secondary": 0,
        "missing_primary": 0,
        "mismatched": 0,
        "duplicates": 0,
        "invalid": 0,
        "future": 0,
        "coverage": Decimal("1"),
        "status": "passed",
        "issues": (),
    }
    data.update(overrides)
    return ReconciliationReport.model_validate(data)


def test_identical_bars_reconcile() -> None:
    result = reconcile([bar()], [bar()], as_of=date(2026, 12, 4))
    assert result.status == "passed"
    assert result.denominator == 1
    assert result.reconciled == 1
    assert result.coverage == Decimal("1")
    assert result.issues == ()


def test_exactly_99_5_percent_passes() -> None:
    primary = [bar(on=(date(2025, 1, 1) + timedelta(days=i)).isoformat()) for i in range(200)]
    secondary = list(primary)
    secondary[-1] = bar(on=str(primary[-1]["on"]), close="105")
    result = reconcile(primary, secondary, as_of=date(2026, 12, 4))
    assert result.denominator == 200
    assert result.reconciled == 199
    assert result.coverage == Decimal("0.995")
    assert result.status == "passed"


def test_below_99_5_percent_fails() -> None:
    primary = [bar(on=(date(2025, 1, 1) + timedelta(days=i)).isoformat()) for i in range(100)]
    secondary = list(primary)
    secondary[-1] = bar(on=str(primary[-1]["on"]), close="105")
    secondary[-2] = bar(on=str(primary[-2]["on"]), close="106")
    result = reconcile(primary, secondary, as_of=date(2026, 12, 4))
    assert result.reconciled == 98
    assert result.coverage == Decimal("0.98")
    assert result.status == "failed"


def test_a_missing_secondary_bar_fails_the_bar() -> None:
    result = reconcile([bar(), bar(on="2026-12-03")], [bar()], as_of=date(2026, 12, 4))
    assert result.denominator == 2
    assert result.missing_secondary == 1
    assert result.reconciled == 1
    assert result.coverage == Decimal("0.5")
    assert result.status == "failed"


def test_extra_secondary_bars_are_reported_outside_the_denominator() -> None:
    result = reconcile(
        [bar()],
        [bar(), bar(on="2026-12-03")],
        as_of=date(2026, 12, 4),
    )
    assert result.denominator == 1
    assert result.reconciled == 1
    assert result.missing_primary == 1
    assert result.status == "passed"
    assert {issue.code for issue in result.issues} == {"extra-secondary"}


def test_a_close_outside_tolerance_is_a_mismatch() -> None:
    result = reconcile([bar(close="100")], [bar(close="100.1")], as_of=date(2026, 12, 4))
    assert result.mismatched == 1
    assert result.reconciled == 0
    assert result.status == "failed"
    assert "value-mismatch" in {issue.code for issue in result.issues}


def test_a_close_inside_tolerance_passes() -> None:
    result = reconcile([bar(close="100")], [bar(close="100.04")], as_of=date(2026, 12, 4))
    assert result.mismatched == 0
    assert result.status == "passed"


def test_volume_is_compared_exactly() -> None:
    result = reconcile([bar(volume=1000)], [bar(volume=1001)], as_of=date(2026, 12, 4))
    assert result.mismatched == 1
    assert "volume" in result.issues[0].message


def test_selected_fields_narrow_the_comparison() -> None:
    result = reconcile(
        [bar(high="105")],
        [bar(high="106")],
        as_of=date(2026, 12, 4),
        fields=("close",),
    )
    assert result.status == "passed"
    assert result.mismatched == 0


def test_duplicate_primary_bars_are_excluded_and_reported() -> None:
    result = reconcile(
        [bar(), bar(close="105")],
        [bar()],
        as_of=date(2026, 12, 4),
    )
    assert result.duplicates == 1
    assert result.denominator == 0
    assert result.status == "empty"
    assert "duplicate-primary" in {issue.code for issue in result.issues}


def test_an_invalid_row_is_reported_and_excluded() -> None:
    result = reconcile([{"isin": "INE002A01018"}], [bar()], as_of=date(2026, 12, 4))
    assert result.invalid == 1
    assert result.denominator == 0
    assert result.status == "empty"
    assert "invalid-primary" in {issue.code for issue in result.issues}


def test_a_future_bar_is_excluded() -> None:
    result = reconcile([bar(on="2026-12-05")], [bar(on="2026-12-05")], as_of=date(2026, 12, 4))
    assert result.denominator == 0
    assert result.future == 2
    assert result.status == "empty"
    assert "future-primary" in {issue.code for issue in result.issues}


def test_an_empty_primary_batch_is_empty_even_with_secondary() -> None:
    result = reconcile([], [bar()], as_of=date(2026, 12, 4))
    assert result.denominator == 0
    assert result.missing_primary == 1
    assert result.status == "empty"


def test_invalid_threshold_or_tolerance_is_refused() -> None:
    with pytest.raises(ValueError, match="threshold"):
        reconcile([bar()], [bar()], as_of=date(2026, 12, 4), threshold=Decimal("1.1"))
    with pytest.raises(ValueError, match="tolerance"):
        reconcile([bar()], [bar()], as_of=date(2026, 12, 4), tolerance=Decimal("-0.1"))
    with pytest.raises(ValueError, match="fields"):
        reconcile([bar()], [bar()], as_of=date(2026, 12, 4), fields=())


def test_report_status_must_match_coverage() -> None:
    with pytest.raises(ValueError, match="status"):
        report(status="failed")


def test_cli_passes_identical_batches(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    primary = tmp_path / "primary.json"
    secondary = tmp_path / "secondary.json"
    primary.write_text(json.dumps({"bars": [bar()]}), encoding="utf-8")
    secondary.write_text(json.dumps({"bars": [bar()]}), encoding="utf-8")
    code = main(["--primary", str(primary), "--secondary", str(secondary), "--as-of", "2026-12-04"])
    assert code == 0
    assert "status=passed" in capsys.readouterr().out


def test_cli_fails_a_mismatch(tmp_path: Path) -> None:
    primary = tmp_path / "primary.json"
    secondary = tmp_path / "secondary.json"
    primary.write_text(json.dumps({"bars": [bar(close="100")]}), encoding="utf-8")
    secondary.write_text(json.dumps({"bars": [bar(close="105")]}), encoding="utf-8")
    code = main(["--primary", str(primary), "--secondary", str(secondary), "--as-of", "2026-12-04"])
    assert code == 1


def test_cli_accepts_a_utf8_bom(tmp_path: Path) -> None:
    primary = tmp_path / "primary.json"
    secondary = tmp_path / "secondary.json"
    primary.write_text("\ufeff" + json.dumps({"bars": [bar()]}), encoding="utf-8")
    secondary.write_text(json.dumps({"bars": [bar()]}), encoding="utf-8")
    code = main(["--primary", str(primary), "--secondary", str(secondary), "--as-of", "2026-12-04"])
    assert code == 0


def test_cli_bad_json_returns_usage_failure(tmp_path: Path) -> None:
    primary = tmp_path / "primary.json"
    secondary = tmp_path / "secondary.json"
    primary.write_text("not json", encoding="utf-8")
    secondary.write_text(json.dumps({"bars": [bar()]}), encoding="utf-8")
    code = main(["--primary", str(primary), "--secondary", str(secondary), "--as-of", "2026-12-04"])
    assert code == 2


def test_cli_accepts_utf16_powershell_output(tmp_path: Path) -> None:
    primary = tmp_path / "primary.json"
    secondary = tmp_path / "secondary.json"
    primary.write_bytes(json.dumps({"bars": [bar()]}).encode("utf-16"))
    secondary.write_bytes(json.dumps({"bars": [bar()]}).encode("utf-16"))
    code = main(["--primary", str(primary), "--secondary", str(secondary), "--as-of", "2026-12-04"])
    assert code == 0


def test_cli_does_not_pass_a_warning_only_report(tmp_path: Path) -> None:
    primary = tmp_path / "primary.json"
    secondary = tmp_path / "secondary.json"
    primary.write_text(json.dumps({"bars": [bar()]}), encoding="utf-8")
    secondary.write_text(
        json.dumps({"bars": [bar(), {**bar(), "on": "2026-12-03"}]}), encoding="utf-8"
    )
    code = main(["--primary", str(primary), "--secondary", str(secondary), "--as-of", "2026-12-04"])
    assert code == 1


@pytest.mark.parametrize("consumer", ["cli", "doctor"])
@pytest.mark.parametrize("defect", ["invalid", "future", "duplicate", "mismatch", "mixed"])
def test_error_findings_block_consumers_even_when_coverage_passes(
    tmp_path: Path, consumer: str, defect: str
) -> None:
    primary_rows = [bar()]
    secondary_rows = [bar()]
    if defect in {"invalid", "mixed"}:
        primary_rows.append(bar(on="2026-12-03", close="-1"))
    elif defect == "future":
        primary_rows.append(bar(on="2026-12-05"))
    elif defect == "duplicate":
        primary_rows.extend([bar(on="2026-12-03"), bar(on="2026-12-03")])
    else:
        primary_rows = [
            bar(on=(date(2025, 1, 1) + timedelta(days=i)).isoformat()) for i in range(200)
        ]
        secondary_rows = list(primary_rows)
        secondary_rows[-1] = {**secondary_rows[-1], "close": "105"}
    if defect == "mixed":
        secondary_rows.append(bar(on="2026-12-02"))

    result = reconcile(primary_rows, secondary_rows, as_of=date(2026, 12, 4))
    assert result.status == "passed"
    assert result.coverage == Decimal("0.995" if defect == "mismatch" else "1")
    assert any(issue.severity == "error" for issue in result.issues)

    if consumer == "cli":
        primary = tmp_path / "primary.json"
        secondary = tmp_path / "secondary.json"
        primary.write_text(json.dumps({"bars": primary_rows}), encoding="utf-8")
        secondary.write_text(json.dumps({"bars": secondary_rows}), encoding="utf-8")
        code = main(
            ["--primary", str(primary), "--secondary", str(secondary), "--as-of", "2026-12-04"]
        )
        assert code == 1
    else:
        path = tmp_path / "reconciliation.json"
        path.write_text(result.model_dump_json(), encoding="utf-8")
        doctor = run_doctor(root=Path.cwd(), as_of=date(2026, 12, 4), reconciliation_path=path)
        check = next(item for item in doctor.checks if item.id == "reconciliation")
        assert check.status == "fail"
        assert doctor.status == "failed"
