"""Inline keyboards for the Telegram admin panel (Phase 6).

Callback data is compact and opaque — ``broca:adm:<action>[:args]`` — always
well under Telegram's 64-byte limit. No storage paths or internal file
identifiers are ever embedded. Every button here is a convenience: the handlers
and services re-verify ``ADMIN_IDS`` and every business rule server-side.
"""

from __future__ import annotations

from telethon import Button

from broca_bot import texts
from broca_bot.repositories.documents import ACCESS_LEVELS, MATERIAL_TYPES
from broca_bot.repositories.models import Document, User
from broca_bot.services.admin_categories import CategoryNodeView
from broca_bot.services.admin_upload import CategoryOption

# Callback values for the document list filter (mirrors DocumentFilter values).
FILTERS = ("all", "active", "inactive", "missing")


def cb(*parts: object) -> str:
    return "broca:adm:" + ":".join(str(part) for part in parts)


def _pagination(page: int, total_pages: int, page_cb) -> list[Button]:
    nav: list[Button] = []
    if page > 0:
        nav.append(Button.inline(texts.PREV_BUTTON, page_cb(page - 1)))
    if page < total_pages - 1:
        nav.append(Button.inline(texts.NEXT_BUTTON, page_cb(page + 1)))
    return nav


def _short_label(text: str, limit: int = 40) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _append(rows: list[list[Button]], nav: list[Button]) -> None:
    if nav:
        rows.append(nav)


# --- main panel / navigation ------------------------------------------------


def panel_keyboard() -> list[list[Button]]:
    """The admin main menu (پنل مدیریت)."""
    return [
        [Button.inline(texts.ADMIN_USERS_BUTTON, cb("users"))],
        [Button.inline(texts.ADMIN_CATEGORIES_BUTTON, cb("categories"))],
        [Button.inline(texts.ADMIN_DOCUMENTS_BUTTON, cb("documents"))],
        [Button.inline(texts.ADMIN_CONTENT_BUTTON, cb("content"))],
        [Button.inline(texts.ADMIN_STATS_BUTTON, cb("stats"))],
        [Button.inline(texts.ADMIN_AUDIT_BUTTON, cb("audit"))],
    ]


def back_to_panel_keyboard() -> list[list[Button]]:
    return [[Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))]]


def cancel_keyboard(target: str = "panel") -> list[list[Button]]:
    return [[Button.inline(texts.ADMIN_CANCEL_BUTTON, cb(target))]]


def confirm_keyboard(yes_cb: str, no_cb: str, yes_label: str | None = None) -> list[list[Button]]:
    return [
        [Button.inline(yes_label or texts.ADMIN_YES_BUTTON, yes_cb)],
        [Button.inline(texts.ADMIN_NO_BUTTON, no_cb)],
    ]


# --- categories -------------------------------------------------------------


def category_menu_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.CATEGORY_CREATE_BUTTON, cb("catnew"))],
        [Button.inline(texts.CATEGORY_BROWSE_BUTTON, cb("catlist"))],
        [Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))],
    ]


def category_list_keyboard(nodes: list[CategoryNodeView]) -> list[list[Button]]:
    rows: list[list[Button]] = []
    for node in nodes:
        marker = "🟢" if node.category.is_active else "🚫"
        indent = " " * min(node.depth, 4)
        count = f" ({node.doc_total})" if node.doc_total else ""
        rows.append(
            [
                Button.inline(
                    f"{marker} {indent}{_short_label(node.category.name)}{count}",
                    cb("cat", node.category.id),
                )
            ]
        )
    rows.append([Button.inline(texts.CATEGORY_CREATE_BUTTON, cb("catnew"))])
    rows.append([Button.inline(texts.BACK_BUTTON, cb("categories"))])
    return rows


def category_create_parent_keyboard(
    options: list[tuple[int, str, int]], page: int, total_pages: int
) -> list[list[Button]]:
    rows = [[Button.inline(texts.CATEGORY_ADD_ROOT_BUTTON, cb("catnew", "root"))]]
    rows += [
        [Button.inline(_short_label(label), cb("catnew", cid))]
        for cid, label, _d in options
    ]
    _append(rows, _pagination(page, total_pages, lambda p: cb("catnewpg", p)))
    rows.append([Button.inline(texts.ADMIN_CANCEL_BUTTON, cb("categories"))])
    return rows


def category_detail_keyboard(detail) -> list[list[Button]]:
    """Actions for one category (``detail`` is ``AdminCategoryService.CategoryDetail``)."""
    summary = getattr(detail, "summary", detail)
    category = summary.category
    doc_id = category.id
    rows = [
        [
            Button.inline(texts.CATEGORY_RENAME_BUTTON, cb("catren", doc_id)),
            Button.inline(texts.CATEGORY_DESCRIPTION_BUTTON, cb("catdesc", doc_id)),
        ],
        [
            Button.inline(texts.CATEGORY_MOVE_BUTTON, cb("catmv", doc_id)),
            Button.inline(texts.CATEGORY_ORDER_BUTTON, cb("catord", doc_id)),
        ],
        [Button.inline(texts.CATEGORY_ADD_CHILD_BUTTON, cb("catnew", doc_id))],
    ]
    if category.is_active:
        rows.append(
            [Button.inline(texts.CATEGORY_DEACTIVATE_BUTTON, cb("catoff", doc_id))]
        )
    else:
        rows.append(
            [Button.inline(texts.CATEGORY_ACTIVATE_BUTTON, cb("catoff", doc_id))]
        )
    rows.append([Button.inline(texts.CATEGORY_DELETE_BUTTON, cb("catdel", doc_id))])
    rows.append(
        [
            Button.inline(texts.BACK_BUTTON, cb("catlist")),
            Button.inline(texts.CATEGORY_MENU_SHORT, cb("categories")),
        ]
    )
    return rows


def category_move_keyboard(
    category_id: int, options: list[tuple[int, str, int]], page: int, total_pages: int
) -> list[list[Button]]:
    rows = [[Button.inline(texts.CATEGORY_MOVE_ROOT_BUTTON, cb("catmvok", category_id, "root"))]]
    rows += [
        [Button.inline(_short_label(label), cb("catmvok", category_id, cid))]
        for cid, label, _d in options
    ]
    _append(rows, _pagination(page, total_pages, lambda p: cb("catmvpg", category_id, p)))
    rows.append([Button.inline(texts.BACK_BUTTON, cb("cat", category_id))])
    return rows


def category_confirm_keyboard(
    yes_cb: str, no_cb: str, yes_label: str | None = None
) -> list[list[Button]]:
    return confirm_keyboard(yes_cb, no_cb, yes_label)


# --- documents --------------------------------------------------------------


def documents_menu_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.DOCUMENT_ADD_BUTTON, cb("add"))],
        [Button.inline(texts.DOCUMENT_BROWSE_BUTTON, cb("list", "all", 0))],
        [Button.inline(texts.DOCUMENT_SEARCH_BUTTON, cb("dsearch"))],
        [Button.inline(texts.DOCUMENT_REVIEW_BUTTON, cb("review", 0))],
        [Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))],
    ]


def document_filter_keyboard(current: str, page: int) -> list[Button]:
    labels = texts.DOCUMENT_FILTER_BUTTONS
    row = [
        Button.inline(labels[value], cb("list", value, page))
        for value in FILTERS
        if value != current
    ]
    return row


def document_list_keyboard(
    documents: list[Document], page: int, total_pages: int, filter_value: str
) -> list[list[Button]]:
    rows: list[list[Button]] = []
    for document in documents:
        marker = "🟢" if document.is_active else "🚫"
        rows.append(
            [
                Button.inline(
                    f"{marker} {_short_label(document.title)}",
                    cb("doc", document.id, filter_value),
                )
            ]
        )
    _append(
        rows,
        _pagination(page, total_pages, lambda p: cb("list", filter_value, p)),
    )
    filter_row = document_filter_keyboard(filter_value, page)
    if filter_row:
        rows.append(filter_row)
    rows.append(
        [
            Button.inline(texts.BACK_BUTTON, cb("documents")),
            Button.inline(texts.DOCUMENT_SEARCH_BUTTON, cb("dsearch")),
        ]
    )
    return rows


def document_detail_keyboard(document: Document, filter_value: str = "all") -> list[list[Button]]:
    doc_id = document.id
    toggle_label = texts.DEACTIVATE_BUTTON if document.is_active else texts.ACTIVATE_BUTTON
    toggle_action = "toggle" if document.is_active else "restore"
    rows = [
        [
            Button.inline(texts.EDIT_TITLE_BUTTON, cb("etitle", doc_id)),
            Button.inline(texts.EDIT_DESC_BUTTON, cb("edesc", doc_id)),
        ],
        [
            Button.inline(texts.EDIT_CATEGORY_BUTTON, cb("ecat", doc_id)),
            Button.inline(texts.EDIT_TYPE_BUTTON, cb("emat", doc_id)),
        ],
        [Button.inline(texts.EDIT_ACCESS_BUTTON, cb("eacc", doc_id))],
        [Button.inline(toggle_label, cb(toggle_action, doc_id))],
        [Button.inline(texts.DELETE_BUTTON, cb("del", doc_id))],
        [
            Button.inline(texts.BACK_BUTTON, cb("list", filter_value, 0)),
            Button.inline(texts.ADMIN_DOCUMENTS_BUTTON, cb("documents")),
        ],
    ]
    return rows


def delete_confirm_keyboard(document_id: int) -> list[list[Button]]:
    return [
        [Button.inline(texts.ADMIN_DOC_DELETE_YES, cb("delok", document_id))],
        [Button.inline(texts.BACK_BUTTON, cb("doc", document_id, "all"))],
    ]


def review_keyboard(
    documents: list[Document], page: int, total_pages: int
) -> list[list[Button]]:
    rows = [
        [Button.inline(f"♻️ {_short_label(document.title)}", cb("doc", document.id, "inactive"))]
        for document in documents
    ]
    _append(rows, _pagination(page, total_pages, lambda p: cb("review", p)))
    rows.append([Button.inline(texts.BACK_BUTTON, cb("documents"))])
    return rows


def upload_category_keyboard(
    options: list[CategoryOption], page: int, total_pages: int
) -> list[list[Button]]:
    rows = [[Button.inline(opt.label, cb("upcat", opt.id))] for opt in options]
    _append(rows, _pagination(page, total_pages, lambda p: cb("addpg", p)))
    rows.append([Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))])
    return rows


def edit_category_keyboard(
    document_id: int, options: list[CategoryOption], page: int, total_pages: int
) -> list[list[Button]]:
    rows = [[Button.inline(opt.label, cb("edcat", document_id, opt.id))] for opt in options]
    _append(rows, _pagination(page, total_pages, lambda p: cb("ecatpg", document_id, p)))
    rows.append([Button.inline(texts.BACK_BUTTON, cb("doc", document_id, "all"))])
    return rows


def upload_material_keyboard() -> list[list[Button]]:
    rows = [
        [Button.inline(texts.MATERIAL_TYPE_LABELS[m], cb("upmat", m))] for m in MATERIAL_TYPES
    ]
    rows.append([Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))])
    return rows


def edit_material_keyboard(document_id: int) -> list[list[Button]]:
    rows = [
        [Button.inline(texts.MATERIAL_TYPE_LABELS[m], cb("edmat", document_id, m))]
        for m in MATERIAL_TYPES
    ]
    rows.append([Button.inline(texts.BACK_BUTTON, cb("doc", document_id, "all"))])
    return rows


def upload_access_keyboard() -> list[list[Button]]:
    rows = [
        [Button.inline(texts.ACCESS_LEVEL_LABELS[a], cb("upacc", a))] for a in ACCESS_LEVELS
    ]
    rows.append([Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))])
    return rows


def edit_access_keyboard(document_id: int) -> list[list[Button]]:
    rows = [
        [Button.inline(texts.ACCESS_LEVEL_LABELS[a], cb("edacc", document_id, a))]
        for a in ACCESS_LEVELS
    ]
    rows.append([Button.inline(texts.BACK_BUTTON, cb("doc", document_id, "all"))])
    return rows


def description_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.UPLOAD_SKIP_BUTTON, cb("upskip"))],
        [Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))],
    ]


def confirm_upload_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.UPLOAD_CONFIRM_BUTTON, cb("upok"))],
        [Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))],
    ]


def edit_text_keyboard(document_id: int) -> list[list[Button]]:
    return [
        [Button.inline(texts.ADMIN_CANCEL_BUTTON, cb("doc", document_id, "all"))],
        [Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))],
    ]


# --- users ------------------------------------------------------------------


def users_menu_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.USER_SEARCH_BUTTON, cb("usearch"))],
        [Button.inline(texts.USER_RECENT_BUTTON, cb("ulist", "recent", 0))],
        [Button.inline(texts.USER_BANNED_BUTTON, cb("ulist", "banned", 0))],
        [Button.inline(texts.USER_STUDENTS_BUTTON, cb("ulist", "students", 0))],
        [Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))],
    ]


def user_list_keyboard(
    users: list[User], page: int, total_pages: int, filter_value: str
) -> list[list[Button]]:
    rows: list[list[Button]] = []
    for user in users:
        if user.username:
            label = f"@{user.username}"
        else:
            name = " ".join(filter(None, [user.first_name, user.last_name]))
            label = name or str(user.telegram_id)
        marker = "🚫" if user.is_banned else "👤"
        rows.append(
            [
                Button.inline(
                    f"{marker} {_short_label(label)}",
                    cb("user", user.telegram_id, filter_value, page),
                )
            ]
        )
    _append(rows, _pagination(page, total_pages, lambda p: cb("ulist", filter_value, p)))
    rows.append([Button.inline(texts.USER_SEARCH_BUTTON, cb("usearch"))])
    rows.append([Button.inline(texts.BACK_BUTTON, cb("users"))])
    return rows


def search_results_keyboard(page, query: str) -> list[list[Button]]:
    """Paginated multi-match search results, plus "search again" + back.

    The query itself is *not* carried in the callback (it can be long, and
    callback data is capped at 64 bytes); the pager is ``usearchp:<page>`` and
    the handler reads the remembered query from the presenter's prompt store.
    """
    rows: list[list[Button]] = []
    for user in page.users:
        if user.username:
            label = f"@{user.username}"
        else:
            name = " ".join(filter(None, [user.first_name, user.last_name]))
            label = name or str(user.telegram_id)
        marker = "🚫" if user.is_banned else "👤"
        # Opening a result uses the "recent" filter/back target; the search
        # context stays remembered for "next page".
        rows.append(
            [
                Button.inline(
                    f"{marker} {_short_label(label)}",
                    cb("user", user.telegram_id, "recent", 0),
                )
            ]
        )
    _append(rows, _pagination(page.page, page.total_pages, lambda p: cb("usearchp", p)))
    rows.append([Button.inline(texts.USER_SEARCH_AGAIN_BUTTON, cb("usearch"))])
    rows.append([Button.inline(texts.BACK_BUTTON, cb("users"))])
    return rows


def user_detail_keyboard(
    user: User, filter_value: str = "recent", page: int = 0
) -> list[list[Button]]:
    tg = user.telegram_id
    rows = [
        [Button.inline(texts.USER_OVERRIDE_BUTTON, cb("ustud", tg))],
        [
            Button.inline(
                texts.USER_UNBAN_BUTTON if user.is_banned else texts.USER_BAN_BUTTON,
                cb("uunban" if user.is_banned else "uban", tg),
            )
        ],
        [Button.inline(texts.USER_NOTE_BUTTON, cb("unote", tg))],
        [
            Button.inline(texts.BACK_BUTTON, cb("ulist", filter_value, page)),
            Button.inline(texts.ADMIN_USERS_BUTTON, cb("users")),
        ],
    ]
    return rows


def user_student_keyboard(telegram_id: int) -> list[list[Button]]:
    return [
        [Button.inline(texts.USER_OVERRIDE_YES, cb("ustudok", telegram_id, "1"))],
        [Button.inline(texts.USER_OVERRIDE_NO, cb("ustudok", telegram_id, "0"))],
        [Button.inline(texts.USER_OVERRIDE_RESET, cb("ustudok", telegram_id, "x"))],
        [Button.inline(texts.BACK_BUTTON, cb("user", telegram_id, "recent", 0))],
    ]


def ban_no_reason_keyboard(telegram_id: int) -> list[list[Button]]:
    return [
        [Button.inline(texts.USER_BAN_NO_REASON_BUTTON, cb("ubanok", telegram_id))],
        [Button.inline(texts.ADMIN_CANCEL_BUTTON, cb("user", telegram_id, "recent", 0))],
    ]


def user_confirm_keyboard(
    yes_cb: str, no_cb: str, yes_label: str | None = None
) -> list[list[Button]]:
    return confirm_keyboard(yes_cb, no_cb, yes_label)


# --- content / stats / audit ------------------------------------------------


def content_menu_keyboard() -> list[list[Button]]:
    """'مدیریت محتوا': taxonomy editing (categories) + document metadata."""
    return [
        [Button.inline(texts.ADMIN_CATEGORIES_BUTTON, cb("categories"))],
        [Button.inline(texts.ADMIN_DOCUMENTS_BUTTON, cb("documents"))],
        [Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))],
    ]


def stats_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.STATS_REFRESH_BUTTON, cb("stats"))],
        [Button.inline(texts.STATS_BY_CATEGORY_BUTTON, cb("statscat"))],
        [Button.inline(texts.STATS_ACTIVITY_BUTTON, cb("activity"))],
        [Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))],
    ]


def activity_keyboard(page: int, *, has_more: bool) -> list[list[Button]]:
    """Pager for the activity feed (next page only while a stream has more)."""
    rows: list[list[Button]] = []
    nav: list[Button] = []
    if page > 0:
        nav.append(Button.inline(texts.PREV_BUTTON, cb("activity", page - 1)))
    if has_more:
        nav.append(Button.inline(texts.NEXT_BUTTON, cb("activity", page + 1)))
    if nav:
        rows.append(nav)
    rows.append([Button.inline(texts.STATS_REFRESH_BUTTON, cb("activity", page))])
    rows.append([Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))])
    return rows


def audit_keyboard(page: int, total_pages: int) -> list[list[Button]]:
    rows: list[list[Button]] = []
    _append(rows, _pagination(page, total_pages, lambda p: cb("audit", p)))
    rows.append([Button.inline(texts.ADMIN_BACK_TO_PANEL, cb("panel"))])
    return rows

