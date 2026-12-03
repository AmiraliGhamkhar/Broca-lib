"""Safe resolution of stored document files.

Only paths that stay inside the persistent ``documents/`` directory and point at
a real file are returned. This prevents path traversal and keeps internal storage
locations server-side (they are never shown to users).
"""

from __future__ import annotations

from pathlib import Path


class DocumentStorage:
    def __init__(self, documents_dir: Path) -> None:
        self._base = Path(documents_dir).resolve()

    @property
    def base_dir(self) -> Path:
        return self._base

    def resolve(self, stored_file_path: str | None) -> Path | None:
        """Return the absolute file path if it is safe and exists, else ``None``."""
        if not stored_file_path:
            return None
        candidate = (self._base / stored_file_path).resolve()
        if not candidate.is_relative_to(self._base):
            return None  # traversal attempt or absolute path outside the base
        if not candidate.is_file():
            return None
        return candidate
