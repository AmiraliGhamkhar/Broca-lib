"""Key/value bot settings stored in SQLite."""

from __future__ import annotations

from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import wrap_db_errors
from broca_bot.utils.timestamps import utc_now_iso


class BotSettingsRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    @wrap_db_errors
    def get(self, key: str, default: str | None = None) -> str | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT value FROM bot_settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row else default

    @wrap_db_errors
    def set(self, key: str, value: str) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO bot_settings (key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, utc_now_iso()),
            )

    @wrap_db_errors
    def delete(self, key: str) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM bot_settings WHERE key = ?", (key,))

    @wrap_db_errors
    def get_all(self) -> dict[str, str | None]:
        with self._db.connection() as conn:
            rows = conn.execute("SELECT key, value FROM bot_settings").fetchall()
            return {row["key"]: row["value"] for row in rows}
