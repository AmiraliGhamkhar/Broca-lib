"""Inline keyboards for library navigation (dynamic, from SQLite categories).

Callback data stays compact (well under Telegram's 64-byte limit):

    broca:lib:home:<cat_page>          -> library home (root categories)
    broca:lib:cat:<id>:<doc_page>:<cat_page>  -> one category (two pagers)
    broca:lib:doc:<id>                 -> request a document (validated server-side)

Navigation follows one rule set: every nested screen has **بازگشت** to its
parent, the library home screen has no back button, and **خانه** is present on
every library screen so a user is never more than one press from the top.
"""

from __future__ import annotations

from telethon import Button

from broca_bot import texts
from broca_bot.services.library import CategoryNode, LibraryView


def home_callback(category_page: int = 0) -> str:
    return f"broca:lib:home:{category_page}"


def category_callback(category_id: int, page: int = 0, category_page: int = 0) -> str:
    return f"broca:lib:cat:{category_id}:{page}:{category_page}"


def document_callback(document_id: int) -> str:
    return f"broca:lib:doc:{document_id}"


def _category_button(node: CategoryNode, category_page: int) -> Button:
    label = f"📁 {node.category.name} ({node.document_count})"
    return Button.inline(label, category_callback(node.category.id, 0, category_page))


def _nav_row(prev_cb: str | None, next_cb: str | None) -> list[Button]:
    row: list[Button] = []
    if prev_cb is not None:
        row.append(Button.inline(texts.PREV_BUTTON, prev_cb))
    if next_cb is not None:
        row.append(Button.inline(texts.NEXT_BUTTON, next_cb))
    return row


def home_keyboard(view: LibraryView) -> list[list[Button]]:
    """Root categories, paginated, with no back button (this *is* the top)."""
    rows: list[list[Button]] = [
        [_category_button(node, view.category_page)] for node in view.subcategories
    ]
    page, total = view.category_page, view.category_total_pages
    if total > 1:
        rows.append(
            _nav_row(
                home_callback(page - 1) if page > 0 else None,
                home_callback(page + 1) if page < total - 1 else None,
            )
        )
    return rows


def home_nav_keyboard() -> list[list[Button]]:
    """Recovery keyboard for "this view is gone": one press back to the top."""
    return [[Button.inline(texts.HOME_BUTTON, home_callback())]]


def category_keyboard(view: LibraryView) -> list[list[Button]]:
    """Subcategories (paginated), then documents (paginated), then navigation."""
    rows: list[list[Button]] = [
        [_category_button(node, view.category_page)] for node in view.subcategories
    ]
    cat_page, cat_total = view.category_page, view.category_total_pages
    assert view.category is not None  # only called for category screens
    if cat_total > 1:
        rows.append(
            _nav_row(
                category_callback(view.category.id, view.page, cat_page - 1)
                if cat_page > 0
                else None,
                category_callback(view.category.id, view.page, cat_page + 1)
                if cat_page < cat_total - 1
                else None,
            )
        )

    for document in view.documents:
        rows.append([Button.inline(f"📄 {document.title}", document_callback(document.id))])

    if view.total_pages > 1:
        rows.append(
            _nav_row(
                category_callback(view.category.id, view.page - 1, cat_page)
                if view.page > 0
                else None,
                category_callback(view.category.id, view.page + 1, cat_page)
                if view.page < view.total_pages - 1
                else None,
            )
        )

    back = (
        category_callback(view.parent_id, 0, 0)
        if view.parent_id is not None
        else home_callback()
    )
    rows.append(
        [Button.inline(texts.BACK_BUTTON, back), Button.inline(texts.HOME_BUTTON, home_callback())]
    )
    return rows
