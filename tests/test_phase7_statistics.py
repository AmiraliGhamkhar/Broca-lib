"""Phase 7: statistics computed by SQLite aggregates, and the activity feed.

The point of these tests is not only that the numbers are right, but that they
are produced *inside* SQLite. ``test_stats_never_loads_tables`` pins that down by
counting the rows the database actually returns: a whole-table scan would show up
as a huge ``rows_out``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from broca_bot import texts
from broca_bot.repositories.database import Database
from broca_bot.services.admin_common import AdminAuthorizationError
from broca_bot.services.admin_stats import AdminStatsService
from broca_bot.services.storage import DocumentStorage

ADMIN = 6094930586
NON_ADMIN = 987654321


@pytest.fixture
def storage(settings):
    return DocumentStorage(settings.documents_dir, settings.temporary_dir)


@pytest.fixture
def stats(repos, settings, storage):
    return AdminStatsService(repos, settings, storage)


def iso_days_ago(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="milliseconds")


def age_everything(repos, *, days: int) -> None:
    """Push every user's timestamps into the past (simulates an old account)."""
    with repos.users._db.transaction() as conn:  # noqa: SLF001 - deliberate setup
        conn.execute(
            "UPDATE users SET created_at = ?, last_seen_at = ?",
            (iso_days_ago(days), iso_days_ago(days)),
        )


def seed_catalogue(repos):
    """Two categories, three documents (one inactive), two users, downloads."""
    base = repos.categories.create("پایه")
    clinical = repos.categories.create("بالینی", parent_id=base.id)
    empty = repos.categories.create("خالی")
    active_public = repos.documents.create(
        title="جزوهٔ فیزیولوژی",
        file_name="physio.pdf",
        stored_file_path="physio.pdf",
        category_id=base.id,
        access_level="public",
        file_size=1024,
    )
    active_restricted = repos.documents.create(
        title="کتاب آناتومی",
        file_name="anatomy.pdf",
        stored_file_path="anatomy.pdf",
        category_id=clinical.id,
        access_level="isfahan_students",
        file_size=2048,
    )
    inactive = repos.documents.create(
        title="خلاصه",
        file_name="summary.pdf",
        stored_file_path="summary.pdf",
        category_id=clinical.id,
        access_level="public",
        file_size=512,
    )
    repos.documents.set_active(inactive.id, False)

    student = repos.users.create(101, username="student")
    repos.users.set_student_status(101, True)
    other = repos.users.create(102, username="other")
    repos.users.set_student_status(102, False)
    repos.users.create(103, username="silent")
    banned = repos.users.create(104, username="banned")
    repos.users.ban(104, reason="spam")
    return {
        "base": base,
        "clinical": clinical,
        "empty": empty,
        "active_public": active_public,
        "active_restricted": active_restricted,
        "inactive": inactive,
        "student": student,
        "other": other,
        "banned": banned,
    }


# --- user statistics ---------------------------------------------------------


async def test_user_statistics_cover_every_required_bucket(stats, repos):
    seed_catalogue(repos)
    view = await stats.snapshot(ADMIN)
    users = view.users
    assert users.total == 4
    assert users.students == 1
    assert users.others == 1
    assert users.unknown == 2  # "silent" and "banned" never answered
    assert users.banned == 1
    assert users.active_last_day == 4
    assert users.active_last_week == 4
    assert users.active_last_month == 4
    assert users.registered_last_day == 4
    assert users.banned_last_week == 1


async def test_activity_windows_separate_old_and_new_users(stats, repos):
    seed_catalogue(repos)
    # A user who registered and was last seen 40 days ago.
    stale = repos.users.create(200, username="stale")
    repos.users.set_student_status(200, True)
    with repos.users._db.transaction() as conn:  # noqa: SLF001
        conn.execute(
            "UPDATE users SET created_at = ?, last_seen_at = ? WHERE id = ?",
            (iso_days_ago(40), iso_days_ago(40), stale.id),
        )

    users = (await stats.snapshot(ADMIN)).users
    assert users.total == 5
    assert users.active_last_day == 4  # the stale user is excluded
    assert users.active_last_week == 4
    assert users.active_last_month == 4
    assert users.registered_last_day == 4


async def test_today_week_month_are_nested(stats, repos):
    """A user active 3 days ago counts in the week and month but not today."""
    seed_catalogue(repos)
    recent = repos.users.create(201, username="recent")
    repos.users.set_student_status(201, True)
    with repos.users._db.transaction() as conn:  # noqa: SLF001
        conn.execute(
            "UPDATE users SET last_seen_at = ? WHERE id = ?",
            (iso_days_ago(3), recent.id),
        )
    users = (await stats.snapshot(ADMIN)).users
    assert users.active_last_day == 4
    assert users.active_last_week == 5
    assert users.active_last_month == 5


# --- library statistics ------------------------------------------------------


async def test_library_statistics(stats, repos):
    seed_catalogue(repos)
    view = await stats.snapshot(ADMIN)
    documents = view.documents
    assert documents.total == 3
    assert documents.active == 2
    assert documents.inactive == 1
    assert documents.public == 2
    assert documents.restricted == 1
    assert documents.total_bytes == 1024 + 2048 + 512
    assert view.categories.total == 3
    assert view.categories.active == 3
    assert view.categories.max_depth == 2


async def test_documents_by_category_includes_empty_categories(stats, repos):
    seed_catalogue(repos)
    rows = await stats.documents_by_category(ADMIN)
    by_name = {row.name: row.document_count for row in rows}
    # Inactive documents are not counted; the empty category still appears.
    assert by_name == {"پایه": 1, "بالینی": 1, "خالی": 0}


async def test_most_downloaded_documents(stats, repos):
    data = seed_catalogue(repos)
    for _ in range(3):
        repos.downloads.record_download(data["student"].id, data["active_public"].id)
    repos.downloads.record_download(data["student"].id, data["active_restricted"].id)

    view = await stats.snapshot(ADMIN)
    assert [d.title for d in view.top_documents][:2] == ["جزوهٔ فیزیولوژی", "کتاب آناتومی"]
    assert view.top_documents[0].download_count == 3
    assert view.downloads.total == 4
    assert view.downloads.last_day == 4


async def test_total_downloads_counter_per_period(stats, repos):
    data = seed_catalogue(repos)
    repos.downloads.record_download(data["student"].id, data["active_public"].id)
    view = await stats.snapshot(ADMIN)
    assert view.downloads.last_day == 1
    assert view.downloads.last_week == 1
    assert view.downloads.last_month == 1
    assert view.downloads.total == 1


# --- aggregation happens in SQL ---------------------------------------------


async def test_stats_never_loads_tables(repos, settings, storage):
    """The snapshot must not read entire tables into Python.

    ``Database.connection`` is instrumented to count fetched rows; a whole-table
    scan of 300 documents would appear here as (at least) 300 rows, while the
    aggregate path returns a handful of scalars.
    """
    big = repos.categories.create("بزرگ")
    for index in range(300):
        repos.documents.create(
            title=f"سند {index}",
            file_name=f"f{index}.pdf",
            stored_file_path=f"f{index}.pdf",
            category_id=big.id,
            file_size=10,
        )
    for index in range(300):
        repos.users.create(900000 + index)

    rows_out = 0
    original_fetchall = Database.connection

    class CountingCursor:
        def __init__(self, cursor):
            self._cursor = cursor

        def fetchall(self):
            nonlocal rows_out
            rows = self._cursor.fetchall()
            rows_out += len(rows)
            return rows

        def fetchone(self):
            nonlocal rows_out
            row = self._cursor.fetchone()
            rows_out += 0 if row is None else 1
            return row

        def __getattr__(self, name):
            return getattr(self._cursor, name)

    class CountingConn:
        def __init__(self, conn):
            self._conn = conn

        def execute(self, *args, **kwargs):
            return CountingCursor(self._conn.execute(*args, **kwargs))

        def __getattr__(self, name):
            return getattr(self._conn, name)

    import contextlib

    @contextlib.contextmanager
    def counting_connection(db_self):
        with original_fetchall(db_self) as conn:
            yield CountingConn(conn)

    Database.connection = counting_connection
    try:
        stats = AdminStatsService(repos, settings, storage)
        view = await stats.snapshot(ADMIN)
    finally:
        Database.connection = original_fetchall

    assert view.documents.total == 300
    assert view.users.total == 300
    # 300 documents + 300 users would be 600 rows; aggregates stay far below.
    assert rows_out < 60, f"statistics fetched {rows_out} rows — table loaded into Python?"


# --- activity statistics -----------------------------------------------------


async def test_recent_registrations_and_downloads(stats, repos):
    data = seed_catalogue(repos)
    repos.downloads.record_download(data["student"].id, data["active_public"].id)
    repos.admin_actions.record(ADMIN, "user_ban", target_id=data["banned"].id, details="spam")

    feed = await stats.activity(ADMIN, limit=5)
    assert feed.registrations.items[0].telegram_id == 104  # newest account first
    assert feed.downloads.items[0].document_title == "جزوهٔ فیزیولوژی"
    assert feed.downloads.items[0].username == "student"
    assert feed.admin_actions.items[0].action == "user_ban"
    assert feed.registrations.total == 4
    assert feed.downloads.total == 1
    assert feed.admin_actions.total == 1


async def test_activity_pagination_offsets_each_stream(stats, repos):
    data = seed_catalogue(repos)
    for index in range(8):
        repos.downloads.record_download(data["student"].id, data["active_public"].id)
        repos.admin_actions.record(ADMIN, "document_upload", target_id=index)

    first = await stats.activity(ADMIN, page=0, limit=3)
    second = await stats.activity(ADMIN, page=1, limit=3)
    assert len(first.downloads.items) == 3
    assert len(second.downloads.items) == 3
    assert {row.id for row in first.downloads.items}.isdisjoint(
        {row.id for row in second.downloads.items}
    )
    assert first.downloads.total == 8
    assert second.downloads.items[0].id < first.downloads.items[-1].id


async def test_daily_downloads_is_zero_filled(stats, repos):
    data = seed_catalogue(repos)
    repos.downloads.record_download(data["student"].id, data["active_public"].id)
    view = await stats.snapshot(ADMIN)
    assert len(view.daily_downloads) == 7
    assert sum(count for _, count in view.daily_downloads) == 1
    assert view.daily_downloads[-1][1] == 1  # today


async def test_audit_count_on_the_snapshot(stats, repos):
    repos.admin_actions.record(ADMIN, "category_create", target_id=1)
    view = await stats.snapshot(ADMIN)
    assert view.audit_entries == 1


# --- authorization -----------------------------------------------------------


async def test_every_stats_read_requires_an_admin(stats, repos):
    with pytest.raises(AdminAuthorizationError):
        await stats.snapshot(NON_ADMIN)
    with pytest.raises(AdminAuthorizationError):
        await stats.activity(NON_ADMIN)
    with pytest.raises(AdminAuthorizationError):
        await stats.documents_by_category(NON_ADMIN)


async def test_unbound_settings_fail_closed(repos, storage):
    from broca_bot.services.admin_stats import AdminStatsService as Service

    service = Service(repos, None, storage)
    with pytest.raises(AdminAuthorizationError):
        await service.snapshot(ADMIN)


# --- rendering (Persian, formatted) -----------------------------------------


async def test_snapshot_renders_with_every_required_section(stats, repos):
    seed_catalogue(repos)
    view = await stats.snapshot(ADMIN)
    rendered = "\n".join(
        [
            texts.STATS_SECTION_USERS.format(
                total=view.users.total,
                students=view.users.students,
                others=view.users.others,
                unknown=view.users.unknown,
                banned=view.users.banned,
                active_day=view.users.active_last_day,
                active_week=view.users.active_last_week,
                active_month=view.users.active_last_month,
            ),
            texts.STATS_SECTION_DOCUMENTS.format(
                total=view.documents.total,
                active=view.documents.active,
                inactive=view.documents.inactive,
                public=view.documents.public,
                restricted=view.documents.restricted,
                size=view.documents.size_label,
            ),
        ]
    )
    assert "فعال این ماه" in rendered
    assert "دانشجو" in rendered
    assert "ویژه دانشجویان" in rendered
    assert view.documents.size_label.endswith("KB")
