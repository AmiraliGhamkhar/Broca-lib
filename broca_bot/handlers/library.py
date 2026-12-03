"""/library: placeholder until browsing/delivery is implemented (Phase 4)."""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot import texts
from broca_bot.config import Settings


def register(client: TelegramClient, settings: Settings) -> None:
    async def on_library(event: events.NewMessage.Event) -> None:
        await event.reply(texts.LIBRARY_PLACEHOLDER)

    client.add_event_handler(on_library, events.NewMessage(pattern=r"^/library(?:@\w+)?(?:\s|$)"))
