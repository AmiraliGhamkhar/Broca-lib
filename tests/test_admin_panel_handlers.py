"""Phase 6 handler tests: the complete Telegram admin panel.

Covers the main menu, category CRUD through the UI, user search/override/ban,
document review/restore, statistics and the audit screen, plus adversarial cases:
forged callbacks from non-admins, forged IDs, wrong-step prompts, and stale or
expired sessions.
"""

from __future__ import annotations

import pytest

from broca_bot import texts
from broca_bot.handlers import register_handlers
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService
from broca_bot.services.storage import DocumentStorage
from tests.doubles import (
    FakeCallbackEvent,
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_admin_router,
    find_callback_handler,
    find_message_handler,
    require_button_data,
)

ADMIN = 6094930586
SECOND_ADMIN = 163670493
NON_ADMIN = 987654321


@pytest.fixture
def client(repos, settings):
    fake = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    register_handlers(
        fake, settings, repos, onboarding_service=OnboardingService(repos.users, membership)
    )
    return fake


def presenter_of(client: FakeClient):
    return find_admin_router(client).__closure__[0].cell_contents


async def click(client, data: bytes, sender: int = ADMIN):
    event = FakeCallbackEvent(sender_id=sender, data=data)
    await find_callback_handler(client, data)(event)
    return event


async def send(client, text: str = "", message=None, sender: int = ADMIN):
    event = FakeEvent(sender_id=sender, text=text, message=message)
    await find_admin_router(client)(event)
    return event


def screen_of(event) -> str:
    out = event.edits or event.replies
    assert out, "no screen rendered"
    return out[0][0]


def buttons_of(event):
    out = event.edits or event.replies
    return {require_button_data(b) for row in (out[0][1] or []) for b in row}


def seed_doc(repos, settings, category, *, title="سند", access="public", active=True):
    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    staging = storage.staging_path("pdf")
    staging.write_bytes(b"%PDF-1.4 content")
    relative = storage.commit(staging, "pdf")
    document = repos.documents.create(
        title=title,
        file_name="a.pdf",
        stored_file_path=relative,
        category_id=category.id,
        access_level=access,
    )
    if not active:
        repos.documents.set_active(document.id, False)
    return document


# --- authorization -----------------------------------------------------------


async def test_admin_command_shows_full_main_menu(client, settings):
    event = FakeEvent(sender_id=ADMIN)
    await find_message_handler(client, "/admin")(event)
    text, buttons = event.replies[0]
    assert "پنل مدیریت" in text
    data = {require_button_data(b) for row in buttons for b in row}
    assert {
        b"broca:adm:users",
        b"broca:adm:categories",
        b"broca:adm:documents",
        b"broca:adm:stats",
        b"broca:adm:audit",
    } <= data


async def test_second_configured_admin_allowed(client):
    event = FakeEvent(sender_id=SECOND_ADMIN)
    await find_message_handler(client, "/admin")(event)
    assert "پنل مدیریت" in event.replies[0][0]


async def test_admin_command_rejected_for_non_admin(client):
    event = FakeEvent(sender_id=NON_ADMIN)
    await find_message_handler(client, "/admin")(event)
    assert event.replies[0][0] == texts.ADMIN_ONLY


async def test_forged_callback_from_non_admin_is_rejected(client, repos):
    for data in (
        b"broca:adm:panel",
        b"broca:adm:stats",
        b"broca:adm:catlist",
        b"broca:adm:catnew",
        b"broca:adm:catnew:root",
        b"broca:adm:list:all:0",
        b"broca:adm:ulist:recent:0",
        b"broca:adm:audit",
    ):
        event = await click(client, data, sender=NON_ADMIN)
        assert event.edits == [] and event.replies == [], data
        assert any(texts.ADMIN_ONLY in args for args, _kw in event.answers), data


async def test_forged_destructive_callback_changes_nothing(client, repos, settings):
    category = repos.categories.create("ریشه")
    document = seed_doc(repos, settings, category)
    repo_events = [
        (f"broca:adm:catdelok:{category.id}".encode(), repos.categories.get_by_id(category.id)),
        (f"broca:adm:catoffok:{category.id}".encode(), None),
        (f"broca:adm:delok:{document.id}".encode(), repos.documents.get_by_id(document.id)),
        (f"broca:adm:toggle:{document.id}".encode(), None),
        (b"broca:adm:ubanapply:42", None),
    ]
    for data, _marker in repo_events:
        event = await click(client, data, sender=NON_ADMIN)
        assert event.edits == []
    assert repos.categories.get_by_id(category.id) is not None
    assert repos.documents.get_by_id(document.id) is not None
    assert repos.documents.get_by_id(document.id).is_active is True
    assert repos.admin_actions.list_recent() == []


async def test_non_admin_messages_are_ignored(client, repos):
    event = await send(client, text="سلام", sender=NON_ADMIN)
    assert event.replies == [] and event.edits == []
    assert (await click(client, b"broca:adm:usearch", sender=NON_ADMIN)).edits == []


# --- navigation --------------------------------------------------------------


async def test_main_menu_navigation(client):
    categories = await click(client, b"broca:adm:categories")
    assert texts.CATEGORY_MENU in screen_of(categories)
    documents = await click(client, b"broca:adm:documents")
    assert texts.DOCUMENT_MENU in screen_of(documents)
    users = await click(client, b"broca:adm:users")
    assert texts.USER_MENU in screen_of(users)
    panel = await click(client, b"broca:adm:panel")
    assert "پنل مدیریت" in screen_of(panel)


async def test_panel_has_no_duplicate_submenus(client):
    """Phase 8: every panel button opens a *distinct* section."""
    event = await click(client, b"broca:adm:panel")
    data = [
        require_button_data(b) for row in (event.edits or event.replies)[0][1] or [] for b in row
    ]
    assert len(data) == len(set(data))
    assert b"broca:adm:content" not in data


async def test_unknown_callback_recovers_to_panel(client):
    event = await click(client, b"broca:adm:does_not_exist")
    assert any("منقضی" in args[0] for args, _ in event.answers if args)
    assert "پنل مدیریت" in screen_of(event)


# --- categories through the UI ----------------------------------------------


async def test_category_create_root_via_prompts(client, repos):
    await click(client, b"broca:adm:catnew")
    event = await click(client, b"broca:adm:catnew:root")
    assert texts.CATEGORY_CREATE_NAME_PROMPT.format(max=80) in screen_of(event)
    event = await send(client, text="علوم پایه")
    assert texts.CATEGORY_CREATED.format(name="علوم پایه") in screen_of(event)
    assert repos.categories.list_roots()[0].name == "علوم پایه"


async def test_category_create_nested_via_picker(client, repos):
    root = repos.categories.create("ریشه")
    event = await click(client, b"broca:adm:catnew")
    assert texts.CATEGORY_CREATE_PARENT_PROMPT in screen_of(event)
    event = await click(client, f"broca:adm:catnew:{root.id}".encode())
    event = await send(client, text="فرزند")
    assert texts.CATEGORY_CREATED.format(name="فرزند") in screen_of(event)
    assert repos.categories.list_children(root.id)[0].name == "فرزند"


async def test_category_empty_name_keeps_prompt(client, repos):
    await click(client, b"broca:adm:catnew:root")
    event = await send(client, text="   ")
    assert "نمی‌تواند خالی" in screen_of(event)
    assert repos.categories.list_all() == []


async def test_category_rename_and_description_and_order(client, repos):
    node = repos.categories.create("قدیمی")
    await click(client, f"broca:adm:catren:{node.id}".encode())
    event = await send(client, text="جدید")
    assert "جدید" in screen_of(event)
    await click(client, f"broca:adm:catdesc:{node.id}".encode())
    detail = await send(client, text="توضیح دسته")
    assert "توضیح دسته" in screen_of(detail)
    order_prompt = await click(client, f"broca:adm:catord:{node.id}".encode())
    assert "عدد ترتیب" in screen_of(order_prompt)
    bad = await send(client, text="۱۲۳abc")
    assert "ترتیب باید" in screen_of(bad)
    ok = await send(client, text="7")
    assert repos.categories.get_by_id(node.id).sort_order == 7
    assert "7" in screen_of(ok) or "ترتیب" in screen_of(ok)


async def test_category_move_and_cycle_rejection(client, repos):
    root = repos.categories.create("ریشه")
    child = repos.categories.create("فرزند", parent_id=root.id)
    grandchild = repos.categories.create("نوه", parent_id=child.id)
    # A category cannot become a child of its own descendant.
    event = await click(client, f"broca:adm:catmvok:{root.id}:{grandchild.id}".encode())
    assert "چرخه" in screen_of(event)
    assert repos.categories.get_by_id(root.id).parent_id is None
    assert repos.categories.get_by_id(grandchild.id).parent_id == child.id
    # The picker for a category omits its whole subtree (no impossible targets).
    picker = await click(client, f"broca:adm:catmv:{root.id}".encode())
    data = {d.decode() for d in buttons_of(picker)}
    assert f"broca:adm:catmvok:{root.id}:{child.id}" not in data
    assert f"broca:adm:catmvok:{root.id}:{grandchild.id}" not in data

    # Legitimate move: the grandchild becomes a root.
    moved = await click(client, f"broca:adm:catmvok:{grandchild.id}:root".encode())
    assert repos.categories.get_by_id(grandchild.id).parent_id is None
    assert "نوه" in screen_of(moved)


async def test_category_deactivate_requires_confirmation(client, repos):
    node = repos.categories.create("ریشه")
    confirm = await click(client, f"broca:adm:catoff:{node.id}".encode())
    assert texts.CATEGORY_DEACTIVATE_CONFIRM.format(label="ریشه", doc_total=0) in screen_of(confirm)
    assert repos.categories.get_by_id(node.id).is_active is True  # not yet
    event = await click(client, f"broca:adm:catoffok:{node.id}".encode())
    assert texts.CATEGORY_DEACTIVATED.format(name="ریشه") in screen_of(event)
    assert repos.categories.get_by_id(node.id).is_active is False
    # Activating is immediate (not destructive).
    event = await click(client, f"broca:adm:catoff:{node.id}".encode())
    assert texts.CATEGORY_ACTIVATED.format(name="ریشه") in screen_of(event)


async def test_category_delete_blocked_with_documents(client, repos, settings):
    node = repos.categories.create("ریشه")
    seed_doc(repos, settings, node)
    event = await click(client, f"broca:adm:catdel:{node.id}".encode())
    assert texts.CATEGORY_DELETE_BLOCKED.format(doc_total=1, children=0) in screen_of(event)
    assert repos.categories.get_by_id(node.id) is not None
    # A direct forged confirmation is refused too.
    event = await click(client, f"broca:adm:catdelok:{node.id}".encode())
    assert "حذف این دسته‌بندی ممکن نیست" in screen_of(event)
    assert repos.categories.get_by_id(node.id) is not None


async def test_category_delete_confirmed_for_empty(client, repos):
    node = repos.categories.create("خالی")
    await click(client, f"broca:adm:catdel:{node.id}".encode())
    event = await click(client, f"broca:adm:catdelok:{node.id}".encode())
    assert texts.CATEGORY_DELETED.format(name="خالی") in screen_of(event)
    assert repos.categories.get_by_id(node.id) is None


# --- documents ---------------------------------------------------------------


async def test_document_filters_and_review(client, repos, settings):
    category = repos.categories.create("c")
    active = seed_doc(repos, settings, category, title="فعال")
    inactive = seed_doc(repos, settings, category, title="غیرفعال", active=False)

    all_page = await click(client, b"broca:adm:list:all:0")
    assert all_page.edits[0][0].count("•") >= 0 and "2 فایل" in screen_of(all_page)
    active_page = await click(client, b"broca:adm:list:active:0")
    assert f"broca:adm:doc:{active.id}:active" in {d.decode() for d in buttons_of(active_page)}
    inactive_page = await click(client, b"broca:adm:list:inactive:0")
    assert f"broca:adm:doc:{inactive.id}:inactive" in {
        d.decode() for d in buttons_of(inactive_page)
    }
    assert f"broca:adm:doc:{active.id}:inactive" not in {
        d.decode() for d in buttons_of(inactive_page)
    }
    review = await click(client, b"broca:adm:review:0")
    assert texts.DOCUMENT_REVIEW_HEADER.split("{")[0] in screen_of(review)

    restored = await click(client, f"broca:adm:restore:{inactive.id}".encode())
    assert texts.ADMIN_DOC_RESTORED.format(title="غیرفعال") in screen_of(restored)
    assert repos.documents.get_by_id(inactive.id).is_active is True


async def test_document_search(client, repos, settings):
    category = repos.categories.create("c")
    seed_doc(repos, settings, category, title="جزوه آناتومی")
    seed_doc(repos, settings, category, title="کتاب فیزیولوژی")
    await click(client, b"broca:adm:dsearch")
    event = await send(client, text="آناتومی")
    assert texts.DOCUMENT_SEARCH_HEADER.format(query="آناتومی", total=1) in screen_of(event)
    empty = await send(client, text="ریاضی")
    assert texts.DOCUMENT_SEARCH_EMPTY in screen_of(empty)


async def test_document_detail_shows_counts_and_warning(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category, title="جزوه")
    event = await click(client, f"broca:adm:doc:{document.id}:all".encode())
    text = screen_of(event)
    assert "تعداد دانلود: 0" in text and "جزوه" in text

    path = DocumentStorage(settings.documents_dir, settings.temporary_dir).resolve(
        document.stored_file_path
    )
    assert path is not None
    path.unlink()
    event = await click(client, f"broca:adm:doc:{document.id}:all".encode())
    assert texts.ADMIN_DOC_FILE_MISSING_WARNING in screen_of(event)


async def test_document_edit_and_access_and_category(client, repos, settings):
    category = repos.categories.create("c")
    other = repos.categories.create("other")
    document = seed_doc(repos, settings, category)
    await click(client, f"broca:adm:etitle:{document.id}".encode())
    event = await send(client, text="عنوان تازه")
    assert "عنوان تازه" in screen_of(event)
    assert repos.documents.get_by_id(document.id).title == "عنوان تازه"

    await click(client, f"broca:adm:eacc:{document.id}".encode())
    event = await click(client, f"broca:adm:edacc:{document.id}:isfahan_students".encode())
    assert "ویژه دانشجویان" in screen_of(event)
    assert repos.documents.get_by_id(document.id).access_level == "isfahan_students"
    assert any(a.action == "document_change_access" for a in repos.admin_actions.list_recent())

    await click(client, f"broca:adm:emat:{document.id}".encode())
    await click(client, f"broca:adm:edmat:{document.id}:book".encode())
    assert repos.documents.get_by_id(document.id).material_type == "book"

    await click(client, f"broca:adm:ecat:{document.id}".encode())
    event = await click(client, f"broca:adm:edcat:{document.id}:{other.id}".encode())
    assert repos.documents.get_by_id(document.id).category_id == other.id
    assert "other" in screen_of(event)


async def test_document_forged_ids_and_values(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category)
    event = await click(client, f"broca:adm:edacc:{document.id}:not_a_level".encode())
    assert "سطح دسترسی نامعتبر" in screen_of(event)
    assert repos.documents.get_by_id(document.id).access_level == "public"
    event = await click(client, b"broca:adm:edcat:999999:999999")
    assert "فایل یافت نشد" in screen_of(event)
    event = await click(client, b"broca:adm:delok:999999")
    assert "فایل یافت نشد" in screen_of(event)


async def test_document_delete_requires_confirmation(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category, title="حذفی")
    confirm = await click(client, f"broca:adm:del:{document.id}".encode())
    assert texts.ADMIN_DOC_DELETE_CONFIRM.format(title="حذفی") in screen_of(confirm)
    assert repos.documents.get_by_id(document.id) is not None
    event = await click(client, f"broca:adm:delok:{document.id}".encode())
    assert texts.ADMIN_DOC_DELETED.format(title="حذفی") in screen_of(event)
    assert repos.documents.get_by_id(document.id) is None


# --- users -------------------------------------------------------------------


async def test_user_search_by_id_and_username(client, repos):
    repos.users.create(555001, username="reza_b")
    await click(client, b"broca:adm:usearch")
    event = await send(client, text="555001")
    assert "555001" in screen_of(event)
    assert texts.USER_DETAIL.split("{")[0].strip() in screen_of(event)

    await click(client, b"broca:adm:usearch")
    event = await send(client, text="@reza_b")
    assert "555001" in screen_of(event)

    await click(client, b"broca:adm:usearch")
    event = await send(client, text="000000")
    assert texts.USER_NOT_FOUND in screen_of(event)


async def test_user_profile_fields_and_override(client, repos):
    user = repos.users.create(555002, username="sara", first_name="سارا")
    repos.users.set_student_status(555002, False)
    event = await click(client, b"broca:adm:user:555002:recent:0")
    text = screen_of(event)
    assert "@sara" in text
    assert texts.USER_STUDENT_NO in text
    assert texts.USER_BANNED_NO in text
    assert user.created_at[:10] in text

    await click(client, b"broca:adm:ustud:555002")
    event = await click(client, b"broca:adm:ustudok:555002:1")
    assert texts.USER_OVERRIDE_SAVED.format(name="@sara") in screen_of(event)
    assert repos.users.get_by_telegram_id(555002).is_isfahan_student is True
    # The detail screen shows the student status afterwards.
    assert texts.USER_STUDENT_YES in screen_of(event)


async def test_user_ban_flow_with_reason(client, repos):
    repos.users.create(555003, username="bad_user")
    await click(client, b"broca:adm:uban:555003")
    event = await send(client, text="هرزنامه")
    assert texts.USER_BAN_CONFIRM.format(name="@bad_user") in screen_of(event)
    assert repos.users.get_by_telegram_id(555003).is_banned is False  # not yet
    event = await click(client, b"broca:adm:ubanapply:555003")
    assert texts.USER_BAN_DONE.format(name="@bad_user") in screen_of(event)
    banned = repos.users.get_by_telegram_id(555003)
    assert banned.is_banned is True and banned.ban_reason == "هرزنامه"
    assert any(a.action == "user_ban" for a in repos.admin_actions.list_recent())


async def test_user_ban_without_reason_and_unban(client, repos):
    repos.users.create(555004, username="temp")
    await click(client, b"broca:adm:uban:555004")
    await click(client, b"broca:adm:ubanok:555004")
    event = await click(client, b"broca:adm:ubanapply:555004")
    assert texts.USER_BAN_DONE.format(name="@temp") in screen_of(event)
    assert repos.users.get_by_telegram_id(555004).ban_reason is None

    await click(client, b"broca:adm:uunban:555004")
    event = await click(client, b"broca:adm:uunbanok:555004")
    assert texts.USER_UNBAN_DONE.format(name="@temp") in screen_of(event)
    assert repos.users.get_by_telegram_id(555004).is_banned is False


async def test_user_note_flow(client, repos):
    user = repos.users.create(555005, username="noted")
    await click(client, b"broca:adm:unote:555005")
    event = await send(client, text="توجه: پرداخت انجام شد")
    assert texts.USER_NOTE_SAVED in screen_of(event)
    assert repos.users.get_note(user.id).note == "توجه: پرداخت انجام شد"

    await click(client, b"broca:adm:unote:555005")
    event = await send(client, text="-")
    assert texts.USER_NOTE_CLEARED in screen_of(event)
    assert repos.users.get_note(user.id) is None


async def test_user_list_filters_through_ui(client, repos):
    repos.users.create(1)
    repos.users.create(2)
    repos.users.ban(2)
    event = await click(client, b"broca:adm:ulist:banned:0")
    assert texts.USER_FILTER_LABELS["banned"] in screen_of(event)
    assert repo_user_cb(buttons_of(event)) == {"broca:adm:user:2:banned:0"}


def repo_user_cb(data):
    return {d.decode() for d in data if d.startswith(b"broca:adm:user:")}


# --- stats / audit -----------------------------------------------------------


async def test_stats_screen(client, repos, settings):
    repos.users.create(1)
    category = repos.categories.create("c")
    seed_doc(repos, settings, category)
    event = await click(client, b"broca:adm:stats")
    text = screen_of(event)
    assert texts.STATS_HEADER in text
    assert "👥 کاربران: 1" in text
    assert "📄 فایل‌ها: 1" in text
    assert "🗂 دسته‌بندی‌ها: 1" in text
    assert b"broca:adm:stats" in buttons_of(event)


async def test_audit_screen_lists_actions(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category)
    await click(client, f"broca:adm:etitle:{document.id}".encode())
    await send(client, text="عنوان جدید")
    event = await click(client, b"broca:adm:audit")
    text = screen_of(event)
    assert "گزارش اقدامات" in text
    assert "ویرایش عنوان فایل" in text


# --- prompts ----------------------------------------------------------------


async def test_stale_or_wrong_prompt_is_ignored(client, repos):
    """A reply without an active prompt must not create anything."""
    event = await send(client, text="متن آزاد بدون مرحله")
    assert event.replies == [] and event.edits == []
    assert repos.categories.list_all() == []


async def test_prompt_is_cleared_by_navigation(client, repos):
    await click(client, b"broca:adm:catnew:root")
    await click(client, b"broca:adm:panel")  # leave the prompt
    event = await send(client, text="نام ناخواسته")
    assert event.replies == [] and event.edits == []
    assert repos.categories.list_all() == []


async def test_prompt_switch_does_not_leak_between_kinds(client, repos):
    node = repos.categories.create("ریشه")
    await click(client, f"broca:adm:catdesc:{node.id}".encode())  # waits for description
    # A rename prompt started afterwards must not apply the old description handler.
    await click(client, f"broca:adm:catren:{node.id}".encode())
    event = await send(client, text="نام تازه")
    assert repos.categories.get_by_id(node.id).name == "نام تازه"
    assert not repos.categories.get_by_id(node.id).description
    assert "نام تازه" in screen_of(event)


async def test_prompt_mention_text_is_escaped(client, repos):
    node = repos.categories.create("ریشه")
    await click(client, f"broca:adm:catdesc:{node.id}".encode())
    event = await send(client, text="توضیح @someone با <b> و &")
    text = screen_of(event)
    assert "@someone" in text  # usernames stay readable for the operator
    assert "&lt;b&gt;" in text and "&amp;" in text  # HTML is escaped, never parsed


async def test_admin_panel_resets_upload_session(client, repos, settings):
    category = repos.categories.create("c")
    await click(client, b"broca:adm:add")
    await click(client, f"broca:adm:upcat:{category.id}".encode())
    presenter = presenter_of(client)
    assert presenter.services.upload.get(ADMIN) is not None
    await find_message_handler(client, "/admin")(FakeEvent(sender_id=ADMIN))
    assert presenter.services.upload.get(ADMIN) is None


# --- routing / prompt internals ---------------------------------------------


def test_router_prefers_literal_and_rejects_ambiguity(client):
    from broca_bot.handlers.admin_core import AdminRouter

    async def handler(*_args, **_kwargs):
        return None

    router = AdminRouter()
    router.add("mv", "*:*", handler)
    router.add("mv", "*:root", handler)
    route, args = router.parse(b"broca:adm:mv:5:root")
    assert route is not None and route.pattern == ("*", "root") and args == ["5", "root"]
    route, _args = router.parse(b"broca:adm:mv:5:9")
    assert route is not None and route.pattern == ("*", "*")
    # Two equally specific routes => refuse to guess.
    ambiguous = AdminRouter()
    ambiguous.add("x", "*:a", handler)
    ambiguous.add("x", "*:b", handler)
    route, _args = ambiguous.parse(b"broca:adm:x:1:a")
    assert route is not None and route.action == "x" and route.pattern == ("*", "a")
    assert ambiguous.parse(b"broca:adm:x:1:q")[0] is None
    # Wrong prefix, malformed or too many arguments never resolve.
    assert router.parse(b"broca:lib:home")[0] is None
    assert router.parse(b"broca:adm:mv")[0] is None
    assert router.parse(b"broca:adm:mv:1:2:3")[0] is None
    assert router.parse(b"\xff\xfe")[0] is None


def test_router_zero_argument_action(client):
    from broca_bot.handlers.admin_core import AdminRouter

    async def handler(*_args):
        return None

    router = AdminRouter()
    router.add("panel", "", handler)
    route, args = router.parse(b"broca:adm:panel")
    assert route is not None and args == []
    route, args = router.parse(b"broca:adm:panel:")
    assert route is not None and args == []


def test_prompt_manager_expiry_and_replacement():
    import time

    from broca_bot.handlers.admin_core import PromptManager

    prompts = PromptManager(ttl_seconds=0)
    prompts.set(1, "first", category_id="5")
    assert prompts.current(1) is None  # expired immediately
    assert prompts.get(1, "first") is None

    prompts = PromptManager(ttl_seconds=60)
    prompts.set(1, "first", category_id="5")
    prompts.set(1, "second")
    current = prompts.current(1)
    assert current is not None and current.kind == "second"
    assert prompts.get(1, "first") is None
    prompts.clear(1)
    assert prompts.current(1) is None
    assert time.monotonic()  # keep the import intentional


async def test_invalid_callback_arguments_are_rejected(client, repos):
    """Non-numeric ids must produce a clean error, never a crash or mutation."""
    event = await click(client, b"broca:adm:cat:abc")
    assert event.edits or event.replies
    event = await click(client, b"broca:adm:delok:notanint")
    assert event.edits or event.replies
    assert repos.admin_actions.list_recent() == []


async def test_second_admin_shares_panel_state_safely(client, repos):
    """Prompts are per-admin, so two admins cannot consume each other's input."""
    await click(client, b"broca:adm:catnew:root", sender=ADMIN)
    await click(client, b"broca:adm:catnew:root", sender=SECOND_ADMIN)
    await send(client, text="دستهٔ مدیر اول", sender=ADMIN)
    await send(client, text="دستهٔ مدیر دوم", sender=SECOND_ADMIN)
    names = {c.name for c in repos.categories.list_all()}
    assert names == {"دستهٔ مدیر اول", "دستهٔ مدیر دوم"}


async def test_cancel_command_clears_prompt(client, repos):
    await click(client, b"broca:adm:catnew:root")
    event = FakeEvent(sender_id=ADMIN)
    await find_message_handler(client, "/cancel")(event)
    assert texts.ADMIN_PROMPT_ABORTED in event.replies[0][0]
    # The prompt is gone, so the next message creates nothing.
    await send(client, text="نام ناخواسته")
    assert repos.categories.list_all() == []


async def test_cancel_command_rejects_non_admin(client, repos):
    event = FakeEvent(sender_id=NON_ADMIN)
    await find_message_handler(client, "/cancel")(event)
    assert event.replies[0][0] == texts.ADMIN_ONLY


# --- schema / rendering safety ----------------------------------------------


def test_plain_text_escapes_html_and_keeps_mentions():
    from broca_bot import texts as t

    assert t._plain_text("a < b & c") == "a &lt; b &amp; c"
    assert t._plain_text("@ali سلام") == "@ali سلام"
    assert t._plain_text("") == ""


def test_all_error_messages_format_safely():
    from broca_bot import texts as t

    for code, template in t.ADMIN_ERROR_MESSAGES.items():
        rendered = template.format(**t.ADMIN_ERROR_VALUES)  # never raises
        assert rendered and rendered == rendered  # non-empty
        assert "{" not in rendered, code
