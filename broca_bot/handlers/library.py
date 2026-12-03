"""Library browsing handlers: /library, category navigation, document delivery.

All access decisions live in :class:`LibraryService` (server-side). This module
only parses compact callback data and renders results. Delivering a document
re-runs the full onboarding gate and checks the document's active/access state,
so forged callback data or document IDs cannot bypass restrictions. Internal
storage paths are never shown to users.
"""

from __future__ import annotations

import logging
import re

from telethon import TelegramClient, events
from telethon.errors import RPCError
from telethon.tl.types import DocumentAttributeFilename

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.moderation import guard
from broca_bot.handlers.onboarding import send_outcome
from broca_bot.handlers.rendering import send_text
from broca_bot.keyboards import library as keyboards
from broca_bot.services.library import DocumentRequestStatus, LibraryService, LibraryView
from broca_bot.services.moderation import ModerationService
from broca_bot.services.onboarding import OnboardingOutcome
from broca_bot.services.storage import DocumentStorage

logger = logging.getLogger(__name__)

_CALLBACK_RE = re.compile(
    rb"^broca:lib:(?:(home)(?::(\d+))?|cat:(\d+):(\d+)(?::(\d+))?|doc:(\d+))$"
)


# The persistent reply button. Matched as a regex (not ``func``) so it is a
# *command-style* handler like every other one: Telethon stops at the first
# matching handler registered for a message, and the admin panel's catch-all
# router keeps receiving ordinary prompt text.
_LIBRARY_BUTTON_PATTERN = r"^📚 ورود به کتابخانه$"


def register(
    client: TelegramClient,
    settings: Settings,
    library_service: LibraryService,
    storage: DocumentStorage,
    moderation: ModerationService,
) -> None:
    async def on_library(event: events.NewMessage.Event) -> None:
        result = await library_service.home(event.sender_id)
        await _send_result(event, result, settings)

    async def on_library_button(event: events.NewMessage.Event) -> None:
        """The persistent "ورود به کتابخانه" reply button."""
        result = await library_service.home(event.sender_id)
        await _send_result(event, result, settings)

    async def on_library_callback(event: events.CallbackQuery.Event) -> None:
        match = _CALLBACK_RE.match(event.data or b"")
        if match is None:
            await event.answer()
            return
        home, home_page, category_id, page, category_page, document_id = match.groups()
        if home is not None:
            await event.answer()
            result = await library_service.home(
                event.sender_id, category_page=int(home_page or 0)
            )
            await _send_result(event, result, settings)
        elif category_id is not None:
            await event.answer()
            result = await library_service.category(
                event.sender_id,
                int(category_id),
                int(page or 0),
                category_page=int(category_page or 0),
            )
            if result is None:
                # Deleted or hidden (e.g. a stale button from an old message):
                # answer visibly and offer one press back to the top.
                await _edit_or_reply(
                    event, texts.LIBRARY_CATEGORY_NOT_FOUND, keyboards.home_nav_keyboard()
                )
            else:
                await _send_result(event, result, settings)
        else:
            await _deliver(event, int(document_id))

    async def _deliver(event: events.CallbackQuery.Event, document_id: int) -> None:
        # Everything is re-checked here, immediately before sending: ban,
        # membership, student status, document state, category chain, access.
        request = await library_service.request_document(event.sender_id, document_id)
        if request.status is DocumentRequestStatus.ONBOARDING_REQUIRED:
            await event.answer()
            await send_outcome(event, request.onboarding_outcome, settings)
            return
        if request.status is DocumentRequestStatus.ACCESS_DENIED:
            await event.answer(texts.LIBRARY_ACCESS_DENIED, alert=True)
            return
        if request.status is DocumentRequestStatus.REPEATED:
            await event.answer(texts.LIBRARY_REPEATED_ALERT, alert=True)
            return
        if request.status is DocumentRequestStatus.NOT_AVAILABLE:
            await event.answer(texts.LIBRARY_DOC_NOT_AVAILABLE, alert=True)
            await _refresh_view(event, settings)
            return

        # Anti-replay: one press delivers; a held finger or a replayed callback
        # for the same file inside the cooldown is refused (and does not count).
        if not library_service.begin_delivery(event.sender_id, document_id):
            await event.answer(texts.LIBRARY_REPEATED_ALERT, alert=True)
            return

        document = request.document
        path = storage.resolve(document.stored_file_path)
        if path is None or path.stat().st_size == 0:
            logger.error("document id=%s has no usable stored file", document.id)
            library_service.release_delivery(event.sender_id, document_id)
            await event.answer(texts.LIBRARY_DOC_NOT_AVAILABLE, alert=True)
            return
        try:
            await client.send_file(
                event.chat_id,
                path,
                caption=_caption(document),
                force_document=True,
                attributes=[DocumentAttributeFilename(document.file_name)],
            )
        except (RPCError, OSError):
            logger.exception("failed to send document id=%s", document.id)
            # Nothing was delivered, so the user may retry immediately.
            library_service.release_delivery(event.sender_id, document_id)
            await event.answer(texts.LIBRARY_DELIVERY_ERROR, alert=True)
            return
        await event.answer()
        await library_service.record_download(request.user.id, document.id)

    async def _refresh_view(event, settings: Settings) -> None:
        """Re-render the library after a stale press so the user can continue."""
        try:
            result = await library_service.home(event.sender_id)
        except Exception:  # pragma: no cover - defensive; never fail the alert
            logger.exception("failed to refresh the library view")
            return
        if isinstance(result, LibraryView):
            text, buttons = _render_view(result)
            await send_text(event, text, buttons=buttons)

    # Banned users are stopped here, before any library code runs.
    client.add_event_handler(
        guard(on_library, moderation, settings, name="library"),
        events.NewMessage(pattern=r"^/library(?:@\w+)?(?:\s|$)"),
    )
    client.add_event_handler(
        guard(on_library_callback, moderation, settings, name="library_callback"),
        events.CallbackQuery(pattern=rb"^broca:lib:"),
    )
    # Persistent reply keyboard, so the library is one tap away from any chat.
    client.add_event_handler(
        guard(on_library_button, moderation, settings, name="library_button"),
        events.NewMessage(pattern=_LIBRARY_BUTTON_PATTERN),
    )


async def _send_result(event, result: LibraryView | OnboardingOutcome, settings: Settings) -> None:
    if isinstance(result, OnboardingOutcome):
        await send_outcome(event, result, settings)
        return
    text, buttons = _render_view(result)
    await _edit_or_reply(event, text, buttons)


async def _edit_or_reply(event, text: str, buttons) -> None:
    await send_text(event, text, buttons=buttons)


def _render_view(view: LibraryView) -> tuple[str, list]:
    if view.category is None:
        text = texts.LIBRARY_HOME
        if not view.subcategories:
            text += texts.LIBRARY_EMPTY_HOME
        elif view.category_total_pages > 1:
            text += texts.LIBRARY_PAGE_LINE.format(
                page=view.category_page + 1, total_pages=view.category_total_pages
            )
        buttons = keyboards.home_keyboard(view)
    else:
        text = texts.LIBRARY_CATEGORY_HEADER.format(name=view.category.name)
        if view.category.description:
            text += f"\n{view.category.description}"
        if view.total_documents:
            text += texts.LIBRARY_CATEGORY_COUNTS.format(
                total=view.total_documents, page=view.page + 1, total_pages=view.total_pages
            )
        if view.total_categories:
            text += texts.LIBRARY_SUBCATEGORY_COUNTS.format(
                total=view.total_categories,
                page=view.category_page + 1,
                total_pages=view.category_total_pages,
            )
        if not view.subcategories and not view.total_documents:
            text += texts.LIBRARY_EMPTY_CATEGORY
        buttons = keyboards.category_keyboard(view)
    access = (
        texts.LIBRARY_ACCESS_FULL if view.user.is_isfahan_student else texts.LIBRARY_ACCESS_PUBLIC
    )
    text += texts.LIBRARY_ACCESS_LINE.format(access=access)
    return text, buttons


def _caption(document) -> str:
    text = texts.LIBRARY_DOWNLOAD_CAPTION.format(title=document.title)
    if document.description:
        text += f"\n{document.description}"
    return text
