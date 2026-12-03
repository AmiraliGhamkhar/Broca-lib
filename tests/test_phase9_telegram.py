"""Telegram transport and lifecycle behavior, exercised without network access."""

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from typing import cast

import pytest
from telethon import TelegramClient
from telethon.errors import FloodWaitError, RPCError
from telethon.extensions.html import parse as parse_html

from broca_bot import texts
from broca_bot.core.telegram_client import StartupError, build_client, start_bot
from broca_bot.handlers import register_handlers
from broca_bot.handlers.admin_core import AdminPresenter, AdminServices, Screen
from broca_bot.handlers.library import _caption
from broca_bot.handlers.rendering import send_text
from broca_bot.keyboards.user import main_reply_keyboard
from broca_bot.main import _run
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService
from broca_bot.utils.paths import ensure_data_dirs
from tests.doubles import (
    FakeCallbackEvent,
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_callback_handler,
)

USER = 555001


def utf16_units(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


async def test_reply_and_inline_keyboards_are_sent_as_separate_supported_messages():
    event = FakeEvent()
    inline = [["inline"]]
    reply = main_reply_keyboard()
    await send_text(event, "Welcome", buttons=inline, reply_markup=reply)
    assert len(event.replies) == 2
    assert event.replies[0][1] == reply
    assert event.replies[1] == ("Welcome", inline)
    assert event.parse_modes == ["html", "html"]
    # Telethon accepts buttons=, but not the Bot API's reply_markup= keyword.
    assert "buttons" in inspect.signature(TelegramClient.send_message).parameters
    assert "reply_markup" not in inspect.signature(TelegramClient.send_message).parameters


async def test_admin_text_response_does_not_edit_or_answer_an_incoming_message(settings):
    class RealisticIncomingEvent:
        def __init__(self):
            self.replies = []

        async def reply(self, text, *, buttons=None, parse_mode=None):
            self.replies.append((text, buttons, parse_mode))

    event = RealisticIncomingEvent()  # deliberately no edit() or answer()
    presenter = AdminPresenter(FakeClient(), settings, cast(AdminServices, object()))
    await presenter.apply(event, Screen("reply to admin"))
    assert event.replies == [("reply to admin", None, "html")]


async def test_outbound_message_and_caption_respect_utf16_limits(repos):
    event = FakeEvent()
    await send_text(event, "😀" * 2500 + " <unsafe>&")
    body = parse_html(event.replies[-1][0])[0]
    assert utf16_units(body) <= 4000
    assert body.endswith("…")
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="😀" * 300,
        description="😀" * 1200,
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
    )
    caption = _caption(document)
    assert utf16_units(caption) <= 1024 and caption.endswith("…")


@pytest.mark.parametrize("mode", ["wrong_bot", "user_account"])
async def test_startup_rejects_session_for_a_different_bot_or_user(settings, monkeypatch, mode):
    import broca_bot.main as main_module

    client = FakeClient()
    client.me = SimpleNamespace(
        id=123456789 if mode == "user_account" else 9999,
        username="other",
        bot=mode != "user_account",
    )
    monkeypatch.setattr(main_module, "build_client", lambda _settings: client)
    code = await _run(settings)
    assert code == 1
    assert client.disconnect_called
    assert not client.handlers and not client.receive_updates


async def test_handlers_are_registered_after_identity_check_before_updates(settings, monkeypatch):
    import broca_bot.main as main_module

    client = FakeClient()

    async def start_with_assertion(bot_token=None):
        assert not client.handlers and not client.receive_updates
        client.started.set()
        return client

    async def enable_with_assertion(enabled):
        assert enabled and client.handlers  # no update is enabled before handlers exist
        assert client.me.bot and client.me.id == int(settings.bot_token.split(":", 1)[0])
        client.receive_updates = enabled

    monkeypatch.setattr(client, "start", start_with_assertion)
    monkeypatch.setattr(client, "set_receive_updates", enable_with_assertion)
    monkeypatch.setattr(main_module, "build_client", lambda _settings: client)
    stop = asyncio.Event()
    stop.set()
    assert await _run(settings, stop_event=stop) == 0
    assert client.disconnect_called and client.receive_updates


async def test_startup_floodwait_and_rpc_errors_are_sanitized(settings):
    client = FakeClient()
    client.start_error = FloodWaitError(request=None, capture=17)
    with pytest.raises(StartupError, match="17s"):
        await start_bot(client, settings)
    client.start_error = RPCError(request=None, message=settings.bot_token)
    with pytest.raises(StartupError) as error:
        await start_bot(client, settings)
    assert settings.bot_token not in str(error.value)


async def test_corrupt_session_file_becomes_a_startup_error(settings):
    ensure_data_dirs(settings)
    settings.session_path.write_bytes(b"not a sqlite database")
    with pytest.raises(StartupError, match="session file"):
        build_client(settings)


async def test_delivery_floodwait_notifies_user_and_allows_retry(repos, settings):
    client = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    register_handlers(
        client, settings, repos, onboarding_service=OnboardingService(repos.users, membership)
    )
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="d",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
        access_level="public",
    )
    user = repos.users.create(USER)
    repos.users.set_student_status(USER, False)
    settings.documents_dir.mkdir(parents=True)
    (settings.documents_dir / "a.pdf").write_bytes(b"%PDF-1.4 file")
    data = f"broca:lib:doc:{document.id}".encode()
    client.send_file_error = FloodWaitError(request=None, capture=23)
    first = FakeCallbackEvent(sender_id=USER, data=data)
    await find_callback_handler(client, data)(first)
    assert any(args and "23" in args[0] for args, _ in first.answers)
    assert repos.downloads.count_for_user(user.id) == 0
    client.send_file_error = None
    second = FakeCallbackEvent(sender_id=USER, data=data)
    await find_callback_handler(client, data)(second)
    assert len(client.sent_files) == 1
    assert repos.downloads.count_for_user(user.id) == 1


async def test_expired_callback_answer_does_not_prevent_download_recording(repos, settings):
    class ExpiredCallback(FakeCallbackEvent):
        async def answer(self, *args, **kwargs):
            raise RPCError(request=None, message="query too old")

    client = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    register_handlers(
        client, settings, repos, onboarding_service=OnboardingService(repos.users, membership)
    )
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="d",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
        access_level="public",
    )
    user = repos.users.create(USER)
    repos.users.set_student_status(USER, False)
    settings.documents_dir.mkdir(parents=True)
    (settings.documents_dir / "a.pdf").write_bytes(b"%PDF-1.4 file")
    data = f"broca:lib:doc:{document.id}".encode()
    await find_callback_handler(client, data)(ExpiredCallback(sender_id=USER, data=data))
    assert len(client.sent_files) == 1
    assert repos.downloads.count_for_user(user.id) == 1


async def test_flood_wait_during_edit_does_not_issue_an_immediate_reply():
    event = FakeCallbackEvent(sender_id=USER, data=texts.LIBRARY_CALLBACK_DATA)
    event.edit_error = FloodWaitError(request=None, capture=30)
    await send_text(event, "text")
    assert not event.edits and not event.replies
