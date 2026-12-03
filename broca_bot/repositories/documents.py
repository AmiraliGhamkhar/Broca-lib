"""Document persistence and access-level filtering."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from broca_bot.repositories.categories import category_is_visible
from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import (
    CategoryValidationError,
    DuplicateDocumentError,
    wrap_db_errors,
)
from broca_bot.repositories.models import Document
from broca_bot.utils.formatting import human_size
from broca_bot.utils.sql import contains_pattern
from broca_bot.utils.timestamps import utc_now_iso

MATERIAL_TYPES = ("lecture_notes", "book", "summary", "review", "other")
ACCESS_LEVELS = ("public", "isfahan_students")


@dataclass(frozen=True)
class DocumentStats:
    """Library-wide document counters, computed by one aggregate query.

    ``public``/``restricted`` and ``total_bytes`` cover **every** document, so
    the catalogue's footprint does not shrink just because an item was
    deactivated; ``active``/``inactive`` carry the serving split.
    """

    total: int
    active: int
    inactive: int
    public: int
    restricted: int
    total_bytes: int

    @property
    def size_label(self) -> str:
        return human_size(self.total_bytes)


@dataclass(frozen=True)
class CategoryDocumentCount:
    """Active documents held by one category (for "documents by category")."""

    category_id: int
    name: str
    document_count: int


class DocumentsRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @wrap_db_errors
    def create(
        self,
        *,
        title: str,
        file_name: str,
        stored_file_path: str,
        category_id: int,
        description: str | None = None,
        file_extension: str | None = None,
        mime_type: str | None = None,
        file_size: int = 0,
        content_hash: str | None = None,
        material_type: str = "other",
        access_level: str = "isfahan_students",
        uploader_admin_id: int | None = None,
        validate_upload: bool = False,
    ) -> Document:
        now = utc_now_iso()
        with self._db.transaction() as conn:
            if validate_upload:
                if not category_is_visible(conn, category_id):
                    raise CategoryValidationError("Upload category is unavailable")
                if (
                    content_hash
                    and conn.execute(
                        "SELECT 1 FROM documents WHERE content_hash = ? LIMIT 1", (content_hash,)
                    ).fetchone()
                ):
                    raise DuplicateDocumentError("Duplicate upload content")
            cursor = conn.execute(
                """
                INSERT INTO documents
                    (title, description, file_name, stored_file_path, file_extension,
                     mime_type, file_size, content_hash, category_id, material_type,
                     access_level, uploader_admin_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    title,
                    description,
                    file_name,
                    stored_file_path,
                    file_extension,
                    mime_type,
                    file_size,
                    content_hash,
                    category_id,
                    material_type,
                    access_level,
                    uploader_admin_id,
                    now,
                    now,
                ),
            )
            assert cursor.lastrowid is not None
            document = self._get(conn, cursor.lastrowid)
            assert document is not None
            return document

    @wrap_db_errors
    def get_by_hash(self, content_hash: str) -> Document | None:
        """First document (active or not) stored with this exact content hash."""
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE content_hash = ? ORDER BY id LIMIT 1",
                (content_hash,),
            ).fetchone()
            return Document.from_row(row) if row else None

    @wrap_db_errors
    def get_by_id(self, document_id: int) -> Document | None:
        with self._db.connection() as conn:
            return self._get(conn, document_id)

    @wrap_db_errors
    def list_by_category(self, category_id: int, *, active_only: bool = True) -> list[Document]:
        sql = "SELECT * FROM documents WHERE category_id = ?"
        if active_only:
            sql += " AND is_active = 1"
        sql += " ORDER BY created_at DESC, id DESC"
        with self._db.connection() as conn:
            rows = conn.execute(sql, (category_id,)).fetchall()
            return [Document.from_row(row) for row in rows]

    @wrap_db_errors
    def list_accessible(
        self,
        is_isfahan_student: bool | None,
        *,
        category_id: int | None = None,
        material_type: str | None = None,
    ) -> list[Document]:
        """Active documents visible to a user with the given self-declared status.

        Students see everything active; everyone else sees only ``public``.
        """
        sql = "SELECT * FROM documents WHERE is_active = 1"
        params: list[object] = []
        if not is_isfahan_student:
            sql += " AND access_level = 'public'"
        if category_id is not None:
            sql += " AND category_id = ?"
            params.append(category_id)
        if material_type is not None:
            sql += " AND material_type = ?"
            params.append(material_type)
        sql += " ORDER BY created_at DESC, id DESC"
        with self._db.connection() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [Document.from_row(row) for row in rows]

    @wrap_db_errors
    def list_all(self, *, active_only: bool = True) -> list[Document]:
        sql = "SELECT * FROM documents"
        if active_only:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY created_at DESC, id DESC"
        with self._db.connection() as conn:
            rows = conn.execute(sql).fetchall()
            return [Document.from_row(row) for row in rows]

    @wrap_db_errors
    def search(self, query: str, *, limit: int = 50) -> list[Document]:
        pattern = contains_pattern(query)
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM documents
                WHERE is_active = 1 AND (title LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (pattern, pattern, limit),
            ).fetchall()
            return [Document.from_row(row) for row in rows]

    @wrap_db_errors
    def set_access_level(self, document_id: int, access_level: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE documents SET access_level = ?, updated_at = ? WHERE id = ?",
                (access_level, utc_now_iso(), document_id),
            )

    @wrap_db_errors
    def set_active(self, document_id: int, is_active: bool) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE documents SET is_active = ?, updated_at = ? WHERE id = ?",
                (int(is_active), utc_now_iso(), document_id),
            )

    @wrap_db_errors
    def update(
        self,
        document_id: int,
        *,
        title: str | None = None,
        description: str | None = None,
        category_id: int | None = None,
        material_type: str | None = None,
    ) -> None:
        fields: list[str] = []
        params: list[object] = []
        for column, value in (
            ("title", title),
            ("description", description),
            ("category_id", category_id),
            ("material_type", material_type),
        ):
            if value is not None:
                fields.append(f"{column} = ?")
                params.append(value)
        if not fields:
            return
        fields.append("updated_at = ?")
        params.append(utc_now_iso())
        params.append(document_id)
        with self._db.transaction() as conn:
            conn.execute(f"UPDATE documents SET {', '.join(fields)} WHERE id = ?", params)

    @wrap_db_errors
    def delete(self, document_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))

    @wrap_db_errors
    def count(self, *, active_only: bool = True) -> int:
        sql = "SELECT COUNT(*) FROM documents"
        if active_only:
            sql += " WHERE is_active = 1"
        with self._db.connection() as conn:
            return int(conn.execute(sql).fetchone()[0])

    @wrap_db_errors
    def stats(self) -> DocumentStats:
        """Document totals by state/access/size — no rows are loaded."""
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*)                                          AS total,
                    COALESCE(SUM(is_active = 1), 0)                    AS active,
                    COALESCE(SUM(is_active = 0), 0)                    AS inactive,
                    COALESCE(SUM(access_level = 'public'), 0)          AS public,
                    COALESCE(SUM(access_level = 'isfahan_students'), 0) AS restricted,
                    COALESCE(SUM(file_size), 0)                        AS total_bytes
                FROM documents
                """
            ).fetchone()
            return DocumentStats(
                total=int(row["total"]),
                active=int(row["active"]),
                inactive=int(row["inactive"]),
                public=int(row["public"]),
                restricted=int(row["restricted"]),
                total_bytes=int(row["total_bytes"]),
            )

    @wrap_db_errors
    def counts_by_category(self) -> list[CategoryDocumentCount]:
        """Active document count per category, ordered by count then name.

        ``LEFT JOIN`` so empty categories appear with zero instead of vanishing.
        """
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT c.id AS category_id, c.name AS name,
                       COUNT(d.id) AS document_count
                FROM categories c
                LEFT JOIN documents d
                       ON d.category_id = c.id AND d.is_active = 1
                GROUP BY c.id
                ORDER BY document_count DESC, c.name
                """
            ).fetchall()
            return [
                CategoryDocumentCount(
                    category_id=int(row["category_id"]),
                    name=row["name"],
                    document_count=int(row["document_count"]),
                )
                for row in rows
            ]

    @staticmethod
    def _get(conn: sqlite3.Connection, document_id: int) -> Document | None:
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        return Document.from_row(row) if row else None
