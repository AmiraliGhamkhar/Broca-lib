"""/start runs the onboarding gate; /help shows the command guide."""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.onboarding import send_outcome


def register(client: TelegramClient, settings: Settings, onboarding_service) -> None:
    async def on_start(event: events.NewMessage.Event) -> None:
        sender = getattr(event, "sender", None)
        outcome = await onboarding_service.start(
            telegram_id=event.sender_id,
            username=getattr(sender, "username", None),
            first_name=getattr(sender, "first_name", None),
            last_name=getattr(sender, "last_name", None),
        )
        await send_outcome(event, outcome, settings)

    async def on_help(event: events.NewMessage.Event) -> None:
        await event.reply(texts.HELP)

    client.add_event_handler(on_start, events.NewMessage(pattern=r"^/start(?:@\w+)?(?:\s|$)"))
    client.add_event_handler(on_help, events.NewMessage(pattern=r"^/help(?:@\w+)?(?:\s|$)"))
