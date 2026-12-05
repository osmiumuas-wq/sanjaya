"""Verify pinned review evidence offline; never install or import candidates."""

import hashlib
import json
import re
import tomllib
from pathlib import Path

PROJECTS = {"pykiteconnect", "docling", "arelle", "qlib"}
FORBIDDEN_RUNTIME_PACKAGES = {"kiteconnect", "docling", "docling-slim", "arelle-release", "pyqlib"}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _normalise(name: str) -> str:
    """Normalise a distribution name the way Python package indexes do."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _pairs(rows: list[dict]) -> set[tuple[str, str]]:
    pairs = {(_normalise(row["name"]), row["version"]) for row in rows}
    if len(pairs) != len(rows):
        raise ValueError("Duplicate dependency inventory entries")
    return pairs


def verify_review(root: Path) -> None:
    """Reject stale evidence, missing notices and premature runtime admission.

    Hashes are reviewed through Git; they are not signatures or proof that source
    is safe. Successful verification means coherent non-admission records only.
    """
    evidence = (root / "third_party").resolve()
    catalogue = _json(evidence / "catalogue.json")
    if catalogue.get("schema_version") != 1 or set(catalogue.get("projects", [])) != PROJECTS:
        raise ValueError("Incomplete review catalogue")
    for relative, digest in catalogue["files"].items():
        path = (evidence / relative).resolve()
        if not path.is_relative_to(evidence) or path == evidence:
            raise ValueError("Evidence path escapes review directory")
        if not path.is_file() or _digest(path) != digest:
            raise ValueError(f"Evidence digest mismatch: {relative}")
    actual = {
        p.relative_to(evidence).as_posix()
        for p in evidence.rglob("*")
        if p.is_file() and p.name != "catalogue.json"
    }
    if actual != set(catalogue["files"]):
        raise ValueError("Evidence files are missing from the catalogue")

    lock = root / "uv.lock"
    if _digest(lock) != catalogue["application_lock_sha256"]:
        raise ValueError("Application lock changed; refresh admission evidence")
    locked = tomllib.loads(lock.read_text(encoding="utf-8"))["package"]
    if {_normalise(p["name"]) for p in locked} & FORBIDDEN_RUNTIME_PACKAGES:
        raise ValueError("Unadmitted candidate added to runtime lock")
    inventory = _json(evidence / "application-lock-inventory.json")
    if inventory["lock_sha256"] != _digest(lock):
        raise ValueError("Application inventory lock digest is stale")
    registry = [p for p in locked if "registry" in p["source"]]
    if _pairs(registry) != _pairs(inventory["packages"]):
        raise ValueError("Application inventory coverage differs from lock")

    for project in sorted(PROJECTS):
        directory = evidence / project
        pin = _json(directory / "pin.json")
        if pin.get("runtime_admitted") is not False or pin.get("status") not in {
            "review-only",
            "blocked",
        }:
            raise ValueError("Candidate runtime admission requires a separate reviewed gate")
        if pin.get("accessible_credentials") != []:
            raise ValueError("Review candidates cannot receive credentials")
        if project == "arelle" and pin["integration_mode"] != "separate-unmodified-service":
            raise ValueError("Arelle service boundary changed")
        if not re.fullmatch(r"[0-9a-f]{40}", pin["commit"]):
            raise ValueError("Upstream commit is not an exact pin")
        for artifact in (pin["wheel"], pin["source"]):
            if not re.fullmatch(r"[0-9a-f]{64}", artifact["sha256"]):
                raise ValueError("Artifact digest is not SHA-256")
        if not pin["source_notice_files"]:
            raise ValueError("Source licence notice missing")
        for notice in pin["source_notice_files"]:
            if not (directory / ("upstream-" + notice)).is_file():
                raise ValueError("Source licence notice missing")
        notices = pin["wheel_evidence_files"]
        if not notices:
            raise ValueError("Wheel licence evidence missing")
        for name in notices:
            path = (directory / name).resolve()
            if not path.is_relative_to(directory.resolve()) or not path.is_file():
                raise ValueError(f"Wheel evidence file is missing: {name}")
            if path.relative_to(evidence).as_posix() not in catalogue["files"]:
                raise ValueError(f"Wheel evidence file is not catalogued: {name}")
        expected = f"{pin['package']}=={pin['version']}"
        if (directory / "requirements.in").read_text(encoding="utf-8").strip() != expected:
            raise ValueError("Candidate requirement differs from reviewed pin")
        release = _json(directory / "release.json")
        if release["info"]["name"].lower() != pin["package"].lower():
            raise ValueError("Candidate release metadata names another package")
        if release["info"]["version"] != pin["version"] or not any(
            artifact["filename"] == pin["wheel"]["filename"]
            and artifact["digests"]["sha256"] == pin["wheel"]["sha256"]
            for artifact in release["urls"]
        ):
            raise ValueError("Candidate artifact differs from recorded release")
        resolution = _json(directory / "resolution.json")
        requirements = directory / "requirements-linux.txt"
        if resolution["exit_code"] != 0:
            if requirements.exists() or (directory / "dependency-inventory.json").exists():
                raise ValueError("Failed resolution cannot supply a complete closure")
            continue
        if not requirements.is_file() or not (directory / "dependency-inventory.json").is_file():
            raise ValueError("Successful resolution is missing its closure")
        closure = _json(directory / "dependency-inventory.json")
        if closure["requirements_sha256"] != _digest(requirements):
            raise ValueError("Dependency closure digest mismatch")
        pairs = set(
            re.findall(
                r"^([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?==([^\s;\\]+)",
                requirements.read_text(encoding="utf-8"),
                re.M,
            )
        )
        if pairs != _pairs(closure["packages"]):
            raise ValueError("Dependency closure inventory is incomplete")


def main() -> int:
    try:
        verify_review(Path(__file__).resolve().parents[1])
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Dependency evidence FAILED: {error}")
        return 1
    print("Dependency evidence PASS: four candidates remain unadmitted; no runtime certification")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
