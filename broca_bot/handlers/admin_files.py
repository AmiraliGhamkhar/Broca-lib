"""Admin file-management handlers: upload workflow + document management.

Thin handlers: every access decision and mutation lives in the services. Both
callbacks and incoming messages re-check ``Settings.is_admin`` server-side, so
forged callbacks from non-admins are rejected. Callback data is parsed into an
action plus arguments; no storage paths are ever exposed to the client.
"""

from __future__ import annotations

import logging

from telethon import TelegramClient, events
from telethon.errors import RPCError

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.admin import panel_view
from broca_bot.keyboards import admin as kbd
from broca_bot.repositories.models import Document
from broca_bot.services.admin_documents import AdminDocumentService, DocumentError
from broca_bot.services.admin_upload import (
    AdminUploadService,
    UploadError,
    UploadSession,
    UploadStep,
)
from broca_bot.services.file_validation import UploadValidationError
from broca_bot.services.storage import DocumentStorage, StorageError

logger = logging.getLogger(__name__)

_FLOW_ERRORS = (UploadError, UploadValidationError, DocumentError, StorageError)


def register(
    client: TelegramClient,
    settings: Settings,
    upload_service: AdminUploadService,
    document_service: AdminDocumentService,
    storage: DocumentStorage,
) -> None:
    async def on_callback(event: events.CallbackQuery.Event) -> None:
        if not settings.is_admin(event.sender_id):
            await event.answer(texts.ADMIN_ONLY, alert=True)
            return
        await event.answer()
        parts = (event.data or b"").decode("utf-8", "replace").split(":")
        action = parts[2] if len(parts) > 2 else ""
        args = parts[3:]
        try:
            await _dispatch(event, action, args)
        except _FLOW_ERRORS as exc:
            await _show_error(event, exc)

    async def on_message(event: events.NewMessage.Event) -> None:
        if not settings.is_admin(event.sender_id):
            return
        text = (event.text or "").strip()
        if text.startswith("/"):
            return  # let command handlers run
        upload = upload_service.get(event.sender_id)
        edit = document_service.get_edit(event.sender_id)
        has_file = getattr(event.message, "document", None) is not None
        try:
            if upload is not None and upload.step is UploadStep.AWAIT_FILE:
                if has_file:
                    await _receive_file(event, event.message)
                elif text:
                    await event.reply(_send_file_prompt())
            elif upload is not None and upload.step is UploadStep.SET_TITLE and text:
                await upload_service.set_title(event.sender_id, text)
                await event.reply(
                    texts.UPLOAD_ENTER_DESCRIPTION, buttons=kbd.description_keyboard()
                )
            elif upload is not None and upload.step is UploadStep.SET_DESCRIPTION and text:
                await upload_service.set_description(event.sender_id, text)
                await event.reply(
                    texts.UPLOAD_SELECT_MATERIAL, buttons=kbd.upload_material_keyboard()
                )
            elif edit is not None and text:
                document = await document_service.submit_edit_text(event.sender_id, text)
                await event.reply(texts.DOC_UPDATED)
                await _reply_detail(event, document)
        except _FLOW_ERRORS as exc:
            await _show_error(event, exc)

    # --- callback dispatch --------------------------------------------------

    async def _dispatch(event, action: str, args: list[str]) -> None:
        admin_id = event.sender_id
        if action == "home":
            await _cancel_all(admin_id)
            await _edit_or_reply(event, *panel_view(settings))
        elif action == "files":
            await _cancel_all(admin_id)
            await _edit_or_reply(event, texts.ADMIN_FILES_MENU, kbd.files_menu_keyboard())
        elif action == "add":
            await _start_upload(event)
        elif action == "addpg":
            await _show_upload_categories(event, int(args[0]))
        elif action == "upcat":
            await upload_service.select_category(admin_id, int(args[0]))
            await _edit_or_reply(event, _send_file_prompt(), kbd.cancel_keyboard())
        elif action == "upskip":
            await upload_service.set_description(admin_id, None)
            await _edit_or_reply(
                event, texts.UPLOAD_SELECT_MATERIAL, kbd.upload_material_keyboard()
            )
        elif action == "upmat":
            await upload_service.select_material_type(admin_id, args[0])
            await _edit_or_reply(event, texts.UPLOAD_SELECT_ACCESS, kbd.upload_access_keyboard())
        elif action == "upacc":
            session = await upload_service.select_access_level(admin_id, args[0])
            text, buttons = await _confirm_view(session)
            await _edit_or_reply(event, text, buttons)
        elif action == "upok":
            document = await upload_service.confirm(admin_id)
            await _edit_or_reply(
                event, texts.UPLOAD_SUCCESS.format(title=document.title), kbd.files_menu_keyboard()
            )
        elif action == "cancel":
            await _cancel_all(admin_id)
            await _edit_or_reply(event, texts.ADMIN_FILES_MENU, kbd.files_menu_keyboard())
        elif action == "list":
            await _show_list(event, int(args[0]))
        elif action == "doc":
            await _show_detail(event, int(args[0]))
        elif action == "etitle":
            await _start_edit(event, int(args[0]), texts.DOC_EDIT_TITLE_PROMPT, title=True)
        elif action == "edesc":
            await _start_edit(event, int(args[0]), texts.DOC_EDIT_DESC_PROMPT, title=False)
        elif action == "ecat":
            await _show_edit_categories(event, int(args[0]), 0)
        elif action == "ecatpg":
            await _show_edit_categories(event, int(args[0]), int(args[1]))
        elif action == "emat":
            await _edit_or_reply(
                event, texts.DOC_EDIT_TYPE_PROMPT, kbd.edit_material_keyboard(int(args[0]))
            )
        elif action == "eacc":
            await _edit_or_reply(
                event, texts.DOC_EDIT_ACCESS_PROMPT, kbd.edit_access_keyboard(int(args[0]))
            )
        elif action == "edcat":
            document = await document_service.change_category(admin_id, int(args[0]), int(args[1]))
            await _edit_or_reply(event, *await _detail_view(document))
        elif action == "edmat":
            document = await document_service.change_material_type(admin_id, int(args[0]), args[1])
            await _edit_or_reply(event, *await _detail_view(document))
        elif action == "edacc":
            document = await document_service.change_access_level(admin_id, int(args[0]), args[1])
            await _edit_or_reply(event, *await _detail_view(document))
        elif action == "toggle":
            document = await document_service.toggle_active(admin_id, int(args[0]))
            await _edit_or_reply(event, *await _detail_view(document))
        elif action == "del":
            document = await document_service.get(int(args[0]))
            if document is None:
                await _edit_or_reply(event, texts.DOC_NOT_FOUND, kbd.files_menu_keyboard())
            else:
                await _edit_or_reply(
                    event,
                    texts.DOC_DELETE_CONFIRM.format(title=document.title),
                    kbd.delete_confirm_keyboard(document.id),
                )
        elif action == "delok":
            await document_service.delete_permanently(admin_id, int(args[0]))
            await _edit_or_reply(event, texts.DOC_DELETED, kbd.files_menu_keyboard())

    # --- upload helpers -----------------------------------------------------

    async def _start_upload(event) -> None:
        document_service.cancel_edit(event.sender_id)
        await upload_service.start(event.sender_id)
        options, page, total = await upload_service.category_options(0)
        if not options:
            await upload_service.cancel(event.sender_id)
            await _edit_or_reply(event, texts.UPLOAD_NO_CATEGORIES, kbd.files_menu_keyboard())
            return
        await _edit_or_reply(
            event, texts.UPLOAD_SELECT_CATEGORY, kbd.upload_category_keyboard(options, page, total)
        )

    async def _show_upload_categories(event, page: int) -> None:
        options, page, total = await upload_service.category_options(page)
        await _edit_or_reply(
            event, texts.UPLOAD_SELECT_CATEGORY, kbd.upload_category_keyboard(options, page, total)
        )

    async def _receive_file(event, message) -> None:
        file = message.file
        try:
            extension = upload_service.precheck(file.name, file.mime_type, file.size)
        except UploadValidationError as exc:
            await _show_error(event, exc)
            return
        staging = storage.staging_path(extension)
        try:
            await client.download_media(message, file=staging)
        except (OSError, RPCError):
            storage.cleanup_staging(staging)
            logger.warning("upload download failed for admin %s", event.sender_id)
            await event.reply(texts.UPLOAD_ERROR_MESSAGES["download_failed"])
            return
        await upload_service.attach_file(event.sender_id, staging, file.name, file.mime_type)
        await event.reply(texts.UPLOAD_ENTER_TITLE, buttons=kbd.cancel_keyboard())

    async def _confirm_view(session: UploadSession) -> tuple[str, list]:
        category = await document_service.category_label(session.category_id)
        summary = texts.UPLOAD_SUMMARY.format(
            title=session.title,
            category=category,
            material=texts.MATERIAL_TYPE_LABELS[session.material_type],
            access=texts.ACCESS_LEVEL_LABELS[session.access_level],
            file_name=session.file_name,
            size=_human_size(session.file_size),
        )
        return texts.UPLOAD_CONFIRM.format(summary=summary), kbd.confirm_keyboard()

    # --- management helpers -------------------------------------------------

    async def _show_list(event, page: int) -> None:
        result = await document_service.list_documents(page)
        if result.total == 0:
            await _edit_or_reply(event, texts.DOC_LIST_EMPTY, kbd.files_menu_keyboard())
            return
        text = texts.DOC_LIST_HEADER.format(
            page=result.page + 1, total_pages=result.total_pages, total=result.total
        )
        buttons = kbd.document_list_keyboard(result.documents, result.page, result.total_pages)
        await _edit_or_reply(event, text, buttons)

    async def _show_detail(event, document_id: int) -> None:
        document = await document_service.get(document_id)
        if document is None:
            await _edit_or_reply(event, texts.DOC_NOT_FOUND, kbd.files_menu_keyboard())
            return
        await _edit_or_reply(event, *await _detail_view(document))

    async def _reply_detail(event, document: Document) -> None:
        text, buttons = await _detail_view(document)
        await event.reply(text, buttons=buttons)

    async def _detail_view(document: Document) -> tuple[str, list]:
        category = await document_service.category_label(document.category_id)
        text = texts.DOC_DETAIL.format(
            title=document.title,
            category=category,
            material=texts.MATERIAL_TYPE_LABELS.get(document.material_type, document.material_type),
            access=texts.ACCESS_LEVEL_LABELS.get(document.access_level, document.access_level),
            status=texts.DOC_STATUS_ACTIVE if document.is_active else texts.DOC_STATUS_INACTIVE,
            file_name=document.file_name,
            size=_human_size(document.file_size),
            downloads=document.download_count,
        )
        return text, kbd.document_detail_keyboard(document)

    async def _start_edit(event, document_id: int, prompt: str, *, title: bool) -> None:
        await upload_service.cancel(event.sender_id)
        if title:
            await document_service.start_edit_title(event.sender_id, document_id)
        else:
            await document_service.start_edit_description(event.sender_id, document_id)
        await _edit_or_reply(event, prompt, kbd.edit_text_keyboard(document_id))

    async def _show_edit_categories(event, document_id: int, page: int) -> None:
        options, page, total = await upload_service.category_options(page)
        await _edit_or_reply(
            event,
            texts.DOC_EDIT_CATEGORY_PROMPT,
            kbd.edit_category_keyboard(document_id, options, page, total),
        )

    # --- shared helpers -----------------------------------------------------

    async def _cancel_all(admin_id: int) -> None:
        await upload_service.cancel(admin_id)
        document_service.cancel_edit(admin_id)

    async def _show_error(event, exc: Exception) -> None:
        code = getattr(exc, "code", "io_error")
        template = texts.UPLOAD_ERROR_MESSAGES.get(code, texts.UPLOAD_ERROR_MESSAGES["io_error"])
        if "{max_mb}" in template:
            template = template.format(max_mb=settings.max_upload_size_bytes // (1024 * 1024))
        buttons = (
            kbd.cancel_keyboard()
            if upload_service.get(event.sender_id) is not None
            else kbd.files_menu_keyboard()
        )
        await _edit_or_reply(event, f"⚠️ {template}", buttons)

    def _send_file_prompt() -> str:
        return texts.UPLOAD_SEND_FILE.format(
            max_mb=settings.max_upload_size_bytes // (1024 * 1024)
        )

    client.add_event_handler(on_callback, events.CallbackQuery(pattern=rb"^broca:adm:"))
    client.add_event_handler(on_message, events.NewMessage(incoming=True))


async def _edit_or_reply(event, text: str, buttons) -> None:
    if isinstance(event, events.CallbackQuery.Event):
        try:
            await event.edit(text, buttons=buttons)
            return
        except RPCError:
            pass
    await event.reply(text, buttons=buttons)


def _human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"
