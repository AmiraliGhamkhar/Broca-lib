"""Operator-initiated, consistent SQLite backups with bounded local retention."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from broca_bot.repositories.database import Database
from broca_bot.utils.paths import secure_dir
from broca_bot.utils.single_instance import AlreadyRunningError, SingleInstanceLock

logger = logging.getLogger(__name__)
DEFAULT_BACKUP_RETENTION = 7
_BACKUP_NAME = re.compile(r"^broca-\d{8}T\d{6}\.\d{6}Z-[0-9a-f]{8}\.sqlite3$")


def create_backup(
    database: Database, backups_dir: Path, *, retain: int = DEFAULT_BACKUP_RETENTION
) -> Path:
    """Take a verified online snapshot and keep the newest *retain* snapshots.

    Only files named by this service are pruned; document files and the Telethon
    session are not included. Copy snapshots and documents off the host too.
    """
    if retain < 1:
        raise ValueError("Backup retention must be at least one")
    secure_dir(backups_dir)
    try:
        # Concurrent backup/prune runs must not remove each other's snapshots.
        with SingleInstanceLock(backups_dir / ".backup.lock"):
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
            destination = backups_dir / f"broca-{stamp}-{uuid4().hex[:8]}.sqlite3"
            database.backup(destination)
            snapshots = sorted(
                (
                    path
                    for path in backups_dir.glob("broca-*.sqlite3")
                    if _BACKUP_NAME.fullmatch(path.name)
                    and path != destination
                    and not path.is_symlink()
                    and path.is_file()
                ),
                reverse=True,
            )
            # Always retain the just-created snapshot, even if the clock moved
            # backwards since a previous run.
            for old in snapshots[retain - 1 :]:
                try:
                    old.unlink()
                except OSError:
                    logger.warning("could not remove expired backup %s", old, exc_info=True)
            return destination
    except AlreadyRunningError as exc:
        raise OSError("Another backup is already running") from exc
