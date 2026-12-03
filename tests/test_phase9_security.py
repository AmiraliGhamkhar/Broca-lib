"""Security regressions for configuration, authorization and forged callbacks."""

from __future__ import annotations

import pytest
from telethon.tl.types import PeerChat

from broca_bot import texts
from broca_bot.config import ConfigError, load_settings
from broca_bot.handlers import register_handlers
from broca_bot.services.admin_common import AdminAuthorizationError
from broca_bot.services.admin_upload import AdminUploadService
from broca_bot.services.file_validation import UploadPolicy
from broca_bot.services.library import LibraryService, LibraryView
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService, OnboardingStep
from broca_bot.services.storage import DocumentStorage
from broca_bot.utils.formatting import SQLITE_MAX_INT, parse_sqlite_id
from tests.doubles import (
    FakeCallbackEvent,
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_callback_handler,
    find_message_handler,
    require_button_data,
)

ADMIN = 6094930586
USER = 555001


@pytest.fixture
def wired(repos, settings):
    client = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    onboarding = OnboardingService(repos.users, membership, settings)
    register_handlers(client, settings, repos, onboarding_service=onboarding)
    return client, membership, onboarding


async def click(client, data: bytes, sender: int = ADMIN) -> FakeCallbackEvent:
    event = FakeCallbackEvent(sender_id=sender, data=data)
    await find_callback_handler(client, data)(event)
    return event


def screen(event) -> str:
    messages = event.edits or event.replies
    assert messages
    return messages[-1][0]


def test_administrators_must_be_explicitly_configured(valid_env):
    env = valid_env()
    env.pop("ADMIN_IDS")
    with pytest.raises(ConfigError, match="ADMIN_IDS"):
        load_settings(env)


@pytest.mark.parametrize("value", ["0", "²", str(SQLITE_MAX_INT + 1), "9" * 5000])
def test_invalid_admin_ids_rejected_without_integer_overflow(valid_env, value):
    with pytest.raises(ConfigError, match="ADMIN_IDS"):
        load_settings(valid_env(ADMIN_IDS=value))
    assert parse_sqlite_id(value) is None


@pytest.mark.parametrize("token", ["abc:secret", "123:", "0:secret", "123:two words"])
def test_invalid_bot_token_rejected_without_echoing_it(valid_env, token):
    with pytest.raises(ConfigError) as error:
        load_settings(valid_env(BOT_TOKEN=token))
    assert "BOT_TOKEN" in str(error.value)
    assert token not in str(error.value)


def test_settings_repr_does_not_disclose_secrets(settings):
    representation = repr(settings)
    assert settings.bot_token not in representation
    assert settings.api_hash not in representation


@pytest.mark.parametrize("value", ["2001", "²", "9" * 5000])
def test_upload_limit_is_bounded_and_invalid_numbers_are_rejected(valid_env, value):
    with pytest.raises(ConfigError, match="BROCA_MAX_UPLOAD_MB"):
        load_settings(valid_env(BROCA_MAX_UPLOAD_MB=value))


async def test_bound_upload_service_rechecks_authorization_for_reads_and_cancel(repos, settings):
    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    service = AdminUploadService(repos, storage, UploadPolicy(1024), settings)
    with pytest.raises(AdminAuthorizationError):
        await service.category_options()
    with pytest.raises(AdminAuthorizationError):
        await service.cancel(USER)
    with pytest.raises(AdminAuthorizationError):
        service.get(USER)


async def test_membership_is_rechecked_for_category_navigation(wired, repos):
    _client, membership, onboarding = wired
    category = repos.categories.create("subject")
    repos.users.create(USER)
    repos.users.set_student_status(USER, True)
    service = LibraryService(repos, onboarding)
    assert isinstance(await service.home(USER), LibraryView)

    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)
    result = await service.category(USER, category.id, 0)
    assert result is not None and not isinstance(result, LibraryView)
    assert result.step is OnboardingStep.JOIN_CHANNEL

    membership.result = MembershipResult(MembershipStatus.UNVERIFIABLE, "network_error")
    result = await service.category(USER, category.id, 0)
    assert result is not None and not isinstance(result, LibraryView)
    assert result.step is OnboardingStep.MEMBERSHIP_UNVERIFIABLE


@pytest.mark.parametrize("student", [None, False])
async def test_configured_admin_has_full_library_view_without_student_flag(wired, repos, student):
    _client, membership, onboarding = wired
    category = repos.categories.create("subject")
    document = repos.documents.create(
        title="restricted",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
        access_level="isfahan_students",
    )
    repos.users.create(ADMIN)
    repos.users.set_student_status(ADMIN, student)
    service = LibraryService(repos, onboarding)
    home = await service.home(ADMIN)
    view = await service.category(ADMIN, category.id, 0)
    assert isinstance(home, LibraryView) and home.has_full_access
    assert home.subcategories[0].document_count == 1
    assert isinstance(view, LibraryView) and view.has_full_access
    assert [item.id for item in view.documents] == [document.id]
    assert membership.calls == []  # the configured admin exemption is intentional


async def test_group_callback_cannot_disclose_or_send_restricted_document(wired, repos, settings):
    client, membership, _onboarding = wired
    category = repos.categories.create("subject")
    document = repos.documents.create(
        title="restricted",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
        access_level="isfahan_students",
    )
    repos.users.create(USER)
    repos.users.set_student_status(USER, True)
    settings.documents_dir.mkdir(parents=True)
    (settings.documents_dir / "a.pdf").write_bytes(b"%PDF-1.4 file")

    data = f"broca:lib:doc:{document.id}".encode()
    event = FakeCallbackEvent(sender_id=USER, data=data)
    event._chat_peer = PeerChat(12345)
    await find_callback_handler(client, data)(event)
    assert client.sent_files == [] and membership.calls == []
    assert any(args and args[0] == texts.PRIVATE_CHAT_ONLY for args, _ in event.answers)


async def test_group_admin_commands_and_callbacks_do_not_open_panel(wired):
    client, _membership, _onboarding = wired
    command = FakeEvent(sender_id=ADMIN, text="/admin")
    command.is_private = False
    await find_message_handler(client, "/admin")(command)
    assert all(texts.ADMIN_PANEL[:10] not in text for text, _ in command.replies)

    data = b"broca:adm:users"
    event = FakeCallbackEvent(sender_id=ADMIN, data=data)
    event._chat_peer = PeerChat(12345)
    await find_callback_handler(client, data)(event)
    assert event.answers and event.answers[0][1].get("alert") is True
    assert not event.edits and not event.replies


async def test_delivery_always_targets_the_authenticated_sender(wired, repos, settings):
    client, _membership, _onboarding = wired
    category = repos.categories.create("subject")
    document = repos.documents.create(
        title="public",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
        access_level="public",
    )
    repos.users.create(USER)
    repos.users.set_student_status(USER, False)
    settings.documents_dir.mkdir(parents=True)
    (settings.documents_dir / "a.pdf").write_bytes(b"%PDF-1.4 file")
    data = f"broca:lib:doc:{document.id}".encode()
    event = FakeCallbackEvent(sender_id=USER, data=data, chat_id=987654)
    await find_callback_handler(client, data)(event)
    assert client.sent_files[0]["entity"] == USER


@pytest.mark.parametrize("kind", ["doc", "cat"])
async def test_library_rejects_out_of_range_callback_ids(wired, repos, kind):
    client, _membership, _onboarding = wired
    repos.users.create(USER)
    repos.users.set_student_status(USER, True)
    too_large = SQLITE_MAX_INT + 1
    data = (
        f"broca:lib:doc:{too_large}" if kind == "doc" else f"broca:lib:cat:{too_large}:0"
    ).encode()
    event = await click(client, data, sender=USER)
    assert event.answers and event.answers[0][1].get("alert") is True
    assert not client.sent_files


async def test_admin_callback_bounds_and_filter_values_are_safe(wired, repos):
    client, _membership, _onboarding = wired
    user = repos.users.create(USER)
    invalid = f"broca:adm:user:{SQLITE_MAX_INT + 1}:recent:0".encode()
    event = await click(client, invalid)
    assert event.answers and event.answers[0][1].get("alert") is True
    assert repos.users.get_by_id(user.id) is not None

    category = repos.categories.create("subject")
    document = repos.documents.create(
        title="x", file_name="a.pdf", stored_file_path="a.pdf", category_id=category.id
    )
    event = await click(client, f"broca:adm:doc:{document.id}:{'x' * 40}".encode())
    rows = (event.edits or event.replies)[0][1]
    assert all(len(require_button_data(button)) <= 64 for row in rows for button in row)


async def test_invalid_student_override_cannot_reset_status(wired, repos):
    client, _membership, _onboarding = wired
    repos.users.create(USER)
    repos.users.set_student_status(USER, True)
    await click(client, f"broca:adm:ustudok:{USER}:forged".encode())
    user = repos.users.get_by_telegram_id(USER)
    assert user is not None and user.is_isfahan_student is True


async def test_ban_confirmation_cannot_be_retargeted_or_replayed(wired, repos):
    client, _membership, _onboarding = wired
    other = USER + 1
    repos.users.create(USER)
    repos.users.create(other)
    await click(client, f"broca:adm:uban:{USER}".encode())
    no_reason = await click(client, f"broca:adm:ubanok:{USER}".encode())
    assert texts.USER_BAN_CONFIRM.split("{")[0] in screen(no_reason)
    forged = await click(client, f"broca:adm:ubanapply:{other}".encode())
    assert texts.ADMIN_PENDING_EXPIRED in screen(forged)
    target = repos.users.get_by_telegram_id(other)
    assert target is not None and not target.is_banned

    await click(client, f"broca:adm:ubanapply:{USER}".encode())
    replay = await click(client, f"broca:adm:ubanapply:{USER}".encode())
    assert texts.ADMIN_PENDING_EXPIRED in screen(replay)


async def test_old_student_button_cannot_reverse_admin_override_or_deliver(wired, repos, settings):
    client, membership, onboarding = wired
    category = repos.categories.create("subject")
    document = repos.documents.create(
        title="restricted",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
        access_level="isfahan_students",
    )
    repos.users.create(USER)
    assert (await onboarding.answer_student_status(USER, True)).access_level is not None
    repos.users.set_student_status(USER, False)  # administrator revokes full access
    event = FakeCallbackEvent(sender_id=USER, data=texts.STUDENT_YES_CALLBACK_DATA)
    await find_callback_handler(client, texts.STUDENT_YES_CALLBACK_DATA)(event)
    user = repos.users.get_by_telegram_id(USER)
    assert user is not None and user.is_isfahan_student is False
    request = await LibraryService(repos, onboarding).request_document(USER, document.id)
    from broca_bot.services.library import DocumentRequestStatus

    assert request.status is DocumentRequestStatus.ACCESS_DENIED
    assert membership.calls  # checked against Telegram on each protected entry
    assert not client.sent_files


@pytest.mark.parametrize("status", [MembershipStatus.NOT_MEMBER, MembershipStatus.UNVERIFIABLE])
async def test_student_callback_does_not_record_before_membership_is_confirmed(
    wired, repos, status
):
    client, membership, _onboarding = wired
    repos.users.create(USER)
    membership.result = MembershipResult(status)
    event = FakeCallbackEvent(sender_id=USER, data=texts.STUDENT_YES_CALLBACK_DATA)
    await find_callback_handler(client, texts.STUDENT_YES_CALLBACK_DATA)(event)
    user = repos.users.get_by_telegram_id(USER)
    assert user is not None and user.is_isfahan_student is None


@pytest.mark.parametrize("intervening_action", ["override", "ban"])
async def test_student_answer_does_not_overwrite_concurrent_admin_action(repos, intervening_action):
    repos.users.create(USER)

    class ConcurrentAdminAction:
        async def check(self, user_id: int) -> MembershipResult:
            if intervening_action == "override":
                repos.users.set_student_status(user_id, False)
            else:
                repos.users.ban(user_id, "reason")
            return MembershipResult(MembershipStatus.MEMBER)

    onboarding = OnboardingService(repos.users, ConcurrentAdminAction())
    await onboarding.answer_student_status(USER, True)
    user = repos.users.get_by_telegram_id(USER)
    assert user is not None
    if intervening_action == "override":
        assert user.is_isfahan_student is False
    else:
        assert user.is_banned and user.is_isfahan_student is None


def test_conditional_student_answer_is_one_time_and_ban_aware(repos):
    repos.users.create(USER)
    assert repos.users.answer_student_status_if_unanswered(USER, False)
    assert not repos.users.answer_student_status_if_unanswered(USER, True)
    repos.users.set_student_status(USER, None)
    repos.users.ban(USER)
    assert not repos.users.answer_student_status_if_unanswered(USER, True)
    user = repos.users.get_by_telegram_id(USER)
    assert user is not None and user.is_isfahan_student is None


async def test_unbound_upload_service_fails_closed(repos, settings):
    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    service = AdminUploadService(repos, storage, UploadPolicy(1024))
    with pytest.raises(AdminAuthorizationError):
        await service.start(ADMIN)
    with pytest.raises(AdminAuthorizationError):
        await service.category_options(admin_id=ADMIN)
    with pytest.raises(AdminAuthorizationError):
        service.get(ADMIN)
    with pytest.raises(AdminAuthorizationError):
        await service.cancel(ADMIN)
