"""Unit tests for the unified Chapter 20 and governance release-gate verifier."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.check_release_gate import main, run_release_gate


def test_release_gate_passes_on_repository_root(capsys: pytest.CaptureFixture[str]) -> None:
    report = run_release_gate(Path.cwd())
    assert report["passed"] is True
    assert len(report["checks"]) == 7
    assert all(check["passed"] for check in report["checks"])

    rc = main(["--repo-root", str(Path.cwd()), "--json"])
    assert rc == 0
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["passed"] is True
    assert len(parsed["checks"]) == 7


def test_release_gate_fails_closed_on_empty_directory(tmp_path: Path) -> None:
    report = run_release_gate(tmp_path)
    assert report["passed"] is False
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["manifests"]["passed"] is False
    assert by_name["doctor"]["passed"] is False
    assert by_name["sqlite_proving"]["passed"] is False
    assert by_name["postgres_schema"]["passed"] is False
    assert main(["--repo-root", str(tmp_path)]) == 1
