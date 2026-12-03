"""Phase 8: the integrated end-to-end experience and its security properties.

These tests drive the *real* registered handlers over a real SQLite database, so
they exercise the wiring the bot actually ships: onboarding → library → delivery
and the admin panel, plus every way the brief says a restricted file must not be
obtainable — direct IDs, manipulated callbacks, repeated requests, old messages,
and replays.
"""

from __future__ import annotations

import pytest

from broca_bot import texts
from broca_bot.handlers import register_handlers
from broca_bot.services.library import DocumentRequestStatus, LibraryService
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService
from broca_bot.services.storage import DocumentStorage
from tests.doubles import (
    FakeCallbackEvent,
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_callback_handler,
    find_message_handler,
)

ADMIN = 6094930586
USER = 555001


# --- fixtures ----------------------------------------------------------------


@pytest.fixture
def membership():
    return FakeMembership(MembershipResult(MembershipStatus.NOT_MEMBER))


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
def catalogue(repos, settings):
    """root → term → subject, with one public and one restricted document."""
    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    root = repos.categories.create("علوم پایه")
    term = repos.categories.create("ترم اول", parent_id=root.id)
    subject = repos.categories.create("فیزیولوژی", parent_id=term.id)
    documents = []
    for title, name, access in (
        ("خلاصه فیزیولوژی", "public.pdf", "public"),
        ("جزوه کامل فیزیولوژی", "restricted.pdf", "isfahan_students"),
    ):
        document = repos.documents.create(
            title=title,
            file_name=name,
            stored_file_path=name,
            category_id=subject.id,
            access_level=access,
            file_size=16,
        )
        path = settings.documents_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-1.4 content")
        documents.append(document)
    return {
        "storage": storage,
        "root": root,
        "term": term,
        "subject": subject,
        "public": documents[0],
        "restricted": documents[1],
    }


# --- helpers -----------------------------------------------------------------


async def start(client, sender: int = USER) -> FakeEvent:
    event = FakeEvent(sender_id=sender, text="/start")
    await find_message_handler(client, "/start")(event)
    return event


async def library(client, sender: int = USER) -> FakeEvent:
    event = FakeEvent(sender_id=sender, text="/library")
    await find_message_handler(client, "/library")(event)
    return event


async def press(client, data, sender: int = USER) -> FakeCallbackEvent:
    payload = data if isinstance(data, bytes) else data.encode()
    event = FakeCallbackEvent(sender_id=sender, data=payload)
    await find_callback_handler(client, payload)(event)
    return event


def view(event) -> str:
    out = event.edits or event.replies
    return out[-1][0]


def keys(event) -> list[str]:
    out = event.edits or event.replies
    return [b.text for row in (out[-1][1] or []) for b in row]


def callbacks(event) -> set[bytes]:
    out = event.edits or event.replies
    return {
        b.type.data
        for row in (out[-1][1] or [])
        for b in row
        if getattr(b, "type", None) is not None and getattr(b.type, "data", None)
    }


def alert(event) -> str | None:
    for args, kwargs in reversed(event.answers):
        if kwargs.get("alert") and args:
            return args[0]
    return None


# --- the specified user flow, step by step -----------------------------------


async def test_start_onboards_with_the_join_screen_first(client, membership):
    event = await start(client)
    text = view(event)
    assert "خوش آمدید" in text and "عضویت" in text
    assert callbacks(event)  # join + check buttons are present
    assert event.reply_markups, "the persistent library keyboard is attached"


async def test_not_a_member_cannot_open_the_library(client, catalogue, membership):
    event = await library(client)
    assert "عضویت" in view(event)
    assert catalogue["root"].name not in view(event)


async def test_membership_then_student_question_then_access(client, catalogue, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)

    asked = await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    assert texts.STUDENT_QUESTION in view(asked)
    assert callbacks(asked) == {texts.STUDENT_YES_CALLBACK_DATA, texts.STUDENT_NO_CALLBACK_DATA}

    ready = await press(client, texts.STUDENT_NO_CALLBACK_DATA)
    assert texts.READY_PUBLIC in view(ready)
    assert callbacks(ready) == {texts.LIBRARY_CALLBACK_DATA}


async def test_full_navigation_root_term_subject_document(client, catalogue, membership):
    """کتابخانه → دسته‌بندی → ترم → درس → جزوات → فایل, then delivery."""
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    # کتابخانه: root categories only.
    home = await press(client, texts.LIBRARY_CALLBACK_DATA)
    assert any(catalogue["root"].name in label for label in keys(home))
    assert callbacks(home) == {f"broca:lib:cat:{catalogue['root'].id}:0:0".encode()}

    # دسته‌بندی (root): its child term is offered; Back is the library home.
    root_screen = await press(client, f"broca:lib:cat:{catalogue['root'].id}:0:0")
    assert any(catalogue["term"].name in label for label in keys(root_screen))
    assert b"broca:lib:home:0" in callbacks(root_screen)

    # ترم: its child subject is offered; Back returns to the root, Home to top.
    term_screen = await press(client, f"broca:lib:cat:{catalogue['term'].id}:0:0")
    assert any(catalogue["subject"].name in label for label in keys(term_screen))
    term_nav = callbacks(term_screen)
    assert f"broca:lib:cat:{catalogue['root'].id}:0:0".encode() in term_nav
    assert b"broca:lib:home:0" in term_nav

    # درس: the subject's documents are listed.
    subject_screen = await press(client, f"broca:lib:cat:{catalogue['subject'].id}:0:0")
    assert texts.LIBRARY_CATEGORY_HEADER.format(name=catalogue["subject"].name) in view(
        subject_screen
    )
    assert "📄 " + catalogue["public"].title in keys(subject_screen)
    # A student sees the restricted document listed too.
    assert "📄 " + catalogue["restricted"].title in keys(subject_screen)

    # انتخاب فایل → ارسال فایل
    await press(client, f"broca:lib:doc:{catalogue['public'].id}")
    assert len(client.sent_files) == 1
    assert client.sent_files[0]["force_document"] is True


async def test_non_student_sees_only_public_documents(client, catalogue, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_NO_CALLBACK_DATA)
    subject_view = await press(client, f"broca:lib:cat:{catalogue['subject'].id}:0:0")
    titles = keys(subject_view)
    assert "📄 " + catalogue["public"].title in titles
    assert "📄 " + catalogue["restricted"].title not in titles


# --- the five forbidden ways to obtain a restricted file ---------------------


async def test_direct_document_id_is_denied_for_non_students(
    client, catalogue, membership
):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_NO_CALLBACK_DATA)

    event = await press(client, f"broca:lib:doc:{catalogue['restricted'].id}")
    assert alert(event) == texts.LIBRARY_ACCESS_DENIED
    assert client.sent_files == []


async def test_document_in_deactivated_category_is_not_deliverable(
    client, catalogue, repos, membership
):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    repos.categories.set_active(catalogue["subject"].id, False)
    event = await press(client, f"broca:lib:doc:{catalogue['public'].id}")
    assert alert(event) == texts.LIBRARY_DOC_NOT_AVAILABLE
    assert client.sent_files == []


async def test_document_under_deactivated_ancestor_is_not_deliverable(
    client, catalogue, repos, membership
):
    """A hidden branch hides its whole subtree, so an ID cannot reach past it."""
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    repos.categories.set_active(catalogue["term"].id, False)
    event = await press(client, f"broca:lib:doc:{catalogue['public'].id}")
    assert alert(event) == texts.LIBRARY_DOC_NOT_AVAILABLE
    assert client.sent_files == []


async def test_repeated_presses_deliver_once(client, catalogue, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    data = f"broca:lib:doc:{catalogue['public'].id}"
    first = await press(client, data)
    assert alert(first) is None
    for _ in range(4):
        repeat = await press(client, data)
        assert alert(repeat) == texts.LIBRARY_REPEATED_ALERT
    assert len(client.sent_files) == 1


async def test_repeated_presses_do_not_inflate_download_counts(
    client, repos, catalogue, membership
):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    data = f"broca:lib:doc:{catalogue['public'].id}"
    for _ in range(5):
        await press(client, data)
    assert repos.downloads.count_for_document(catalogue["public"].id) == 1


async def test_old_callback_for_a_deactivated_document_is_rejected(
    client, repos, catalogue, membership
):
    """A button rendered before the file was withdrawn must stop working."""
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    document_id = catalogue["public"].id
    repos.documents.set_active(document_id, False)
    event = await press(client, f"broca:lib:doc:{document_id}")
    assert alert(event) == texts.LIBRARY_DOC_NOT_AVAILABLE
    assert client.sent_files == []


async def test_stale_category_button_recovers_instead_of_failing(
    client, catalogue, membership
):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    # A category that never existed (or was deleted) must answer visibly.
    event = await press(client, b"broca:lib:cat:987654:0:0")
    assert view(event) == texts.LIBRARY_CATEGORY_NOT_FOUND
    assert b"broca:lib:home:0" in callbacks(event)


async def test_stale_category_hidden_by_a_deactivated_parent_recovers(
    client, catalogue, repos, membership
):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    repos.categories.set_active(catalogue["root"].id, False)
    event = await press(client, f"broca:lib:cat:{catalogue['term'].id}:0:0")
    assert view(event) == texts.LIBRARY_CATEGORY_NOT_FOUND
    assert b"broca:lib:home:0" in callbacks(event)


async def test_access_revoked_between_view_and_press_is_denied(
    client, catalogue, repos, membership
):
    """Permission is re-read at send time, not taken from the rendered keyboard."""
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    # The student status is withdrawn by an administrator...
    repos.users.set_student_status(USER, False)
    event = await press(client, f"broca:lib:doc:{catalogue['restricted'].id}")
    assert alert(event) == texts.LIBRARY_ACCESS_DENIED
    assert client.sent_files == []


async def test_membership_lost_between_view_and_press_is_denied(
    client, catalogue, membership
):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)
    event = await press(client, f"broca:lib:doc:{catalogue['public'].id}")
    assert client.sent_files == []
    assert "عضویت" in view(event)  # sent back to the join screen


async def test_ban_between_view_and_press_is_denied(client, catalogue, repos, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    repos.users.ban(USER, reason="تخلف")
    event = await press(client, f"broca:lib:doc:{catalogue['public'].id}")
    assert texts.BANNED in view(event)
    assert client.sent_files == []


async def test_malformed_callbacks_are_ignored_safely(client, catalogue, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    for data in (b"broca:lib:doc:notanumber", b"broca:lib:cat:x:y", b"broca:lib:garbage"):
        event = await press(client, data)
        assert client.sent_files == []
        assert alert(event) is None or isinstance(alert(event), str)


# --- UX requirements ---------------------------------------------------------


async def test_every_nested_library_screen_offers_back_and_home(
    client, catalogue, membership
):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    for category_id in (catalogue["root"].id, catalogue["term"].id):
        event = await press(client, f"broca:lib:cat:{category_id}:0:0")
        labels = keys(event)
        assert texts.BACK_BUTTON in labels
        assert texts.HOME_BUTTON in labels


async def test_home_screen_has_no_back_button(client, catalogue, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    home = await press(client, texts.LIBRARY_CALLBACK_DATA)
    labels = keys(home)
    assert texts.BACK_BUTTON not in labels  # nothing above it
    assert texts.HOME_BUTTON not in labels


async def test_empty_library_has_a_clear_message(client, repos, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    home = await press(client, texts.LIBRARY_CALLBACK_DATA)
    assert texts.LIBRARY_EMPTY_HOME in view(home)
    assert keys(home) == []  # no dead buttons


async def test_empty_category_has_a_clear_message(client, repos, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    empty = repos.categories.create("خالی")
    event = await press(client, f"broca:lib:cat:{empty.id}:0:0")
    assert texts.LIBRARY_EMPTY_CATEGORY in view(event)
    assert texts.BACK_BUTTON in keys(event)


async def test_long_category_lists_are_paginated(client, repos, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    for index in range(14):
        repos.categories.create(f"دسته {index:02d}")

    home = await press(client, texts.LIBRARY_CALLBACK_DATA)
    labels = keys(home)
    assert len([label for label in labels if label.startswith("📁 ")]) == 6
    assert texts.NEXT_BUTTON in labels
    assert texts.PREV_BUTTON not in labels

    second = await press(client, b"broca:lib:home:1")
    assert len([label for label in keys(second) if label.startswith("📁 ")]) == 6
    assert texts.PREV_BUTTON in keys(second)


async def test_help_points_at_one_next_step(client):
    event = FakeEvent(sender_id=USER, text="/help")
    await find_message_handler(client, "/help")(event)
    text = view(event)
    assert "/admin" in text
    assert callbacks(event) == {texts.LIBRARY_CALLBACK_DATA}


async def test_library_reply_button_opens_the_library(client, catalogue, membership):
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    event = FakeEvent(sender_id=USER, text=texts.LIBRARY_BUTTON)
    await find_message_handler(client, texts.LIBRARY_BUTTON)(event)
    assert any(catalogue["root"].name in label for label in keys(event))


async def test_admin_flow_shows_a_single_level_panel(client):
    event = FakeEvent(sender_id=ADMIN, text="/admin")
    await find_message_handler(client, "/admin")(event)
    panel = view(event)
    assert "پنل مدیریت" in panel
    data = callbacks(event)
    assert b"broca:adm:users" in data
    assert b"broca:adm:documents" in data
    assert b"broca:adm:categories" in data
    assert b"broca:adm:stats" in data
    # No duplicate submenu: the panel's five actions each open a distinct section.
    assert len(data) == 5


# --- service-level guarantees ------------------------------------------------


async def test_service_reports_chain_visibility_separately_from_content(repos, settings, catalogue):
    service = LibraryService(
        repos,
        OnboardingService(
            repos.users,
            FakeMembership(MembershipResult(MembershipStatus.MEMBER)),
            settings,
        ),
    )
    repos.users.create(USER)
    repos.users.set_student_status(USER, True)
    granted = await service.request_document(USER, catalogue["public"].id)
    assert granted.status is DocumentRequestStatus.GRANTED

    repos.categories.set_active(catalogue["root"].id, False)
    hidden = await service.request_document(USER, catalogue["public"].id)
    assert hidden.status is DocumentRequestStatus.NOT_AVAILABLE


async def test_delivery_claim_is_per_user_and_document(repos, settings):
    service = LibraryService(
        repos,
        OnboardingService(
            repos.users, FakeMembership(MembershipResult(MembershipStatus.MEMBER))
        ),
    )
    assert service.begin_delivery(1, 10, now=1000.0) is True
    assert service.begin_delivery(1, 10, now=1001.0) is False
    assert service.begin_delivery(1, 11, now=1001.0) is True  # other document
    assert service.begin_delivery(2, 10, now=1001.0) is True  # other user
    assert service.begin_delivery(1, 10, now=1005.0) is True  # cooldown elapsed


async def test_failed_delivery_releases_the_claim(client, catalogue, repos, membership):
    """A send failure must not lock the user out for the cooldown window."""
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)

    client.send_file_error = OSError("network down")
    failed = await press(client, f"broca:lib:doc:{catalogue['public'].id}")
    assert alert(failed) == texts.LIBRARY_DELIVERY_ERROR
    assert client.sent_files == []

    client.send_file_error = None
    retried = await press(client, f"broca:lib:doc:{catalogue['public'].id}")
    assert alert(retried) is None
    assert len(client.sent_files) == 1


# --- escaping is correct *and* the parse mode matches it ---------------------


async def test_user_text_with_html_characters_reaches_the_user_verbatim(
    client, repos, settings, membership
):
    """The exact vulnerability class: text echoed from the DB.

    A category name containing ``<``, ``>`` and ``&`` must arrive as literal
    characters — not stripped by the parser, and not double-escaped into
    ``&amp;`` — which requires escaping and ``parse_mode="html"`` to agree.
    """
    from telethon.extensions.html import parse as html_parse

    nasty = "علوم <b>پایه</b> & تخصصی"
    root = repos.categories.create(nasty)

    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    home = await press(client, texts.LIBRARY_CALLBACK_DATA)

    # The button label carries the raw name (Telegram renders labels literally).
    assert any(nasty in label for label in keys(home))

    # Sending it as *text* must survive the HTML parser unchanged.
    from broca_bot.handlers.rendering import send_text

    event = FakeEvent(sender_id=USER, text="")
    await send_text(event, f"📚 {nasty}")
    body, _buttons = event.replies[-1]
    parsed, _entities = html_parse(body)
    assert parsed == f"📚 {nasty}"
    assert event.parse_modes[-1] == "html"
    assert root.name == nasty


async def test_every_sent_message_uses_html_parse_mode(client, catalogue, membership):
    """A stray send without parse_mode would double-escape; none may exist."""
    await start(client)
    membership.result = MembershipResult(MembershipStatus.MEMBER)
    await press(client, texts.MEMBERSHIP_CALLBACK_DATA)
    await press(client, texts.STUDENT_YES_CALLBACK_DATA)
    events = [
        await press(client, texts.LIBRARY_CALLBACK_DATA),
        await press(client, f"broca:lib:cat:{catalogue['subject'].id}:0:0"),
        await press(client, b"broca:lib:cat:999999:0:0"),
        FakeEvent(sender_id=USER, text="/help"),
    ]
    await find_message_handler(client, "/help")(events[-1])
    for event in events:
        assert event.parse_modes, f"no message sent by {event!r}"
        assert set(event.parse_modes) == {"html"}, event.parse_modes


async def test_escape_is_idempotent():
    from broca_bot.texts import escaped

    for raw in ("C & D", "a < b", "x > y", "&lt;b&gt; &amp;", "@mention سلام"):
        once = escaped(raw)
        assert escaped(once) == once
    assert escaped("C & D") == "C &amp; D"
    assert escaped("@ali") == "@ali"


async def test_admin_panel_echoes_hostile_text_as_literal_characters(client, repos, settings):
    """Admin-entered text reaches the panel escaped *and* HTML-parsed."""
    from telethon.extensions.html import parse as html_parse

    from broca_bot.handlers.admin_core import AdminPresenter, AdminServices

    services = AdminServices(
        version="test",
        categories=None,
        documents=None,
        users=None,
        stats=None,
        audit=None,
        upload=None,
        storage=None,
    )
    presenter = AdminPresenter(client, settings, services)
    from broca_bot.handlers.admin_core import Screen

    event = FakeCallbackEvent(sender_id=min(settings.admin_ids), data=b"broca:adm:cats")
    # Category names are admin-entered and echoed back on this screen.
    await presenter.show(event, Screen(text="دسته‌ها: A & B <script>"))

    body, _ = event.edits[-1]
    # Escaped on the wire, but the HTML parser hands the admin back the literal
    # characters they typed — never "A &amp; B" and never a dropped <script>.
    assert event.parse_modes[-1] == "html"
    assert html_parse(body)[0] == "دسته‌ها: A & B <script>"


def test_handlers_never_send_text_directly():
    """Every user-visible send goes through rendering.send_text/answer.

    A direct ``event.reply``/``event.edit`` skips ``parse_mode``, which is
    exactly how escaped text leaks ``&amp;`` to users.
    """
    import re
    from pathlib import Path

    handlers = Path("broca_bot/handlers")
    allowed = {"rendering.py"}
    offenders = []
    for path in sorted(handlers.glob("*.py")):
        if path.name in allowed:
            continue
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if re.search(r"event\.(reply|edit)\(", line):
                offenders.append(f"{path.name}:{number}: {line.strip()}")
    assert offenders == [], "use rendering.send_text: " + "; ".join(offenders)
