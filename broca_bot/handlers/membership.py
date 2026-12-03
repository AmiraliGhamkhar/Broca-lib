"""/membership: manual membership recheck through the onboarding gate."""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot.config import Settings
from broca_bot.handlers.moderation import guard
from broca_bot.handlers.onboarding import send_outcome
from broca_bot.services.moderation import ModerationService


def register(
    client: TelegramClient,
    settings: Settings,
    onboarding_service,
    moderation: ModerationService,
) -> None:
    async def on_membership(event: events.NewMessage.Event) -> None:
        outcome = await onboarding_service.recheck(event.sender_id)
        await send_outcome(event, outcome, settings)

    client.add_event_handler(
        guard(on_membership, moderation, settings, name="membership"),
        events.NewMessage(pattern=r"^/membership(?:@\w+)?(?:\s|$)"),
    )
