"""Reusable channel-membership checking via Telethon MTProto participant lookup.

Design guarantees
-----------------
* Checks the **actual** Telegram membership every time; never trusts a previous
  database value.
* **Fails closed**: any API/network/verification problem yields ``UNVERIFIABLE``,
  which callers must treat as "not a confirmed member".
* Distinguishes a real "not a member" result from an error.

The bot must be an **administrator** of the channel for ``GetParticipantRequest``
to inspect other users. No special admin permissions beyond that are required.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from telethon.errors import (
    ChannelInvalidError,
    ChannelPrivateError,
    ChatAdminRequiredError,
    FloodWaitError,
    RPCError,
    UserNotParticipantError,
)
from telethon.tl.functions.channels import GetParticipantRequest
from telethon.tl.types import (
    ChannelParticipant,
    ChannelParticipantAdmin,
    ChannelParticipantBanned,
    ChannelParticipantCreator,
    ChannelParticipantLeft,
    ChannelParticipantSelf,
)

logger = logging.getLogger(__name__)


class RequestInvoker(Protocol):
    """Anything that can execute a Telethon request (the client, or a test double)."""

    async def __call__(self, request: object) -> object: ...


class MembershipStatus(Enum):
    MEMBER = "member"
    NOT_MEMBER = "not_member"
    UNVERIFIABLE = "unverifiable"


@dataclass(frozen=True)
class MembershipResult:
    status: MembershipStatus
    reason: str = ""
    retry_after: int | None = None

    @property
    def is_member(self) -> bool:
        return self.status is MembershipStatus.MEMBER


class MembershipService:
    """Check whether a user is a member of the configured public channel."""

    def __init__(self, invoker: RequestInvoker, channel_username: str) -> None:
        self._invoke = invoker
        self._channel = channel_username

    async def check(self, user_id: int) -> MembershipResult:
        try:
            result = await self._invoke(
                GetParticipantRequest(channel=self._channel, participant=user_id)
            )
        except UserNotParticipantError:
            return MembershipResult(MembershipStatus.NOT_MEMBER, "not_participant")
        except FloodWaitError as exc:
            return MembershipResult(
                MembershipStatus.UNVERIFIABLE, "flood_wait", retry_after=exc.seconds
            )
        except (ChannelPrivateError, ChatAdminRequiredError, ChannelInvalidError):
            # Bot is not an admin of the channel, or the channel is inaccessible.
            return MembershipResult(MembershipStatus.UNVERIFIABLE, "channel_inaccessible")
        except RPCError as exc:
            return MembershipResult(
                MembershipStatus.UNVERIFIABLE, f"rpc_error:{type(exc).__name__}"
            )
        except (OSError, TimeoutError):
            return MembershipResult(MembershipStatus.UNVERIFIABLE, "network_error")
        except Exception as exc:  # fail closed on anything unexpected
            logger.warning("unexpected membership-check error: %s", exc)
            return MembershipResult(MembershipStatus.UNVERIFIABLE, "unexpected_error")

        return self._classify(getattr(result, "participant", None))

    @staticmethod
    def _classify(participant: object) -> MembershipResult:
        # Kicked / restricted participants are treated as non-members (fail closed).
        if isinstance(participant, ChannelParticipantBanned):
            return MembershipResult(MembershipStatus.NOT_MEMBER, "banned_or_restricted")
        if isinstance(participant, ChannelParticipantLeft):
            return MembershipResult(MembershipStatus.NOT_MEMBER, "left")
        if isinstance(
            participant,
            (
                ChannelParticipant,
                ChannelParticipantSelf,
                ChannelParticipantAdmin,
                ChannelParticipantCreator,
            ),
        ):
            return MembershipResult(MembershipStatus.MEMBER, "active")
        # Unknown / missing participant type: cannot confirm membership.
        return MembershipResult(MembershipStatus.UNVERIFIABLE, "unexpected_participant")
