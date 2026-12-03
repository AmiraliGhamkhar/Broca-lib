"""Membership service tests: valid/left/kicked/restricted, errors, fail-closed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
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
    ChatAdminRights,
    ChatBannedRights,
    PeerChannel,
)

from broca_bot.services.membership import MembershipService, MembershipStatus

_PEER = PeerChannel(channel_id=1)


def _member():
    return ChannelParticipant(user_id=1, date=None)


def _admin():
    return ChannelParticipantAdmin(
        user_id=1, promoted_by=1, date=None, admin_rights=ChatAdminRights()
    )


def _creator():
    return ChannelParticipantCreator(user_id=1, admin_rights=ChatAdminRights())


def _left():
    return ChannelParticipantLeft(peer=_PEER)


def _banned(left: bool):
    return ChannelParticipantBanned(
        peer=_PEER,
        kicked_by=1,
        date=None,
        banned_rights=ChatBannedRights(until_date=None),
        left=left,
    )


class FakeInvoker:
    def __init__(self, participant=None, error: Exception | None = None) -> None:
        self.participant = participant
        self.error = error
        self.requests: list[object] = []

    async def __call__(self, request):
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(participant=self.participant)


@pytest.mark.parametrize("participant", [_member(), _admin(), _creator()])
async def test_active_participants_are_members(participant):
    service = MembershipService(FakeInvoker(participant=participant), "BrocaMed")
    result = await service.check(42)
    assert result.status is MembershipStatus.MEMBER
    assert result.is_member


async def test_uses_get_participant_request():
    invoker = FakeInvoker(participant=_member())
    service = MembershipService(invoker, "BrocaMed")
    await service.check(42)
    assert isinstance(invoker.requests[0], GetParticipantRequest)


async def test_not_participant_is_not_member():
    invoker = FakeInvoker(error=UserNotParticipantError(request=None))
    service = MembershipService(invoker, "BrocaMed")
    result = await service.check(42)
    assert result.status is MembershipStatus.NOT_MEMBER


async def test_left_is_not_member():
    service = MembershipService(FakeInvoker(participant=_left()), "BrocaMed")
    assert (await service.check(42)).status is MembershipStatus.NOT_MEMBER


@pytest.mark.parametrize("left", [True, False])
async def test_banned_or_restricted_is_not_member(left):
    service = MembershipService(FakeInvoker(participant=_banned(left)), "BrocaMed")
    assert (await service.check(42)).status is MembershipStatus.NOT_MEMBER


@pytest.mark.parametrize(
    "error",
    [
        ChannelPrivateError(request=None),
        ChatAdminRequiredError(request=None),
        ChannelInvalidError(request=None),
    ],
)
async def test_inaccessible_channel_is_unverifiable(error):
    service = MembershipService(FakeInvoker(error=error), "BrocaMed")
    result = await service.check(42)
    assert result.status is MembershipStatus.UNVERIFIABLE
    assert not result.is_member


async def test_flood_wait_is_unverifiable_with_retry_after():
    invoker = FakeInvoker(error=FloodWaitError(request=None, capture=7))
    service = MembershipService(invoker, "BrocaMed")
    result = await service.check(42)
    assert result.status is MembershipStatus.UNVERIFIABLE
    assert result.retry_after == 7


async def test_generic_rpc_error_is_unverifiable():
    invoker = FakeInvoker(error=RPCError(request=None, message="boom"))
    service = MembershipService(invoker, "BrocaMed")
    assert (await service.check(42)).status is MembershipStatus.UNVERIFIABLE


async def test_network_error_is_unverifiable():
    service = MembershipService(FakeInvoker(error=ConnectionError("down")), "BrocaMed")
    assert (await service.check(42)).status is MembershipStatus.UNVERIFIABLE


async def test_unexpected_error_fails_closed():
    service = MembershipService(FakeInvoker(error=ValueError("surprise")), "BrocaMed")
    assert (await service.check(42)).status is MembershipStatus.UNVERIFIABLE


async def test_missing_participant_fails_closed():
    service = MembershipService(FakeInvoker(participant=None), "BrocaMed")
    assert (await service.check(42)).status is MembershipStatus.UNVERIFIABLE
