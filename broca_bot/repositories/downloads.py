"""Download tracking: append-only log plus a denormalized per-document counter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import wrap_db_errors
from broca_bot.repositories.models import Document, Download
from broca_bot.utils.timestamps import utc_now_iso


@dataclass(frozen=True)
class RecentDownload:
    """A download joined with the document title and downloading user."""

    id: int
    user_telegram_id: int
    username: str | None
    first_name: str | None
    document_id: int
    document_title: str
    downloaded_at: str


@dataclass(frozen=True)
class DownloadPeriodCounts:
    """Download totals for rolling windows plus the all-time total."""

    last_day: int
    last_week: int
    last_month: int
    total: int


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
    def period_counts(self) -> DownloadPeriodCounts:
        """Downloads in the last 24 hours / 7 days / 30 days (UTC).

        Uses SQLite's ``datetime('now')`` against the ISO-8601 timestamps written
        by :func:`utc_now_iso`; the first 19 characters compare lexicographically.
        """
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT
                  COALESCE(SUM(substr(downloaded_at, 1, 19) >=
                      strftime('%Y-%m-%dT%H:%M:%S', 'now', '-1 day')), 0)   AS day,
                  COALESCE(SUM(substr(downloaded_at, 1, 19) >=
                      strftime('%Y-%m-%dT%H:%M:%S', 'now', '-7 days')), 0)  AS week,
                  COALESCE(SUM(substr(downloaded_at, 1, 19) >=
                      strftime('%Y-%m-%dT%H:%M:%S', 'now', '-30 days')), 0) AS month,
                  COUNT(*) AS total
                FROM downloads
                """
            ).fetchone()
            return DownloadPeriodCounts(
                last_day=int(row["day"]),
                last_week=int(row["week"]),
                last_month=int(row["month"]),
                total=int(row["total"]),
            )

    @wrap_db_errors
    def recent(
        self, *, limit: int = 10, offset: int = 0
    ) -> list[RecentDownload]:
        """Newest downloads with their document/user labels (one JOIN query).

        Recent-activity feed: rows come back already labelled, so rendering a
        page never needs a second lookup per row.
        """
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT dl.id            AS id,
                       u.telegram_id    AS user_telegram_id,
                       u.username       AS username,
                       u.first_name     AS first_name,
                       d.id             AS document_id,
                       d.title          AS document_title,
                       dl.downloaded_at AS downloaded_at
                FROM downloads dl
                JOIN users u     ON u.id = dl.user_id
                JOIN documents d ON d.id = dl.document_id
                ORDER BY dl.downloaded_at DESC, dl.id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
            return [
                RecentDownload(
                    id=int(row["id"]),
                    user_telegram_id=int(row["user_telegram_id"]),
                    username=row["username"],
                    first_name=row["first_name"],
                    document_id=int(row["document_id"]),
                    document_title=row["document_title"],
                    downloaded_at=row["downloaded_at"],
                )
                for row in rows
            ]

    @wrap_db_errors
    def count(self) -> int:
        """All-time download rows (one aggregate row)."""
        with self._db.connection() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0])

    @wrap_db_errors
    def daily_counts(self, *, days: int = 7) -> list[tuple[str, int]]:
        """Downloads per UTC day for the last *days* days, oldest first.

        SQLite does the grouping; Python only fills the gaps for days with no
        downloads so the chart has a stable length.
        """
        days = max(1, int(days))
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT substr(downloaded_at, 1, 10) AS day, COUNT(*) AS total
                FROM downloads
                WHERE substr(downloaded_at, 1, 19) >=
                      strftime('%Y-%m-%dT%H:%M:%S', 'now', ?)
                GROUP BY day
                ORDER BY day
                """,
                (f"-{days - 1} days",),
            ).fetchall()
            counts = {row["day"]: int(row["total"]) for row in rows}
        today = datetime.now(UTC).date()
        return [
            ((day := (today - timedelta(days=offset)).isoformat()), counts.get(day, 0))
            for offset in range(days - 1, -1, -1)
        ]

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
