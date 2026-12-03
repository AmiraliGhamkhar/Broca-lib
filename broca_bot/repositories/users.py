"""User persistence: creation, profile, self-declared status, bans, search."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import DuplicateUserError, wrap_db_errors
from broca_bot.repositories.models import User, UserNote
from broca_bot.utils.sql import contains_pattern
from broca_bot.utils.timestamps import utc_now_iso


@dataclass(frozen=True)
class UserStats:
    """Aggregate user counters for the admin statistics screen.

    Every field is computed by one SQL aggregate query — no table is ever loaded
    into Python to count it.
    """

    total: int
    students: int
    others: int
    unknown: int
    banned: int
    active_last_day: int
    active_last_week: int
    active_last_month: int
    registered_last_day: int
    registered_last_week: int
    banned_last_week: int


# Rolling activity windows, evaluated by SQLite in UTC (the clock every stored
# timestamp is written with). The bounds are fixed SQL literals — a bound
# parameter cannot carry an expression — so they come from this constant map
# rather than from user input.
WINDOW_SQL = {
    "day": "strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 day')",
    "week": "strftime('%Y-%m-%dT%H:%M:%S', 'now', '-7 days')",
    "month": "strftime('%Y-%m-%dT%H:%M:%S', 'now', '-30 days')",
}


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
                assert cursor.lastrowid is not None
                user = self._get_by_id(conn, cursor.lastrowid)
                assert user is not None
                return user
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
    def touch_last_seen_if_stale(self, telegram_id: int, *, minutes: int = 30) -> None:
        """Refresh ``last_seen_at`` only when it is older than *minutes*.

        Activity statistics read this column, but writing it on every button
        press would turn browsing into a stream of write transactions. The
        ``WHERE`` clause makes the common case a no-op, so the clock stays
        accurate to the half hour at a fraction of the cost.
        """
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE users SET last_seen_at = ?
                WHERE telegram_id = ?
                  AND (last_seen_at IS NULL
                       OR substr(last_seen_at, 1, 19) <
                          strftime('%Y-%m-%dT%H:%M:%S', 'now', ?))
                """,
                (utc_now_iso(), telegram_id, f"-{int(minutes)} minutes"),
            )

    @wrap_db_errors
    def update_profile(
        self,
        telegram_id: int,
        *,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> None:
        """Refresh profile fields an administrator corrected manually."""
        fields: list[str] = []
        params: list[object] = []
        for column, value in (
            ("username", username),
            ("first_name", first_name),
            ("last_name", last_name),
        ):
            if value is not None:
                fields.append(f"{column} = ?")
                params.append(value)
        if not fields:
            return
        params.append(telegram_id)
        with self._db.transaction() as conn:
            conn.execute(f"UPDATE users SET {', '.join(fields)} WHERE telegram_id = ?", params)

    @wrap_db_errors
    def set_student_status(self, telegram_id: int, is_student: bool | None) -> None:
        """Record an admin override (None resets the status to unknown)."""
        value = None if is_student is None else int(is_student)
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE users SET is_isfahan_student = ? WHERE telegram_id = ?",
                (value, telegram_id),
            )

    @wrap_db_errors
    def answer_student_status_if_unanswered(self, telegram_id: int, is_student: bool) -> bool:
        """Set a self-declaration only while it is unanswered and the user is not banned.

        The predicate is part of the write transaction so a stale button cannot
        overwrite a concurrent administrator override or ban.
        """
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE users SET is_isfahan_student = ?
                WHERE telegram_id = ? AND is_isfahan_student IS NULL AND is_banned = 0
                """,
                (int(is_student), telegram_id),
            )
            return cursor.rowcount == 1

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
        pattern = contains_pattern(query)
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM users
                WHERE username LIKE ? ESCAPE '\\'
                   OR first_name LIKE ? ESCAPE '\\'
                   OR last_name LIKE ? ESCAPE '\\'
                   OR CAST(telegram_id AS TEXT) LIKE ? ESCAPE '\\'
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (pattern, pattern, pattern, pattern, limit),
            ).fetchall()
            return [User.from_row(row) for row in rows]

    @wrap_db_errors
    def search_page(self, query: str, *, limit: int = 20, offset: int = 0) -> list[User]:
        """One page of substring search results (ID, username, first/last name)."""
        pattern = contains_pattern(query)
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM users
                WHERE username LIKE ? ESCAPE '\\'
                   OR first_name LIKE ? ESCAPE '\\'
                   OR last_name LIKE ? ESCAPE '\\'
                   OR CAST(telegram_id AS TEXT) LIKE ? ESCAPE '\\'
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (pattern, pattern, pattern, pattern, limit, offset),
            ).fetchall()
            return [User.from_row(row) for row in rows]

    @wrap_db_errors
    def count_search(self, query: str) -> int:
        """Row count for the same predicate ``search_page`` uses."""
        pattern = contains_pattern(query)
        with self._db.connection() as conn:
            return int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM users
                    WHERE username LIKE ? ESCAPE '\\'
                   OR first_name LIKE ? ESCAPE '\\'
                   OR last_name LIKE ? ESCAPE '\\'
                       OR CAST(telegram_id AS TEXT) LIKE ? ESCAPE '\\'
                    """,
                    (pattern, pattern, pattern, pattern),
                ).fetchone()[0]
            )

    @wrap_db_errors
    def find_by_username(self, username: str) -> User | None:
        """Case-insensitive exact username match (Telegram usernames are unique)."""
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE ORDER BY id DESC LIMIT 1",
                (username.lstrip("@").strip(),),
            ).fetchone()
            return User.from_row(row) if row else None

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

    @wrap_db_errors
    def stats(self) -> UserStats:
        """All user counters in a single aggregate query.

        Activity windows compare stored ISO timestamps (``YYYY-MM-DDTHH:MM:SS``)
        against ``strftime('now', '-N days')``, which SQLite evaluates in UTC —
        the same clock the timestamps are written with.
        """
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*)                                              AS total,
                    COALESCE(SUM(is_isfahan_student = 1), 0)              AS students,
                    COALESCE(SUM(is_isfahan_student = 0), 0)              AS others,
                    COALESCE(SUM(is_isfahan_student IS NULL), 0)          AS unknown,
                    COALESCE(SUM(is_banned = 1), 0)                       AS banned,
                    COALESCE(SUM(
                        substr(last_seen_at, 1, 19) >= {day}), 0)          AS active_day,
                    COALESCE(SUM(
                        substr(last_seen_at, 1, 19) >= {week}), 0)         AS active_week,
                    COALESCE(SUM(
                        substr(last_seen_at, 1, 19) >= {month}), 0)        AS active_month,
                    COALESCE(SUM(
                        substr(created_at, 1, 19) >= {day}), 0)            AS new_day,
                    COALESCE(SUM(
                        substr(created_at, 1, 19) >= {week}), 0)           AS new_week,
                    COALESCE(SUM(
                        is_banned = 1
                        AND substr(banned_at, 1, 19) >= {week}), 0)        AS banned_week
                FROM users
                """.format(**WINDOW_SQL)
            ).fetchone()
            return UserStats(
                total=int(row["total"]),
                students=int(row["students"]),
                others=int(row["others"]),
                unknown=int(row["unknown"]),
                banned=int(row["banned"]),
                active_last_day=int(row["active_day"]),
                active_last_week=int(row["active_week"]),
                active_last_month=int(row["active_month"]),
                registered_last_day=int(row["new_day"]),
                registered_last_week=int(row["new_week"]),
                banned_last_week=int(row["banned_week"]),
            )

    @wrap_db_errors
    def list_page(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        banned_only: bool = False,
        students_only: bool = False,
    ) -> list[User]:
        sql = "SELECT * FROM users WHERE 1 = 1"
        params: list[object] = []
        if banned_only:
            sql += " AND is_banned = 1"
        if students_only:
            sql += " AND is_isfahan_student = 1"
        sql += " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self._db.connection() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [User.from_row(row) for row in rows]

    @wrap_db_errors
    def count_filtered(self, *, banned_only: bool = False, students_only: bool = False) -> int:
        sql = "SELECT COUNT(*) FROM users WHERE 1 = 1"
        if banned_only:
            sql += " AND is_banned = 1"
        if students_only:
            sql += " AND is_isfahan_student = 1"
        with self._db.connection() as conn:
            return int(conn.execute(sql).fetchone()[0])

    # --- admin notes --------------------------------------------------------

    @wrap_db_errors
    def get_note(self, user_id: int) -> UserNote | None:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM user_notes WHERE user_id = ?", (user_id,)).fetchone()
            return UserNote.from_row(row) if row else None

    @wrap_db_errors
    def set_note(self, user_id: int, note: str, *, updated_by: int) -> UserNote:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO user_notes (user_id, note, updated_by, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    note = excluded.note,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """,
                (user_id, note, updated_by, utc_now_iso()),
            )
            row = conn.execute("SELECT * FROM user_notes WHERE user_id = ?", (user_id,)).fetchone()
            return UserNote.from_row(row)

    @wrap_db_errors
    def delete_note(self, user_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM user_notes WHERE user_id = ?", (user_id,))

    @staticmethod
    def _get_by_id(conn: sqlite3.Connection, user_id: int) -> User | None:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return User.from_row(row) if row else None
