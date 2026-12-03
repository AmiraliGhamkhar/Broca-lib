"""Admin document management: listing, edits, (de)activation, permanent deletion."""

from __future__ import annotations

import pytest

from broca_bot.services.admin_common import AdminAuthorizationError, AdminError
from broca_bot.services.admin_documents import AdminDocumentService, DocumentFilter
from broca_bot.services.storage import DocumentStorage

ADMIN = 6094930586  # a configured admin in the default Settings


@pytest.fixture
def storage(tmp_path):
    return DocumentStorage(tmp_path / "documents", tmp_path / "temporary")


@pytest.fixture
def service(repos, storage, settings):
    return AdminDocumentService(repos, storage, settings)


@pytest.fixture
def category(repos):
    return repos.categories.create("علوم پایه")


def make_doc(repos, storage, category, *, title="سند", access="public", active=True):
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


async def test_list_documents_pagination(service, repos, storage, category):
    for i in range(11):
        make_doc(repos, storage, category, title=f"سند {i}")
    page0 = await service.list_documents(ADMIN, 0)
    page1 = await service.list_documents(ADMIN, 1)
    assert page0.total == 11
    assert page0.total_pages == 2
    assert len(page0.documents) == 8
    assert len(page1.documents) == 3


async def test_list_includes_inactive(service, repos, storage, category):
    make_doc(repos, storage, category, active=False)
    result = await service.list_documents(ADMIN, 0)
    assert result.total == 1


async def test_get(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    assert (await service.get(ADMIN, document.id)).id == document.id
    assert await service.get(ADMIN, 999999) is None


async def test_edit_title_via_session(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.start_edit_title(ADMIN, document.id)
    updated = await service.submit_edit_text(ADMIN, "عنوان جدید")
    assert updated.title == "عنوان جدید"
    assert service.get_edit(ADMIN) is None
    assert any(a.action == "document_edit_title" for a in repos.admin_actions.list_recent())


async def test_edit_description_via_session(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.start_edit_description(ADMIN, document.id)
    updated = await service.submit_edit_text(ADMIN, "توضیح جدید")
    assert updated.description == "توضیح جدید"


async def test_edit_title_empty_rejected(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.start_edit_title(ADMIN, document.id)
    with pytest.raises(AdminError) as exc:
        await service.submit_edit_text(ADMIN, "   ")
    assert exc.value.code == "invalid_title"


async def test_submit_without_session(service):
    with pytest.raises(AdminError) as exc:
        await service.submit_edit_text(ADMIN, "x")
    assert exc.value.code == "no_edit_session"


async def test_start_edit_missing_document(service):
    with pytest.raises(AdminError) as exc:
        await service.start_edit_title(ADMIN, 999999)
    assert exc.value.code == "not_found"


async def test_change_category(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    other = repos.categories.create("دیگر")
    updated = await service.change_category(ADMIN, document.id, other.id)
    assert updated.category_id == other.id


async def test_change_category_invalid(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    with pytest.raises(AdminError) as exc:
        await service.change_category(ADMIN, document.id, 999999)
    assert exc.value.code == "invalid_category"


async def test_change_material_type(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    updated = await service.change_material_type(ADMIN, document.id, "book")
    assert updated.material_type == "book"
    with pytest.raises(AdminError):
        await service.change_material_type(ADMIN, document.id, "bogus")


async def test_change_access_level(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    updated = await service.change_access_level(ADMIN, document.id, "isfahan_students")
    assert updated.access_level == "isfahan_students"
    with pytest.raises(AdminError):
        await service.change_access_level(ADMIN, document.id, "bogus")


async def test_toggle_active(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    deactivated = await service.toggle_active(ADMIN, document.id)
    assert deactivated.is_active is False
    reactivated = await service.toggle_active(ADMIN, document.id)
    assert reactivated.is_active is True


async def test_delete_permanently_removes_row_and_file(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    path = storage.resolve(document.stored_file_path)
    assert path is not None
    assert await service.delete_permanently(ADMIN, document.id) is True
    assert repos.documents.get_by_id(document.id) is None
    assert not path.exists()
    assert any(a.action == "document_delete" for a in repos.admin_actions.list_recent())


async def test_delete_missing_document(service):
    with pytest.raises(AdminError) as exc:
        await service.delete_permanently(ADMIN, 999999)
    assert exc.value.code == "not_found"


async def test_category_label(service, repos, category):
    child = repos.categories.create("ترم اول", parent_id=category.id)
    assert await service.category_label(ADMIN, child.id) == "علوم پایه / ترم اول"


# --- Phase 6: authorization, filtering, review queue ------------------------


async def test_unauthorized_service_calls_rejected(repos, storage, settings):
    service = AdminDocumentService(repos, storage, settings)
    with pytest.raises(AdminAuthorizationError):
        await service.list_documents(999)
    with pytest.raises(AdminAuthorizationError):
        await service.get(999, 1)
    with pytest.raises(AdminAuthorizationError):
        await service.toggle_active(999, 1)


async def test_unbound_service_fails_closed(repos, storage):
    service = AdminDocumentService(repos, storage)  # no settings bound
    with pytest.raises(AdminError):
        await service.list_documents(ADMIN)


async def test_filter_and_search(service, repos, storage, category):
    make_doc(repos, storage, category, title="جزوه آناتومی")
    inactive = make_doc(repos, storage, category, title="جزوه بافت")
    repos.documents.set_active(inactive.id, False)

    active_page = await service.list_documents(ADMIN, 0, filter=DocumentFilter.ACTIVE)
    inactive_page = await service.list_documents(ADMIN, 0, filter=DocumentFilter.INACTIVE)
    assert [d.title for d in active_page.documents] == ["جزوه آناتومی"]
    assert [d.title for d in inactive_page.documents] == ["جزوه بافت"]

    found = await service.list_documents(ADMIN, 0, query="آناتومی")
    assert found.total == 1 and found.documents[0].title == "جزوه آناتومی"
    missing = await service.list_documents(ADMIN, 0, query="ریاضی")
    assert missing.total == 0


async def test_missing_file_filter(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    storage.resolve(document.stored_file_path).unlink()
    page = await service.list_documents(ADMIN, 0, filter=DocumentFilter.MISSING_FILE)
    assert page.total == 1
    detail = await service.detail(ADMIN, document.id)
    assert detail.has_file is False


async def test_review_queue_lists_deactivated(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.deactivate(ADMIN, document.id)
    queue = await service.review_queue(ADMIN)
    assert queue.total == 1
    restored = await service.restore(ADMIN, document.id)
    assert restored.is_active is True
    assert (await service.review_queue(ADMIN)).total == 0


async def test_audit_trail_written(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.change_access_level(ADMIN, document.id, "public")
    await service.deactivate(ADMIN, document.id)
    await service.restore(ADMIN, document.id)
    actions = [a.action for a in repos.admin_actions.list_recent()]
    assert "document_change_access" in actions
    assert "document_deactivate" in actions
    assert "document_activate" in actions


async def test_description_can_be_cleared(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.start_edit_description(ADMIN, document.id)
    updated = await service.submit_edit_text(ADMIN, "توضیح")
    assert updated.description == "توضیح"
    await service.start_edit_description(ADMIN, document.id)
    cleared = await service.submit_edit_text(ADMIN, "   ")
    assert cleared.description == ""
