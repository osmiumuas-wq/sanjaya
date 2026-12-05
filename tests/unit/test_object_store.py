"""Raw evidence is either complete and verified or unavailable."""

import hashlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from sanjaya.core.object_store import IntegrityError, ObjectStore


def test_known_digest_and_reopen(tmp_path: Path) -> None:
    store = ObjectStore(tmp_path)
    ref = store.put([b"a", b"bc"])
    assert ref.digest == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert ref.size == 3
    assert ObjectStore(tmp_path).get(ref.digest) == b"abc"


def test_empty_object(tmp_path: Path) -> None:
    store = ObjectStore(tmp_path)
    ref = store.put([])
    assert ref.digest == hashlib.sha256(b"").hexdigest()
    assert ref.size == 0
    assert store.get(ref.digest) == b""


def test_store_requires_existing_root(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="root"):
        ObjectStore(tmp_path / "not-created" / "nested")


def test_windows_reader_can_delay_staging_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class SharingViolation(PermissionError):
        winerror = 32

    def sharing_violation(*args, **kwargs):
        raise SharingViolation("reader holds file open")

    store = ObjectStore(tmp_path)
    monkeypatch.setattr(Path, "unlink", sharing_violation)
    ref = store.put([b"published despite delayed cleanup"])
    assert store.get(ref.digest) == b"published despite delayed cleanup"
    assert list((tmp_path / "tmp").iterdir())


def test_concurrent_duplicate_publication(tmp_path: Path) -> None:
    store = ObjectStore(tmp_path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        refs = list(pool.map(lambda _: store.put([b"same object"]), range(32)))
    assert len(set(refs)) == 1
    assert store.get(refs[0].digest) == b"same object"
    assert len(list((tmp_path / "sha256").glob("*/*"))) == 1
    assert not list((tmp_path / "tmp").iterdir())


def test_interrupted_input_is_not_published(tmp_path: Path) -> None:
    def broken():
        yield b"partial"
        raise OSError("source interrupted")

    store = ObjectStore(tmp_path)
    with pytest.raises(OSError, match="source interrupted"):
        store.put(broken())
    assert not list((tmp_path / "sha256").glob("*/*"))
    assert not list((tmp_path / "tmp").iterdir())


def test_publish_failure_leaves_no_object(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args, **kwargs):
        raise OSError("publication interrupted")

    store = ObjectStore(tmp_path)
    monkeypatch.setattr("sanjaya.core.object_store.os.link", fail)
    with pytest.raises(OSError, match="publication interrupted"):
        store.put([b"not published"])
    assert not list((tmp_path / "sha256").glob("*/*"))
    assert not list((tmp_path / "tmp").iterdir())


@pytest.mark.parametrize("digest", ["../outside", "A" * 64, "g" * 64, "a" * 63, ""])
def test_invalid_identifier_rejected(tmp_path: Path, digest: str) -> None:
    with pytest.raises(ValueError, match="digest"):
        ObjectStore(tmp_path).get(digest)


def test_missing_object_is_not_empty_data(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        ObjectStore(tmp_path).get("0" * 64)


def test_corruption_detected_on_read_and_republication(tmp_path: Path) -> None:
    store = ObjectStore(tmp_path)
    ref = store.put([b"original"])
    path = tmp_path / "sha256" / ref.digest[:2] / ref.digest
    path.write_bytes(b"corrupt")
    with pytest.raises(IntegrityError):
        store.get(ref.digest)
    with pytest.raises(IntegrityError):
        store.put([b"original"])
    assert path.read_bytes() == b"corrupt"  # Never silently repair evidence.


def test_abrupt_process_exit_keeps_staging_unpublished(tmp_path: Path) -> None:
    script = """
import os
import sys
from pathlib import Path
from sanjaya.core.object_store import ObjectStore
def interrupted():
    yield b'partial' * 10000
    os._exit(17)
ObjectStore(Path(sys.argv[1])).put(interrupted())
"""
    result = subprocess.run(  # noqa: S603 - controlled code, no shell or external inputs.
        [sys.executable, "-c", script, str(tmp_path)], check=False, timeout=15
    )
    assert result.returncode == 17
    assert not list((tmp_path / "sha256").glob("*/*"))
    assert list((tmp_path / "tmp").iterdir())  # An orphan is not a published object.
    store = ObjectStore(tmp_path)
    ref = store.put([b"complete after restart"])
    assert store.get(ref.digest) == b"complete after restart"
