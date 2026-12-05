"""Review evidence must fail closed when stale, incomplete or silently admitted."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from scripts.check_dependencies import verify_review

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def review_copy(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "third_party", tmp_path / "third_party")
    shutil.copy2(ROOT / "uv.lock", tmp_path / "uv.lock")
    return tmp_path


def update_evidence(root: Path, relative: str, data: dict) -> None:
    path = root / "third_party" / relative
    path.write_text(json.dumps(data), encoding="utf-8")
    catalogue_path = root / "third_party/catalogue.json"
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    catalogue["files"][relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    catalogue_path.write_text(json.dumps(catalogue), encoding="utf-8")


def test_repository_review_evidence_is_current() -> None:
    verify_review(ROOT)


def test_tampered_review_is_rejected(review_copy: Path) -> None:
    path = review_copy / "third_party/docling/REVIEW.md"
    path.write_text("Changed without review", encoding="utf-8")
    with pytest.raises(ValueError, match="digest"):
        verify_review(review_copy)


def test_missing_notice_is_rejected(review_copy: Path) -> None:
    (review_copy / "third_party/qlib/upstream-LICENSE").unlink()
    with pytest.raises(ValueError):
        verify_review(review_copy)


def test_lock_drift_requires_fresh_inventory(review_copy: Path) -> None:
    with (review_copy / "uv.lock").open("ab") as output:
        output.write(b"\n# changed\n")
    with pytest.raises(ValueError, match="lock"):
        verify_review(review_copy)


def test_runtime_admission_cannot_be_enabled_by_metadata_edit(review_copy: Path) -> None:
    path = review_copy / "third_party/pykiteconnect/pin.json"
    pin = json.loads(path.read_text(encoding="utf-8"))
    pin["runtime_admitted"] = True
    update_evidence(review_copy, "pykiteconnect/pin.json", pin)
    with pytest.raises(ValueError, match="runtime"):
        verify_review(review_copy)


def test_incomplete_closure_inventory_is_rejected(review_copy: Path) -> None:
    path = review_copy / "third_party/docling/dependency-inventory.json"
    inventory = json.loads(path.read_text(encoding="utf-8"))
    inventory["packages"].pop()
    update_evidence(review_copy, "docling/dependency-inventory.json", inventory)
    with pytest.raises(ValueError, match="closure"):
        verify_review(review_copy)


def test_catalogue_cannot_escape_review_directory(review_copy: Path) -> None:
    path = review_copy / "third_party/catalogue.json"
    catalogue = json.loads(path.read_text(encoding="utf-8"))
    catalogue["files"]["../outside"] = "0" * 64
    path.write_text(json.dumps(catalogue), encoding="utf-8")
    with pytest.raises(ValueError, match="path"):
        verify_review(review_copy)


def test_failed_resolution_cannot_claim_a_complete_closure(review_copy: Path) -> None:
    path = review_copy / "third_party/qlib/resolution.json"
    resolution = json.loads(path.read_text(encoding="utf-8"))
    resolution["exit_code"] = 0
    update_evidence(review_copy, "qlib/resolution.json", resolution)
    with pytest.raises(ValueError, match="closure"):
        verify_review(review_copy)


def rewrite_lock(root: Path, packages: list[str]) -> None:
    """Replace the lock with a synthetic one and re-bind the evidence to it."""
    lock = root / "uv.lock"
    entries = "".join(
        f'[[package]]\nname = "{name}"\nversion = "9.9.9"\n'
        'source = { registry = "https://pypi.org/simple" }\n\n'
        for name in packages
    )
    lock.write_text("version = 1\n\n" + entries, encoding="utf-8")
    digest = hashlib.sha256(lock.read_bytes()).hexdigest()
    catalogue_path = root / "third_party/catalogue.json"
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    catalogue["application_lock_sha256"] = digest
    catalogue_path.write_text(json.dumps(catalogue), encoding="utf-8")
    update_evidence(
        root,
        "application-lock-inventory.json",
        {
            "lock_sha256": digest,
            "packages": [{"name": name, "version": "9.9.9"} for name in packages],
        },
    )


def test_lock_guard_accepts_an_ordinary_lock(review_copy: Path) -> None:
    rewrite_lock(review_copy, ["requests"])
    verify_review(review_copy)


def test_lock_guard_normalises_candidate_package_names(review_copy: Path) -> None:
    rewrite_lock(review_copy, ["Docling_Slim"])
    with pytest.raises(ValueError, match="lock"):
        verify_review(review_copy)


def test_wheel_licence_evidence_cannot_be_dropped(review_copy: Path) -> None:
    (review_copy / "third_party/pykiteconnect/licenses__LICENSE").unlink()
    catalogue_path = review_copy / "third_party/catalogue.json"
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    catalogue["files"].pop("pykiteconnect/licenses__LICENSE")
    catalogue_path.write_text(json.dumps(catalogue), encoding="utf-8")
    with pytest.raises(ValueError, match="Wheel"):
        verify_review(review_copy)


def test_release_metadata_for_another_package_is_rejected(review_copy: Path) -> None:
    path = review_copy / "third_party/arelle/release.json"
    release = json.loads(path.read_text(encoding="utf-8"))
    release["info"]["name"] = "docling"
    update_evidence(review_copy, "arelle/release.json", release)
    with pytest.raises(ValueError, match="another package"):
        verify_review(review_copy)


def test_empty_wheel_evidence_list_is_rejected(review_copy: Path) -> None:
    path = review_copy / "third_party/docling/pin.json"
    pin = json.loads(path.read_text(encoding="utf-8"))
    pin["wheel_evidence_files"] = []
    update_evidence(review_copy, "docling/pin.json", pin)
    with pytest.raises(ValueError, match="Wheel licence evidence"):
        verify_review(review_copy)
