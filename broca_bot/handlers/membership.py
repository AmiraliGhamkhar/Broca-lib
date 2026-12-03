"""/membership: manual membership recheck through the onboarding gate."""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot.config import Settings
from broca_bot.handlers.onboarding import send_outcome


def register(client: TelegramClient, settings: Settings, onboarding_service) -> None:
    async def on_membership(event: events.NewMessage.Event) -> None:
        outcome = await onboarding_service.recheck(event.sender_id)
        await send_outcome(event, outcome, settings)

    client.add_event_handler(
        on_membership, events.NewMessage(pattern=r"^/membership(?:@\w+)?(?:\s|$)")
    )
