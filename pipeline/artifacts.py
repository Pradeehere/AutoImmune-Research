"""Private content-addressed storage for provenance and evidence bytes."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path


class ArtifactError(ValueError):
    """An invalid reference or a failed integrity check."""


class ArtifactStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def _path(self, digest: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ArtifactError("expected a full SHA-256 digest")
        return self.root / digest[:2] / digest

    def put(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        destination = self._path(digest)
        created = [d for d in (destination.parent, *destination.parent.parents) if not d.exists()]
        destination.parent.mkdir(parents=True, exist_ok=True)
        for directory in created:                          # the API container reads the store through the owner's group
            directory.chmod(0o750)
        if destination.parent.is_symlink():
            raise ArtifactError("symbolic links are invalid artifact directories")
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".writing-", delete=False) as file:
            temporary = Path(file.name)
            try:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
                file.close()
                temporary.chmod(0o640)                     # a temporary file starts as 0600
                try:
                    os.link(temporary, destination)
                except FileExistsError:
                    self.read(digest)
                if os.name != "nt":
                    for directory in (destination.parent, self.root):
                        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
                        try:
                            os.fsync(descriptor)
                        finally:
                            os.close(descriptor)
            finally:
                file.close()
                temporary.unlink(missing_ok=True)
        return digest

    def read(self, digest: str) -> bytes:
        path = self._path(digest)
        if path.is_symlink() or path.parent.is_symlink():
            raise ArtifactError("symbolic links are invalid artifact references")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ArtifactError("artifact contents do not match the reference")
        return data
