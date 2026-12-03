"""Handler registration and behavior tests using fake client/event doubles."""

from __future__ import annotations

from broca_bot import texts
from broca_bot.handlers import admin, library, membership, register_handlers, start
from broca_bot.services.membership import MembershipCheckError
from tests.doubles import FakeClient, FakeEvent, find_callback_handler, find_message_handler


class FakeMembershipService:
    def __init__(self, member: bool = True, error: Exception | None = None) -> None:
        self.member = member
        self.error = error

    async def is_member(self, user_id: int) -> bool:
        if self.error is not None:
            raise self.error
        return self.member


def test_register_handlers_attaches_all(settings):
    client = FakeClient()
    register_handlers(client, settings)
    # start(2) + membership(2) + library(1) + admin(1) = 6 handlers
    assert len(client.handlers) == 6


async def test_start_replies_welcome_with_keyboard(settings):
    client = FakeClient()
    start.register(client, settings)
    event = FakeEvent()
    await find_message_handler(client, "/start")(event)
    assert len(event.replies) == 1
    text, buttons = event.replies[0]
    assert "بروکا" in text
    assert settings.channel_url in text
    assert buttons is not None


async def test_help_replies_guide(settings):
    client = FakeClient()
    start.register(client, settings)
    event = FakeEvent()
    await find_message_handler(client, "/help")(event)
    assert "/membership" in event.replies[0][0]


async def test_membership_member(settings):
    client = FakeClient()
    membership.register(client, settings, service=FakeMembershipService(member=True))
    event = FakeEvent()
    await find_message_handler(client, "/membership")(event)
    assert event.replies[0][0] == texts.MEMBER_OK


async def test_membership_not_member(settings):
    client = FakeClient()
    membership.register(client, settings, service=FakeMembershipService(member=False))
    event = FakeEvent()
    await find_message_handler(client, "/membership")(event)
    assert settings.channel_url in event.replies[0][0]


async def test_membership_error(settings):
    client = FakeClient()
    membership.register(
        client, settings, service=FakeMembershipService(error=MembershipCheckError("x"))
    )
    event = FakeEvent()
    await find_message_handler(client, "/membership")(event)
    assert event.replies[0][0] == texts.MEMBERSHIP_ERROR


async def test_membership_callback_answers_and_replies(settings):
    client = FakeClient()
    membership.register(client, settings, service=FakeMembershipService(member=True))
    event = FakeEvent()
    await find_callback_handler(client)(event)
    assert len(event.answers) == 1
    assert event.replies[0][0] == texts.MEMBER_OK


async def test_library_placeholder(settings):
    client = FakeClient()
    library.register(client, settings)
    event = FakeEvent()
    await find_message_handler(client, "/library")(event)
    assert event.replies[0][0] == texts.LIBRARY_PLACEHOLDER


async def test_admin_denied_for_non_admin(settings):
    client = FakeClient()
    admin.register(client, settings)
    event = FakeEvent(sender_id=999)
    await find_message_handler(client, "/admin")(event)
    assert event.replies[0][0] == texts.ADMIN_ONLY


async def test_admin_panel_for_admin(settings):
    client = FakeClient()
    admin.register(client, settings)
    event = FakeEvent(sender_id=6094930586)
    await find_message_handler(client, "/admin")(event)
    text = event.replies[0][0]
    assert "بروکا" in text
    assert settings.channel_username in text
