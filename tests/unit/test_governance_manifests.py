"""Tests for declarative governance manifests and fail-closed cross-validator."""

from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanjaya.core.manifests import ManifestError, load_repository_manifests
from sanjaya.decision.divisions_and_panic import DIVISION_SPECS


def _copy_manifests(tmp_path: Path) -> Path:
    repo = Path.cwd()
    for folder in ("constitution", "divisions", "playbooks", "workflows", "sessions", "ops"):
        shutil.copytree(repo / folder, tmp_path / folder)
    return tmp_path


def test_real_repository_manifests_load_cleanly_and_match_code_specs() -> None:
    bundle = load_repository_manifests(Path.cwd())
    assert bundle.mandate.signed is False
    assert bundle.mandate.max_autonomy_level == "A1"
    assert bundle.mandate.is_investment_advice is False
    assert len(bundle.divisions.divisions) == len(DIVISION_SPECS) == 5
    assert len(bundle.playbooks.playbooks) == 7
    assert len(bundle.workflows.workflows) == 8
    assert bundle.operating_cycle.automated_login_allowed is False
    assert bundle.ops_runbooks.rpo_minutes == 15
    assert bundle.ops_runbooks.rto_minutes == 60
    assert len(bundle.ops_runbooks.runbooks) == 6
    assert len(bundle.ops_slos.slos) == 6


def test_unsigned_live_autonomy_mandate_is_rejected(tmp_path: Path) -> None:
    root = _copy_manifests(tmp_path)
    mandate_path = root / "constitution" / "mandate.template.json"
    payload = json.loads(mandate_path.read_text(encoding="utf-8"))
    payload["max_autonomy_level"] = "A2"
    mandate_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(root)


def test_division_drift_derivative_playbook_and_auto_login_rejected(tmp_path: Path) -> None:
    # 1. Division sleeve drift from DIVISION_SPECS
    r1 = _copy_manifests(tmp_path / "drift")
    div_path = r1 / "divisions" / "charters.v1.json"
    div_data = json.loads(div_path.read_text(encoding="utf-8"))
    div_data["divisions"][0]["max_sleeve_fraction"] = str(Decimal("0.90"))
    div_path.write_text(json.dumps(div_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r1)

    # 2. Derivative instrument playbook rejected
    r2 = _copy_manifests(tmp_path / "deriv")
    pb_path = r2 / "playbooks" / "library.v1.json"
    pb_data = json.loads(pb_path.read_text(encoding="utf-8"))
    pb_data["playbooks"][0]["instrument_class"] = "futures"
    pb_path.write_text(json.dumps(pb_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r2)

    # 3. Automated broker login flag rejected
    r3 = _copy_manifests(tmp_path / "autologin")
    sess_path = r3 / "sessions" / "operating_cycle.v1.json"
    sess_data = json.loads(sess_path.read_text(encoding="utf-8"))
    sess_data["automated_login_allowed"] = True
    sess_path.write_text(json.dumps(sess_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r3)


def test_manifest_hardening_and_ops_validation(tmp_path: Path) -> None:
    # 1. Signed mismatch (signed=True without signature ref, or signed=False with ref) rejected.
    r1 = _copy_manifests(tmp_path / "sig_mismatch")
    m_path = r1 / "constitution" / "mandate.template.json"
    m_data = json.loads(m_path.read_text(encoding="utf-8"))
    m_data["signed"] = True
    m_path.write_text(json.dumps(m_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r1)

    # 2. Duplicate Constitution article rejected even when set covers 1..12.
    r2 = _copy_manifests(tmp_path / "dup_article")
    m2_path = r2 / "constitution" / "mandate.template.json"
    m2_data = json.loads(m2_path.read_text(encoding="utf-8"))
    m2_data["articles"].append({"number": 1, "title": "Duplicate article"})
    m2_path.write_text(json.dumps(m2_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r2)

    # 3. Pilot/live playbook rejected while mandate max_autonomy_level is A1.
    r3 = _copy_manifests(tmp_path / "pilot_stage")
    p3_path = r3 / "playbooks" / "library.v1.json"
    p3_data = json.loads(p3_path.read_text(encoding="utf-8"))
    p3_data["playbooks"][0]["stage"] = "pilot"
    p3_path.write_text(json.dumps(p3_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r3)

    # 4. Duplicate / non-monotonic panic stage rejected.
    r4 = _copy_manifests(tmp_path / "panic_dup")
    s4_path = r4 / "sessions" / "operating_cycle.v1.json"
    s4_data = json.loads(s4_path.read_text(encoding="utf-8"))
    s4_data["panic_stages"][1]["drawdown_threshold_pct"] = "0.35"
    s4_path.write_text(json.dumps(s4_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r4)

    # 5. Ops RPO > 15m or automated broker login in runbooks rejected.
    r5 = _copy_manifests(tmp_path / "bad_rpo")
    rb5_path = r5 / "ops" / "runbooks.v1.json"
    rb5_data = json.loads(rb5_path.read_text(encoding="utf-8"))
    rb5_data["rpo_minutes"] = 30
    rb5_path.write_text(json.dumps(rb5_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r5)

    r6 = _copy_manifests(tmp_path / "bad_runbook_auth")
    rb6_path = r6 / "ops" / "runbooks.v1.json"
    rb6_data = json.loads(rb6_path.read_text(encoding="utf-8"))
    rb6_data["runbooks"][0]["automated_broker_login_allowed"] = True
    rb6_path.write_text(json.dumps(rb6_data), encoding="utf-8")
    with pytest.raises((ManifestError, ValidationError)):
        load_repository_manifests(r6)
