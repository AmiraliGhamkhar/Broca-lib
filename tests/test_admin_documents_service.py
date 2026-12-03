"""Admin document management: listing, edits, (de)activation, permanent deletion."""

from __future__ import annotations

import pytest

from broca_bot.services.admin_documents import AdminDocumentService, DocumentError
from broca_bot.services.storage import DocumentStorage


@pytest.fixture
def storage(tmp_path):
    return DocumentStorage(tmp_path / "documents", tmp_path / "temporary")


@pytest.fixture
def service(repos, storage):
    return AdminDocumentService(repos, storage)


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
    page0 = await service.list_documents(0)
    page1 = await service.list_documents(1)
    assert page0.total == 11
    assert page0.total_pages == 2
    assert len(page0.documents) == 8
    assert len(page1.documents) == 3


async def test_list_includes_inactive(service, repos, storage, category):
    make_doc(repos, storage, category, active=False)
    result = await service.list_documents(0)
    assert result.total == 1


async def test_get(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    assert (await service.get(document.id)).id == document.id
    assert await service.get(999999) is None


async def test_edit_title_via_session(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.start_edit_title(1, document.id)
    updated = await service.submit_edit_text(1, "عنوان جدید")
    assert updated.title == "عنوان جدید"
    assert service.get_edit(1) is None
    assert any(a.action == "document_edit_title" for a in repos.admin_actions.list_recent())


async def test_edit_description_via_session(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.start_edit_description(1, document.id)
    updated = await service.submit_edit_text(1, "توضیح جدید")
    assert updated.description == "توضیح جدید"


async def test_edit_title_empty_rejected(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    await service.start_edit_title(1, document.id)
    with pytest.raises(DocumentError) as exc:
        await service.submit_edit_text(1, "   ")
    assert exc.value.code == "invalid_title"


async def test_submit_without_session(service):
    with pytest.raises(DocumentError) as exc:
        await service.submit_edit_text(1, "x")
    assert exc.value.code == "no_edit_session"


async def test_start_edit_missing_document(service):
    with pytest.raises(DocumentError) as exc:
        await service.start_edit_title(1, 999999)
    assert exc.value.code == "not_found"


async def test_change_category(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    other = repos.categories.create("دیگر")
    updated = await service.change_category(1, document.id, other.id)
    assert updated.category_id == other.id


async def test_change_category_invalid(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    with pytest.raises(DocumentError) as exc:
        await service.change_category(1, document.id, 999999)
    assert exc.value.code == "invalid_category"


async def test_change_material_type(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    updated = await service.change_material_type(1, document.id, "book")
    assert updated.material_type == "book"
    with pytest.raises(DocumentError):
        await service.change_material_type(1, document.id, "bogus")


async def test_change_access_level(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    updated = await service.change_access_level(1, document.id, "isfahan_students")
    assert updated.access_level == "isfahan_students"
    with pytest.raises(DocumentError):
        await service.change_access_level(1, document.id, "bogus")


async def test_toggle_active(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    deactivated = await service.toggle_active(1, document.id)
    assert deactivated.is_active is False
    reactivated = await service.toggle_active(1, document.id)
    assert reactivated.is_active is True


async def test_delete_permanently_removes_row_and_file(service, repos, storage, category):
    document = make_doc(repos, storage, category)
    path = storage.resolve(document.stored_file_path)
    assert path is not None
    assert await service.delete_permanently(1, document.id) is True
    assert repos.documents.get_by_id(document.id) is None
    assert not path.exists()
    assert any(a.action == "document_delete" for a in repos.admin_actions.list_recent())


async def test_delete_missing_document(service):
    with pytest.raises(DocumentError) as exc:
        await service.delete_permanently(1, 999999)
    assert exc.value.code == "not_found"


async def test_category_label(service, repos, category):
    child = repos.categories.create("ترم اول", parent_id=category.id)
    assert await service.category_label(child.id) == "علوم پایه / ترم اول"
