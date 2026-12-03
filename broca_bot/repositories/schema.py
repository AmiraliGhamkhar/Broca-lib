"""SQLite schema (DDL) for Broca Library.

The schema is idempotent (``CREATE ... IF NOT EXISTS``) so initialization works
on a fresh installation and is safe to re-run. ``SCHEMA_VERSION`` is stored in
``PRAGMA user_version`` to support future migrations.

Version history
---------------
* **1** — users, categories, documents, downloads, admin_actions, bot_settings.
* **2** — adds ``documents.content_hash`` (duplicate detection).
* **3** — adds ``user_notes`` (admin notes about users) and an index on
  ``admin_actions.action`` (audit filtering).
* **4** — Phase 7 moderation/statistics: covering indexes so the aggregate
  screens run inside SQLite instead of scanning tables in Python.
"""

from __future__ import annotations

SCHEMA_VERSION = 4

SCHEMA_V2_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id         INTEGER NOT NULL UNIQUE,
    username            TEXT,
    first_name          TEXT,
    last_name           TEXT,
    -- Self-declared status: NULL = not yet answered, 1 = student, 0 = other.
    is_isfahan_student  INTEGER DEFAULT NULL CHECK (is_isfahan_student IN (0, 1)),
    is_banned           INTEGER NOT NULL DEFAULT 0 CHECK (is_banned IN (0, 1)),
    ban_reason          TEXT,
    banned_at           TEXT,
    created_at          TEXT NOT NULL,
    last_seen_at        TEXT
);

CREATE TABLE IF NOT EXISTS categories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    description TEXT,
    parent_id   INTEGER REFERENCES categories(id) ON DELETE RESTRICT,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    CHECK (parent_id IS NULL OR parent_id <> id)
);

CREATE TABLE IF NOT EXISTS documents (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    title             TEXT NOT NULL,
    description       TEXT,
    file_name         TEXT NOT NULL,
    stored_file_path  TEXT NOT NULL,
    file_extension    TEXT,
    mime_type         TEXT,
    file_size         INTEGER NOT NULL DEFAULT 0,
    content_hash      TEXT,
    category_id       INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    material_type     TEXT NOT NULL DEFAULT 'other'
                      CHECK (material_type IN
                          ('lecture_notes', 'book', 'summary', 'review', 'other')),
    access_level      TEXT NOT NULL DEFAULT 'isfahan_students'
                      CHECK (access_level IN ('public', 'isfahan_students')),
    uploader_admin_id INTEGER,
    download_count    INTEGER NOT NULL DEFAULT 0,
    is_active         INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS downloads (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    document_id   INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    downloaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_actions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_telegram_id INTEGER NOT NULL,
    action            TEXT NOT NULL,
    target_id         INTEGER,
    details           TEXT,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bot_settings (
    key        TEXT PRIMARY KEY,
    value      TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_telegram_id   ON users(telegram_id);
CREATE INDEX IF NOT EXISTS idx_users_is_banned     ON users(is_banned);
CREATE INDEX IF NOT EXISTS idx_categories_parent   ON categories(parent_id);
CREATE INDEX IF NOT EXISTS idx_categories_active   ON categories(is_active);
CREATE INDEX IF NOT EXISTS idx_documents_category  ON documents(category_id);
CREATE INDEX IF NOT EXISTS idx_documents_access    ON documents(is_active, access_level);
CREATE INDEX IF NOT EXISTS idx_documents_type      ON documents(material_type);
-- idx_documents_hash is created in Database._migrate (after content_hash exists).
CREATE INDEX IF NOT EXISTS idx_downloads_user      ON downloads(user_id);
CREATE INDEX IF NOT EXISTS idx_downloads_document  ON downloads(document_id);
CREATE INDEX IF NOT EXISTS idx_downloads_time      ON downloads(downloaded_at);
CREATE INDEX IF NOT EXISTS idx_admin_actions_admin ON admin_actions(admin_telegram_id);
CREATE INDEX IF NOT EXISTS idx_admin_actions_time  ON admin_actions(created_at);
"""

# --- v3 additions (Phase 6: admin panel) ------------------------------------

SCHEMA_V3_SQL = """
-- Free-text notes administrators keep about a user (e.g. support context).
CREATE TABLE IF NOT EXISTS user_notes (
    user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    note       TEXT NOT NULL,
    updated_by INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_admin_actions_action ON admin_actions(action);
CREATE INDEX IF NOT EXISTS idx_documents_category_active
    ON documents(category_id, is_active);
"""

# --- v4 additions (Phase 7: moderation & statistics) ------------------------

SCHEMA_V4_SQL = """
-- Activity windows (active today/this week/this month) filter on last_seen_at.
CREATE INDEX IF NOT EXISTS idx_users_last_seen ON users(last_seen_at);
CREATE INDEX IF NOT EXISTS idx_users_created   ON users(created_at);
CREATE INDEX IF NOT EXISTS idx_users_banned_at ON users(banned_at);
-- "documents by category" and the top-downloads ranking.
CREATE INDEX IF NOT EXISTS idx_documents_downloads
    ON documents(download_count DESC);
-- Recent activity feed: newest downloads / audit rows without a full scan.
CREATE INDEX IF NOT EXISTS idx_downloads_time_id ON downloads(downloaded_at, id);
CREATE INDEX IF NOT EXISTS idx_admin_actions_time_id ON admin_actions(created_at, id);
"""

SCHEMA_SQL = SCHEMA_V2_SQL + SCHEMA_V3_SQL + SCHEMA_V4_SQL
