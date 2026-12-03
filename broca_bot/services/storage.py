"""Persistent document storage: safe resolution, atomic staging/commit, deletion.

Files live under ``BROCA_DATA_DIR/documents/`` (permanent) with a staging area in
``BROCA_DATA_DIR/temporary/``. Uploads are downloaded to staging, validated, then
atomically moved into permanent storage with a generated unique name — never the
user's filename, never a path inside the Git checkout. Only paths that stay inside
the documents directory and point at a real file are ever resolved, which blocks
path traversal and keeps internal storage locations server-side.
"""

from __future__ import annotations

import errno
import os
import uuid
from pathlib import Path


class StorageError(Exception):
    """A filesystem operation failed (e.g. insufficient disk space)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DocumentStorage:
    def __init__(self, documents_dir: Path, temporary_dir: Path | None = None) -> None:
        self._base = Path(documents_dir).resolve()
        self._temp = Path(temporary_dir).resolve() if temporary_dir is not None else None

    @property
    def base_dir(self) -> Path:
        return self._base

    def resolve(self, stored_file_path: str | None) -> Path | None:
        """Return the absolute file path if it is safe and exists, else ``None``."""
        if not stored_file_path or "\x00" in stored_file_path:
            return None
        relative = Path(stored_file_path)
        if relative.is_absolute():
            return None
        try:
            candidate = (self._base / relative).resolve()
            if not candidate.is_relative_to(self._base) or not candidate.is_file():
                return None
        except (OSError, RuntimeError, ValueError):
            return None
        return candidate

    def new_name(self, extension: str) -> str:
        """A unique, opaque storage filename (no user input in the path)."""
        if not extension or not extension.isascii() or not extension.isalnum():
            raise StorageError("invalid_extension")
        return f"{uuid.uuid4().hex}.{extension.lower()}"

    def staging_path(self, extension: str) -> Path:
        """A unique path in the staging area for an in-progress upload."""
        if self._temp is None:
            raise StorageError("no_staging_area")
        self._temp.mkdir(parents=True, exist_ok=True)
        return self._temp / self.new_name(extension)

    def commit(self, staging: Path, extension: str) -> str:
        """Atomically move a validated staged file into permanent storage.

        Returns the relative storage path. Raises :class:`StorageError` on failure
        (including insufficient disk space).
        """
        self._base.mkdir(parents=True, exist_ok=True)
        destination = self._base / self.new_name(extension)
        try:
            os.replace(staging, destination)
        except OSError as exc:
            raise StorageError(_storage_code(exc)) from exc
        return destination.name

    def delete(self, stored_file_path: str | None) -> bool:
        """Delete a stored file safely. Returns True if a file was removed."""
        path = self.resolve(stored_file_path)
        if path is None:
            return False
        try:
            path.unlink()
        except OSError as exc:
            raise StorageError(_storage_code(exc)) from exc
        return True

    @staticmethod
    def cleanup_staging(staging: Path | None) -> None:
        """Best-effort removal of an abandoned staged file."""
        if staging is None:
            return
        try:
            staging.unlink(missing_ok=True)
        except OSError:
            pass


def _storage_code(exc: OSError) -> str:
    if exc.errno == errno.ENOSPC:
        return "disk_full"
    if exc.errno in (errno.EACCES, errno.EPERM):
        return "permission_denied"
    return "io_error"
