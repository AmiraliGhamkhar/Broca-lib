"""Admin document handlers: browse/search/review, metadata edits, upload workflow.

The upload state machine lives in :class:`AdminUploadService` (Phase 5, extended);
this module only drives it and renders. Document browsing, edits, (de)activation,
and deletion go through :class:`AdminDocumentService`. Every callback and message
is authorized by the presenter before dispatch and re-authorized by the services.
"""

from __future__ import annotations

import logging

from telethon.errors import RPCError

from broca_bot import texts
from broca_bot.handlers.admin_core import AdminPresenter, FlowError, render, reply_screen
from broca_bot.keyboards import admin as kbd
from broca_bot.services.admin_common import human_size
from broca_bot.services.admin_documents import DocumentFilter, EditField
from broca_bot.services.admin_upload import UploadError, UploadStep
from broca_bot.services.file_validation import UploadValidationError
from broca_bot.services.storage import StorageError

logger = logging.getLogger(__name__)

SEARCH = "doc_search"
EDIT_TITLE = "doc_edit_title"
EDIT_DESCRIPTION = "doc_edit_description"

FILTERS = {f.value: f for f in DocumentFilter}


def register(presenter: AdminPresenter) -> None:
    service = presenter.services.documents
    upload = presenter.services.upload
    storage = presenter.services.storage

    # --- list / search / review --------------------------------------------

    async def show_list(event, filter_value: str = "all", page_arg: str = "0"):
        doc_filter = FILTERS.get(filter_value, DocumentFilter.ALL)
        result = await service.list_documents(
            event.sender_id, int(page_arg), filter=doc_filter
        )
        if result.total == 0:
            return render(texts.DOC_LIST_EMPTY, kbd.documents_menu_keyboard())
        text = texts.DOCUMENT_LIST_HEADER.format(
            filter=texts.DOCUMENT_FILTER_BUTTONS[doc_filter.value],
            page=result.page + 1,
            total_pages=result.total_pages,
            total=result.total,
        )
        return render(
            text,
            kbd.document_list_keyboard(
                result.documents, result.page, result.total_pages, doc_filter.value
            ),
        )

    async def start_search(event, *_args):
        screen = presenter.prompt(
            event, SEARCH, texts.DOCUMENT_SEARCH_PROMPT, kbd.cancel_keyboard("documents")
        )
        return render(screen.text, screen.buttons)

    async def on_search(event, prompt_record):
        query = (event.text or "").strip()
        result = await service.list_documents(event.sender_id, 0, query=query)
        if result.total == 0:
            return render(texts.DOCUMENT_SEARCH_EMPTY, kbd.documents_menu_keyboard())
        text = texts.DOCUMENT_SEARCH_HEADER.format(
            query=query[:40], total=result.total
        )
        return render(
            text,
            kbd.document_list_keyboard(result.documents, 0, result.total_pages, "all"),
        )

    async def show_review(event, page_arg: str = "0"):
        result = await service.review_queue(event.sender_id, int(page_arg))
        if result.total == 0:
            return render(texts.DOCUMENT_REVIEW_EMPTY, kbd.documents_menu_keyboard())
        text = texts.DOCUMENT_REVIEW_HEADER.format(
            page=result.page + 1, total_pages=result.total_pages, total=result.total
        )
        return render(
            text, kbd.review_keyboard(result.documents, result.page, result.total_pages)
        )

    async def show_detail(event, document_id: str, filter_value: str = "all", *_args):
        detail = await service.detail(event.sender_id, int(document_id))
        document = detail.document
        text = texts.ADMIN_DOC_DETAIL.format(
            title=document.title,
            category=detail.category_label,
            material=texts.MATERIAL_TYPE_LABELS.get(
                document.material_type, document.material_type
            ),
            access=texts.ACCESS_LEVEL_LABELS.get(
                document.access_level, document.access_level
            ),
            status=(
                texts.DOC_STATUS_ACTIVE if document.is_active else texts.DOC_STATUS_INACTIVE
            ),
            downloads=document.download_count,
            file_name=document.file_name,
            size=detail.file_size_label,
            id=document.id,
        )
        if not detail.has_file:
            text += texts.ADMIN_DOC_FILE_MISSING_WARNING
        presenter.prompts.clear(event.sender_id)
        return render(text, kbd.document_detail_keyboard(document, filter_value))

    # --- metadata edits -----------------------------------------------------

    async def start_edit(event, field: str, document_id: str):
        kind = EDIT_TITLE if field == "title" else EDIT_DESCRIPTION
        await service.start_edit(
            event.sender_id,
            int(document_id),
            EditField.TITLE if field == "title" else EditField.DESCRIPTION,
        )
        screen = presenter.prompt(
            event,
            kind,
            texts.ADMIN_DOC_EDIT_PROMPT[field],
            kbd.edit_text_keyboard(int(document_id)),
            document_id=document_id,
        )
        return render(screen.text, screen.buttons)

    async def on_edit_text(event, prompt_record):
        document = await service.submit_edit_text(event.sender_id, event.text)
        return await show_detail(event, str(document.id))

    async def show_edit_categories(event, document_id: str, page_arg: str = "0"):
        options, page, total = await upload.category_options(
            int(page_arg), admin_id=event.sender_id
        )
        if not options:
            return render(texts.UPLOAD_NO_CATEGORIES, kbd.documents_menu_keyboard())
        return render(
            texts.DOC_EDIT_CATEGORY_PROMPT,
            kbd.edit_category_keyboard(int(document_id), options, page, total),
        )

    async def apply_category(event, document_id: str, category_id: str):
        document = await service.change_category(
            event.sender_id, int(document_id), int(category_id)
        )
        return await show_detail(event, str(document.id))

    async def show_edit_material(event, document_id: str):
        return render(
            texts.DOC_EDIT_TYPE_PROMPT, kbd.edit_material_keyboard(int(document_id))
        )

    async def apply_material(event, document_id: str, material_type: str):
        document = await service.change_material_type(
            event.sender_id, int(document_id), material_type
        )
        return await show_detail(event, str(document.id))

    async def show_edit_access(event, document_id: str):
        return render(
            texts.DOC_EDIT_ACCESS_PROMPT, kbd.edit_access_keyboard(int(document_id))
        )

    async def apply_access(event, document_id: str, access_level: str):
        document = await service.change_access_level(
            event.sender_id, int(document_id), access_level
        )
        return await show_detail(event, str(document.id))

    # --- lifecycle ----------------------------------------------------------

    async def toggle(event, document_id: str):
        document = await service.toggle_active(event.sender_id, int(document_id))
        if document.is_active:
            return render(texts.ADMIN_DOC_RESTORED.format(title=document.title))
        return render(texts.ADMIN_DOC_DEACTIVATED.format(title=document.title))

    async def restore(event, document_id: str):
        document = await service.restore(event.sender_id, int(document_id))
        return render(texts.ADMIN_DOC_RESTORED.format(title=document.title))

    async def start_delete(event, document_id: str):
        detail = await service.detail(event.sender_id, int(document_id))
        return render(
            texts.ADMIN_DOC_DELETE_CONFIRM.format(title=detail.document.title),
            kbd.delete_confirm_keyboard(detail.document.id),
        )

    async def confirm_delete(event, document_id: str):
        detail = await service.detail(event.sender_id, int(document_id))
        await service.delete_permanently(event.sender_id, int(document_id))
        return render(
            texts.ADMIN_DOC_DELETED.format(title=detail.document.title),
            kbd.documents_menu_keyboard(),
        )

    # --- upload workflow ----------------------------------------------------

    async def start_upload(event, *_args):
        await upload.start(event.sender_id)
        service.cancel_edit(event.sender_id)
        options, page, total = await upload.category_options(0, admin_id=event.sender_id)
        if not options:
            await upload.cancel(event.sender_id)
            return render(texts.UPLOAD_NO_CATEGORIES, kbd.documents_menu_keyboard())
        return render(
            texts.UPLOAD_SELECT_CATEGORY,
            kbd.upload_category_keyboard(options, page, total),
        )

    async def show_upload_categories(event, page_arg: str):
        options, page, total = await upload.category_options(
            int(page_arg), admin_id=event.sender_id
        )
        return render(
            texts.UPLOAD_SELECT_CATEGORY,
            kbd.upload_category_keyboard(options, page, total),
        )

    async def select_upload_category(event, category_id: str):
        await upload.select_category(event.sender_id, int(category_id))
        return render(_send_file_prompt(presenter), kbd.cancel_keyboard("documents"))

    async def skip_description(event, *_args):
        await upload.set_description(event.sender_id, None)
        return render(texts.UPLOAD_SELECT_MATERIAL, kbd.upload_material_keyboard())

    async def select_material(event, material_type: str):
        await upload.select_material_type(event.sender_id, material_type)
        return render(texts.UPLOAD_SELECT_ACCESS, kbd.upload_access_keyboard())

    async def select_access(event, access_level: str):
        session = await upload.select_access_level(event.sender_id, access_level)
        return await _confirm_view(event, session)

    async def confirm_upload(event, *_args):
        document = await upload.confirm(event.sender_id)
        return render(
            texts.UPLOAD_SUCCESS.format(title=document.title),
            kbd.documents_menu_keyboard(),
        )

    async def cancel(event, *_args):
        await upload.cancel(event.sender_id)
        service.cancel_edit(event.sender_id)
        presenter.prompts.clear(event.sender_id)
        return render(texts.ADMIN_FILES_MENU, kbd.documents_menu_keyboard())

    # --- upload helper views ------------------------------------------------

    async def _confirm_view(event, session) -> str:
        category = await service.category_label(event.sender_id, session.category_id)
        summary = texts.UPLOAD_SUMMARY.format(
            title=session.title,
            category=category,
            material=texts.MATERIAL_TYPE_LABELS[session.material_type],
            access=texts.ACCESS_LEVEL_LABELS[session.access_level],
            file_name=session.file_name,
            size=human_size(session.file_size),
        )
        return render(texts.UPLOAD_CONFIRM.format(summary=summary), kbd.confirm_upload_keyboard())

    # --- message steps (title / description / file) ------------------------

    async def on_upload_file(event, prompt_record):
        """A file/photo/document arrived while the workflow awaits one."""
        session = upload.get(event.sender_id)
        message = event.message
        if session is None:
            return None
        if session.step is not UploadStep.AWAIT_FILE:
            if event.text:
                return None
            return render(_send_file_prompt(presenter), kbd.cancel_keyboard("documents"))
        file = message.file
        try:
            extension = upload.precheck(file.name, file.mime_type, file.size)
        except UploadValidationError as exc:
            raise FlowError(_upload_error(presenter, exc)) from exc
        staging = storage.staging_path(extension)
        try:
            await presenter.client.download_media(message, file=staging)
        except (OSError, RPCError) as exc:
            storage.cleanup_staging(staging)
            logger.warning("upload download failed for admin %s", event.sender_id)
            raise FlowError(texts.UPLOAD_ERROR_MESSAGES["download_failed"]) from exc
        try:
            await upload.attach_file(event.sender_id, staging, file.name, file.mime_type)
        except UploadValidationError as exc:
            raise FlowError(_upload_error(presenter, exc)) from exc
        except UploadError as exc:
            raise FlowError(_upload_error(presenter, exc)) from exc
        except StorageError as exc:
            raise FlowError(_upload_error(presenter, exc)) from exc
        screen = presenter.prompt(
            event, UPLOAD_TITLE, texts.UPLOAD_ENTER_TITLE, kbd.cancel_keyboard()
        )
        return reply_screen(screen.text, screen.buttons)

    async def on_upload_title(event, prompt_record):
        await upload.set_title(event.sender_id, event.text)
        screen = presenter.prompt(
            event,
            UPLOAD_DESCRIPTION,
            texts.UPLOAD_ENTER_DESCRIPTION,
            kbd.description_keyboard(),
        )
        return render(screen.text, screen.buttons)

    async def on_upload_description(event, prompt_record):
        await upload.set_description(event.sender_id, event.text)
        return render(texts.UPLOAD_SELECT_MATERIAL, kbd.upload_material_keyboard())

    async def on_upload_text(event, prompt_record):
        """Text arrived while a file is expected: re-prompt instead of ignoring."""
        session = upload.get(event.sender_id)
        if session is not None and session.step is UploadStep.AWAIT_FILE:
            return render(_send_file_prompt(presenter), kbd.cancel_keyboard())
        return None

    # --- wiring -------------------------------------------------------------

    presenter.add("list", "*:*", show_list, ints=(False, True))
    presenter.add("dsearch", "", start_search)
    presenter.add("review", "*", show_review, ints=(True,))
    presenter.add("doc", "*", show_detail, ints=(True,))
    presenter.add("doc", "*:*", show_detail, ints=(True, False))
    presenter.add(
        "etitle", "*", lambda event, doc_id: start_edit(event, "title", doc_id), ints=(True,)
    )
    presenter.add(
        "edesc", "*", lambda event, doc_id: start_edit(event, "description", doc_id), ints=(True,)
    )
    presenter.add("ecat", "*", show_edit_categories, ints=(True,))
    presenter.add("ecatpg", "*:*", show_edit_categories, ints=(True, True))
    presenter.add("edcat", "*:*", apply_category, ints=(True, True))
    presenter.add("emat", "*", show_edit_material, ints=(True,))
    presenter.add("edmat", "*:*", apply_material, ints=(True, False))
    presenter.add("eacc", "*", show_edit_access, ints=(True,))
    presenter.add("edacc", "*:*", apply_access, ints=(True, False))
    presenter.add("toggle", "*", toggle, ints=(True,))
    presenter.add("restore", "*", restore, ints=(True,))
    presenter.add("del", "*", start_delete, ints=(True,))
    presenter.add("delok", "*", confirm_delete, ints=(True,))
    presenter.add("add", "", start_upload)
    presenter.add("addpg", "*", show_upload_categories, ints=(True,))
    presenter.add("upcat", "*", select_upload_category, ints=(True,))
    presenter.add("upskip", "", skip_description)
    presenter.add("upmat", "*", select_material)
    presenter.add("upacc", "*", select_access)
    presenter.add("upok", "", confirm_upload)
    presenter.add("cancel", "", cancel)

    presenter.on_text("file", on_upload_file)
    presenter.on_text(UPLOAD_TITLE, on_upload_title)
    presenter.on_text(UPLOAD_DESCRIPTION, on_upload_description)
    presenter.on_text("upload_await_file", on_upload_text)
    presenter.on_text(EDIT_TITLE, on_edit_text)
    presenter.on_text(EDIT_DESCRIPTION, on_edit_text)
    presenter.on_text(SEARCH, on_search)


UPLOAD_TITLE = "upload_title"
UPLOAD_DESCRIPTION = "upload_description"


def _send_file_prompt(presenter: AdminPresenter) -> str:
    return texts.UPLOAD_SEND_FILE.format(
        max_mb=presenter.settings.max_upload_size_bytes // (1024 * 1024)
    )


def _upload_error(presenter: AdminPresenter, exc: Exception) -> str:
    code = getattr(exc, "code", "io_error")
    template = texts.UPLOAD_ERROR_MESSAGES.get(code, texts.UPLOAD_ERROR_MESSAGES["io_error"])
    if "{max_mb}" in template:
        template = template.format(max_mb=presenter.settings.max_upload_size_bytes // (1024 * 1024))
    return template
