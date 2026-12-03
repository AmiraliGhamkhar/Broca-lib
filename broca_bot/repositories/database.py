"""SQLite engine: connection management, initialization, and transactions.

Concurrency model
-----------------
* A **fresh connection per operation** — no connection is ever shared between
  async handlers or threads, which avoids sqlite3's thread-affinity pitfalls.
* **WAL** journal mode for concurrent readers alongside a single writer.
* ``BEGIN IMMEDIATE`` for write transactions so writes are serialized and never
  fail with an upgrade deadlock; ``busy_timeout`` makes concurrent writers wait.
* ``foreign_keys`` is enabled on every connection.

Repositories are synchronous; async callers should run them via
``asyncio.to_thread`` so the event loop is never blocked.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from broca_bot.repositories.schema import (
    SCHEMA_SQL,
    SCHEMA_V3_SQL,
    SCHEMA_V4_SQL,
    SCHEMA_VERSION,
)

DEFAULT_BUSY_TIMEOUT_MS = 5000


class Database:
    """Owns the SQLite file path and hands out short-lived connections."""

    def __init__(self, path: Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> None:
        self._path = Path(path)
        self._busy_timeout_ms = busy_timeout_ms

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self._path),
            timeout=self._busy_timeout_ms / 1000.0,
            isolation_level=None,  # autocommit; transactions are explicit
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """A read connection (autocommit). Always closed on exit."""
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """A write transaction: ``BEGIN IMMEDIATE`` … COMMIT / ROLLBACK."""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create the schema on a fresh database; safe to re-run (idempotent).

        Existing databases are migrated forward in place (additive, non-destructive)
        before ``user_version`` is stamped to ``SCHEMA_VERSION``.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA_SQL)
            self._migrate(conn)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        """Apply additive migrations for databases created at an older version."""
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version < 2:
            # v2: documents.content_hash for duplicate detection.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(documents)")}
            if "content_hash" not in columns:
                conn.execute("ALTER TABLE documents ADD COLUMN content_hash TEXT")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents(content_hash)"
            )
        if version < 3:
            # v3: user notes + audit/listing indexes (all idempotent DDL).
            conn.executescript(SCHEMA_V3_SQL)
        if version < 4:
            # v4: covering indexes for the Phase 7 statistics/activity queries.
            conn.executescript(SCHEMA_V4_SQL)

    def schema_version(self) -> int:
        with self.connection() as conn:
            return int(conn.execute("PRAGMA user_version").fetchone()[0])
