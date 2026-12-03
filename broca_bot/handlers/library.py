"""/library: gated entry. Enforces onboarding; delivery arrives in Phase 4."""

from __future__ import annotations

from telethon import TelegramClient, events

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.onboarding import send_outcome
from broca_bot.services.onboarding import LibraryAccess, OnboardingStep


def register(client: TelegramClient, settings: Settings, onboarding_service) -> None:
    async def show_library(event) -> None:
        outcome = await onboarding_service.recheck(event.sender_id)
        if outcome.step is OnboardingStep.READY:
            text = (
                texts.LIBRARY_READY_FULL
                if outcome.access_level is LibraryAccess.FULL
                else texts.LIBRARY_READY_PUBLIC
            )
            await event.reply(text)
        else:
            await send_outcome(event, outcome, settings)

    async def on_library(event: events.NewMessage.Event) -> None:
        await show_library(event)

    async def on_library_callback(event: events.CallbackQuery.Event) -> None:
        await event.answer()
        await show_library(event)

    client.add_event_handler(on_library, events.NewMessage(pattern=r"^/library(?:@\w+)?(?:\s|$)"))
    client.add_event_handler(
        on_library_callback, events.CallbackQuery(pattern=texts.LIBRARY_CALLBACK_DATA)
    )
