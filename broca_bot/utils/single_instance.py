"""Cross-process single-instance lock (Linux ``flock``).

Prevents two bot processes from sharing one data directory / Telegram
session, which would corrupt the session and cause update conflicts.
"""

from __future__ import annotations

import errno
import fcntl
import os
import stat
from pathlib import Path
from types import TracebackType


class AlreadyRunningError(Exception):
    """Raised when another process already holds the instance lock."""


class SingleInstanceLock:
    """Context manager acquiring an exclusive, non-blocking ``flock``.

    The lock is released automatically when the process exits, even on
    crashes, so a stale lock file never blocks a restart.
    """

    def __init__(self, lock_path: Path) -> None:
        self._lock_path = lock_path
        self._fd: int | None = None

    def __enter__(self) -> SingleInstanceLock:
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self._lock_path, flags, 0o600)
        try:
            metadata = os.fstat(fd)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                raise OSError(f"Lock path must be an unshared regular file: {self._lock_path}")
            os.fchmod(fd, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN):
                    raise
                raise AlreadyRunningError(
                    f"Another Broca Library instance is already running "
                    f"(lock: {self._lock_path}). Stop it before starting a second one."
                ) from exc
            os.ftruncate(fd, 0)
            os.write(fd, str(os.getpid()).encode("ascii"))
            self._fd = fd
        except BaseException:
            os.close(fd)
            raise
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._fd is not None:
            os.close(self._fd)  # closing the fd releases the flock
            self._fd = None
