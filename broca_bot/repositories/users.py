"""User persistence: creation, profile, self-declared status, bans, search."""

from __future__ import annotations

import sqlite3

from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import DuplicateUserError, wrap_db_errors
from broca_bot.repositories.models import User
from broca_bot.utils.timestamps import utc_now_iso


class UsersRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @wrap_db_errors
    def create(
        self,
        telegram_id: int,
        *,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> User:
        """Insert a new user. Raises ``DuplicateUserError`` if the ID exists."""
        now = utc_now_iso()
        try:
            with self._db.transaction() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO users
                        (telegram_id, username, first_name, last_name,
                         created_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (telegram_id, username, first_name, last_name, now, now),
                )
                return self._get_by_id(conn, cursor.lastrowid)
        except sqlite3.IntegrityError as exc:
            raise DuplicateUserError(
                f"A user with telegram_id={telegram_id} already exists."
            ) from exc

    @wrap_db_errors
    def get_or_create(
        self,
        telegram_id: int,
        *,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> User:
        """Return the existing user or create one; refresh profile + last seen."""
        now = utc_now_iso()
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO users
                    (telegram_id, username, first_name, last_name,
                     created_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    username     = COALESCE(excluded.username, users.username),
                    first_name   = COALESCE(excluded.first_name, users.first_name),
                    last_name    = COALESCE(excluded.last_name, users.last_name),
                    last_seen_at = excluded.last_seen_at
                """,
                (telegram_id, username, first_name, last_name, now, now),
            )
            row = conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
            return User.from_row(row)

    @wrap_db_errors
    def get_by_telegram_id(self, telegram_id: int) -> User | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
            return User.from_row(row) if row else None

    @wrap_db_errors
    def get_by_id(self, user_id: int) -> User | None:
        with self._db.connection() as conn:
            return self._get_by_id(conn, user_id)

    @wrap_db_errors
    def touch_last_seen(self, telegram_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE users SET last_seen_at = ? WHERE telegram_id = ?",
                (utc_now_iso(), telegram_id),
            )

    @wrap_db_errors
    def set_student_status(self, telegram_id: int, is_student: bool | None) -> None:
        """Record the self-declared student status (None resets to unknown)."""
        value = None if is_student is None else int(is_student)
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE users SET is_isfahan_student = ? WHERE telegram_id = ?",
                (value, telegram_id),
            )

    @wrap_db_errors
    def ban(self, telegram_id: int, reason: str | None = None) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE users
                SET is_banned = 1, ban_reason = ?, banned_at = ?
                WHERE telegram_id = ?
                """,
                (reason, utc_now_iso(), telegram_id),
            )

    @wrap_db_errors
    def unban(self, telegram_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE users
                SET is_banned = 0, ban_reason = NULL, banned_at = NULL
                WHERE telegram_id = ?
                """,
                (telegram_id,),
            )

    @wrap_db_errors
    def search(self, query: str, *, limit: int = 50) -> list[User]:
        pattern = f"%{query}%"
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM users
                WHERE username LIKE ? OR first_name LIKE ? OR last_name LIKE ?
                   OR CAST(telegram_id AS TEXT) LIKE ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (pattern, pattern, pattern, pattern, limit),
            ).fetchall()
            return [User.from_row(row) for row in rows]

    @wrap_db_errors
    def list_all(self, *, limit: int = 100, offset: int = 0) -> list[User]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM users ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            return [User.from_row(row) for row in rows]

    @wrap_db_errors
    def count(self) -> int:
        with self._db.connection() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    @staticmethod
    def _get_by_id(conn: sqlite3.Connection, user_id: int) -> User:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return User.from_row(row)
