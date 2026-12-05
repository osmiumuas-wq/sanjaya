"""The only initial orchestration job writes synthetic local evidence."""

from pathlib import Path

import pytest

from sanjaya.core.object_store import ObjectStore
from sanjaya.orchestration.definitions import foundation_smoke


def test_foundation_job_publishes_verified_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RAW_STORE_ROOT", str(tmp_path))
    result = foundation_smoke.execute_in_process()
    assert result.success
    digest = result.output_for_node("publish_synthetic_evidence")
    assert ObjectStore(tmp_path).get(digest) == b"SANJAYA foundation probe v1\n"
