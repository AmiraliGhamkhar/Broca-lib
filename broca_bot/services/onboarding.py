"""User onboarding orchestration: registration, ban, membership, student status.

The service is async (membership checks hit Telegram) and offloads synchronous
repository calls with ``asyncio.to_thread``.
It contains no Telegram I/O beyond the injected membership service, so every
branch is unit-testable with a fake membership gateway and a real temp database.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from broca_bot.config import Settings
from broca_bot.repositories.models import User
from broca_bot.repositories.users import UsersRepository
from broca_bot.services.membership import MembershipResult, MembershipStatus


class MembershipChecker(Protocol):
    """Membership gateway, implemented by Telegram and offline test doubles."""

    async def check(self, user_id: int) -> MembershipResult: ...


class OnboardingStep(Enum):
    BANNED = "banned"
    JOIN_CHANNEL = "join_channel"
    MEMBERSHIP_UNVERIFIABLE = "membership_unverifiable"
    ASK_STUDENT_STATUS = "ask_student_status"
    READY = "ready"


class LibraryAccess(Enum):
    FULL = "full"
    PUBLIC = "public"


@dataclass(frozen=True)
class OnboardingOutcome:
    step: OnboardingStep
    user: User
    membership: MembershipResult | None = None
    access_level: LibraryAccess | None = None


class OnboardingService:
    def __init__(
        self,
        users: UsersRepository,
        membership: MembershipChecker,
        settings: Settings | None = None,
    ) -> None:
        self._users = users
        self._membership = membership
        # When set, administrators bypass the gate entirely (channel membership,
        # student question, and their own ban row). The panel must never be
        # unreachable — including when an admin was banned by mistake and needs
        # to lift that very ban. ``None`` (tests) disables the exemption.
        self._settings = settings

    def is_admin(self, telegram_id: int) -> bool:
        return self._settings is not None and self._settings.is_admin(telegram_id)

    async def start(
        self,
        *,
        telegram_id: int,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> OnboardingOutcome:
        """Identify the user, create the record if needed, refresh last_seen."""
        user = await asyncio.to_thread(
            self._users.get_or_create,
            telegram_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
        )
        return await self._route(user)

    async def _admin_outcome(self, user: User) -> OnboardingOutcome:
        """Ready outcome for an administrator; no membership call, no ban gate."""
        return OnboardingOutcome(
            OnboardingStep.READY, user, membership=None, access_level=LibraryAccess.FULL
        )

    async def recheck(self, telegram_id: int) -> OnboardingOutcome:
        """Re-run the gate for an existing user (membership recheck callback)."""
        user = await asyncio.to_thread(self._users.get_by_telegram_id, telegram_id)
        if user is None:
            user = await asyncio.to_thread(self._users.get_or_create, telegram_id)
        else:
            await asyncio.to_thread(self._users.touch_last_seen, telegram_id)
        return await self._route(user)

    async def set_student_status(self, telegram_id: int, is_student: bool | None) -> None:
        """Persist the self-declared status. Reusable for admin overrides."""
        await asyncio.to_thread(self._users.set_student_status, telegram_id, is_student)

    async def answer_student_status(self, telegram_id: int, is_student: bool) -> OnboardingOutcome:
        """Accept one answer only after the ban and live-membership checks pass.

        The conditional write prevents old buttons from reversing an existing
        answer or a concurrent admin override. Admins may explicitly reset a
        user's status to unanswered when a new declaration is desired.
        """
        outcome = await self.recheck(telegram_id)
        if outcome.step is not OnboardingStep.ASK_STUDENT_STATUS:
            return outcome
        await asyncio.to_thread(
            self._users.answer_student_status_if_unanswered, telegram_id, is_student
        )
        return await self.recheck(telegram_id)

    async def _route(self, user: User) -> OnboardingOutcome:
        if self.is_admin(user.telegram_id):
            return await self._admin_outcome(user)
        if user.is_banned:
            return OnboardingOutcome(OnboardingStep.BANNED, user)

        membership = await self._membership.check(user.telegram_id)
        if membership.status is MembershipStatus.UNVERIFIABLE:
            return OnboardingOutcome(
                OnboardingStep.MEMBERSHIP_UNVERIFIABLE, user, membership=membership
            )
        if membership.status is MembershipStatus.NOT_MEMBER:
            return OnboardingOutcome(OnboardingStep.JOIN_CHANNEL, user, membership=membership)

        if user.is_isfahan_student is None:
            return OnboardingOutcome(OnboardingStep.ASK_STUDENT_STATUS, user, membership=membership)

        access = LibraryAccess.FULL if user.is_isfahan_student else LibraryAccess.PUBLIC
        return OnboardingOutcome(
            OnboardingStep.READY, user, membership=membership, access_level=access
        )
