"""Admin upload service: session state machine, validation, duplicates, persistence."""

from __future__ import annotations

from dataclasses import replace

import pytest

from broca_bot.services.admin_upload import AdminUploadService, UploadError, UploadStep
from broca_bot.services.file_validation import UploadPolicy, UploadValidationError
from broca_bot.services.storage import DocumentStorage

PDF = b"%PDF-1.4\ncontent\n"


@pytest.fixture
def storage(tmp_path):
    return DocumentStorage(tmp_path / "documents", tmp_path / "temporary")


@pytest.fixture
def service(repos, storage, settings):
    test_settings = replace(settings, admin_ids=frozenset({1}))
    return AdminUploadService(
        repos, storage, UploadPolicy(max_size_bytes=1024 * 1024), test_settings
    )


@pytest.fixture
def category(repos):
    return repos.categories.create("علوم پایه")


def stage(storage, content=PDF, ext="pdf"):
    path = storage.staging_path(ext)
    path.write_bytes(content)
    return path


async def drive(service, storage, category_id, **overrides):
    kwargs = {
        "content": PDF,
        "name": "a.pdf",
        "mime": "application/pdf",
        "title": "جزوه آناتومی",
        "desc": None,
        "mat": "lecture_notes",
        "acc": "public",
    }
    kwargs.update(overrides)
    await service.start(1)
    await service.select_category(1, category_id)
    await service.attach_file(1, stage(storage, kwargs["content"]), kwargs["name"], kwargs["mime"])
    await service.set_title(1, kwargs["title"])
    await service.set_description(1, kwargs["desc"])
    await service.select_material_type(1, kwargs["mat"])
    await service.select_access_level(1, kwargs["acc"])
    return await service.confirm(1)


async def test_start_creates_session(service):
    session = await service.start(1)
    assert session.step is UploadStep.SELECT_CATEGORY
    assert service.get(1) is session


async def test_category_options_show_full_paths(service, repos):
    root = repos.categories.create("علوم پایه")
    child = repos.categories.create("ترم اول", parent_id=root.id)
    options, page, total = await service.category_options(0, admin_id=1)
    labels = {opt.id: opt.label for opt in options}
    assert labels[child.id] == "علوم پایه / ترم اول"
    assert page == 0 and total == 1


async def test_select_category_invalid(service):
    await service.start(1)
    with pytest.raises(UploadError) as exc:
        await service.select_category(1, 999999)
    assert exc.value.code == "invalid_category"


async def test_select_category_inactive(service, repos, category):
    repos.categories.set_active(category.id, False)
    await service.start(1)
    with pytest.raises(UploadError):
        await service.select_category(1, category.id)


async def test_attach_file_sets_metadata(service, storage, category):
    await service.start(1)
    await service.select_category(1, category.id)
    staging = stage(storage)
    session = await service.attach_file(1, staging, "a.pdf", "application/pdf")
    assert session.step is UploadStep.SET_TITLE
    assert session.file_extension == "pdf"
    assert session.file_size == len(PDF)
    assert session.content_hash
    assert session.staging_path == staging


async def test_attach_invalid_content_cleans_staging(service, storage, category):
    await service.start(1)
    await service.select_category(1, category.id)
    staging = stage(storage, content=b"MZ exe bytes")
    with pytest.raises(UploadValidationError) as exc:
        await service.attach_file(1, staging, "a.pdf", "application/pdf")
    assert exc.value.code == "content_mismatch"
    assert not staging.exists()


async def test_attach_unsupported_extension(service, storage, category):
    await service.start(1)
    await service.select_category(1, category.id)
    staging = stage(storage, ext="exe")
    with pytest.raises(UploadValidationError) as exc:
        await service.attach_file(1, staging, "a.exe", "application/octet-stream")
    assert exc.value.code == "unsupported_format"
    assert not staging.exists()


async def test_duplicate_content_rejected(service, storage, category, repos):
    await drive(service, storage, category.id)  # stores PDF once
    await service.start(1)
    await service.select_category(1, category.id)
    staging = stage(storage, content=PDF)
    with pytest.raises(UploadError) as exc:
        await service.attach_file(1, staging, "again.pdf", "application/pdf")
    assert exc.value.code == "duplicate"
    assert not staging.exists()
    assert repos.documents.count() == 1


async def test_set_title_empty_rejected(service, storage, category):
    await service.start(1)
    await service.select_category(1, category.id)
    await service.attach_file(1, stage(storage), "a.pdf", "application/pdf")
    with pytest.raises(UploadError) as exc:
        await service.set_title(1, "   ")
    assert exc.value.code == "invalid_title"


async def test_invalid_material_and_access(service, storage, category):
    await service.start(1)
    await service.select_category(1, category.id)
    await service.attach_file(1, stage(storage), "a.pdf", "application/pdf")
    await service.set_title(1, "T")
    await service.set_description(1, None)
    with pytest.raises(UploadError):
        await service.select_material_type(1, "bogus")
    await service.select_material_type(1, "book")
    with pytest.raises(UploadError):
        await service.select_access_level(1, "bogus")


async def test_wrong_step_rejected(service):
    await service.start(1)  # SELECT_CATEGORY
    with pytest.raises(UploadError) as exc:
        await service.set_title(1, "T")
    assert exc.value.code == "wrong_step"


async def test_no_session_rejected(service):
    with pytest.raises(UploadError) as exc:
        await service.select_category(1, 1)
    assert exc.value.code == "no_session"


async def test_confirm_persists_document_and_file(service, storage, category, repos):
    document = await drive(service, storage, category.id, title="جزوه", acc="isfahan_students")
    assert document.title == "جزوه"
    assert document.access_level == "isfahan_students"
    assert document.material_type == "lecture_notes"
    assert document.uploader_admin_id == 1
    assert document.content_hash
    stored = storage.resolve(document.stored_file_path)
    assert stored is not None and stored.read_bytes() == PDF
    assert service.get(1) is None  # session cleared
    actions = repos.admin_actions.list_recent()
    assert any(a.action == "document_upload" and a.target_id == document.id for a in actions)


async def test_confirm_removes_staging(service, storage, category):
    await service.start(1)
    await service.select_category(1, category.id)
    staging = stage(storage)
    await service.attach_file(1, staging, "a.pdf", "application/pdf")
    await service.set_title(1, "T")
    await service.set_description(1, None)
    await service.select_material_type(1, "other")
    await service.select_access_level(1, "public")
    await service.confirm(1)
    assert not staging.exists()


async def test_cancel_cleans_staging(service, storage, category):
    await service.start(1)
    await service.select_category(1, category.id)
    staging = stage(storage)
    await service.attach_file(1, staging, "a.pdf", "application/pdf")
    await service.cancel(1)
    assert not staging.exists()
    assert service.get(1) is None


async def test_start_replaces_session_and_cleans_old_staging(service, storage, category):
    await service.start(1)
    await service.select_category(1, category.id)
    old_staging = stage(storage)
    await service.attach_file(1, old_staging, "a.pdf", "application/pdf")
    await service.start(1)  # restart abandons the old staged file
    assert not old_staging.exists()
    assert service.get(1).step is UploadStep.SELECT_CATEGORY


async def test_confirm_rolls_back_file_on_db_failure(
    service, storage, category, repos, monkeypatch
):
    await service.start(1)
    await service.select_category(1, category.id)
    staging = stage(storage)
    await service.attach_file(1, staging, "a.pdf", "application/pdf")
    await service.set_title(1, "T")
    await service.set_description(1, None)
    await service.select_material_type(1, "other")
    await service.select_access_level(1, "public")

    def boom(**kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(repos.documents, "create", boom)
    with pytest.raises(RuntimeError):
        await service.confirm(1)
    assert service.get(1) is None  # session cleared
    assert not staging.exists()  # staged file moved then removed
    assert list(storage.base_dir.glob("*.pdf")) == []  # no orphan committed file
    assert repos.documents.count() == 0


async def test_description_optional(service, storage, category):
    document = await drive(service, storage, category.id, desc="توضیح اختیاری")
    assert document.description == "توضیح اختیاری"
    document2 = await drive(service, storage, category.id, content=b"%PDF-1.4 other\n", desc=None)
    assert document2.description is None


# --- Phase 6: authorization inside the upload workflow ---------------------


async def test_bound_service_rejects_non_admin_steps(repos, storage, settings, category):
    from broca_bot.services.admin_common import AdminAuthorizationError

    service = AdminUploadService(
        repos, storage, UploadPolicy(max_size_bytes=1024 * 1024)
    ).bind_settings(settings)
    with pytest.raises(AdminAuthorizationError):
        await service.start(999)

    admin = 6094930586
    await service.start(admin)
    with pytest.raises(AdminAuthorizationError):
        await service.select_category(999, category.id)
    await service.select_category(admin, category.id)
    await service.attach_file(admin, stage(storage), "a.pdf", "application/pdf")
    with pytest.raises(AdminAuthorizationError):
        await service.set_title(999, "x")
    with pytest.raises(AdminAuthorizationError):
        await service.category_options(0, admin_id=999)
    await service.cancel(admin)
    assert repos.documents.count() == 0
