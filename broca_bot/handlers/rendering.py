"""One place that sends text to users, so escaping and parse mode always agree.

Why this module exists
----------------------
The bot echoes database text back to users: category names, document titles,
descriptions, usernames, ban reasons. That text may contain ``<``, ``>`` or ``&``,
which Telegram's HTML parser would try to interpret (dropping it, or failing the
whole message).

Two bugs are possible and both have been seen:

* **Under-escaping** — interpolating raw text and letting the parser eat it.
* **Over-escaping / mode drift** — escaping to ``&amp;`` for an HTML parser that
  is not actually enabled, so users read the literal ``&amp;``.

The fix is to make the pair inseparable: every send goes through
:func:`send_text`, which passes ``texts.escaped()`` output *and*
``parse_mode="html"`` in the same call. Handlers never call ``event.reply`` with
user data directly, so the two cannot drift apart.
"""

from __future__ import annotations

import logging

from telethon import events
from telethon.errors import RPCError

from broca_bot import texts

logger = logging.getLogger(__name__)

PARSE_MODE = "html"


async def send_text(
    event, message: str, *, buttons=None, reply_markup=None, edit: bool | None = None
) -> None:
    """Send *message* with HTML parse mode, escaping any untrusted content.

    ``texts.escaped`` is idempotent for text that is already escaped and leaves
    ``@mentions`` alone, so callers can pass either a literal Persian template or
    a string with database values already interpolated.

    ``edit`` selects the transport: ``True`` edits the message the event refers
    to (falling back to a reply), ``False`` always sends a new message, and
    ``None`` edits only when the event is a button press.
    """
    payload = texts.escaped(message)
    should_edit = isinstance(event, events.CallbackQuery.Event) if edit is None else edit
    if should_edit:
        try:
            await event.edit(payload, buttons=buttons, parse_mode=PARSE_MODE)
            return
        except RPCError as exc:
            logger.debug("edit failed (%s); replying instead", exc)
    kwargs = {"buttons": buttons, "parse_mode": PARSE_MODE}
    if reply_markup is not None:
        kwargs["reply_markup"] = reply_markup
    await event.reply(payload, **kwargs)


async def answer(event, message: str | None = None, *, alert: bool = False) -> None:
    """Acknowledge a callback (Telegram spins until this happens).

    Callback answers and alerts carry **no parse mode** — Telegram shows the
    string literally — so *message* is deliberately not escaped here. Escaping it
    would make popups read ``&amp;``. Keep these strings free of user data.
    """
    try:
        if message is None:
            await event.answer()
        else:
            await event.answer(message, alert=alert)
    except RPCError:  # pragma: no cover - query too old to answer
        logger.debug("could not answer callback")
