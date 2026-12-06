"""Local development definitions; no data feeds or execution services."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from dagster import Definitions, job, op

from sanjaya.core.object_store import ObjectStore
from sanjaya.doctor import run_doctor


@op
def publish_synthetic_evidence() -> str:
    """Exercise the same publication path used by later ingestion work."""
    store = ObjectStore(Path(os.environ["RAW_STORE_ROOT"]))
    ref = store.put([b"SANJAYA foundation probe v1\n"])
    store.get(ref.digest)
    return ref.digest


@op
def publish_doctor_snapshot() -> str:
    """Run deterministic sanjaya-doctor diagnostics and store immutable snapshot bytes."""
    store_root = Path(os.environ["RAW_STORE_ROOT"])
    repo_root = Path(os.environ.get("SANJAYA_REPO_ROOT", "."))
    as_of_raw = os.environ.get("SANJAYA_DOCTOR_AS_OF")
    as_of = date.fromisoformat(as_of_raw.strip()) if as_of_raw and as_of_raw.strip() else None

    report = run_doctor(root=repo_root, as_of=as_of)
    payload_bytes = json.dumps(
        report.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    store = ObjectStore(store_root)
    ref = store.put([payload_bytes])
    store.get(ref.digest)
    return ref.digest


@job
def foundation_smoke():
    publish_synthetic_evidence()


@job
def doctor_diagnostics_job():
    publish_doctor_snapshot()


defs = Definitions(jobs=[foundation_smoke, doctor_diagnostics_job])
