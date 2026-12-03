"""Append-only audit log of administrator actions."""

from __future__ import annotations

from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import wrap_db_errors
from broca_bot.repositories.models import AdminAction
from broca_bot.utils.timestamps import utc_now_iso

AUDIT_PAGE_SIZE = 10


class AdminActionsRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @wrap_db_errors
    def record(
        self,
        admin_telegram_id: int,
        action: str,
        *,
        target_id: int | None = None,
        details: str | None = None,
    ) -> AdminAction:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO admin_actions
                    (admin_telegram_id, action, target_id, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (admin_telegram_id, action, target_id, details, utc_now_iso()),
            )
            row = conn.execute(
                "SELECT * FROM admin_actions WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            return AdminAction.from_row(row)

    @wrap_db_errors
    def list_recent(self, *, limit: int = 50) -> list[AdminAction]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM admin_actions ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [AdminAction.from_row(row) for row in rows]

    @wrap_db_errors
    def list_by_admin(self, admin_telegram_id: int, *, limit: int = 50) -> list[AdminAction]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM admin_actions WHERE admin_telegram_id = ?
                ORDER BY created_at DESC, id DESC LIMIT ?
                """,
                (admin_telegram_id, limit),
            ).fetchall()
            return [AdminAction.from_row(row) for row in rows]

    @wrap_db_errors
    def list_page(self, *, limit: int = AUDIT_PAGE_SIZE, offset: int = 0) -> list[AdminAction]:
        """Newest-first page of the audit log (stable ordering by id)."""
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM admin_actions ORDER BY id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            return [AdminAction.from_row(row) for row in rows]

    @wrap_db_errors
    def count(self) -> int:
        with self._db.connection() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM admin_actions").fetchone()[0])
