"""SQLite engine: short-lived connections, atomic migrations and online backups.

Every operation owns its connection. WAL permits concurrent readers; write
transactions use BEGIN IMMEDIATE and a busy timeout to serialize writers.
Foreign keys are enabled on every connection. Async callers use ``to_thread``.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from broca_bot.repositories.schema import (
    SCHEMA_SQL,
    SCHEMA_V3_SQL,
    SCHEMA_V4_SQL,
    SCHEMA_VERSION,
)
from broca_bot.utils.paths import secure_file

DEFAULT_BUSY_TIMEOUT_MS = 5000


def _execute_script(conn: sqlite3.Connection, script: str) -> None:
    """Execute DDL without ``executescript``'s implicit transaction commit."""
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            conn.execute(statement)
            statement = ""
    if statement.strip() and not all(
        not line.strip() or line.lstrip().startswith("--") for line in statement.splitlines()
    ):
        raise sqlite3.OperationalError("Incomplete schema statement")


class Database:
    """Owns the SQLite path and hands out short-lived, configured connections."""

    def __init__(self, path: Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> None:
        self._path = Path(path)
        self._busy_timeout_ms = busy_timeout_ms

    @property
    def path(self) -> Path:
        return self._path

    def _secure_files(self) -> None:
        for suffix in ("", "-journal", "-wal", "-shm"):
            secure_file(self._path.with_name(self._path.name + suffix))

    def _connect(self) -> sqlite3.Connection:
        self._secure_files()
        conn = sqlite3.connect(
            str(self._path),
            timeout=self._busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(f"PRAGMA busy_timeout = {int(self._busy_timeout_ms)}")
            conn.execute("PRAGMA synchronous = NORMAL")
            self._secure_files()
        except BaseException:
            conn.close()
            raise
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """A read connection (autocommit), always closed on exit."""
        conn = self._connect()
        try:
            yield conn
        finally:
            try:
                self._secure_files()
            finally:
                conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """A write transaction: BEGIN IMMEDIATE, then COMMIT or ROLLBACK."""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            try:
                self._secure_files()
            finally:
                conn.close()

    def initialize(self) -> None:
        """Initialize or migrate the database atomically; safe to repeat."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise sqlite3.OperationalError("Could not enable SQLite WAL mode")
        with self.transaction() as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise sqlite3.DatabaseError(
                    f"Database schema version {version} is newer than supported {SCHEMA_VERSION}"
                )
            _execute_script(conn, SCHEMA_SQL)
            self._migrate(conn)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        """Apply additive migrations inside the caller's transaction."""
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version < 2:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(documents)")}
            if "content_hash" not in columns:
                conn.execute("ALTER TABLE documents ADD COLUMN content_hash TEXT")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents(content_hash)")
        if version < 3:
            _execute_script(conn, SCHEMA_V3_SQL)
        if version < 4:
            _execute_script(conn, SCHEMA_V4_SQL)

    def schema_version(self) -> int:
        with self.connection() as conn:
            return int(conn.execute("PRAGMA user_version").fetchone()[0])

    def integrity_check(self) -> list[str]:
        """Return SQLite's integrity-check messages (normally just ``['ok']``)."""
        with self.connection() as conn:
            return [str(row[0]) for row in conn.execute("PRAGMA integrity_check")]

    def checkpoint(self) -> tuple[int, int, int]:
        """Checkpoint the WAL on shutdown; the busy result is reported to callers."""
        with self.connection() as conn:
            row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            return int(row[0]), int(row[1]), int(row[2])

    def backup(self, destination: Path) -> Path:
        """Write a consistent online snapshot, including committed WAL contents.

        Build it in a private temporary file and atomically publish it only after
        SQLite's integrity check succeeds. The source may remain in active use.
        """
        destination = Path(destination)
        if destination.resolve() == self._path.resolve():
            raise ValueError("Backup destination must differ from the database")
        # A typo in BROCA_DATA_DIR must not silently create a successful-looking
        # empty backup, and backup itself must not initialize or migrate data.
        if not self._path.is_file() or self._path.stat().st_size == 0:
            raise FileNotFoundError(f"Database is missing or empty: {self._path}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".broca-backup-", suffix=".tmp", dir=destination.parent)
        os.close(fd)
        temporary = Path(name)
        try:
            with self.connection() as source, closing(sqlite3.connect(str(temporary))) as target:
                source.backup(target)
                result = [str(row[0]) for row in target.execute("PRAGMA integrity_check")]
                if result != ["ok"]:
                    raise sqlite3.DatabaseError(
                        "Backup failed integrity check: " + ", ".join(result)
                    )
                if target.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise sqlite3.DatabaseError("Backup failed foreign-key check")
            secure_file(temporary)
            os.replace(temporary, destination)
            secure_file(destination)
            return destination
        finally:
            temporary.unlink(missing_ok=True)
