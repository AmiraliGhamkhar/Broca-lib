"""Persistent data-directory layout and filesystem permission helpers."""

from __future__ import annotations

import os
from pathlib import Path

from broca_bot.config import Settings

DIR_MODE = 0o700
FILE_MODE = 0o600


def secure_dir(path: Path) -> None:
    """Create *path* if missing and restrict permissions to owner-only (0700)."""
    if path.is_symlink():
        raise OSError(f"Sensitive directory must not be a symlink: {path}")
    path.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    if os.name == "posix":
        os.chmod(path, DIR_MODE)  # fail startup rather than silently exposing secrets


def secure_file(path: Path) -> None:
    """Restrict an existing sensitive file (session, DB, backup) to owner-only (0600)."""
    if path.is_symlink():
        raise OSError(f"Sensitive file must not be a symlink: {path}")
    if os.name == "posix":
        try:
            os.chmod(path, FILE_MODE)
        except FileNotFoundError:
            # SQLite sidecars may disappear between concurrent connections.
            pass


def ensure_data_dirs(settings: Settings) -> None:
    """Create the persistent directory tree under ``BROCA_DATA_DIR`` with 0700 perms.

    Layout (matches the recommended ``/var/lib/broca`` structure)::

        $BROCA_DATA_DIR/
        ├── database/    # broca.sqlite3 (WAL)
        ├── documents/   # uploaded educational files
        ├── temporary/   # scratch space for uploads
        ├── sessions/    # Telethon session file
        ├── backups/     # database backups
        └── logs/        # rotating JSON logs
    """
    for path in (
        settings.data_dir,
        settings.database_dir,
        settings.documents_dir,
        settings.temporary_dir,
        settings.sessions_dir,
        settings.backups_dir,
        settings.logs_dir,
    ):
        secure_dir(path)


def cleanup_temporary_dir(temporary_dir: Path) -> int:
    """Remove abandoned staging files from ``temporary/`` on process startup.

    Must only be called while holding ``SingleInstanceLock`` so an in-progress
    upload in another process can never be touched.
    """
    if not temporary_dir.is_dir():
        return 0
    removed = 0
    for entry in temporary_dir.iterdir():
        if entry.is_file() or entry.is_symlink():
            try:
                entry.unlink(missing_ok=True)
                removed += 1
            except OSError:
                continue
    return removed
