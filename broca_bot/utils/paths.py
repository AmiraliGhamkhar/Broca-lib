"""Persistent data-directory layout helpers."""

from __future__ import annotations

from broca_bot.config import Settings


def ensure_data_dirs(settings: Settings) -> None:
    """Create the persistent directory tree under ``BROCA_DATA_DIR``.

    Layout::

        $BROCA_DATA_DIR/
        ├── sessions/    # Telethon session file
        ├── documents/   # uploaded educational files (later phases)
        └── logs/        # rotating JSON logs
    """
    for path in (
        settings.data_dir,
        settings.sessions_dir,
        settings.documents_dir,
        settings.logs_dir,
    ):
        path.mkdir(parents=True, exist_ok=True)
