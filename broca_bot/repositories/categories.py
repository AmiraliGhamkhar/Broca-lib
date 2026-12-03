"""Hierarchical category persistence (adjacency list via ``parent_id``)."""

from __future__ import annotations

import sqlite3

from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import (
    CategoryValidationError,
    DuplicateCategoryError,
    wrap_db_errors,
)
from broca_bot.repositories.models import Category, CategorySummary
from broca_bot.utils.timestamps import utc_now_iso


def category_is_visible(conn: sqlite3.Connection, category_id: int) -> bool:
    """Check the complete active chain; cycles and missing roots fail closed."""
    row = conn.execute(
        """
        WITH RECURSIVE chain(id, parent_id, is_active) AS (
            SELECT id, parent_id, is_active FROM categories WHERE id = ?
            UNION
            SELECT c.id, c.parent_id, c.is_active
            FROM categories c JOIN chain ON c.id = chain.parent_id
        )
        SELECT COUNT(*) AS depth,
               COALESCE(MIN(is_active), 0) AS all_active,
               COALESCE(MAX(parent_id IS NULL), 0) AS has_root
        FROM chain
        """,
        (category_id,),
    ).fetchone()
    return bool(row["depth"]) and bool(row["all_active"]) and bool(row["has_root"])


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
            self._assert_unique_sibling(conn, name, parent_id)
            cursor = conn.execute(
                """
                INSERT INTO categories
                    (name, description, parent_id, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, description, parent_id, sort_order, now, now),
            )
            assert cursor.lastrowid is not None
            category = self._get(conn, cursor.lastrowid)
            assert category is not None
            return category

    @wrap_db_errors
    def get_by_id(self, category_id: int) -> Category | None:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
            return Category.from_row(row) if row else None

    @wrap_db_errors
    def is_visible(self, category_id: int) -> bool:
        """Whether a category and **every ancestor** exist and are active.

        One recursive-CTE query, so "is this document reachable in the library?"
        is answered by the database rather than by trusting the caller. A
        deactivated parent hides its whole subtree from users, so a document
        filed under it must not be deliverable even by direct ID.
        """
        with self._db.connection() as conn:
            return category_is_visible(conn, category_id)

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
            current = self._get(conn, category_id)
            if current is not None and (name is not None or is_active is True):
                will_be_active = is_active if is_active is not None else current.is_active
                if will_be_active:
                    self._assert_unique_sibling(
                        conn,
                        name if name is not None else current.name,
                        current.parent_id,
                        exclude_id=category_id,
                    )
            conn.execute(f"UPDATE categories SET {', '.join(fields)} WHERE id = ?", params)

    @wrap_db_errors
    def set_parent(self, category_id: int, parent_id: int | None) -> None:
        """Re-parent a category, rejecting self-parents and cycles."""
        with self._db.transaction() as conn:
            current = self._get(conn, category_id)
            if current is None:
                raise CategoryValidationError(f"Category {category_id} does not exist.")
            self._assert_valid_parent(conn, category_id=category_id, parent_id=parent_id)
            if current.is_active:
                self._assert_unique_sibling(conn, current.name, parent_id, exclude_id=category_id)
            conn.execute(
                "UPDATE categories SET parent_id = ?, updated_at = ? WHERE id = ?",
                (parent_id, utc_now_iso(), category_id),
            )

    @wrap_db_errors
    def set_active(self, category_id: int, is_active: bool) -> None:
        with self._db.transaction() as conn:
            current = self._get(conn, category_id)
            if is_active and current is not None:
                self._assert_unique_sibling(
                    conn, current.name, current.parent_id, exclude_id=category_id
                )
            conn.execute(
                "UPDATE categories SET is_active = ?, updated_at = ? WHERE id = ?",
                (int(is_active), utc_now_iso(), category_id),
            )

    @wrap_db_errors
    def delete(self, category_id: int) -> None:
        """Hard delete. Fails if the category has children or documents (FK RESTRICT)."""
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    @wrap_db_errors
    def nickname_exists(
        self, name: str, parent_id: int | None, *, exclude_id: int | None = None
    ) -> bool:
        """Whether an active sibling in the same parent already uses *name*.

        Sibling names are compared case-insensitively (after trimming) so the
        admin panel cannot create two indistinguishable entries under one parent.
        """
        with self._db.connection() as conn:
            return self._sibling_name_exists(conn, name, parent_id, exclude_id=exclude_id)

    @staticmethod
    def _sibling_name_exists(
        conn: sqlite3.Connection, name: str, parent_id: int | None, *, exclude_id: int | None = None
    ) -> bool:
        sql = "SELECT id, name FROM categories WHERE parent_id IS ? AND is_active = 1"
        params: list[object] = [parent_id]
        if exclude_id is not None:
            sql += " AND id <> ?"
            params.append(exclude_id)
        wanted = name.strip().casefold()
        return any(row["name"].strip().casefold() == wanted for row in conn.execute(sql, params))

    @classmethod
    def _assert_unique_sibling(
        cls,
        conn: sqlite3.Connection,
        name: str,
        parent_id: int | None,
        *,
        exclude_id: int | None = None,
    ) -> None:
        # BEGIN IMMEDIATE surrounds both check and write, including other admins.
        if cls._sibling_name_exists(conn, name, parent_id, exclude_id=exclude_id):
            raise DuplicateCategoryError("An active sibling already has this name.")

    @wrap_db_errors
    def document_counts(self, category_id: int) -> tuple[int, int]:
        """``(total, active)`` documents directly assigned to a category."""
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END), 0) AS active
                FROM documents WHERE category_id = ?
                """,
                (category_id,),
            ).fetchone()
            return int(row["total"]), int(row["active"])

    @wrap_db_errors
    def subtree_document_counts(self, category_id: int) -> tuple[int, int]:
        """``(total, active)`` documents in the category **and all descendants**."""
        sql = """
            WITH RECURSIVE subtree(id) AS (
                SELECT id FROM categories WHERE id = ?
                UNION
                SELECT c.id FROM categories c JOIN subtree s ON c.parent_id = s.id
            )
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN d.is_active = 1 THEN 1 ELSE 0 END), 0) AS active
            FROM documents d WHERE d.category_id IN (SELECT id FROM subtree)
        """
        with self._db.connection() as conn:
            row = conn.execute(sql, (category_id,)).fetchone()
            return int(row["total"]), int(row["active"])

    @wrap_db_errors
    def children_count(self, category_id: int) -> int:
        with self._db.connection() as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM categories WHERE parent_id = ?", (category_id,)
                ).fetchone()[0]
            )

    @wrap_db_errors
    def stats(self) -> tuple[int, int, int]:
        """(total, active, inactive) category counts in one aggregate query."""
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(is_active = 1), 0) AS active,
                       COALESCE(SUM(is_active = 0), 0) AS inactive
                FROM categories
                """
            ).fetchone()
            return int(row["total"]), int(row["active"]), int(row["inactive"])

    @wrap_db_errors
    def list_summaries(self) -> list[CategorySummary]:
        """All categories with direct document and child counts in one query."""
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COALESCE(d.total, 0) AS doc_total,
                       COALESCE(d.active, 0) AS doc_active,
                       COALESCE(ch.total, 0) AS children_total
                FROM categories c
                LEFT JOIN (
                    SELECT category_id, COUNT(*) AS total, SUM(is_active = 1) AS active
                    FROM documents GROUP BY category_id
                ) d ON d.category_id = c.id
                LEFT JOIN (
                    SELECT parent_id, COUNT(*) AS total
                    FROM categories WHERE parent_id IS NOT NULL GROUP BY parent_id
                ) ch ON ch.parent_id = c.id
                ORDER BY c.sort_order, c.name
                """
            ).fetchall()
            return [
                CategorySummary(
                    category=Category.from_row(row),
                    doc_total=int(row["doc_total"]),
                    doc_active=int(row["doc_active"]),
                    children_total=int(row["children_total"]),
                )
                for row in rows
            ]

    @wrap_db_errors
    def summary(self, category_id: int) -> CategorySummary | None:
        """A single read combining the category with the counts admins need."""
        with self._db.connection() as conn:
            category = self._get(conn, category_id)
            if category is None:
                return None
            row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END), 0) AS active
                FROM documents WHERE category_id = ?
                """,
                (category_id,),
            ).fetchone()
            children = int(
                conn.execute(
                    "SELECT COUNT(*) FROM categories WHERE parent_id = ?", (category_id,)
                ).fetchone()[0]
            )
            return CategorySummary(
                category=category,
                doc_total=int(row["total"]),
                doc_active=int(row["active"]),
                children_total=children,
            )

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
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        return Category.from_row(row) if row else None

    @staticmethod
    def _assert_valid_parent(
        conn: sqlite3.Connection, *, category_id: int | None, parent_id: int | None
    ) -> None:
        if parent_id is None:
            return
        if category_id is not None and parent_id == category_id:
            raise CategoryValidationError("A category cannot be its own parent.")
        parent = conn.execute("SELECT id FROM categories WHERE id = ?", (parent_id,)).fetchone()
        if parent is None:
            raise CategoryValidationError(f"Parent category {parent_id} does not exist.")
        # Walk up from the proposed parent, refusing existing corruption too.
        current: int | None = parent_id
        seen: set[int] = set()
        while current is not None:
            if category_id is not None and current == category_id:
                raise CategoryValidationError(
                    "Re-parenting would create a cycle in the category hierarchy."
                )
            if current in seen:
                raise CategoryValidationError("Parent hierarchy already contains a cycle.")
            seen.add(current)
            row = conn.execute(
                "SELECT parent_id FROM categories WHERE id = ?", (current,)
            ).fetchone()
            if row is None:
                raise CategoryValidationError("Parent hierarchy contains a missing category.")
            current = row["parent_id"]
