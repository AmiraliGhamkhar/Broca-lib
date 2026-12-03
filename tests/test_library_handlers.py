"""Phase 4 handler tests: navigation callbacks, delivery, and bypass resistance."""

from __future__ import annotations

import pytest
from telethon.errors import RPCError

from broca_bot import texts
from broca_bot.handlers import register_handlers
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService
from tests.doubles import (
    FakeCallbackEvent,
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_callback_handler,
    find_message_handler,
    require_button_data,
)


@pytest.fixture
def wired(repos, settings):
    client = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    service = OnboardingService(repos.users, membership)
    register_handlers(client, settings, repos, onboarding_service=service)
    return client, membership


def seed(repos):
    root = repos.categories.create("علوم پایه")
    t1 = repos.categories.create("ترم اول", parent_id=root.id)
    anatomy = repos.categories.create("آناتومی", parent_id=t1.id)
    pub = repos.documents.create(
        title="جزوه عمومی",
        file_name="pub.pdf",
        stored_file_path="anatomy/pub.pdf",
        category_id=anatomy.id,
        access_level="public",
    )
    res = repos.documents.create(
        title="جزوه اختصاصی",
        file_name="res.pdf",
        stored_file_path="anatomy/res.pdf",
        category_id=anatomy.id,
        access_level="isfahan_students",
    )
    return {"root": root, "t1": t1, "anatomy": anatomy, "pub": pub, "res": res}


def make_user(repos, telegram_id, *, student):
    repos.users.create(telegram_id)
    repos.users.set_student_status(telegram_id, student)


def write_file(settings, relative):
    path = settings.documents_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 test content")
    return path


def button_rows(buttons):
    return [[(b.text, require_button_data(b)) for b in row] for row in buttons]


def all_data(buttons):
    return {require_button_data(b) for row in buttons for b in row}


# --- /library command + home callback ---------------------------------------


async def test_library_command_shows_home(wired, repos):
    client, _ = wired
    seed(repos)
    make_user(repos, 42, student=True)
    event = FakeEvent(sender_id=42)
    await find_message_handler(client, "/library")(event)
    text, buttons = event.replies[0]
    assert texts.LIBRARY_HOME in text
    assert texts.LIBRARY_ACCESS_FULL in text
    assert any("علوم پایه" in b.text for row in buttons for b in row)


async def test_home_callback_edits_message(wired, repos):
    client, _ = wired
    seed(repos)
    make_user(repos, 42, student=False)
    event = FakeCallbackEvent(sender_id=42, data=b"broca:lib:home")
    await find_callback_handler(client, b"broca:lib:home")(event)
    assert event.edits  # edited, not replied
    text, _buttons = event.edits[0]
    assert texts.LIBRARY_ACCESS_PUBLIC in text


async def test_home_callback_edit_failure_falls_back_to_reply(wired, repos):
    client, _ = wired
    seed(repos)
    make_user(repos, 42, student=True)
    event = FakeCallbackEvent(sender_id=42, data=b"broca:lib:home")
    event.edit_error = RPCError(request=None, message="message not modified")
    await find_callback_handler(client, b"broca:lib:home")(event)
    assert event.replies  # fallback reply
    assert texts.LIBRARY_HOME in event.replies[0][0]


# --- category navigation -----------------------------------------------------


async def test_category_callback_shows_subcategories_and_back_home(wired, repos):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    data = f"broca:lib:cat:{ids['t1'].id}:0:0".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    text, buttons = event.edits[0]
    assert "ترم اول" in text
    rows = button_rows(buttons)
    assert any("آناتومی" in b.text for row in buttons for b in row)
    # last row is back + home
    last = rows[-1]
    assert texts.BACK_BUTTON in [t for t, _ in last]
    assert texts.HOME_BUTTON in [t for t, _ in last]
    assert f"broca:lib:cat:{ids['root'].id}:0:0".encode() in all_data(buttons)  # back -> parent
    assert b"broca:lib:home:0" in all_data(buttons)


async def test_category_callback_lists_documents_for_student(wired, repos):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    data = f"broca:lib:cat:{ids['anatomy'].id}:0:0".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    _text, buttons = event.edits[0]
    assert f"broca:lib:doc:{ids['pub'].id}".encode() in all_data(buttons)
    assert f"broca:lib:doc:{ids['res'].id}".encode() in all_data(buttons)


async def test_category_callback_hides_restricted_for_non_student(wired, repos):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=False)
    data = f"broca:lib:cat:{ids['anatomy'].id}:0:0".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    _text, buttons = event.edits[0]
    assert f"broca:lib:doc:{ids['pub'].id}".encode() in all_data(buttons)
    assert f"broca:lib:doc:{ids['res'].id}".encode() not in all_data(buttons)


async def test_missing_category_callback_shows_not_found(wired, repos):
    client, _ = wired
    make_user(repos, 42, student=True)
    data = b"broca:lib:cat:999999:0:0"
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    text, buttons = event.edits[0]
    assert text == texts.LIBRARY_CATEGORY_NOT_FOUND
    assert b"broca:lib:home:0" in all_data(buttons)


# --- pagination --------------------------------------------------------------


async def test_pagination_buttons(wired, repos):
    client, _ = wired
    category = repos.categories.create("درس حجیم")
    for i in range(11):
        repos.documents.create(
            title=f"فایل {i}",
            file_name=f"f{i}.pdf",
            stored_file_path=f"bulk/f{i}.pdf",
            category_id=category.id,
            access_level="public",
        )
    make_user(repos, 42, student=False)

    data0 = f"broca:lib:cat:{category.id}:0:0".encode()
    event0 = FakeCallbackEvent(sender_id=42, data=data0)
    await find_callback_handler(client, data0)(event0)
    _t, buttons0 = event0.edits[0]
    assert f"broca:lib:cat:{category.id}:1:0".encode() in all_data(buttons0)  # next
    assert f"broca:lib:cat:{category.id}:-1:0".encode() not in all_data(buttons0)

    data1 = f"broca:lib:cat:{category.id}:1:0".encode()
    event1 = FakeCallbackEvent(sender_id=42, data=data1)
    await find_callback_handler(client, data1)(event1)
    _t, buttons1 = event1.edits[0]
    assert f"broca:lib:cat:{category.id}:0:0".encode() in all_data(buttons1)  # prev
    assert f"broca:lib:cat:{category.id}:2:0".encode() in all_data(buttons1)  # next


# --- document delivery -------------------------------------------------------


async def test_delivery_sends_file_and_records_download(wired, repos, settings):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    expected = write_file(settings, "anatomy/pub.pdf")
    data = f"broca:lib:doc:{ids['pub'].id}".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert len(client.sent_files) == 1
    sent = client.sent_files[0]
    assert sent["file"] == expected.resolve()
    assert sent["force_document"] is True
    assert "جزوه عمومی" in sent["caption"]
    assert sent["attributes"][0].file_name == "pub.pdf"
    user = repos.users.get_by_telegram_id(42)
    assert repos.downloads.count_for_user(user.id) == 1


async def test_delivery_denied_for_non_student_restricted(wired, repos, settings):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=False)
    write_file(settings, "anatomy/res.pdf")
    data = f"broca:lib:doc:{ids['res'].id}".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert client.sent_files == []
    assert any(texts.LIBRARY_ACCESS_DENIED in args for args, _kw in event.answers)
    assert any(kw.get("alert") for _args, kw in event.answers)


async def test_delivery_inactive_document_not_available(wired, repos, settings):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    repos.documents.set_active(ids["pub"].id, False)
    data = f"broca:lib:doc:{ids['pub'].id}".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert client.sent_files == []
    assert any(texts.LIBRARY_DOC_NOT_AVAILABLE in args for args, _kw in event.answers)


async def test_delivery_forged_document_id(wired, repos):
    client, _ = wired
    make_user(repos, 42, student=True)
    data = b"broca:lib:doc:999999"
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert client.sent_files == []
    assert any(texts.LIBRARY_DOC_NOT_AVAILABLE in args for args, _kw in event.answers)


async def test_delivery_zero_byte_file_not_available(wired, repos, settings):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    path = settings.documents_dir / "anatomy/pub.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")  # corrupted / empty file
    data = f"broca:lib:doc:{ids['pub'].id}".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert client.sent_files == []
    assert any(texts.LIBRARY_DOC_NOT_AVAILABLE in args for args, _kw in event.answers)


async def test_delivery_missing_stored_file(wired, repos):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    # no file written to disk
    data = f"broca:lib:doc:{ids['pub'].id}".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert client.sent_files == []
    assert any(texts.LIBRARY_DOC_NOT_AVAILABLE in args for args, _kw in event.answers)


async def test_delivery_requires_live_membership(wired, repos, settings):
    client, membership = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    write_file(settings, "anatomy/pub.pdf")
    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)
    data = f"broca:lib:doc:{ids['pub'].id}".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert client.sent_files == []
    assert membership.calls == [42]
    # onboarding join screen rendered via edit
    assert any(settings.channel_url in text for text, _b in event.edits)


async def test_delivery_blocked_for_banned_user(wired, repos, settings):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    write_file(settings, "anatomy/pub.pdf")
    repos.users.ban(42)
    data = f"broca:lib:doc:{ids['pub'].id}".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert client.sent_files == []
    assert any(texts.BANNED in text for text, _b in event.edits)


async def test_delivery_send_error_does_not_record_download(wired, repos, settings):
    client, _ = wired
    ids = seed(repos)
    make_user(repos, 42, student=True)
    write_file(settings, "anatomy/pub.pdf")
    client.send_file_error = RPCError(request=None, message="upload failed")
    data = f"broca:lib:doc:{ids['pub'].id}".encode()
    event = FakeCallbackEvent(sender_id=42, data=data)
    await find_callback_handler(client, data)(event)
    assert any(texts.LIBRARY_DELIVERY_ERROR in args for args, _kw in event.answers)
    user = repos.users.get_by_telegram_id(42)
    assert repos.downloads.count_for_user(user.id) == 0


# --- malformed / forged callback data ---------------------------------------


async def test_malformed_callback_data_is_ignored(wired, repos):
    client, _ = wired
    make_user(repos, 42, student=True)
    for data in (b"broca:lib:doc:notanumber", b"broca:lib:garbage", b"broca:lib:cat:x:y"):
        event = FakeCallbackEvent(sender_id=42, data=data)
        await find_callback_handler(client, b"broca:lib:home")(event)
        assert client.sent_files == []
        assert event.edits == []
        assert event.answers  # acknowledged, no crash
