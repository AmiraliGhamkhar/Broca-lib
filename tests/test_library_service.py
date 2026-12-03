"""Phase 4 library service: dynamic categories, access filtering, counts,
pagination, and server-side document-request validation (bypass resistance)."""

from __future__ import annotations

import pytest

from broca_bot.services.library import (
    DOCUMENTS_PER_PAGE,
    DocumentRequestStatus,
    LibraryService,
    LibraryView,
)
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService, OnboardingStep
from tests.doubles import FakeMembership


@pytest.fixture
def membership():
    return FakeMembership(MembershipResult(MembershipStatus.MEMBER))


@pytest.fixture
def service(repos, membership):
    return LibraryService(repos, OnboardingService(repos.users, membership))


def seed(repos):
    """A dynamic, multi-level category tree with mixed-access documents."""
    root = repos.categories.create("علوم پایه", sort_order=0)
    t1 = repos.categories.create("ترم اول", parent_id=root.id)
    anatomy = repos.categories.create("آناتومی", parent_id=t1.id)
    t2 = repos.categories.create("ترم دوم", parent_id=root.id)
    other_root = repos.categories.create("بالینی", sort_order=1)

    pub_a = repos.documents.create(
        title="جزوه عمومی آناتومی",
        file_name="pub_a.pdf",
        stored_file_path="anatomy/pub_a.pdf",
        category_id=anatomy.id,
        access_level="public",
    )
    res_a = repos.documents.create(
        title="جزوه اختصاصی آناتومی",
        file_name="res_a.pdf",
        stored_file_path="anatomy/res_a.pdf",
        category_id=anatomy.id,
        access_level="isfahan_students",
    )
    pub_t2 = repos.documents.create(
        title="خلاصه عمومی ترم دو",
        file_name="pub_t2.pdf",
        stored_file_path="t2/pub_t2.pdf",
        category_id=t2.id,
        access_level="public",
    )
    inactive = repos.documents.create(
        title="فایل غیرفعال",
        file_name="off.pdf",
        stored_file_path="off.pdf",
        category_id=anatomy.id,
        access_level="public",
    )
    repos.documents.set_active(inactive.id, False)
    return {
        "root": root,
        "t1": t1,
        "anatomy": anatomy,
        "t2": t2,
        "other_root": other_root,
        "pub_a": pub_a,
        "res_a": res_a,
        "pub_t2": pub_t2,
        "inactive": inactive,
    }


def make_user(repos, telegram_id, *, student):
    repos.users.create(telegram_id)
    repos.users.set_student_status(telegram_id, student)
    return repos.users.get_by_telegram_id(telegram_id)


# --- home / dynamic categories ----------------------------------------------


async def test_home_lists_root_categories_dynamically(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    view = await service.home(42)
    assert isinstance(view, LibraryView)
    assert view.category is None
    names = [node.category.name for node in view.subcategories]
    assert names == ["علوم پایه", "بالینی"]  # from SQLite, not hard-coded
    assert {node.category.id for node in view.subcategories} == {
        ids["root"].id,
        ids["other_root"].id,
    }


async def test_home_requires_onboarding(service, repos, membership):
    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)
    make_user(repos, 42, student=True)
    outcome = await service.home(42)
    assert outcome.step is OnboardingStep.JOIN_CHANNEL


async def test_home_counts_reflect_access_level(service, repos):
    ids = seed(repos)
    make_user(repos, 1, student=True)
    make_user(repos, 2, student=False)
    student_view = await service.home(1)
    public_view = await service.home(2)
    student_root = next(n for n in student_view.subcategories if n.category.id == ids["root"].id)
    public_root = next(n for n in public_view.subcategories if n.category.id == ids["root"].id)
    # student: pub_a + res_a + pub_t2 = 3 ; public: pub_a + pub_t2 = 2 (inactive excluded)
    assert student_root.document_count == 3
    assert public_root.document_count == 2


# --- category navigation / access filtering ---------------------------------


async def test_category_lists_subcategories_and_documents(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    view = await service.category(42, ids["t1"].id, 0)
    assert view.category.id == ids["t1"].id
    assert [n.category.name for n in view.subcategories] == ["آناتومی"]
    assert view.parent_id == ids["root"].id


async def test_restricted_documents_hidden_from_non_students(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=False)
    view = await service.category(42, ids["anatomy"].id, 0)
    titles = [d.title for d in view.documents]
    assert "جزوه عمومی آناتومی" in titles
    assert "جزوه اختصاصی آناتومی" not in titles
    assert view.total_documents == 1


async def test_students_see_public_and_restricted(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    view = await service.category(42, ids["anatomy"].id, 0)
    titles = {d.title for d in view.documents}
    assert titles == {"جزوه عمومی آناتومی", "جزوه اختصاصی آناتومی"}
    assert view.total_documents == 2


async def test_inactive_documents_never_listed(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    view = await service.category(42, ids["anatomy"].id, 0)
    assert all(d.id != ids["inactive"].id for d in view.documents)


async def test_missing_category_returns_none(service, repos):
    make_user(repos, 42, student=True)
    assert await service.category(42, 999999, 0) is None


async def test_inactive_category_returns_none(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    repos.categories.set_active(ids["anatomy"].id, False)
    assert await service.category(42, ids["anatomy"].id, 0) is None


async def test_category_for_unanswered_user_reroutes_to_onboarding(service, repos):
    ids = seed(repos)
    repos.users.create(42)  # registered but never answered student question
    outcome = await service.category(42, ids["anatomy"].id, 0)
    assert outcome.step is OnboardingStep.ASK_STUDENT_STATUS


async def test_category_for_banned_user_reroutes_to_banned(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    repos.users.ban(42, reason="spam")
    outcome = await service.category(42, ids["anatomy"].id, 0)
    assert outcome.step is OnboardingStep.BANNED


# --- pagination --------------------------------------------------------------


async def test_pagination_splits_documents(service, repos):
    category = repos.categories.create("درس حجیم")
    for i in range(DOCUMENTS_PER_PAGE * 2 + 1):  # 11 documents -> 3 pages
        repos.documents.create(
            title=f"فایل {i}",
            file_name=f"f{i}.pdf",
            stored_file_path=f"bulk/f{i}.pdf",
            category_id=category.id,
            access_level="public",
        )
    make_user(repos, 42, student=False)
    page0 = await service.category(42, category.id, 0)
    page2 = await service.category(42, category.id, 2)
    assert page0.total_documents == 11
    assert page0.total_pages == 3
    assert len(page0.documents) == DOCUMENTS_PER_PAGE
    assert len(page2.documents) == 1
    assert page0.page == 0 and page2.page == 2


async def test_pagination_clamps_out_of_range_page(service, repos):
    category = repos.categories.create("درس")
    repos.documents.create(
        title="فایل",
        file_name="f.pdf",
        stored_file_path="f.pdf",
        category_id=category.id,
        access_level="public",
    )
    make_user(repos, 42, student=False)
    view = await service.category(42, category.id, 99)
    assert view.page == 0
    assert len(view.documents) == 1


# --- document request validation (security) ---------------------------------


async def test_request_granted_for_student_restricted(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    request = await service.request_document(42, ids["res_a"].id)
    assert request.status is DocumentRequestStatus.GRANTED
    assert request.document.id == ids["res_a"].id


async def test_request_denied_for_non_student_restricted(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=False)
    request = await service.request_document(42, ids["res_a"].id)
    assert request.status is DocumentRequestStatus.ACCESS_DENIED
    assert request.document is None


async def test_request_public_allowed_for_non_student(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=False)
    request = await service.request_document(42, ids["pub_a"].id)
    assert request.status is DocumentRequestStatus.GRANTED


async def test_request_inactive_document_not_available(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    request = await service.request_document(42, ids["inactive"].id)
    assert request.status is DocumentRequestStatus.NOT_AVAILABLE


async def test_request_forged_document_id_not_available(service, repos):
    make_user(repos, 42, student=True)
    request = await service.request_document(42, 999999)
    assert request.status is DocumentRequestStatus.NOT_AVAILABLE


async def test_request_rechecks_membership_live(service, repos, membership):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)
    request = await service.request_document(42, ids["pub_a"].id)
    assert request.status is DocumentRequestStatus.ONBOARDING_REQUIRED
    assert request.onboarding_outcome.step is OnboardingStep.JOIN_CHANNEL
    assert membership.calls == [42]  # live check actually happened


async def test_request_blocked_for_banned_user(service, repos):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    repos.users.ban(42)
    request = await service.request_document(42, ids["pub_a"].id)
    assert request.status is DocumentRequestStatus.ONBOARDING_REQUIRED
    assert request.onboarding_outcome.step is OnboardingStep.BANNED


async def test_request_blocked_when_membership_unverifiable(service, repos, membership):
    ids = seed(repos)
    make_user(repos, 42, student=True)
    membership.result = MembershipResult(MembershipStatus.UNVERIFIABLE)
    request = await service.request_document(42, ids["pub_a"].id)
    assert request.status is DocumentRequestStatus.ONBOARDING_REQUIRED
    assert request.onboarding_outcome.step is OnboardingStep.MEMBERSHIP_UNVERIFIABLE


async def test_request_blocked_for_unregistered_user(service, repos):
    ids = seed(repos)
    request = await service.request_document(42, ids["pub_a"].id)
    assert request.status is DocumentRequestStatus.ONBOARDING_REQUIRED


async def test_request_denied_after_status_downgrade(service, repos):
    """A forged/stale student button must not grant restricted access after downgrade."""
    ids = seed(repos)
    make_user(repos, 42, student=True)
    repos.users.set_student_status(42, False)  # admin override / re-answer
    request = await service.request_document(42, ids["res_a"].id)
    assert request.status is DocumentRequestStatus.ACCESS_DENIED


async def test_record_download_increments_counter(service, repos):
    ids = seed(repos)
    user = make_user(repos, 42, student=True)
    await service.record_download(user.id, ids["pub_a"].id)
    assert repos.downloads.count_for_document(ids["pub_a"].id) == 1
    assert repos.documents.get_by_id(ids["pub_a"].id).download_count == 1
