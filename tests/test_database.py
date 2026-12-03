"""Database initialization, pragmas, and fresh-install behavior."""

from __future__ import annotations

import pytest

from broca_bot.repositories import create_repositories
from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import IntegrityViolationError

EXPECTED_TABLES = {
    "users", "categories", "documents", "downloads", "admin_actions", "bot_settings",
}


def test_initialize_creates_all_tables(db):
    with db.connection() as conn:
        names = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert EXPECTED_TABLES <= names


def test_wal_mode_enabled(db):
    with db.connection() as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert mode.lower() == "wal"


def test_foreign_keys_enabled(db):
    with db.connection() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_busy_timeout_set(db):
    with db.connection() as conn:
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_schema_version(db):
    assert db.schema_version() == 2


def test_initialize_is_idempotent_and_preserves_data(tmp_path):
    path = tmp_path / "broca.sqlite3"
    database = Database(path)
    database.initialize()
    repos = create_repositories(database)
    repos.users.create(111, first_name="Ali")

    database.initialize()  # re-run must not drop data or raise
    assert repos.users.get_by_telegram_id(111) is not None
    assert database.schema_version() == 2


def test_migration_v1_to_v2_adds_content_hash(tmp_path):
    """An existing v1 database gains documents.content_hash without data loss."""
    import sqlite3

    path = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            description TEXT, parent_id INTEGER, sort_order INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT,
            file_name TEXT NOT NULL, stored_file_path TEXT NOT NULL, file_extension TEXT,
            mime_type TEXT, file_size INTEGER NOT NULL DEFAULT 0,
            category_id INTEGER NOT NULL, material_type TEXT NOT NULL DEFAULT 'other',
            access_level TEXT NOT NULL DEFAULT 'isfahan_students', uploader_admin_id INTEGER,
            download_count INTEGER NOT NULL DEFAULT 0, is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        INSERT INTO categories (name, created_at, updated_at) VALUES ('c', 't', 't');
        INSERT INTO documents (title, file_name, stored_file_path, category_id, created_at,
            updated_at) VALUES ('old', 'old.pdf', 'old.pdf', 1, 't', 't');
        PRAGMA user_version = 1;
        """
    )
    conn.commit()
    conn.close()

    database = Database(path)
    database.initialize()
    assert database.schema_version() == 2
    repos = create_repositories(database)
    document = repos.documents.get_by_id(1)
    assert document is not None and document.title == "old"
    assert document.content_hash is None
    with database.connection() as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(documents)")}
    assert "content_hash" in columns


def test_fresh_install_works_without_manual_sql(tmp_path):
    database = Database(tmp_path / "brand-new" / "broca.sqlite3")
    database.initialize()
    repos = create_repositories(database)
    category = repos.categories.create("علوم پایه")
    document = repos.documents.create(
        title="جزوه", file_name="a.pdf", stored_file_path="a.pdf", category_id=category.id
    )
    user = repos.users.create(111)
    repos.downloads.record_download(user.id, document.id)
    assert repos.documents.get_by_id(document.id).download_count == 1


def test_foreign_key_enforced(repos):
    with pytest.raises(IntegrityViolationError):
        repos.documents.create(
            title="x", file_name="x.pdf", stored_file_path="x.pdf", category_id=9999
        )


def test_transaction_rolls_back_on_error(db):
    repos = create_repositories(db)
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            conn.execute(
                "INSERT INTO users (telegram_id, created_at) VALUES (?, ?)",
                (555, "2026-01-01T00:00:00.000+00:00"),
            )
            raise RuntimeError("force rollback")
    assert repos.users.get_by_telegram_id(555) is None
