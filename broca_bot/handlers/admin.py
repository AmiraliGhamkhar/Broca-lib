"""/admin: admin-only panel and entry point to file management.

Authorization reads ``ADMIN_IDS`` through ``Settings.is_admin`` — no IDs are
hard-coded here. Opening the panel resets any in-progress upload/edit session so
the admin always starts from a clean state.
"""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot import __version__, texts
from broca_bot.config import Settings
from broca_bot.keyboards.admin import admin_panel_keyboard


def panel_view(settings: Settings) -> tuple[str, list]:
    text = texts.ADMIN_PANEL.format(
        version=__version__,
        channel=settings.channel_username,
        data_dir=settings.data_dir,
        timezone=settings.app_timezone.key,
        admin_count=len(settings.admin_ids),
    )
    return text, admin_panel_keyboard()


def register(client: TelegramClient, settings: Settings, upload_service, document_service) -> None:
    async def on_admin(event: events.NewMessage.Event) -> None:
        if not settings.is_admin(event.sender_id):
            await event.reply(texts.ADMIN_ONLY)
            return
        await upload_service.cancel(event.sender_id)
        document_service.cancel_edit(event.sender_id)
        text, buttons = panel_view(settings)
        await event.reply(text, buttons=buttons)

    client.add_event_handler(on_admin, events.NewMessage(pattern=r"^/admin(?:@\w+)?(?:\s|$)"))
