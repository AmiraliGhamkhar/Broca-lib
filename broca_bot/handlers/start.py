"""/start and /help: welcome message and command guide."""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.keyboards.user import start_keyboard


def register(client: TelegramClient, settings: Settings) -> None:
    async def on_start(event: events.NewMessage.Event) -> None:
        await event.reply(
            texts.WELCOME.format(channel_url=settings.channel_url),
            buttons=start_keyboard(settings.channel_url),
        )

    async def on_help(event: events.NewMessage.Event) -> None:
        await event.reply(texts.HELP)

    client.add_event_handler(on_start, events.NewMessage(pattern=r"^/start(?:@\w+)?(?:\s|$)"))
    client.add_event_handler(on_help, events.NewMessage(pattern=r"^/help(?:@\w+)?(?:\s|$)"))
