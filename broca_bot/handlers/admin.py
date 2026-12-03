"""/admin: admin-only runtime status panel (Phase 1 diagnostic).

Full admin workflows (documents, categories, users, stats) arrive in Phase 5.
Authorization reads ``ADMIN_IDS`` through ``Settings.is_admin`` — no IDs are
hard-coded here.
"""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot import __version__, texts
from broca_bot.config import Settings


def register(client: TelegramClient, settings: Settings) -> None:
    async def on_admin(event: events.NewMessage.Event) -> None:
        if not settings.is_admin(event.sender_id):
            await event.reply(texts.ADMIN_ONLY)
            return
        await event.reply(
            texts.ADMIN_PANEL.format(
                version=__version__,
                channel=settings.channel_username,
                data_dir=settings.data_dir,
                timezone=settings.app_timezone.key,
                admin_count=len(settings.admin_ids),
            )
        )

    client.add_event_handler(on_admin, events.NewMessage(pattern=r"^/admin(?:@\w+)?(?:\s|$)"))
