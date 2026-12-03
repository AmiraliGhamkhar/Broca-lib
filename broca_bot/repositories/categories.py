"""Hierarchical category persistence (adjacency list via ``parent_id``)."""

from __future__ import annotations

import sqlite3

from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import CategoryValidationError, wrap_db_errors
from broca_bot.repositories.models import Category
from broca_bot.utils.timestamps import utc_now_iso


class CategoriesRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @wrap_db_errors
    def create(
        self,
        name: str,
        *,
        description: str | None = None,
        parent_id: int | None = None,
        sort_order: int = 0,
    ) -> Category:
        now = utc_now_iso()
        with self._db.transaction() as conn:
            self._assert_valid_parent(conn, category_id=None, parent_id=parent_id)
            cursor = conn.execute(
                """
                INSERT INTO categories
                    (name, description, parent_id, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, description, parent_id, sort_order, now, now),
            )
            return self._get(conn, cursor.lastrowid)

    @wrap_db_errors
    def get_by_id(self, category_id: int) -> Category | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM categories WHERE id = ?", (category_id,)
            ).fetchone()
            return Category.from_row(row) if row else None

    @wrap_db_errors
    def list_roots(self, *, active_only: bool = True) -> list[Category]:
        return self._list_children(None, active_only=active_only)

    @wrap_db_errors
    def list_children(self, parent_id: int, *, active_only: bool = True) -> list[Category]:
        return self._list_children(parent_id, active_only=active_only)

    @wrap_db_errors
    def list_all(self, *, active_only: bool = True) -> list[Category]:
        sql = "SELECT * FROM categories"
        if active_only:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY sort_order, name"
        with self._db.connection() as conn:
            rows = conn.execute(sql).fetchall()
            return [Category.from_row(row) for row in rows]

    @wrap_db_errors
    def update(
        self,
        category_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        sort_order: int | None = None,
        is_active: bool | None = None,
    ) -> None:
        fields: list[str] = []
        params: list[object] = []
        if name is not None:
            fields.append("name = ?")
            params.append(name)
        if description is not None:
            fields.append("description = ?")
            params.append(description)
        if sort_order is not None:
            fields.append("sort_order = ?")
            params.append(sort_order)
        if is_active is not None:
            fields.append("is_active = ?")
            params.append(int(is_active))
        if not fields:
            return
        fields.append("updated_at = ?")
        params.append(utc_now_iso())
        params.append(category_id)
        with self._db.transaction() as conn:
            conn.execute(
                f"UPDATE categories SET {', '.join(fields)} WHERE id = ?", params
            )

    @wrap_db_errors
    def set_parent(self, category_id: int, parent_id: int | None) -> None:
        """Re-parent a category, rejecting self-parents and cycles."""
        with self._db.transaction() as conn:
            if self._get(conn, category_id) is None:
                raise CategoryValidationError(f"Category {category_id} does not exist.")
            self._assert_valid_parent(conn, category_id=category_id, parent_id=parent_id)
            conn.execute(
                "UPDATE categories SET parent_id = ?, updated_at = ? WHERE id = ?",
                (parent_id, utc_now_iso(), category_id),
            )

    @wrap_db_errors
    def set_active(self, category_id: int, is_active: bool) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE categories SET is_active = ?, updated_at = ? WHERE id = ?",
                (int(is_active), utc_now_iso(), category_id),
            )

    @wrap_db_errors
    def delete(self, category_id: int) -> None:
        """Hard delete. Fails if the category has children or documents (FK RESTRICT)."""
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    def _list_children(self, parent_id: int | None, *, active_only: bool) -> list[Category]:
        sql = "SELECT * FROM categories WHERE parent_id IS ?"
        if active_only:
            sql += " AND is_active = 1"
        sql += " ORDER BY sort_order, name"
        with self._db.connection() as conn:
            rows = conn.execute(sql, (parent_id,)).fetchall()
            return [Category.from_row(row) for row in rows]

    @staticmethod
    def _get(conn: sqlite3.Connection, category_id: int) -> Category | None:
        row = conn.execute(
            "SELECT * FROM categories WHERE id = ?", (category_id,)
        ).fetchone()
        return Category.from_row(row) if row else None

    @staticmethod
    def _assert_valid_parent(
        conn: sqlite3.Connection, *, category_id: int | None, parent_id: int | None
    ) -> None:
        if parent_id is None:
            return
        if category_id is not None and parent_id == category_id:
            raise CategoryValidationError("A category cannot be its own parent.")
        parent = conn.execute(
            "SELECT id FROM categories WHERE id = ?", (parent_id,)
        ).fetchone()
        if parent is None:
            raise CategoryValidationError(f"Parent category {parent_id} does not exist.")
        # Walk up from the proposed parent; reaching category_id means a cycle.
        if category_id is not None:
            current: int | None = parent_id
            seen: set[int] = set()
            while current is not None:
                if current == category_id:
                    raise CategoryValidationError(
                        "Re-parenting would create a cycle in the category hierarchy."
                    )
                if current in seen:
                    break
                seen.add(current)
                row = conn.execute(
                    "SELECT parent_id FROM categories WHERE id = ?", (current,)
                ).fetchone()
                current = row["parent_id"] if row else None
