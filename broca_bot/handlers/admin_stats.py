"""Admin statistics, activity feed and audit-log screens (read-only).

Every figure comes from an aggregate query in the repositories; this module only
formats. Splitting the screen in three (snapshot / activity / audit) keeps one
message well inside Telegram's 4096-character limit while still meeting the
"clean Persian admin interface" requirement.
"""

from __future__ import annotations

from broca_bot import texts
from broca_bot.handlers.admin_core import AdminPresenter, render
from broca_bot.keyboards import admin as kbd


def register(presenter: AdminPresenter) -> None:
    stats = presenter.services.stats
    audit = presenter.services.audit
    settings = presenter.settings

    # --- statistics ---------------------------------------------------------

    async def show_stats(event, *_args):
        view = await stats.snapshot(event.sender_id)
        sections = [
            texts.STATS_HEADER,
            "",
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
            "",
            texts.STATS_SECTION_DOCUMENTS.format(
                total=view.documents.total,
                active=view.documents.active,
                inactive=view.documents.inactive,
                public=view.documents.public,
                restricted=view.documents.restricted,
                size=view.documents.size_label,
            ),
            "",
            texts.STATS_SECTION_CATEGORIES.format(
                total=view.categories.total,
                active=view.categories.active,
                inactive=view.categories.inactive,
                depth=view.categories.max_depth,
            ),
            "",
            texts.STATS_SECTION_DOWNLOADS.format(
                total=view.downloads.total,
                day=view.downloads.last_day,
                week=view.downloads.last_week,
                month=view.downloads.last_month,
            ),
            "",
            texts.STATS_SECTION_WEEK.format(items=_week_items(view)),
            "",
            texts.STATS_SECTION_TOP.format(items=_top_items(view)),
            "",
            texts.STATS_SECTION_STORAGE.format(
                path=str(settings.data_dir),
                files=view.storage.files_on_disk,
                files_size=view.storage.files_label,
                database=view.storage.database_label,
            ),
            "",
            texts.STATS_SECTION_AUDIT.format(count=view.audit_entries),
        ]
        return render("\n".join(sections), kbd.stats_keyboard())

    # --- documents by category ----------------------------------------------

    async def show_by_category(event, *_args):
        rows = await stats.documents_by_category(event.sender_id)
        items = (
            "\n".join(
                texts.STATS_BY_CATEGORY_ITEM.format(name=row.name, count=row.document_count)
                for row in rows
            )
            if rows
            else texts.STATS_BY_CATEGORY_EMPTY
        )
        header = texts.STATS_SECTION_BY_CATEGORY.format(
            items=items, total=sum(row.document_count for row in rows)
        )
        return render(header, kbd.stats_keyboard())

    # --- activity feed -------------------------------------------------------

    async def show_activity(event, page_arg: str = "0", *_args):
        page = max(0, int(page_arg))
        limit = texts.ACTIVITY_PAGE_SIZE
        feed = await stats.activity(event.sender_id, page=page, limit=limit)
        page = feed.registrations.page
        # The three streams are independent tables, so a page exists while any
        # of them still has rows beyond the current window.
        has_more = any(
            stream.total > (page + 1) * limit
            for stream in (feed.registrations, feed.downloads, feed.admin_actions)
        )
        lines = [
            texts.ACTIVITY_HEADER.format(page=page + 1),
            "",
            texts.ACTIVITY_SECTION_REGISTRATIONS.format(items=_registration_items(feed)),
            "",
            texts.ACTIVITY_SECTION_DOWNLOADS.format(items=_download_items(feed, audit)),
            "",
            texts.ACTIVITY_SECTION_ACTIONS.format(items=_action_items(feed, audit)),
        ]
        return render(
            "\n".join(lines),
            kbd.activity_keyboard(page, has_more=has_more),
        )

    # --- audit log -----------------------------------------------------------

    async def show_audit(event, page_arg: str = "0"):
        page = await audit.page(event.sender_id, int(page_arg))
        if page.total == 0:
            return render(texts.AUDIT_EMPTY, kbd.audit_keyboard(0, 1))
        header = texts.AUDIT_HEADER.format(
            page=page.page + 1, total_pages=page.total_pages, total=page.total
        )
        lines = [header, ""]
        lines.extend(audit.describe(entry) for entry in page.entries)
        return render("\n".join(lines), kbd.audit_keyboard(page.page, page.total_pages))

    # --- wiring --------------------------------------------------------------

    presenter.add("stats", "", show_stats)
    presenter.add("stats", "*", show_by_category, ints=(False,))
    presenter.add("statscat", "", show_by_category)
    presenter.add("activity", "", show_activity)
    presenter.add("activity", "*", show_activity, ints=(True,))
    presenter.add("audit", "", show_audit)
    presenter.add("audit", "*", show_audit, ints=(True,))


# --- rendering helpers -------------------------------------------------------


def _top_items(view) -> str:
    if not view.top_documents:
        return texts.STATS_TOP_EMPTY
    return "\n".join(
        texts.STATS_TOP_ITEM.format(
            index=index, title=document.title[:45], downloads=document.download_count
        )
        for index, document in enumerate(view.top_documents, start=1)
    )


def _week_items(view) -> str:
    if not view.daily_downloads:
        return texts.STATS_TOP_EMPTY
    return "\n".join(
        texts.STATS_WEEK_ITEM.format(day=_short_day(day), count=count)
        for day, count in view.daily_downloads
    )


def _short_day(iso_day: str) -> str:
    """``2026-12-03`` -> ``12-03`` to keep the chart compact."""
    return iso_day[5:] if len(iso_day) >= 10 else iso_day


def _registration_items(feed) -> str:
    if not feed.registrations.items:
        return texts.ACTIVITY_EMPTY
    return "\n".join(
        texts.ACTIVITY_REGISTRATION_ITEM.format(name=_user_label(user), date=user.created_at[:10])
        for user in feed.registrations.items
    )


def _download_items(feed, audit) -> str:
    if not feed.downloads.items:
        return texts.ACTIVITY_EMPTY
    return "\n".join(
        texts.ACTIVITY_DOWNLOAD_ITEM.format(
            user=_download_user(row),
            title=row.document_title[:28],
            date=audit.local_time(row.downloaded_at),
        )
        for row in feed.downloads.items
    )


def _action_items(feed, audit) -> str:
    if not feed.admin_actions.items:
        return texts.ACTIVITY_EMPTY
    return "\n".join(
        texts.ACTIVITY_ACTION_ITEM.format(
            admin=entry.admin_telegram_id,
            action=audit.label(entry),
            date=audit.local_time(entry.created_at),
        )
        for entry in feed.admin_actions.items
    )


def _user_label(user) -> str:
    if user.username:
        return f"@{user.username}"
    name = " ".join(filter(None, [user.first_name, user.last_name]))
    return name or texts.ACTIVITY_UNKNOWN_USER.format(telegram_id=user.telegram_id)


def _download_user(row) -> str:
    if row.username:
        return f"@{row.username}"
    if row.first_name:
        return row.first_name
    return texts.ACTIVITY_UNKNOWN_USER.format(telegram_id=row.user_telegram_id)
