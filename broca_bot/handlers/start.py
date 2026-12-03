"""/start runs the onboarding gate; /help shows the command guide."""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.moderation import ban_text
from broca_bot.handlers.onboarding import send_outcome
from broca_bot.services.moderation import ModerationService


def register(
    client: TelegramClient,
    settings: Settings,
    onboarding_service,
    moderation: ModerationService,
) -> None:
    async def on_start(event: events.NewMessage.Event) -> None:
        # Cheapest possible gate: a banned user is told so immediately and
        # never reaches registration/membership calls.
        if not settings.is_admin(event.sender_id):
            notice = await moderation.blocked(event.sender_id)
            if notice is not None:
                await event.reply(ban_text(notice))
                return
        sender = getattr(event, "sender", None)
        outcome = await onboarding_service.start(
            telegram_id=event.sender_id,
            username=getattr(sender, "username", None),
            first_name=getattr(sender, "first_name", None),
            last_name=getattr(sender, "last_name", None),
        )
        await send_outcome(event, outcome, settings)

    async def on_help(event: events.NewMessage.Event) -> None:
        if not settings.is_admin(event.sender_id):
            notice = await moderation.blocked(event.sender_id)
            if notice is not None:
                await event.reply(ban_text(notice))
                return
        await event.reply(texts.HELP)

    client.add_event_handler(on_start, events.NewMessage(pattern=r"^/start(?:@\w+)?(?:\s|$)"))
    client.add_event_handler(on_help, events.NewMessage(pattern=r"^/help(?:@\w+)?(?:\s|$)"))
