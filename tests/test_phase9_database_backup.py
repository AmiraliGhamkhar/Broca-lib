"""SQLite recovery, online backup, permissions and statistics regressions."""

from __future__ import annotations

import logging
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from broca_bot.config import load_settings
from broca_bot.core.telegram_client import build_client
from broca_bot.logging_config import PrivateRotatingFileHandler, setup_logging
from broca_bot.main import main
from broca_bot.repositories import create_repositories
from broca_bot.repositories.database import Database
from broca_bot.services.backup import create_backup
from broca_bot.utils.paths import cleanup_temporary_dir, ensure_data_dirs


def test_schema_and_migration_are_one_atomic_transaction(db, repos, monkeypatch):
    repos.users.create(123, first_name="preserved")
    with db.connection() as conn:
        conn.execute("PRAGMA user_version = 1")

    def failing_migration(conn):
        conn.execute("CREATE TABLE migration_marker (id INTEGER)")
        raise sqlite3.OperationalError("simulated migration failure")

    monkeypatch.setattr(Database, "_migrate", staticmethod(failing_migration))
    with pytest.raises(sqlite3.OperationalError, match="simulated migration failure"):
        db.initialize()
    with db.connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE name = 'migration_marker'"
            ).fetchone()[0]
            == 0
        )
    assert repos.users.get_by_telegram_id(123) is not None


def test_newer_schema_is_not_silently_downgraded(db):
    with db.connection() as conn:
        conn.execute("PRAGMA user_version = 99")
    with pytest.raises(sqlite3.DatabaseError, match="newer than supported"):
        db.initialize()
    assert db.schema_version() == 99


def test_failed_begin_preserves_the_original_locked_error(db):
    competing = Database(db.path, busy_timeout_ms=0)
    with db.transaction():
        with pytest.raises(sqlite3.OperationalError, match="locked") as error:
            with competing.transaction():
                pass
    assert "rollback" not in str(error.value).lower()


def test_database_integrity_foreign_keys_and_recovery(db, repos):
    user = repos.users.create(1234)
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="d", file_name="a.pdf", stored_file_path="a.pdf", category_id=category.id
    )
    repos.downloads.record_download(user.id, document.id)
    assert db.integrity_check() == ["ok"]
    with db.connection() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.checkpoint()[0] == 0
    restarted = Database(db.path)
    restarted.initialize()
    restored = create_repositories(restarted)
    assert restored.downloads.count_for_document(document.id) == 1
    assert restored.users.get_by_telegram_id(1234) is not None


def test_online_backup_includes_committed_wal_content(db, repos, tmp_path):
    repos.users.create(1, first_name="before")
    # Keep a reader open so committed writes remain in the WAL during backup.
    with db.connection() as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM users").fetchone()
        repos.users.create(2, first_name="after")
        backup = db.backup(tmp_path / "snapshot.sqlite3")
        reader.execute("ROLLBACK")
    with sqlite3.connect(str(backup)) as snapshot:
        assert snapshot.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert snapshot.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
        assert snapshot.execute("PRAGMA foreign_key_check").fetchall() == []
    if os.name == "posix":
        assert backup.stat().st_mode & 0o777 == 0o600


def test_backup_failure_does_not_publish_partial_file(db, tmp_path, monkeypatch):
    destination = tmp_path / "snapshot.sqlite3"
    destination.write_bytes(b"previous snapshot")

    def fail_replace(source, target):
        raise OSError("simulated publishing failure")

    monkeypatch.setattr("broca_bot.repositories.database.os.replace", fail_replace)
    with pytest.raises(OSError, match="publishing failure"):
        db.backup(destination)
    assert destination.read_bytes() == b"previous snapshot"
    assert list(tmp_path.glob(".broca-backup-*")) == []


def test_backup_cannot_overwrite_live_database(db):
    with pytest.raises(ValueError, match="differ"):
        db.backup(db.path)
    assert db.integrity_check() == ["ok"]


def test_backup_retention_prunes_only_service_snapshots(db, tmp_path):
    directory = tmp_path / "backups"
    directory.mkdir()
    manual = directory / "broca-manual.sqlite3"
    manual.write_bytes(b"not managed by retention")
    snapshots = [create_backup(db, directory, retain=2) for _ in range(3)]
    assert not snapshots[0].exists()
    assert all(path.exists() for path in snapshots[1:])
    assert manual.read_bytes() == b"not managed by retention"
    with pytest.raises(ValueError, match="at least one"):
        create_backup(db, directory, retain=0)


def test_backup_cli_runs_without_telegram(valid_env, monkeypatch, capsys):
    env = valid_env()
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    settings = load_settings(env)
    ensure_data_dirs(settings)
    db = Database(settings.database_path)
    db.initialize()
    create_repositories(db).users.create(12345)
    assert main(["--backup", "--backup-retain", "2"]) == 0
    assert "Database backup created:" in capsys.readouterr().out
    (snapshot,) = settings.backups_dir.glob("broca-*.sqlite3")
    with sqlite3.connect(str(snapshot)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_daily_downloads_include_the_whole_oldest_calendar_day(db, repos):
    user = repos.users.create(101)
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="d", file_name="a.pdf", stored_file_path="a.pdf", category_id=category.id
    )
    earlier = repos.downloads.record_download(user.id, document.id)
    later = repos.downloads.record_download(user.id, document.id)
    previous_day = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    with db.transaction() as conn:
        conn.execute(
            "UPDATE downloads SET downloaded_at = ? WHERE id = ?",
            (f"{previous_day}T00:01:00.000+00:00", earlier.id),
        )
        conn.execute(
            "UPDATE downloads SET downloaded_at = ? WHERE id = ?",
            (f"{previous_day}T23:59:00.000+00:00", later.id),
        )
    assert repos.downloads.daily_counts(days=2)[0] == (previous_day, 2)


def test_search_treats_sql_like_metacharacters_literally(repos):
    repos.users.create(1, username="has%percent")
    repos.users.create(2, username="hasXpercent")
    repos.users.create(3, username="has_under")
    repos.users.create(4, username=r"has\slash")
    assert [u.telegram_id for u in repos.users.search("%")] == [1]
    assert [u.telegram_id for u in repos.users.search("_")] == [3]
    assert [u.telegram_id for u in repos.users.search("\\")] == [4]
    assert repos.users.count_search("%") == 1
    assert [u.telegram_id for u in repos.users.search_page("_")] == [3]
    category = repos.categories.create("c")
    repos.documents.create(
        title="has%percent", file_name="a", stored_file_path="a", category_id=category.id
    )
    repos.documents.create(
        title="hasXpercent", file_name="b", stored_file_path="b", category_id=category.id
    )
    assert [d.title for d in repos.documents.search("%")] == ["has%percent"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
async def test_private_directories_database_session_and_rotated_logs(settings):
    ensure_data_dirs(settings)
    for directory in (
        settings.data_dir,
        settings.sessions_dir,
        settings.database_dir,
        settings.logs_dir,
    ):
        assert directory.stat().st_mode & 0o777 == 0o700
    database = Database(settings.database_path)
    database.initialize()
    with database.connection() as reader:
        reader.execute("SELECT COUNT(*) FROM users").fetchone()
        create_repositories(database).users.create(123)
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(settings.database_path) + suffix)
            if path.exists():
                assert path.stat().st_mode & 0o777 == 0o600

    client = build_client(settings)
    try:
        assert settings.session_path.stat().st_mode & 0o777 == 0o600
    finally:
        await client.disconnect()
    setup_logging(settings)
    handler = next(
        h for h in logging.getLogger().handlers if isinstance(h, PrivateRotatingFileHandler)
    )
    handler.maxBytes = 1
    logging.getLogger("test.audit").warning("first")
    logging.getLogger("test.audit").warning("second")
    logs = list(settings.logs_dir.glob("broca.log*"))
    assert len(logs) >= 2
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in logs)


def test_sensitive_directory_symlinks_fail_closed(settings, tmp_path):
    settings.data_dir.mkdir(parents=True)
    external = tmp_path / "external"
    external.mkdir()
    settings.sessions_dir.symlink_to(external, target_is_directory=True)
    with pytest.raises(OSError, match="symlink"):
        ensure_data_dirs(settings)


def test_temporary_cleanup_removes_files_without_following_symlinks(tmp_path):
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    external = tmp_path / "keep.txt"
    external.write_text("keep")
    (temporary / "staged.pdf").write_bytes(b"staged")
    (temporary / "link.pdf").symlink_to(external)
    assert cleanup_temporary_dir(temporary) == 2
    assert list(temporary.iterdir()) == []
    assert external.read_text() == "keep"


def test_backup_refuses_foreign_key_corruption(db, repos, tmp_path):
    category = repos.categories.create("parent")
    repos.documents.create(
        title="orphan", file_name="a", stored_file_path="a", category_id=category.id
    )
    with sqlite3.connect(str(db.path)) as connection:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("DELETE FROM categories WHERE id = ?", (category.id,))
    destination = tmp_path / "invalid.sqlite3"
    with pytest.raises(sqlite3.DatabaseError, match="foreign-key check"):
        db.backup(destination)
    assert not destination.exists()
    assert list(tmp_path.glob(".broca-backup-*")) == []


def test_download_day_query_can_use_the_time_index(db):
    with db.connection() as conn:
        plan = conn.execute(
            """
            EXPLAIN QUERY PLAN
            SELECT substr(downloaded_at, 1, 10), COUNT(*) FROM downloads
            WHERE downloaded_at >= strftime('%Y-%m-%dT00:00:00', 'now', ?)
            GROUP BY 1 ORDER BY 1
            """,
            ("-6 days",),
        ).fetchall()
    assert any("INDEX" in row[3] and "downloaded_at>" in row[3] for row in plan)


async def test_corrupt_category_cycles_and_orphans_fail_closed(db, repos, settings):
    from broca_bot.repositories.errors import CategoryValidationError
    from broca_bot.services.library import LibraryService, LibraryView
    from broca_bot.services.membership import MembershipResult, MembershipStatus
    from broca_bot.services.onboarding import OnboardingService
    from tests.doubles import FakeMembership

    first = repos.categories.create("first")
    second = repos.categories.create("second", parent_id=first.id)
    orphan = repos.categories.create("orphan")
    with db.connection() as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("UPDATE categories SET parent_id = ? WHERE id = ?", (second.id, first.id))
        conn.execute("UPDATE categories SET parent_id = ? WHERE id = ?", (99999, orphan.id))
    assert not repos.categories.is_visible(first.id)
    assert not repos.categories.is_visible(second.id)
    assert not repos.categories.is_visible(orphan.id)
    assert repos.categories.subtree_document_counts(first.id) == (0, 0)
    with pytest.raises(CategoryValidationError, match="cycle"):
        repos.categories.create("new", parent_id=first.id)
    repos.users.create(42)
    repos.users.set_student_status(42, True)
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    view = await LibraryService(repos, OnboardingService(repos.users, membership, settings)).home(
        42
    )
    assert isinstance(view, LibraryView) and not view.subcategories


async def test_offline_coordinated_database_and_documents_restore(valid_env, tmp_path, monkeypatch):
    import shutil

    from broca_bot.handlers import register_handlers
    from broca_bot.services.membership import MembershipResult, MembershipStatus
    from broca_bot.services.onboarding import OnboardingService
    from broca_bot.services.storage import DocumentStorage
    from tests.doubles import FakeCallbackEvent, FakeClient, FakeMembership, find_callback_handler

    env = valid_env()
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    settings = load_settings(env)
    ensure_data_dirs(settings)
    database = Database(settings.database_path)
    database.initialize()
    repos = create_repositories(database)
    user = repos.users.create(4242)
    repos.users.set_student_status(4242, False)
    category = repos.categories.create("restored category")
    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    stage = storage.staging_path("pdf")
    payload = b"%PDF-1.4\nbacked up contents\n"
    stage.write_bytes(payload)
    relative_path = storage.commit(stage, "pdf")
    document = repos.documents.create(
        title="restored document",
        file_name="restored.pdf",
        stored_file_path=relative_path,
        category_id=category.id,
        access_level="public",
    )
    repos.downloads.record_download(user.id, document.id)

    # Coordinated bundle: no writer is running while DB and documents are copied.
    bundle = tmp_path / "offline-backup"
    bundle.mkdir()
    snapshot = create_backup(database, settings.backups_dir)
    shutil.copy2(snapshot, bundle / "database.sqlite3")
    shutil.copytree(settings.documents_dir, bundle / "documents")

    # Simulate later divergence and an old sidecar, then follow the restore procedure.
    repos.users.create(9999)
    assert storage.delete(relative_path)
    stale_wal = Path(str(settings.database_path) + "-wal")
    stale_wal.write_bytes(b"old WAL must not be paired with the snapshot")
    rollback = tmp_path / "rollback"
    rollback.mkdir()
    shutil.copy2(settings.database_path, rollback / "old.sqlite3")
    stale_wal.rename(rollback / "old.sqlite3-wal")
    shutil.copy2(bundle / "database.sqlite3", settings.database_path)
    shutil.rmtree(settings.documents_dir)
    shutil.copytree(bundle / "documents", settings.documents_dir)

    assert main(["--check"]) == 0
    restarted = Database(settings.database_path)
    restarted.initialize()
    restored = create_repositories(restarted)
    assert restarted.integrity_check() == ["ok"]
    assert restored.users.get_by_telegram_id(9999) is None
    assert restored.downloads.count_for_document(document.id) == 1
    restored_file = DocumentStorage(settings.documents_dir).resolve(relative_path)
    assert restored_file is not None and restored_file.read_bytes() == payload
    with restarted.connection() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

    # Exercise the restored file through the real access/delivery handler with Telegram mocked.
    client = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    onboarding = OnboardingService(restored.users, membership, settings)
    register_handlers(client, settings, restored, onboarding_service=onboarding)
    callback = f"broca:lib:doc:{document.id}".encode()
    await find_callback_handler(client, callback)(FakeCallbackEvent(sender_id=4242, data=callback))
    assert len(client.sent_files) == 1
    assert client.sent_files[0]["file"].read_bytes() == payload
    assert restored.downloads.count_for_document(document.id) == 2


def test_concurrent_backup_is_rejected_before_retention(db, tmp_path):
    from broca_bot.utils.single_instance import SingleInstanceLock

    directory = tmp_path / "backups"
    directory.mkdir()
    with SingleInstanceLock(directory / ".backup.lock"):
        with pytest.raises(OSError, match="Another backup"):
            create_backup(db, directory, retain=1)
    assert not list(directory.glob("broca-*.sqlite3"))


def test_retention_never_removes_new_snapshot_when_clock_moves_backwards(db, tmp_path):
    directory = tmp_path / "backups"
    directory.mkdir()
    future = directory / "broca-99991231T235959.999999Z-abcdef12.sqlite3"
    future.write_bytes(b"previous backup with a future timestamp")
    created = create_backup(db, directory, retain=1)
    assert created.is_file()
    assert not future.exists()


@pytest.mark.parametrize("mode", ["--backup", "--check"])
def test_maintenance_does_not_rotate_the_running_bots_log(valid_env, monkeypatch, mode):
    env = valid_env()
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    if mode == "--backup":
        settings = load_settings(env)
        ensure_data_dirs(settings)
        Database(settings.database_path).initialize()

    def fail_open(*args, **kwargs):
        raise AssertionError("maintenance must not open the shared rotating log")

    monkeypatch.setattr("broca_bot.logging_config.PrivateRotatingFileHandler", fail_open)
    assert main([mode]) == 0


def test_backup_refuses_missing_or_empty_source_without_creating_database(tmp_path):
    source = tmp_path / "missing.sqlite3"
    destination = tmp_path / "snapshot.sqlite3"
    with pytest.raises(FileNotFoundError, match="missing or empty"):
        Database(source).backup(destination)
    assert not source.exists() and not destination.exists()
    source.touch()
    with pytest.raises(FileNotFoundError, match="missing or empty"):
        Database(source).backup(destination)
    assert source.stat().st_size == 0 and not destination.exists()


def test_backup_cli_refuses_missing_database(valid_env, monkeypatch):
    env = valid_env()
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    settings = load_settings(env)
    assert main(["--backup"]) == 2
    assert not settings.database_path.exists()
    assert not list(settings.backups_dir.glob("broca-*.sqlite3"))


def test_backup_cli_does_not_migrate_existing_source(valid_env, monkeypatch):
    env = valid_env()
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    settings = load_settings(env)
    ensure_data_dirs(settings)
    database = Database(settings.database_path)
    database.initialize()
    with database.connection() as conn:
        conn.execute("PRAGMA user_version = 1")
    assert main(["--backup"]) == 0
    assert database.schema_version() == 1
    (snapshot,) = settings.backups_dir.glob("broca-*.sqlite3")
    with sqlite3.connect(str(snapshot)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
