"""Ban enforcement at the transport layer, for both messages and callbacks.

A ban must block library access, delivery and protected callbacks. The
onboarding service also checks bans, but some interactions such as ``/help``
do not use it. :func:`guard` wraps an ordinary-user handler so the moderation
check happens first, on either transport, before feature code runs:

* **Callback** — the press is acknowledged with a rejection alert (Telegram
  spins forever otherwise) and the ban screen is sent as an edit.
* **Message** — the ban screen is replied.

Administrators bypass the gate. That is deliberate: an admin account that was
banned by mistake must still be able to open ``/admin`` and lift the ban. Being
an admin is checked server-side against ``ADMIN_IDS``, never by the presence of
a button.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from telethon import events

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.rendering import answer, send_text
from broca_bot.services.moderation import BanNotice, ModerationService

logger = logging.getLogger(__name__)

Handler = Callable[..., Awaitable[None]]


def ban_text(notice: BanNotice) -> str:
    """Full Persian ban screen, including the stored reason when present."""
    text = texts.BANNED
    if notice.has_reason:
        text += texts.BANNED_REASON.format(reason=notice.reason)
    if notice.banned_at:
        text += texts.BANNED_AT.format(date=notice.banned_at[:10])
    return text


def is_private_event(event) -> bool:
    """Fail closed unless Telegram identifies the event as a private chat."""
    return getattr(event, "is_private", False) is True


async def send_ban_notice(event, notice: BanNotice) -> None:
    """Deliver the ban screen on either transport (never raises to the caller)."""
    text = ban_text(notice)
    if isinstance(event, events.CallbackQuery.Event):
        await answer(event, texts.BANNED_ALERT, alert=True)
    await send_text(event, text)


def guard(
    handler: Handler,
    moderation: ModerationService,
    settings: Settings,
    *,
    name: str | None = None,
) -> Handler:
    """Wrap *handler* so banned users are stopped before it runs.

    ``settings.is_admin`` is consulted first so an administrator is never locked
    out of their own panel by their own ban row.
    """

    label = name or getattr(handler, "__name__", "handler")

    async def guarded(event, *args, **kwargs):
        if not is_private_event(event):
            if isinstance(event, events.CallbackQuery.Event):
                await answer(event, texts.PRIVATE_CHAT_ONLY, alert=True)
            else:
                await send_text(event, texts.PRIVATE_CHAT_ONLY)
            return
        sender_id = getattr(event, "sender_id", None)
        if not settings.is_admin(sender_id):
            notice = await moderation.blocked(sender_id)
            if notice is not None:
                logger.info("blocked interaction from banned user %s on %s", sender_id, label)
                await send_ban_notice(event, notice)
                return
            if sender_id is None:
                return
        await handler(event, *args, **kwargs)

    guarded.__name__ = f"guarded_{label}"
    guarded._guarded_handler = handler  # type: ignore[attr-defined]
    return guarded
