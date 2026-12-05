"""Local development definitions; no data feeds or execution services."""

import os
from pathlib import Path

from dagster import Definitions, job, op

from sanjaya.core.object_store import ObjectStore


@op
def publish_synthetic_evidence() -> str:
    """Exercise the same publication path used by later ingestion work."""
    store = ObjectStore(Path(os.environ["RAW_STORE_ROOT"]))
    ref = store.put([b"SANJAYA foundation probe v1\n"])
    store.get(ref.digest)
    return ref.digest


@job
def foundation_smoke():
    publish_synthetic_evidence()


defs = Definitions(jobs=[foundation_smoke])
