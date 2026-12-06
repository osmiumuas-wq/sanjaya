"""Tests for Dagster doctor_diagnostics_job orchestration."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from sanjaya.core.object_store import ObjectStore
from sanjaya.doctor import DoctorReport
from sanjaya.orchestration.definitions import defs, doctor_diagnostics_job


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
    }
