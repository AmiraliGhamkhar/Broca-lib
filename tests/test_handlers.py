"""Phase 3 handler tests: onboarding flow, callbacks, admin bypass, library gate."""

from __future__ import annotations

import pytest

from broca_bot import texts
from broca_bot.handlers import register_handlers
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService
from tests.doubles import (
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_callback_handler,
    find_message_handler,
)


@pytest.fixture
def wired(repos, settings):
    """Register all handlers with a real onboarding service + fake membership."""
    client = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    service = OnboardingService(repos.users, membership)
    register_handlers(client, settings, repos, onboarding_service=service)
    return client, membership, service


async def test_start_new_member_is_asked_student_status(wired, repos):
    client, _membership, _service = wired
    event = FakeEvent(sender_id=42, first_name="Ali")
    await find_message_handler(client, "/start")(event)
    assert texts.STUDENT_QUESTION in event.replies[-1][0]
    assert repos.users.get_by_telegram_id(42) is not None


async def test_start_not_member_shows_join_screen(wired, settings):
    client, membership, _service = wired
    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)
    event = FakeEvent(sender_id=42)
    await find_message_handler(client, "/start")(event)
    text, buttons = event.replies[-1]
    assert settings.channel_url in text
    assert buttons is not None


async def test_start_unverifiable_fails_closed(wired):
    client, membership, _service = wired
    membership.result = MembershipResult(MembershipStatus.UNVERIFIABLE)
    event = FakeEvent(sender_id=42)
    await find_message_handler(client, "/start")(event)
    assert "امکان بررسی عضویت" in event.replies[-1][0]


async def test_start_banned_user_is_blocked(wired, repos):
    client, _membership, _service = wired
    repos.users.create(42)
    repos.users.ban(42, reason="spam")
    event = FakeEvent(sender_id=42)
    await find_message_handler(client, "/start")(event)
    assert "مسدود" in event.replies[0][0]


async def test_student_yes_callback_saves_and_grants_full(wired, repos):
    client, _membership, _service = wired
    await find_message_handler(client, "/start")(FakeEvent(sender_id=42))
    event = FakeEvent(sender_id=42)
    await find_callback_handler(client, texts.STUDENT_YES_CALLBACK_DATA)(event)
    assert repos.users.get_by_telegram_id(42).is_isfahan_student is True
    assert event.replies[0][0] == texts.READY_FULL


async def test_student_no_callback_saves_and_grants_public(wired, repos):
    client, _membership, _service = wired
    await find_message_handler(client, "/start")(FakeEvent(sender_id=42))
    event = FakeEvent(sender_id=42)
    await find_callback_handler(client, texts.STUDENT_NO_CALLBACK_DATA)(event)
    assert repos.users.get_by_telegram_id(42).is_isfahan_student is False
    assert event.replies[0][0] == texts.READY_PUBLIC


async def test_recheck_callback_reruns_gate(wired, repos):
    client, membership, _service = wired
    await find_message_handler(client, "/start")(FakeEvent(sender_id=42))
    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)
    event = FakeEvent(sender_id=42)
    await find_callback_handler(client, texts.MEMBERSHIP_CALLBACK_DATA)(event)
    assert "عضویت" in event.replies[0][0]
    assert len(event.answers) == 1


async def test_answered_user_not_asked_again(wired, repos):
    client, _membership, _service = wired
    await find_message_handler(client, "/start")(FakeEvent(sender_id=42))
    await find_callback_handler(client, texts.STUDENT_YES_CALLBACK_DATA)(FakeEvent(sender_id=42))
    event = FakeEvent(sender_id=42)
    await find_message_handler(client, "/start")(event)
    assert event.replies[-1][0] == texts.READY_FULL


async def test_library_gate_blocks_non_member(wired, settings):
    client, membership, _service = wired
    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)
    event = FakeEvent(sender_id=42)
    await find_message_handler(client, "/library")(event)
    assert settings.channel_url in event.replies[0][0]


async def test_library_ready_shows_access_level(wired, repos):
    client, _membership, _service = wired
    await find_message_handler(client, "/start")(FakeEvent(sender_id=42))
    await find_callback_handler(client, texts.STUDENT_YES_CALLBACK_DATA)(FakeEvent(sender_id=42))
    event = FakeEvent(sender_id=42)
    await find_message_handler(client, "/library")(event)
    text = event.replies[0][0]
    assert texts.LIBRARY_HOME in text
    assert texts.LIBRARY_ACCESS_FULL in text


async def test_admin_panel_accessible_without_onboarding(wired):
    client, _membership, _service = wired
    event = FakeEvent(sender_id=6094930586)  # configured admin, never onboarded
    await find_message_handler(client, "/admin")(event)
    text, buttons = event.replies[0]
    assert "پنل مدیریت" in text
    assert buttons is not None  # file-management entry button


async def test_admin_panel_denied_for_non_admin(wired):
    client, _membership, _service = wired
    event = FakeEvent(sender_id=999)
    await find_message_handler(client, "/admin")(event)
    assert event.replies[0][0] == texts.ADMIN_ONLY
