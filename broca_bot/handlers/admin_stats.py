"""Admin statistics and audit-log screens (read-only)."""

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

    # --- audit log ----------------------------------------------------------

    async def show_audit(event, page_arg: str = "0"):
        page = await audit.page(event.sender_id, int(page_arg))
        if page.total == 0:
            return render(texts.AUDIT_EMPTY, kbd.audit_keyboard(0, 1))
        header = texts.AUDIT_HEADER.format(
            page=page.page + 1, total_pages=page.total_pages, total=page.total
        )
        lines = [header, ""]
        lines.extend(audit.describe(entry) for entry in page.entries)
        return render(
            "\n".join(lines), kbd.audit_keyboard(page.page, page.total_pages)
        )

    presenter.add("stats", "", show_stats)
    presenter.add("audit", "", show_audit)
    presenter.add("audit", "*", show_audit, ints=(True,))


def _top_items(view) -> str:
    if not view.top_documents:
        return texts.STATS_TOP_EMPTY
    return "\n".join(
        texts.STATS_TOP_ITEM.format(
            index=index, title=document.title[:45], downloads=document.download_count
        )
        for index, document in enumerate(view.top_documents, start=1)
    )
