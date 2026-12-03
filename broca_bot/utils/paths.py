"""Persistent data-directory layout helpers."""

from __future__ import annotations

from broca_bot.config import Settings


def ensure_data_dirs(settings: Settings) -> None:
    """Create the persistent directory tree under ``BROCA_DATA_DIR``.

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
        path.mkdir(parents=True, exist_ok=True)
