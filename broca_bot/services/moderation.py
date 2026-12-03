"""Ban enforcement for ordinary users, checked on every entry point.

Why a separate service
----------------------
The onboarding gate already refuses a banned user, but *reaching* that gate
requires a service round-trip that some paths skip for speed (intermediate
library navigation) and some callbacks perform only after answering the press.
Phase 7 makes the guarantee explicit and cheap:

* **One authoritative check** — :meth:`ModerationService.blocked` reads the single
  ``users.is_banned`` row and returns a ready-to-send :class:`BanNotice`.
* **Both transports** — :func:`broca_bot.handlers.moderation.guard` wraps every
  ordinary-user message and callback handler, so a banned user is stopped before
  any feature code runs, whether they send text or press an inline button.
* **Server-side only** — there is no client state to forge. The database row is
  the truth, so unbanning restores access on the user's very next interaction.

Administrators are never blocked: ``ADMIN_IDS`` short-circuits the check, which
keeps the panel reachable even from an account that was banned by mistake.

The service is deliberately framework-free (repository in, frozen dataclass out)
so every rule is unit-testable without Telegram.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from broca_bot.repositories.models import User
from broca_bot.repositories.users import UsersRepository


@dataclass(frozen=True)
class BanNotice:
    """The Persian message shown to a banned user, with the stored reason."""

    reason: str | None
    banned_at: str | None
    telegram_id: int

    @property
    def has_reason(self) -> bool:
        return bool(self.reason and self.reason.strip())


@dataclass(frozen=True)
class AccessCheck:
    """Outcome of the moderation gate for one interaction."""

    allowed: bool
    notice: BanNotice | None = None
    user: User | None = None


class ModerationService:
    """Read-side ban gate (writes live in :class:`AdminUserService`)."""

    def __init__(self, users: UsersRepository) -> None:
        self._users = users

    async def check(self, telegram_id: int | None) -> AccessCheck:
        """Decide whether this Telegram ID may use the library right now.

        An unknown user (never started the bot) is *not* blocked here — the
        onboarding flow registers them. Only an explicit ban blocks, so a
        missing row can never lock anybody out of ``/start``.
        """
        if telegram_id is None:
            return AccessCheck(allowed=False, notice=None)
        user = await asyncio.to_thread(self._users.get_by_telegram_id, telegram_id)
        if user is None or not user.is_banned:
            return AccessCheck(allowed=True, user=user)
        return AccessCheck(
            allowed=False,
            user=user,
            notice=BanNotice(
                reason=user.ban_reason,
                banned_at=user.banned_at,
                telegram_id=user.telegram_id,
            ),
        )

    async def blocked(self, telegram_id: int | None) -> BanNotice | None:
        """Convenience wrapper: the notice when banned, otherwise ``None``."""
        check = await self.check(telegram_id)
        return check.notice

    async def delete_user_data_guard(self, telegram_id: int) -> bool:
        """Whether this ID is currently banned (used to skip download logging)."""
        check = await self.check(telegram_id)
        return not check.allowed
