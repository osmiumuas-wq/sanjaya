"""Local, content-addressed evidence with atomic no-overwrite publication.

The root is a trusted, private local directory, not a shared writable upload
area. Filesystem links inside it must not be modified by other applications.
Readers verify content on every read. Publication precedes database manifests;
a crash may leave an orphan object, but never a partially published object.
"""

import hashlib
import os
import re
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path


class IntegrityError(OSError):
    """Stored content no longer matches its immutable identifier."""


@dataclass(frozen=True)
class ObjectRef:
    """Verified content identity; no source or time semantics are inferred."""

    digest: str
    size: int


def _sync_directory(path: Path) -> None:
    # Windows supports file fsync, but not this POSIX directory durability API.
    # Its process-crash visibility is tested; power-loss durability is not claimed.
    if os.name != "nt":
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


class ObjectStore:
    """Publish byte chunks on a local filesystem supporting atomic hard links."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        if not self.root.is_dir():
            raise FileNotFoundError("Object-store root must be an existing durable directory")
        self.objects = self.root / "sha256"
        self.staging = self.root / "tmp"
        self.objects.mkdir(exist_ok=True)
        self.staging.mkdir(exist_ok=True)

    def _path(self, digest: str) -> Path:
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError("Expected a lowercase SHA-256 digest")
        return self.objects / digest[:2] / digest

    def get(self, digest: str) -> bytes:
        """Return verified bytes; absence and corruption remain explicit errors."""
        content = self._path(digest).read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise IntegrityError(f"Object checksum mismatch: {digest}")
        return content

    def put(self, chunks: Iterable[bytes]) -> ObjectRef:
        """Publish complete content, returning only after verification/durability.

        Concurrent identical writers converge without replacing an existing file.
        Failed input is cleaned up; a forcibly killed writer can leave staging
        files, which are never visible through get(). No automatic repair occurs.
        """
        digest = hashlib.sha256()
        size = 0
        descriptor, name = tempfile.mkstemp(dir=self.staging, prefix="object-")
        temporary = Path(name)
        try:
            with os.fdopen(descriptor, "wb") as output:
                for chunk in chunks:
                    output.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                output.flush()
                os.fsync(output.fileno())
            ref = ObjectRef(digest.hexdigest(), size)
            destination = self._path(ref.digest)
            destination.parent.mkdir(exist_ok=True)
            try:
                os.link(temporary, destination)
            except FileExistsError:
                self.get(ref.digest)  # Fail on existing corruption, never overwrite.
            _sync_directory(destination.parent)
            _sync_directory(self.objects)
            _sync_directory(self.root)
            return ref
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as error:
                # NTFS readers may deny deletion of another hard link to the file.
                # Leave the staging orphan; do not turn publication into failure.
                if getattr(error, "winerror", None) != 32:
                    raise
