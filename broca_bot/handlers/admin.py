"""/admin: the Telegram admin panel — entry point, main menu, and navigation.

Authorization is enforced by :class:`~broca_bot.handlers.admin_core.AdminPresenter`
for every callback and free-text message, and again by the services before any
read or mutation. Opening the panel resets unfinished prompts and upload/edit
sessions so an admin always starts from a clean state.
"""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.admin_core import AdminPresenter, AdminServices, render
from broca_bot.keyboards import admin as kbd


async def _cancel_everything(presenter: AdminPresenter, admin_id: int) -> None:
    presenter.prompts.clear(admin_id)
    document_service = presenter.services.documents
    if document_service.get_edit(admin_id) is not None:
        document_service.cancel_edit(admin_id)
    upload = presenter.services.upload
    if upload.get(admin_id) is not None:
        # Removes the in-progress upload session and its staged file.
        await upload.cancel(admin_id)


def register(client: TelegramClient, settings: Settings, services: AdminServices) -> AdminPresenter:
    presenter = AdminPresenter(client=client, settings=settings, services=services)
    _register_navigation(presenter)
    return presenter


def _register_navigation(presenter: AdminPresenter) -> None:
    async def on_admin(event: events.NewMessage.Event):
        if not presenter.settings.is_admin(event.sender_id):
            await event.reply(texts.ADMIN_ONLY)
            return
        await _cancel_everything(presenter, event.sender_id)
        screen = presenter.panel_screen()
        await presenter.reply(event, screen)

    async def on_panel(event, *_args):
        presenter.prompts.clear(event.sender_id)
        screen = presenter.panel_screen()
        return render(screen.text, screen.buttons)

    async def on_categories(event, *_args):
        presenter.prompts.clear(event.sender_id)
        return render(texts.CATEGORY_MENU, kbd.category_menu_keyboard())

    async def on_documents(event, *_args):
        presenter.prompts.clear(event.sender_id)
        return render(texts.DOCUMENT_MENU, kbd.documents_menu_keyboard())

    async def on_users(event, *_args):
        presenter.prompts.clear(event.sender_id)
        return render(texts.USER_MENU, kbd.users_menu_keyboard())

    async def on_content(event, *_args):
        presenter.prompts.clear(event.sender_id)
        return render(texts.CONTENT_MENU, kbd.content_menu_keyboard())

    async def on_exit(event, *_args):
        presenter.prompts.clear(event.sender_id)
        return render(texts.ADMIN_EXIT, kbd.back_to_panel_keyboard())

    async def on_cancel(event: events.NewMessage.Event) -> None:
        """Escape hatch for a stuck prompt (also available as buttons)."""
        if not presenter.settings.is_admin(event.sender_id):
            await event.reply(texts.ADMIN_ONLY)
            return
        await _cancel_everything(presenter, event.sender_id)
        await event.reply(texts.ADMIN_PROMPT_ABORTED, buttons=kbd.back_to_panel_keyboard())

    presenter.add("panel", "", on_panel)
    presenter.add("categories", "", on_categories)
    presenter.add("documents", "", on_documents)
    presenter.add("users", "", on_users)
    presenter.add("content", "", on_content)
    presenter.add("exit", "", on_exit)

    client = presenter.client
    client.add_event_handler(
        on_admin, events.NewMessage(pattern=r"^/admin(?:@\w+)?(?:\s|$)")
    )
    client.add_event_handler(
        on_cancel, events.NewMessage(pattern=r"^/cancel(?:@\w+)?(?:\s|$)")
    )
    presenter.register_callbacks()
    presenter.register_messages()


__all__ = ["register"]
