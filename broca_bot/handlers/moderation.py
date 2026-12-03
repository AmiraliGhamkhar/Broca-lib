"""Ban enforcement at the transport layer, for both messages and callbacks.

Phase 7 requires a ban to block *library access*, *document delivery*, and
*protected callback operations*. The onboarding gate already does that for full
flows, but two kinds of interaction never reach it:

* intermediate library navigation (fast stored-status path), and
* a callback whose answer is sent before the gate runs.

:func:`guard` wraps an ordinary-user handler so the moderation check happens
**first**, on either transport, before a single line of feature code runs:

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
from telethon.errors import RPCError

from broca_bot import texts
from broca_bot.config import Settings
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


async def send_ban_notice(event, notice: BanNotice) -> None:
    """Deliver the ban screen on either transport (never raises to the caller)."""
    text = ban_text(notice)
    if isinstance(event, events.CallbackQuery.Event):
        try:
            await event.answer(texts.BANNED_ALERT, alert=True)
        except RPCError:  # pragma: no cover - query too old
            logger.debug("could not answer banned callback")
        try:
            await event.edit(text, buttons=None)
            return
        except RPCError:
            pass  # message not editable; fall through to a plain reply
    await event.reply(text)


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
