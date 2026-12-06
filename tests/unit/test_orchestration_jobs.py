"""Tests for Dagster doctor_diagnostics_job orchestration."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from sanjaya.core.object_store import ObjectStore
from sanjaya.doctor import DoctorReport
from sanjaya.orchestration.definitions import (
    defs,
    doctor_diagnostics_job,
    owner_board_job,
)


def test_doctor_diagnostics_job_stores_verified_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RAW_STORE_ROOT", str(tmp_path))
    monkeypatch.setenv("SANJAYA_REPO_ROOT", str(Path.cwd()))
    monkeypatch.setenv("SANJAYA_DOCTOR_AS_OF", "2026-12-04")

    result = doctor_diagnostics_job.execute_in_process()
    assert result.success
    digest = result.output_for_node("publish_doctor_snapshot")

    raw_bytes = ObjectStore(tmp_path).get(digest)
    parsed = DoctorReport.model_validate(json.loads(raw_bytes.decode("utf-8")))
    assert parsed.as_of == date(2026, 12, 4)
    assert any(check.id == "market-structure" and check.status == "pass" for check in parsed.checks)
    assert {job_def.name for job_def in defs.resolve_all_job_defs()} >= {
        "foundation_smoke",
        "doctor_diagnostics_job",
        "owner_board_job",
    }


def test_owner_board_job_stores_escaped_non_advisory_html(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RAW_STORE_ROOT", str(tmp_path))
    monkeypatch.setenv("SANJAYA_REPO_ROOT", str(Path.cwd()))
    monkeypatch.setenv("SANJAYA_DOCTOR_AS_OF", "2026-12-04")

    result = owner_board_job.execute_in_process()
    assert result.success
    digest = result.output_for_node("publish_owner_board_html")

    html_text = ObjectStore(tmp_path).get(digest).decode("utf-8")
    assert "SANJAYA Owner's Board" in html_text
    assert "governance-manifests" in html_text
    assert "not investment advice" in html_text
    assert "<script" not in html_text.lower()
