"""Download tracking: append-only log plus a denormalized per-document counter."""

from __future__ import annotations

from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import wrap_db_errors
from broca_bot.repositories.models import Document, Download
from broca_bot.utils.timestamps import utc_now_iso


class DownloadsRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @wrap_db_errors
    def record_download(self, user_id: int, document_id: int) -> Download:
        """Log a download and bump the document counter in one atomic transaction."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO downloads (user_id, document_id, downloaded_at) VALUES (?, ?, ?)",
                (user_id, document_id, utc_now_iso()),
            )
            conn.execute(
                "UPDATE documents SET download_count = download_count + 1 WHERE id = ?",
                (document_id,),
            )
            row = conn.execute(
                "SELECT * FROM downloads WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            return Download.from_row(row)

    @wrap_db_errors
    def list_by_user(self, user_id: int, *, limit: int = 100) -> list[Download]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM downloads WHERE user_id = ? ORDER BY downloaded_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            return [Download.from_row(row) for row in rows]

    @wrap_db_errors
    def list_by_document(self, document_id: int, *, limit: int = 100) -> list[Download]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM downloads WHERE document_id = ?
                ORDER BY downloaded_at DESC LIMIT ?
                """,
                (document_id, limit),
            ).fetchall()
            return [Download.from_row(row) for row in rows]

    @wrap_db_errors
    def count_for_document(self, document_id: int) -> int:
        with self._db.connection() as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM downloads WHERE document_id = ?", (document_id,)
                ).fetchone()[0]
            )

    @wrap_db_errors
    def count_for_user(self, user_id: int) -> int:
        with self._db.connection() as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM downloads WHERE user_id = ?", (user_id,)
                ).fetchone()[0]
            )

    @wrap_db_errors
    def top_documents(self, *, limit: int = 10) -> list[Document]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM documents
                WHERE is_active = 1
                ORDER BY download_count DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [Document.from_row(row) for row in rows]
