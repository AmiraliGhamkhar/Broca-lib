"""Tests for the channel membership service (mocked Telegram invoker)."""

from __future__ import annotations

import pytest
from telethon.errors import (
    ChannelPrivateError,
    ChatAdminRequiredError,
    UserNotParticipantError,
)
from telethon.tl.functions.channels import GetParticipantRequest

from broca_bot.services.membership import MembershipCheckError, MembershipService


class FakeInvoker:
    def __init__(self, result=None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error
        self.requests: list[object] = []

    async def __call__(self, request):
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return self.result


async def test_member_returns_true():
    invoker = FakeInvoker(result=object())
    service = MembershipService(invoker, "BrocaMed")
    assert await service.is_member(42) is True
    assert isinstance(invoker.requests[0], GetParticipantRequest)


async def test_not_member_returns_false():
    invoker = FakeInvoker(error=UserNotParticipantError(request=None))
    service = MembershipService(invoker, "BrocaMed")
    assert await service.is_member(42) is False


@pytest.mark.parametrize(
    "error",
    [ChannelPrivateError(request=None), ChatAdminRequiredError(request=None)],
)
async def test_uninspectable_channel_raises(error):
    invoker = FakeInvoker(error=error)
    service = MembershipService(invoker, "BrocaMed")
    with pytest.raises(MembershipCheckError):
        await service.is_member(42)
