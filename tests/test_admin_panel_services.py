"""Phase 6 service tests: category management, users, stats, audit, authorization."""

from __future__ import annotations

import pytest

from broca_bot.services.admin_categories import (
    AdminCategoryService,
    _depths,
    _subtree_ids,
)
from broca_bot.services.admin_common import (
    AdminAuthorizationError,
    AdminError,
    human_size,
    require_admin,
    strip_mentions,
)
from broca_bot.services.admin_users import AdminUserService, UserFilter

ADMIN = 6094930586
OTHER_ADMIN = 163670493
NON_ADMIN = 999


@pytest.fixture
def categories(repos, settings):
    return AdminCategoryService(repos, settings)


@pytest.fixture
def users(repos, settings):
    return AdminUserService(repos, settings)


# --- authorization -----------------------------------------------------------


def test_require_admin(settings):
    require_admin(settings, ADMIN)
    require_admin(settings, OTHER_ADMIN)
    with pytest.raises(AdminAuthorizationError):
        require_admin(settings, NON_ADMIN)
    with pytest.raises(AdminAuthorizationError):
        require_admin(settings, None)


async def test_every_category_action_is_authorized(categories, repos):
    root = repos.categories.create("ریشه")
    calls = [
        categories.overview(NON_ADMIN),
        categories.detail(NON_ADMIN, root.id),
        categories.options(NON_ADMIN),
        categories.create(NON_ADMIN, name="x"),
        categories.rename(NON_ADMIN, root.id, "y"),
        categories.set_description(NON_ADMIN, root.id, "d"),
        categories.set_parent(NON_ADMIN, root.id, None),
        categories.set_sort_order(NON_ADMIN, root.id, 1),
        categories.activate(NON_ADMIN, root.id),
        categories.deactivate(NON_ADMIN, root.id),
        categories.delete_check(NON_ADMIN, root.id),
        categories.delete(NON_ADMIN, root.id),
    ]
    for call in calls:
        with pytest.raises(AdminAuthorizationError):
            await call
    # Nothing was mutated.
    assert repos.categories.get_by_id(root.id).name == "ریشه"
    assert repos.admin_actions.list_recent() == []


async def test_every_user_action_is_authorized(users, repos):
    user = repos.users.create(555)
    calls = [
        users.list_users(NON_ADMIN),
        users.search(NON_ADMIN, "555"),
        users.profile(NON_ADMIN, 555),
        users.set_student_status(NON_ADMIN, 555, True),
        users.ban(NON_ADMIN, 555),
        users.unban(NON_ADMIN, 555),
        users.set_note(NON_ADMIN, 555, "x"),
    ]
    for call in calls:
        with pytest.raises(AdminAuthorizationError):
            await call
    assert repos.users.get_by_telegram_id(555).is_banned is False
    assert repos.users.get_by_telegram_id(555).is_isfahan_student is None
    assert repos.users.get_note(user.id) is None


# --- category management -----------------------------------------------------


async def test_create_root_and_nested(categories, repos):
    root = await categories.create(ADMIN, name="  علوم   پایه ")
    assert root.name == "علوم پایه"  # normalized whitespace
    child = await categories.create(ADMIN, name="ترم اول", parent_id=root.id)
    assert child.parent_id == root.id
    actions = [a.action for a in repos.admin_actions.list_recent()]
    assert actions.count("category_create") == 2


async def test_create_rejects_empty_duplicate_and_bad_parent(categories, repos):
    with pytest.raises(AdminError) as exc:
        await categories.create(ADMIN, name="   ")
    assert exc.value.code == "cat_invalid_name"

    root = await categories.create(ADMIN, name="ریشه")
    assert root.name == "ریشه"
    with pytest.raises(AdminError) as exc:
        await categories.create(ADMIN, name="ریشه")
    assert exc.value.code == "cat_duplicate_name"
    # Case-insensitive duplicate check.
    repos.categories.create("English")
    with pytest.raises(AdminError) as exc:
        await categories.create(ADMIN, name="english")
    assert exc.value.code == "cat_duplicate_name"
    # Same name under a different parent is allowed.
    child_parent = await categories.create(ADMIN, name="دیگر")
    allowed = await categories.create(ADMIN, name="ریشه", parent_id=child_parent.id)
    assert allowed.parent_id == child_parent.id
    with pytest.raises(AdminError) as exc:
        await categories.create(ADMIN, name="x", parent_id=999999)
    assert exc.value.code == "cat_invalid_parent"

    inactive = repos.categories.create("غیرفعال")
    repos.categories.set_active(inactive.id, False)
    with pytest.raises(AdminError) as exc:
        await categories.create(ADMIN, name="y", parent_id=inactive.id)
    assert exc.value.code == "cat_invalid_parent"


async def test_rename_and_description(categories, repos):
    root = await categories.create(ADMIN, name="قدیمی")
    renamed = await categories.rename(ADMIN, root.id, "جدید")
    assert renamed.name == "جدید"
    described = await categories.set_description(ADMIN, root.id, "توضیح")
    assert described.description == "توضیح"
    cleared = await categories.set_description(ADMIN, root.id, None)
    assert not cleared.description
    actions = [a.action for a in repos.admin_actions.list_recent()]
    assert "category_rename" in actions and "category_description" in actions


async def test_rename_duplicate_rejected(categories, repos):
    first = await categories.create(ADMIN, name="الف")
    await categories.create(ADMIN, name="ب")
    with pytest.raises(AdminError) as exc:
        await categories.rename(ADMIN, first.id, "ب")
    assert exc.value.code == "cat_duplicate_name"


async def test_sort_order_and_moving(categories, repos):
    root = await categories.create(ADMIN, name="ریشه")
    a = await categories.create(ADMIN, name="الف", parent_id=root.id)
    b = await categories.create(ADMIN, name="ب", parent_id=root.id)
    assert a.parent_id == root.id and b.parent_id == root.id
    ordered = await categories.set_sort_order(ADMIN, b.id, 0)
    assert ordered.sort_order == 0
    with pytest.raises(AdminError) as exc:
        await categories.set_sort_order(ADMIN, b.id, 10**7)
    assert exc.value.code == "cat_invalid_order"

    moved = await categories.set_parent(ADMIN, b.id, None)
    assert moved.parent_id is None
    actions = [a.action for a in repos.admin_actions.list_recent()]
    assert "category_reorder" in actions and "category_move" in actions


async def test_move_rejects_cycles(categories, repos):
    root = await categories.create(ADMIN, name="ریشه")
    child = await categories.create(ADMIN, name="فرزند", parent_id=root.id)
    with pytest.raises(AdminError) as exc:
        await categories.set_parent(ADMIN, root.id, child.id)
    assert exc.value.code == "cat_cycle"
    with pytest.raises(AdminError) as exc:
        await categories.set_parent(ADMIN, root.id, root.id)
    assert exc.value.code == "cat_cycle"


async def test_options_exclude_chosen_subtree(categories, repos):
    root = await categories.create(ADMIN, name="ریشه")
    child = await categories.create(ADMIN, name="فرزند", parent_id=root.id)
    grandchild = await categories.create(ADMIN, name="نوه", parent_id=child.id)
    sibling = await categories.create(ADMIN, name="همسایه")
    options = await categories.options(ADMIN, exclude_subtree_of=root.id)
    ids = {option[0] for option in options}
    assert ids == {sibling.id}
    assert grandchild.id not in ids


async def test_deactivate_and_activate(categories, repos):
    root = await categories.create(ADMIN, name="ریشه")
    off = await categories.deactivate(ADMIN, root.id)
    assert off.is_active is False
    on = await categories.activate(ADMIN, root.id)
    assert on.is_active is True
    actions = [a.action for a in repos.admin_actions.list_recent()]
    assert "category_deactivate" in actions and "category_activate" in actions


async def test_activate_requires_active_parent(categories, repos):
    root = await categories.create(ADMIN, name="ریشه")
    child = await categories.create(ADMIN, name="فرزند", parent_id=root.id)
    await categories.deactivate(ADMIN, root.id)
    await categories.deactivate(ADMIN, child.id)
    with pytest.raises(AdminError) as exc:
        await categories.activate(ADMIN, child.id)
    assert exc.value.code == "cat_parent_inactive"


async def test_delete_blocked_when_documents_exist(categories, repos):
    root = await categories.create(ADMIN, name="ریشه")
    child = await categories.create(ADMIN, name="فرزند", parent_id=root.id)
    repos.documents.create(
        title="فایل", file_name="a.pdf", stored_file_path="a.pdf", category_id=child.id
    )
    check = await categories.delete_check(ADMIN, root.id)
    assert check.allowed is False and check.doc_total == 1
    with pytest.raises(AdminError) as exc:
        await categories.delete(ADMIN, root.id)
    assert exc.value.code == "cat_not_empty_documents"
    assert repos.categories.get_by_id(root.id) is not None
    # Even a deactivated document protects the category (nothing is orphaned).
    repos.documents.set_active(repos.documents.list_all()[0].id, False)
    with pytest.raises(AdminError) as exc:
        await categories.delete(ADMIN, child.id)
    assert exc.value.code == "cat_not_empty_documents"


async def test_delete_blocked_when_children_exist(categories, repos):
    root = await categories.create(ADMIN, name="ریشه")
    await categories.create(ADMIN, name="فرزند", parent_id=root.id)
    with pytest.raises(AdminError) as exc:
        await categories.delete(ADMIN, root.id)
    assert exc.value.code == "cat_not_empty_children"
    assert repos.categories.get_by_id(root.id) is not None


async def test_delete_empty_category(categories, repos):
    node = await categories.create(ADMIN, name="خالی")
    await categories.delete(ADMIN, node.id)
    assert repos.categories.get_by_id(node.id) is None
    assert any(a.action == "category_delete" for a in repos.admin_actions.list_recent())


async def test_overview_is_tree_ordered(categories, repos):
    b = await categories.create(ADMIN, name="ب")
    a = await categories.create(ADMIN, name="الف")
    child = await categories.create(ADMIN, name="فرزند الف", parent_id=a.id)
    await categories.set_sort_order(ADMIN, a.id, 1)
    await categories.set_sort_order(ADMIN, b.id, 2)
    overview = await categories.overview(ADMIN)
    assert [n.category.id for n in overview.nodes] == [a.id, child.id, b.id]
    assert overview.nodes[1].depth == 1
    assert overview.total == 3


async def test_max_depth_guard(categories, repos):
    parent = await categories.create(ADMIN, name="سطح-0")
    for level in range(1, 10):
        parent = await categories.create(
            ADMIN, name=f"سطح-{level}", parent_id=parent.id
        )
    with pytest.raises(AdminError) as exc:
        await categories.create(ADMIN, name="خیلی عمیق", parent_id=parent.id)
    assert exc.value.code == "cat_too_deep"


def test_tree_helpers_are_cycle_safe(repos):
    root = repos.categories.create("r")
    child = repos.categories.create("c", parent_id=root.id)
    categories = [root, child]
    assert _depths(categories) == {root.id: 0, child.id: 1}
    assert _subtree_ids(categories, root.id) == {root.id, child.id}
    assert _subtree_ids(categories, child.id) == {child.id}


# --- user management ---------------------------------------------------------


async def test_search_by_id_and_username(users, repos):
    repos.users.create(123456, username="Ali_User", first_name="علی")
    found = await users.search(ADMIN, "123456")
    assert found.user.telegram_id == 123456
    found = await users.search(ADMIN, "@ali_user")  # case-insensitive
    assert found.user.telegram_id == 123456
    found = await users.search(ADMIN, "ali_user")
    assert found.user.telegram_id == 123456
    assert (await users.search(ADMIN, "999999")).kind.value == "not_found"
    assert (await users.search(ADMIN, "")).kind.value == "invalid"
    assert (await users.search(ADMIN, "نام کاربری با فاصله")).kind.value == "invalid"


async def test_profile_with_note_and_downloads(users, repos):
    user = repos.users.create(321)
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="d", file_name="f", stored_file_path="f", category_id=category.id
    )
    repos.downloads.record_download(user.id, document.id)
    await users.set_note(ADMIN, 321, "یادداشت مهم")
    profile = await users.profile(ADMIN, 321)
    assert profile.note.note == "یادداشت مهم"
    assert profile.download_count == 1
    with pytest.raises(AdminError) as exc:
        await users.profile(ADMIN, 404404)
    assert exc.value.code == "user_not_found"


async def test_student_override(users, repos):
    repos.users.create(42)
    updated = await users.set_student_status(ADMIN, 42, True)
    assert updated.is_isfahan_student is True
    updated = await users.set_student_status(ADMIN, 42, False)
    assert updated.is_isfahan_student is False
    updated = await users.set_student_status(ADMIN, 42, None)
    assert updated.is_isfahan_student is None
    assert any(
        a.action == "user_student_override" for a in repos.admin_actions.list_recent()
    )


async def test_ban_and_unban(users, repos):
    repos.users.create(42)
    banned = await users.ban(ADMIN, 42, reason="  ارسال  هرزنامه ")
    assert banned.is_banned is True and banned.ban_reason == "ارسال هرزنامه"
    assert banned.banned_at is not None
    unbanned = await users.unban(ADMIN, 42)
    assert unbanned.is_banned is False and unbanned.ban_reason is None
    actions = [a.action for a in repos.admin_actions.list_recent()]
    assert "user_ban" in actions and "user_unban" in actions


async def test_ban_reason_too_long(users, repos):
    repos.users.create(42)
    with pytest.raises(AdminError) as exc:
        await users.ban(ADMIN, 42, reason="x" * 201)
    assert exc.value.code == "reason_too_long"
    assert repos.users.get_by_telegram_id(42).is_banned is False


async def test_banned_user_is_blocked_by_onboarding_gate(users, repos, settings):
    """A ban takes effect on the next interaction (existing onboarding gate)."""
    from broca_bot.services.membership import MembershipResult, MembershipStatus
    from broca_bot.services.onboarding import OnboardingService, OnboardingStep
    from tests.doubles import FakeMembership

    repos.users.create(42)
    await users.ban(ADMIN, 42)
    onboarding = OnboardingService(
        repos.users, FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    )
    outcome = await onboarding.recheck(42)
    assert outcome.step is OnboardingStep.BANNED


async def test_notes_set_and_clear(users, repos):
    user = repos.users.create(42)
    saved = await users.set_note(ADMIN, 42, "  نکته  ")
    assert saved.note == "نکته" and saved.updated_by == ADMIN
    with pytest.raises(AdminError) as exc:
        await users.set_note(ADMIN, 42, "")
    assert exc.value.code == "note_cleared"
    assert repos.users.get_note(user.id) is None
    with pytest.raises(AdminError) as exc:
        await users.set_note(ADMIN, 42, "x" * 501)
    assert exc.value.code == "note_too_long"


async def test_user_listing_filters(users, repos):
    student = repos.users.create(1)
    repos.users.set_student_status(1, True)
    repos.users.create(2)
    repos.users.create(3)
    repos.users.ban(3)

    recent = await users.list_users(ADMIN, 0, filter=UserFilter.RECENT)
    assert recent.total == 3
    banned_page = await users.list_users(ADMIN, 0, filter=UserFilter.BANNED)
    assert [u.telegram_id for u in banned_page.users] == [3]
    students_page = await users.list_users(ADMIN, 0, filter=UserFilter.STUDENTS)
    assert [u.telegram_id for u in students_page.users] == [1]
    assert student.id  # silence unused warnings


async def test_username_correction(users, repos):
    repos.users.create(42)
    updated = await users.set_username(ADMIN, 42, "@new_name")
    assert updated.username == "new_name"
    with pytest.raises(AdminError) as exc:
        await users.set_username(ADMIN, 42, "bad name")
    assert exc.value.code == "invalid_username"


# --- stats / audit -----------------------------------------------------------


async def test_stats_snapshot(repos, settings, tmp_path):
    from broca_bot.services.admin_stats import AdminStatsService
    from broca_bot.services.storage import DocumentStorage

    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    stats = AdminStatsService(repos, settings, storage)
    student = repos.users.create(1)
    repos.users.set_student_status(1, True)
    repos.users.create(2)
    category = repos.categories.create("ریشه")
    repos.categories.create("فرزند", parent_id=category.id)
    document = repos.documents.create(
        title="فایل",
        file_name="f.pdf",
        stored_file_path="f.pdf",
        category_id=category.id,
        access_level="public",
        file_size=2048,
    )
    repos.documents.set_active(document.id, False)
    repos.downloads.record_download(student.id, document.id)

    view = await stats.snapshot(ADMIN)
    assert view.users.total == 2 and view.users.students == 1
    assert view.documents.total == 1 and view.documents.inactive == 1
    assert view.documents.public == 1
    assert view.documents.size_label == "2.0 KB"
    assert view.categories.total == 2 and view.categories.max_depth == 2
    assert view.downloads.total == 1 and view.downloads.last_day == 1
    assert view.audit_entries == 0
    with pytest.raises(AdminAuthorizationError):
        await stats.snapshot(NON_ADMIN)


async def test_audit_descriptions(repos, settings):
    from broca_bot.services.admin_audit import AdminAuditService

    audit = AdminAuditService(repos, settings)
    repos.admin_actions.record(ADMIN, "document_upload", target_id=5, details="جزوه")
    repos.admin_actions.record(ADMIN, "custom_future_action", target_id=6)
    page = await audit.page(ADMIN)
    assert page.total == 2
    described = [audit.describe(entry) for entry in page.entries]
    assert any("افزودن فایل" in line and "#5" in line for line in described)
    assert any("custom_future_action" in line for line in described)  # shown, not hidden
    with pytest.raises(AdminAuthorizationError):
        await audit.page(NON_ADMIN)


async def test_audit_pagination(repos, settings):
    from broca_bot.services.admin_audit import AdminAuditService

    audit = AdminAuditService(repos, settings)
    for index in range(25):
        repos.admin_actions.record(ADMIN, "document_upload", target_id=index)
    page = await audit.page(ADMIN, 0)
    assert page.total == 25 and page.total_pages == 3
    assert len(page.entries) == 10
    last = await audit.page(ADMIN, 99)  # clamped
    assert last.page == 2 and len(last.entries) == 5


# --- helpers -----------------------------------------------------------------


def test_helpers():
    assert human_size(512) == "512 B"
    assert human_size(2048) == "2.0 KB"
    assert human_size(3 * 1024 * 1024) == "3.0 MB"
    assert strip_mentions("سلام @ali و @sara") == "سلام  و"
    assert strip_mentions("بدون منشن") == "بدون منشن"
