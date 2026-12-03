"""Membership status check (Phase 1 diagnostic; full gating arrives later).

Works both as the ``/membership`` command and as the inline
"check membership" callback button from the welcome keyboard.
"""

from __future__ import annotations

import logging

from telethon import TelegramClient, events

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.services.membership import MembershipCheckError, MembershipService

logger = logging.getLogger(__name__)


def register(
    client: TelegramClient,
    settings: Settings,
    service: MembershipService | None = None,
) -> None:
    if service is None:
        service = MembershipService(client, settings.channel_username)

    async def report(event: events.NewMessage.Event | events.CallbackQuery.Event) -> None:
        try:
            is_member = await service.is_member(event.sender_id)
        except MembershipCheckError as exc:
            logger.warning("membership check unavailable: %s", exc)
            await event.reply(texts.MEMBERSHIP_ERROR)
            return
        if is_member:
            await event.reply(texts.MEMBER_OK)
        else:
            await event.reply(texts.MEMBER_NO.format(channel_url=settings.channel_url))

    async def on_command(event: events.NewMessage.Event) -> None:
        await report(event)

    async def on_callback(event: events.CallbackQuery.Event) -> None:
        await event.answer()  # stop the client-side loading spinner
        await report(event)

    client.add_event_handler(
        on_command, events.NewMessage(pattern=r"^/membership(?:@\w+)?(?:\s|$)")
    )
    client.add_event_handler(
        on_callback, events.CallbackQuery(pattern=texts.MEMBERSHIP_CALLBACK_DATA)
    )
