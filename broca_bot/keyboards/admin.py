"""Inline keyboards for the admin file-management panel.

Callback data is compact and opaque (``broca:adm:<action>[:args]``), well under
Telegram's 64-byte limit. No storage paths or internal identifiers are exposed.
"""

from __future__ import annotations

from telethon import Button

from broca_bot import texts
from broca_bot.repositories.documents import ACCESS_LEVELS, MATERIAL_TYPES
from broca_bot.repositories.models import Document
from broca_bot.services.admin_upload import CategoryOption


def cb(*parts: object) -> str:
    return "broca:adm:" + ":".join(str(part) for part in parts)


def admin_panel_keyboard() -> list[list[Button]]:
    return [[Button.inline(texts.ADMIN_FILES_BUTTON, cb("files"))]]


def files_menu_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.ADMIN_ADD_FILE_BUTTON, cb("add"))],
        [Button.inline(texts.ADMIN_LIST_FILES_BUTTON, cb("list", 0))],
        [Button.inline(texts.ADMIN_PANEL_BUTTON, cb("home"))],
    ]


def _pagination(page: int, total_pages: int, page_cb) -> list[Button]:
    nav: list[Button] = []
    if page > 0:
        nav.append(Button.inline(texts.PREV_BUTTON, page_cb(page - 1)))
    if page < total_pages - 1:
        nav.append(Button.inline(texts.NEXT_BUTTON, page_cb(page + 1)))
    return nav


def upload_category_keyboard(
    options: list[CategoryOption], page: int, total_pages: int
) -> list[list[Button]]:
    rows = [[Button.inline(opt.label, cb("upcat", opt.id))] for opt in options]
    nav = _pagination(page, total_pages, lambda p: cb("addpg", p))
    if nav:
        rows.append(nav)
    rows.append([Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))])
    return rows


def edit_category_keyboard(
    document_id: int, options: list[CategoryOption], page: int, total_pages: int
) -> list[list[Button]]:
    rows = [[Button.inline(opt.label, cb("edcat", document_id, opt.id))] for opt in options]
    nav = _pagination(page, total_pages, lambda p: cb("ecatpg", document_id, p))
    if nav:
        rows.append(nav)
    rows.append([Button.inline(texts.BACK_BUTTON, cb("doc", document_id))])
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
    rows.append([Button.inline(texts.BACK_BUTTON, cb("doc", document_id))])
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
    rows.append([Button.inline(texts.BACK_BUTTON, cb("doc", document_id))])
    return rows


def description_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.UPLOAD_SKIP_BUTTON, cb("upskip"))],
        [Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))],
    ]


def confirm_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.UPLOAD_CONFIRM_BUTTON, cb("upok"))],
        [Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))],
    ]


def cancel_keyboard() -> list[list[Button]]:
    return [[Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))]]


def edit_text_keyboard(document_id: int) -> list[list[Button]]:
    return [
        [Button.inline(texts.UPLOAD_CANCEL_BUTTON, cb("cancel"))],
        [Button.inline(texts.BACK_BUTTON, cb("doc", document_id))],
    ]


def document_list_keyboard(
    documents: list[Document], page: int, total_pages: int
) -> list[list[Button]]:
    rows = []
    for document in documents:
        marker = "🟢" if document.is_active else "🚫"
        title = document.title if len(document.title) <= 40 else document.title[:39] + "…"
        rows.append([Button.inline(f"{marker} {title}", cb("doc", document.id))])
    nav = _pagination(page, total_pages, lambda p: cb("list", p))
    if nav:
        rows.append(nav)
    rows.append([Button.inline(texts.BACK_BUTTON, cb("files"))])
    return rows


def document_detail_keyboard(document: Document) -> list[list[Button]]:
    doc_id = document.id
    toggle_label = texts.DEACTIVATE_BUTTON if document.is_active else texts.ACTIVATE_BUTTON
    return [
        [
            Button.inline(texts.EDIT_TITLE_BUTTON, cb("etitle", doc_id)),
            Button.inline(texts.EDIT_DESC_BUTTON, cb("edesc", doc_id)),
        ],
        [
            Button.inline(texts.EDIT_CATEGORY_BUTTON, cb("ecat", doc_id)),
            Button.inline(texts.EDIT_TYPE_BUTTON, cb("emat", doc_id)),
        ],
        [Button.inline(texts.EDIT_ACCESS_BUTTON, cb("eacc", doc_id))],
        [Button.inline(toggle_label, cb("toggle", doc_id))],
        [Button.inline(texts.DELETE_BUTTON, cb("del", doc_id))],
        [
            Button.inline(texts.BACK_BUTTON, cb("list", 0)),
            Button.inline(texts.ADMIN_FILES_BUTTON, cb("files")),
        ],
    ]


def delete_confirm_keyboard(document_id: int) -> list[list[Button]]:
    return [
        [Button.inline(texts.DOC_DELETE_CONFIRM_BUTTON, cb("delok", document_id))],
        [Button.inline(texts.BACK_BUTTON, cb("doc", document_id))],
    ]
