"""Phase 7 admin UI: ban/unban flow, statistics screens, activity, search paging.

Complements ``test_admin_panel_*`` (Phase 6): here the focus is the Phase 7
screens — the statistics sections required by the brief, the activity feed with
its pager, and a paginated user search — plus the audit rows a ban writes.
"""

from __future__ import annotations

import pytest

from broca_bot import texts
from broca_bot.handlers import register_handlers
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService
from tests.doubles import (
    FakeCallbackEvent,
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_admin_router,
    find_callback_handler,
    require_button_data,
)

ADMIN = 6094930586
TARGET = 5550001


@pytest.fixture
def client(repos, settings):
    fake = FakeClient()
    register_handlers(
        fake,
        settings,
        repos,
        onboarding_service=OnboardingService(
            repos.users,
            FakeMembership(MembershipResult(MembershipStatus.MEMBER)),
            settings,
        ),
    )
    return fake


async def click(client, data: bytes, sender: int = ADMIN) -> FakeCallbackEvent:
    event = FakeCallbackEvent(sender_id=sender, data=data)
    await find_callback_handler(client, data)(event)
    return event


async def send(client, text: str = "", sender: int = ADMIN) -> FakeEvent:
    event = FakeEvent(sender_id=sender, text=text)
    await find_admin_router(client)(event)
    return event


def screen(event) -> str:
    out = event.edits or event.replies
    return out[0][0]


def buttons(event) -> set[bytes]:
    out = event.edits or event.replies
    return {require_button_data(b) for row in (out[0][1] or []) for b in row}


@pytest.fixture
def target(repos):
    user = repos.users.create(TARGET, username="target", first_name="هدف")
    repos.users.set_student_status(TARGET, True)
    return user


# --- ban / unban through the UI ---------------------------------------------


async def test_ban_with_reason_is_audited(client, repos, target):
    await click(client, f"broca:adm:uban:{TARGET}".encode())
    await send(client, "تخلف از قوانین")
    event = await click(client, f"broca:adm:ubanapply:{TARGET}".encode())

    assert texts.USER_BAN_DONE.format(name="@target") in screen(event)
    stored = repos.users.get_by_telegram_id(TARGET)
    assert stored.is_banned is True
    assert stored.ban_reason == "تخلف از قوانین"
    assert stored.banned_at is not None

    actions = repos.admin_actions.list_recent(limit=5)
    ban_rows = [a for a in actions if a.action == "user_ban"]
    assert ban_rows and ban_rows[0].admin_telegram_id == ADMIN
    assert ban_rows[0].details == "تخلف از قوانین"
    assert ban_rows[0].target_id == target.id


async def test_ban_without_reason(client, repos, target):
    await click(client, f"broca:adm:uban:{TARGET}".encode())
    await click(client, f"broca:adm:ubanok:{TARGET}:0".encode())
    event = await click(client, f"broca:adm:ubanapply:{TARGET}".encode())
    assert texts.USER_BAN_DONE.format(name="@target") in screen(event)
    stored = repos.users.get_by_telegram_id(TARGET)
    assert stored.is_banned is True
    assert stored.ban_reason is None


async def test_unban_clears_reason_and_timestamp(client, repos, target):
    repos.users.ban(TARGET, reason="قدیمی")
    await click(client, f"broca:adm:uunban:{TARGET}".encode())
    event = await click(client, f"broca:adm:uunbanok:{TARGET}".encode())
    assert texts.USER_UNBAN_DONE.format(name="@target") in screen(event)
    stored = repos.users.get_by_telegram_id(TARGET)
    assert stored.is_banned is False
    assert stored.ban_reason is None
    assert stored.banned_at is None
    assert any(a.action == "user_unban" for a in repos.admin_actions.list_recent(limit=5))


async def test_ban_requires_confirmation(client, repos, target):
    """Asking for the reason must not ban anybody by itself."""
    await click(client, f"broca:adm:uban:{TARGET}".encode())
    await send(client, "دلیل")
    assert repos.users.get_by_telegram_id(TARGET).is_banned is False


async def test_ban_reason_too_long_is_rejected(client, repos, target):
    await click(client, f"broca:adm:uban:{TARGET}".encode())
    await send(client, "x" * 500)
    assert repos.users.get_by_telegram_id(TARGET).is_banned is False
    await click(client, f"broca:adm:ubanapply:{TARGET}".encode())
    assert repos.users.get_by_telegram_id(TARGET).is_banned is False


async def test_profile_shows_ban_details(client, repos, target):
    repos.users.ban(TARGET, reason="تخلف")
    event = await click(client, f"broca:adm:user:{TARGET}:recent:0".encode())
    text = screen(event)
    assert "مسدود" in text
    assert "تخلف" in text
    assert str(TARGET) in text


async def test_banned_filter_lists_the_user(client, repos, target):
    repos.users.ban(TARGET, reason="تخلف")
    event = await click(client, b"broca:adm:ulist:banned:0")
    out = event.edits or event.replies
    labels = [b.text for row in (out[0][1] or []) for b in row]
    assert any("@target" in label for label in labels)
    assert any(f"user:{TARGET}:banned:0" in data.decode() for data in buttons(event))


# --- statistics screens ------------------------------------------------------


async def test_statistics_screen_has_all_phase7_sections(client, repos, settings):
    from broca_bot.services.storage import DocumentStorage

    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    category = repos.categories.create("پایه")
    document = repos.documents.create(
        title="جزوه",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
        access_level="public",
        file_size=2048,
    )
    student = repos.users.create(1, username="stu")
    repos.users.set_student_status(1, True)
    repos.users.create(2, username="other")
    repos.users.set_student_status(2, False)
    repos.downloads.record_download(student.id, document.id)
    assert storage  # keeps the fixture import honest

    event = await click(client, b"broca:adm:stats")
    text = screen(event)
    # user statistics
    assert "👥 کاربران: 2" in text
    assert "دانشجو (خوداظهاری): 1" in text
    assert "سایر: 1" in text
    assert "مسدود: 0" in text
    assert "فعال امروز" in text and "فعال این هفته" in text and "فعال این ماه" in text
    # library statistics
    assert "📄 فایل‌ها: 1" in text
    assert "🗂 دسته‌بندی‌ها: 1" in text
    assert "⬇️ دانلودها: 1" in text
    assert "پربازدیدترین فایل‌ها" in text
    assert "جزوه" in text
    # navigation
    assert b"broca:adm:statscat" in buttons(event)
    assert b"broca:adm:activity" in buttons(event)


async def test_documents_by_category_screen(client, repos):
    parent = repos.categories.create("پایه")
    repos.categories.create("بالینی", parent_id=parent.id)
    repos.documents.create(
        title="a",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=parent.id,
        file_size=1,
    )
    event = await click(client, b"broca:adm:statscat")
    text = screen(event)
    assert "به تفکیک دسته" in text
    assert "پایه: 1" in text
    assert "بالینی: 0" in text


async def test_activity_screen_renders_three_streams(client, repos):
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="فایل",
        file_name="a.pdf",
        stored_file_path="a.pdf",
        category_id=category.id,
        file_size=1,
    )
    user = repos.users.create(77, username="reader", first_name="خواننده")
    repos.downloads.record_download(user.id, document.id)
    repos.admin_actions.record(ADMIN, "document_upload", target_id=document.id)

    event = await click(client, b"broca:adm:activity")
    text = screen(event)
    assert texts.ACTIVITY_HEADER.format(page=1) in text
    assert "آخرین ثبت‌نام‌ها" in text and "@reader" in text
    assert "آخرین دانلودها" in text and "فایل" in text
    assert "آخرین اقدامات مدیران" in text and "افزودن فایل" in text


async def test_activity_next_page(client, repos):
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="فایل", file_name="a.pdf", stored_file_path="a.pdf", category_id=category.id
    )
    user = repos.users.create(88, username="u")
    for _ in range(texts.ACTIVITY_PAGE_SIZE + 2):
        repos.downloads.record_download(user.id, document.id)

    first = await click(client, b"broca:adm:activity")
    assert texts.ACTIVITY_HEADER.format(page=1) in screen(first)
    assert f"broca:adm:activity:{1}".encode() in buttons(first)

    second = await click(client, b"broca:adm:activity:1")
    assert texts.ACTIVITY_HEADER.format(page=2) in screen(second)


async def test_activity_is_admin_only(client):
    event = await click(client, b"broca:adm:activity", sender=999)
    assert event.answers and event.answers[0][1].get("alert") is True


# --- paginated user search ---------------------------------------------------


async def test_search_single_match_opens_profile(client, repos, target):
    await click(client, b"broca:adm:usearch")
    event = await send(client, str(TARGET))
    assert texts.USER_DETAIL.split("\n")[0] in screen(event)
    assert texts.USER_DETAIL.format(
        telegram_id=TARGET,
        username="@target",
        name="هدف",
        student=texts.USER_STUDENT_YES,
        banned=texts.USER_BANNED_NO,
        created_at=repos.users.get_by_telegram_id(TARGET).created_at[:10],
        last_seen=repos.users.get_by_telegram_id(TARGET).last_seen_at[:10],
        downloads=0,
        note=texts.USER_NEVER,
    ) in screen(event)


async def test_search_by_username(client, repos, target):
    await click(client, b"broca:adm:usearch")
    event = await send(client, "@target")
    assert str(TARGET) in screen(event)


async def test_multi_match_search_is_paginated(client, repos):
    for index in range(1, 13):
        repos.users.create(7000 + index, username=f"shared{index}", first_name="هم‌نام")
    await click(client, b"broca:adm:usearch")
    event = await send(client, "shared")
    text = screen(event)
    assert texts.USER_SEARCH_RESULTS.format(query="shared", page=1, total_pages=2, total=12) in text
    assert b"broca:adm:usearchp:1" in buttons(event)

    page_two = await click(client, b"broca:adm:usearchp:1")
    assert texts.USER_SEARCH_RESULTS.format(
        query="shared", page=2, total_pages=2, total=12
    ) in screen(page_two)


async def test_search_pager_without_context_is_rejected(client):
    event = await click(client, b"broca:adm:usearchp:1")
    assert texts.ADMIN_PENDING_EXPIRED in screen(event)
    assert b"broca:adm:usearch" in buttons(event)


async def test_search_not_found(client):
    await click(client, b"broca:adm:usearch")
    event = await send(client, "nobody_here")
    assert texts.USER_NOT_FOUND in screen(event)


async def test_opening_a_result_keeps_the_search_context(client, repos):
    """A profile opened from a result list must not drop the pager context."""
    for index in range(1, 21):
        repos.users.create(8000 + index, username=f"g{index}", first_name="گروه")
    await click(client, b"broca:adm:usearch")
    first = await send(client, "g")
    assert b"broca:adm:usearchp:1" in buttons(first)

    # Open a profile from page 1, then ask for page 2: still the same query.
    await click(client, b"broca:adm:user:8001:recent:0")
    page_two = await click(client, b"broca:adm:usearchp:1")
    assert texts.USER_SEARCH_RESULTS.format(query="g", page=2, total_pages=3, total=20) in screen(
        page_two
    )


def event_has_alert(event) -> bool:
    return bool(event.answers and event.answers[0][1].get("alert"))


async def test_forged_search_page_from_non_admin(client, repos):
    event = await click(client, b"broca:adm:usearchp:0", sender=999)
    assert event_has_alert(event)
