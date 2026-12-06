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
    for folder in ("constitution", "divisions", "playbooks", "workflows", "sessions"):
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
