"""Database initialization, pragmas, and fresh-install behavior."""

from __future__ import annotations

import pytest

from broca_bot.repositories import create_repositories
from broca_bot.repositories.database import Database
from broca_bot.repositories.errors import IntegrityViolationError

EXPECTED_TABLES = {
    "users",
    "categories",
    "documents",
    "downloads",
    "admin_actions",
    "bot_settings",
}


def test_initialize_creates_all_tables(db):
    with db.connection() as conn:
        names = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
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
    assert db.schema_version() == 4


def test_initialize_is_idempotent_and_preserves_data(tmp_path):
    path = tmp_path / "broca.sqlite3"
    database = Database(path)
    database.initialize()
    repos = create_repositories(database)
    repos.users.create(111, first_name="Ali")

    database.initialize()  # re-run must not drop data or raise
    assert repos.users.get_by_telegram_id(111) is not None
    assert database.schema_version() == 4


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
    assert database.schema_version() == 4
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
    stored = repos.documents.get_by_id(document.id)
    assert stored is not None and stored.download_count == 1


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


def test_migration_v2_to_v3_adds_user_notes_and_indexes(tmp_path):
    """A v2 database gains user_notes + audit indexes without data loss."""
    path = tmp_path / "v2.sqlite3"
    database = Database(path)
    database.initialize()
    repos = create_repositories(database)
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="old", file_name="old.pdf", stored_file_path="old.pdf", category_id=category.id
    )
    # Simulate a database created before Phase 6.
    with database.connection() as conn:
        conn.execute("DROP TABLE user_notes")
        conn.execute("DROP INDEX idx_admin_actions_action")
        conn.execute("DROP INDEX idx_documents_category_active")
        conn.execute("PRAGMA user_version = 2")

    database.initialize()  # re-run migrates forward
    assert database.schema_version() == 4
    stored = repos.documents.get_by_id(document.id)
    assert stored is not None and stored.title == "old"
    user = repos.users.create(111)
    repos.users.set_note(user.id, "یادداشت", updated_by=1)
    note = repos.users.get_note(user.id)
    assert note is not None and note.note == "یادداشت"
    with database.connection() as conn:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        indexes = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
    assert "user_notes" in tables
    assert {"idx_admin_actions_action", "idx_documents_category_active"} <= indexes


def test_schema_exposes_category_management_aggregates(repos):
    """Sibling-name checks + document/child counts used by the admin panel."""
    root = repos.categories.create("علوم پایه")
    child = repos.categories.create("ترم اول", parent_id=root.id)
    repos.documents.create(
        title="a", file_name="a.pdf", stored_file_path="a.pdf", category_id=child.id
    )
    inactive = repos.documents.create(
        title="b", file_name="b.pdf", stored_file_path="b.pdf", category_id=child.id
    )
    repos.documents.set_active(inactive.id, False)

    assert repos.categories.nickname_exists("علوم پایه", None) is True
    assert repos.categories.nickname_exists("علوم  پایه", None) is False
    assert repos.categories.nickname_exists("علوم پایه", None, exclude_id=root.id) is False
    assert repos.categories.document_counts(child.id) == (2, 1)
    assert repos.categories.subtree_document_counts(root.id) == (2, 1)
    assert repos.categories.children_count(root.id) == 1
    summary = repos.categories.summary(root.id)
    assert summary.doc_total == 0 and summary.children_total == 1
    assert repos.categories.summary(999999) is None


def test_migration_v3_to_v4_adds_activity_indexes(tmp_path):
    """A v3 database gains the Phase 7 aggregation indexes, data intact."""
    path = tmp_path / "v3.sqlite3"
    database = Database(path)
    database.initialize()
    repos = create_repositories(database)
    user = repos.users.create(777)
    with database.connection() as conn:
        for name in (
            "idx_users_last_seen",
            "idx_users_created",
            "idx_documents_downloads",
            "idx_downloads_time_id",
            "idx_admin_actions_time_id",
        ):
            conn.execute(f"DROP INDEX {name}")
        conn.execute("PRAGMA user_version = 3")

    database.initialize()
    assert database.schema_version() == 4
    stored_user = repos.users.get_by_telegram_id(777)
    assert stored_user is not None and stored_user.id == user.id
    with database.connection() as conn:
        indexes = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
    assert {
        "idx_users_last_seen",
        "idx_users_created",
        "idx_users_banned_at",
        "idx_documents_downloads",
        "idx_downloads_time_id",
        "idx_admin_actions_time_id",
    } <= indexes
