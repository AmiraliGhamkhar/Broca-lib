"""Channel membership checking (Phase 1: diagnostic only; gating comes later).

The service depends on a narrow ``RequestInvoker`` protocol instead of the
full Telethon client, so it is unit-testable without a network (DIP/ISP).
"""

from __future__ import annotations

from typing import Protocol

from telethon.errors import ChannelPrivateError, ChatAdminRequiredError, UserNotParticipantError
from telethon.tl.functions.channels import GetParticipantRequest


class RequestInvoker(Protocol):
    """Anything that can execute a Telethon request (the client, or a test double)."""

    async def __call__(self, request: object) -> object: ...


class MembershipCheckError(Exception):
    """The bot cannot inspect the channel (e.g. it is not a channel admin)."""


class MembershipService:
    """Check whether a user is a member of the configured channel."""

    def __init__(self, invoker: RequestInvoker, channel_username: str) -> None:
        self._invoke = invoker
        self._channel = channel_username

    async def is_member(self, user_id: int) -> bool:
        try:
            await self._invoke(
                GetParticipantRequest(channel=self._channel, participant=user_id)
            )
        except UserNotParticipantError:
            return False
        except (ChannelPrivateError, ChatAdminRequiredError) as exc:
            raise MembershipCheckError(
                f"Cannot inspect channel @{self._channel}; "
                "the bot must be an administrator of the channel."
            ) from exc
        return True
