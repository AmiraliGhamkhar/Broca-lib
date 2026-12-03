"""Inline keyboards for library navigation (dynamic, from SQLite categories).

Callback data is compact (well under Telegram's 64-byte limit):
    broca:lib:home                 -> library home (root categories)
    broca:lib:cat:<id>:<page>      -> a category view (paginated documents)
    broca:lib:doc:<id>             -> request a document (server-side validated)
"""

from __future__ import annotations

from telethon import Button

from broca_bot import texts
from broca_bot.services.library import CategoryNode, LibraryView


def home_callback() -> str:
    return "broca:lib:home"


def category_callback(category_id: int, page: int = 0) -> str:
    return f"broca:lib:cat:{category_id}:{page}"


def document_callback(document_id: int) -> str:
    return f"broca:lib:doc:{document_id}"


def _category_button(node: CategoryNode) -> Button:
    label = f"📁 {node.category.name} ({node.document_count})"
    return Button.inline(label, category_callback(node.category.id, 0))


def home_keyboard(subcategories: list[CategoryNode]) -> list[list[Button]]:
    return [[_category_button(node)] for node in subcategories]


def home_nav_keyboard() -> list[list[Button]]:
    return [[Button.inline(texts.HOME_BUTTON, home_callback())]]


def category_keyboard(view: LibraryView) -> list[list[Button]]:
    rows: list[list[Button]] = [[_category_button(node)] for node in view.subcategories]
    for document in view.documents:
        rows.append([Button.inline(f"📄 {document.title}", document_callback(document.id))])

    if view.total_pages > 1 and view.category is not None:
        nav: list[Button] = []
        if view.page > 0:
            nav.append(
                Button.inline(texts.PREV_BUTTON, category_callback(view.category.id, view.page - 1))
            )
        if view.page < view.total_pages - 1:
            nav.append(
                Button.inline(texts.NEXT_BUTTON, category_callback(view.category.id, view.page + 1))
            )
        if nav:
            rows.append(nav)

    back = (
        category_callback(view.parent_id, 0)
        if view.parent_id is not None
        else home_callback()
    )
    rows.append(
        [Button.inline(texts.BACK_BUTTON, back), Button.inline(texts.HOME_BUTTON, home_callback())]
    )
    return rows
