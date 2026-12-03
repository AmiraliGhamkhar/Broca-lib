"""Phase 7: ban enforcement across **both** transports.

A ban must block library access, document delivery and protected callbacks —
whether the user sends a message or presses an inline button — and it must take
effect immediately, without any client-side state to forge. These tests drive the
real handlers registered by ``register_handlers`` so they exercise the exact
wrapping the production bot uses.
"""

from __future__ import annotations

import pytest

from broca_bot import texts
from broca_bot.handlers import moderation as moderation_handlers
from broca_bot.handlers import register_handlers
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.moderation import ModerationService
from broca_bot.services.onboarding import OnboardingService
from tests.doubles import (
    FakeCallbackEvent,
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_callback_handler,
    find_message_handler,
)

ADMIN = 6094930586
BANNED = 424242
REASON = "نقض قوانین کتابخانه"


@pytest.fixture
def membership():
    return FakeMembership(MembershipResult(MembershipStatus.MEMBER))


@pytest.fixture
def client(repos, settings, membership):
    fake = FakeClient()
    register_handlers(
        fake,
        settings,
        repos,
        onboarding_service=OnboardingService(repos.users, membership, settings),
    )
    return fake


@pytest.fixture
def banned_user(repos):
    """A registered student who has been banned, with a stored reason."""
    user = repos.users.create(BANNED, username="spammer", first_name="اسپم")
    repos.users.set_student_status(BANNED, True)
    repos.users.ban(BANNED, reason=REASON)
    return user


@pytest.fixture
def document(repos):
    category = repos.categories.create("عمومی")
    return repos.documents.create(
        title="جزوه",
        file_name="lecture.pdf",
        stored_file_path="lecture.pdf",
        category_id=category.id,
        access_level="public",
        file_size=128,
    )


async def message(client, command: str, sender: int = BANNED) -> FakeEvent:
    event = FakeEvent(sender_id=sender, text=command)
    await find_message_handler(client, command)(event)
    return event


async def press(client, data: bytes, sender: int = BANNED) -> FakeCallbackEvent:
    event = FakeCallbackEvent(sender_id=sender, data=data)
    await find_callback_handler(client, data)(event)
    return event


def only_text(event) -> str:
    assert event.replies, "expected a reply"
    return event.replies[0][0]


# --- message transport ------------------------------------------------------


async def test_start_shows_ban_screen_with_reason(client, banned_user):
    event = await message(client, "/start")
    text = only_text(event)
    assert texts.BANNED in text
    assert REASON in text
    assert "2026" in text or "تاریخ مسدودی" in text


async def test_help_is_blocked_for_banned_user(client, banned_user):
    event = await message(client, "/help")
    assert texts.BANNED in only_text(event)
    assert texts.HELP not in only_text(event)


async def test_library_command_is_blocked(client, banned_user):
    event = await message(client, "/library")
    assert texts.BANNED in only_text(event)


async def test_library_button_is_blocked(client, banned_user):
    """The persistent reply button is a message path too, so it is gated."""
    event = FakeEvent(sender_id=BANNED, text=texts.LIBRARY_BUTTON)
    await find_message_handler(client, texts.LIBRARY_BUTTON)(event)
    assert texts.BANNED in only_text(event)


async def test_banned_user_never_reaches_membership_api(client, banned_user, membership):
    """The gate answers before onboarding can call Telegram at all."""
    await message(client, "/start")
    assert membership.calls == []


# --- callback transport -----------------------------------------------------


async def test_document_delivery_callback_is_blocked(client, banned_user, document):
    event = await press(client, f"broca:lib:doc:{document.id}".encode())
    assert event.answers, "callback must be acknowledged"
    assert event.answers[0][1].get("alert") is True
    assert texts.BANNED in event.edits[0][0]
    assert client.sent_files == []  # nothing was delivered


async def test_category_navigation_callback_is_blocked(client, banned_user, repos, document):
    category_id = document.category_id
    event = await press(client, f"broca:lib:cat:{category_id}:0".encode())
    assert texts.BANNED in event.edits[0][0]
    assert not any(texts.LIBRARY_HOME in text for text, _ in event.edits)


async def test_home_callback_is_blocked(client, banned_user):
    event = await press(client, b"broca:lib:home")
    assert texts.BANNED in event.edits[0][0]


@pytest.mark.parametrize(
    "data",
    [texts.STUDENT_YES_CALLBACK_DATA, texts.STUDENT_NO_CALLBACK_DATA],
)
async def test_student_callbacks_are_blocked(client, banned_user, data):
    event = await press(client, data)
    assert event.answers[0][1].get("alert") is True
    assert texts.BANNED in event.edits[0][0]


async def test_membership_recheck_callback_is_blocked(client, banned_user, membership):
    event = await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    assert texts.BANNED in event.edits[0][0]
    assert membership.calls == []


async def test_ban_blocks_download_counting(client, repos, banned_user, document):
    """No download row may be written for a blocked delivery."""
    event = await press(client, f"broca:lib:doc:{document.id}".encode())
    assert texts.BANNED in event.edits[0][0]
    assert repos.documents.get_by_id(document.id).download_count == 0
    assert repos.downloads.count_for_document(document.id) == 0


# --- the ban is live, not cached --------------------------------------------


async def test_unban_restores_access_on_the_next_interaction(client, repos, banned_user):
    event = await message(client, "/library")
    assert texts.BANNED in only_text(event)

    repos.users.unban(BANNED)

    event = await message(client, "/library")
    assert texts.BANNED not in only_text(event)


async def test_ban_applies_to_an_already_onboarded_user(client, repos):
    """A user who used the bot successfully is stopped the moment they are banned."""
    repos.users.create(BANNED, username="good")
    repos.users.set_student_status(BANNED, True)
    first = await message(client, "/library")
    assert texts.BANNED not in only_text(first)

    repos.users.ban(BANNED, reason=REASON)
    second = await message(client, "/library")
    assert texts.BANNED in only_text(second)


async def test_unknown_user_is_not_blocked_by_the_gate(client, repos):
    """Only an explicit ban blocks; a missing row must not lock out ``/start``."""
    event = await message(client, "/start", sender=555000111)
    assert texts.BANNED not in only_text(event)
    assert repos.users.get_by_telegram_id(555000111) is not None


# --- administrators are exempt ----------------------------------------------


async def test_admin_can_still_open_the_panel_while_banned(client, repos):
    """An admin account banned by mistake must be able to lift its own ban."""
    repos.users.create(ADMIN, username="owner")
    repos.users.ban(ADMIN, reason="accidental")
    event = await message(client, "/admin", sender=ADMIN)
    assert texts.ADMIN_PANEL[:12] in only_text(event)


async def test_admin_library_access_is_not_blocked(client, repos, document):
    repos.users.create(ADMIN, username="owner")
    repos.users.ban(ADMIN)
    event = await message(client, "/library", sender=ADMIN)
    assert texts.BANNED not in only_text(event)


# --- guard unit behaviour ----------------------------------------------------


async def test_guard_passes_through_for_allowed_users(settings):
    calls: list[str] = []

    async def handler(event):
        calls.append("ran")

    class Repo:
        def get_by_telegram_id(self, telegram_id):
            return None

    guarded = moderation_handlers.guard(handler, ModerationService(Repo()), settings)
    await guarded(FakeEvent(sender_id=777))
    assert calls == ["ran"]


async def test_guard_answers_then_edits_for_callbacks(settings):
    from types import SimpleNamespace

    calls: list[str] = []

    async def handler(event):
        calls.append("ran")

    class Repo:
        def get_by_telegram_id(self, telegram_id):
            return SimpleNamespace(
                is_banned=True, ban_reason="r", banned_at=None, telegram_id=telegram_id
            )

    guarded = moderation_handlers.guard(handler, ModerationService(Repo()), settings)
    event = FakeCallbackEvent(sender_id=888, data=b"broca:lib:home")
    await guarded(event)
    assert calls == []
    assert event.answers[0][1]["alert"] is True
    assert "r" in event.edits[0][0]


async def test_guard_falls_back_to_reply_when_edit_fails(settings):
    from types import SimpleNamespace

    from telethon.errors import MessageNotModifiedError

    async def handler(event):  # pragma: no cover - must not run
        raise AssertionError("handler should not run")

    class Repo:
        def get_by_telegram_id(self, telegram_id):
            return SimpleNamespace(
                is_banned=True, ban_reason=None, banned_at=None, telegram_id=telegram_id
            )

    guarded = moderation_handlers.guard(handler, ModerationService(Repo()), settings)
    event = FakeCallbackEvent(sender_id=999, data=b"broca:lib:home")
    event.edit_error = MessageNotModifiedError(request=None)
    await guarded(event)
    assert event.replies  # fell back to a new message


def test_ban_text_includes_reason_and_date():
    from broca_bot.services.moderation import BanNotice

    plain = moderation_handlers.ban_text(
        BanNotice(reason=None, banned_at="2026-12-03T10:00:00+00:00", telegram_id=1)
    )
    assert texts.BANNED in plain and "2026-12-03" in plain
    with_reason = moderation_handlers.ban_text(
        BanNotice(reason="spam", banned_at=None, telegram_id=1)
    )
    assert "spam" in with_reason


# --- moderation service ------------------------------------------------------


async def test_moderation_service_reports_the_notice(repos, banned_user):
    service = ModerationService(repos.users)
    notice = await service.blocked(BANNED)
    assert notice is not None
    assert notice.reason == REASON
    assert notice.has_reason is True
    assert notice.banned_at is not None


async def test_moderation_service_allows_clean_users(repos):
    service = ModerationService(repos.users)
    repos.users.create(31337)
    assert await service.blocked(31337) is None
    assert await service.blocked(None) is None


async def test_moderation_check_exposes_the_user_row(repos):
    service = ModerationService(repos.users)
    user = repos.users.create(31338)
    check = await service.check(31338)
    assert check.allowed is True
    assert check.user is not None and check.user.id == user.id
