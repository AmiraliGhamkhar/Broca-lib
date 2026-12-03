"""Upload validation, concurrent confirmation and admin workflow regressions."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from broca_bot import texts
from broca_bot.handlers import register_handlers
from broca_bot.repositories.models import Document
from broca_bot.services.admin_categories import AdminCategoryService
from broca_bot.services.admin_upload import AdminUploadService, UploadError, UploadStep
from broca_bot.services.file_validation import (
    UploadPolicy,
    UploadValidationError,
    safe_display_name,
    validate_content,
)
from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import OnboardingService
from broca_bot.services.storage import DocumentStorage, StorageError
from tests.doubles import (
    FakeCallbackEvent,
    FakeClient,
    FakeEvent,
    FakeMembership,
    find_admin_router,
    find_callback_handler,
    find_message_handler,
    make_file_message,
    require_button_data,
)

ADMIN = 6094930586
OTHER_ADMIN = 163670493
PDF = b"%PDF-1.4\nunique upload bytes\n"


@pytest.fixture
def upload(repos, settings, tmp_path):
    storage = DocumentStorage(tmp_path / "documents", tmp_path / "temporary")
    service = AdminUploadService(repos, storage, UploadPolicy(1024 * 1024), settings)
    return service, storage


async def prepare(service, storage, category_id, admin=ADMIN):
    await service.start(admin)
    await service.select_category(admin, category_id)
    path = storage.staging_path("pdf")
    path.write_bytes(PDF)
    await service.attach_file(admin, path, "file.pdf", "application/pdf")
    await service.set_title(admin, "title")
    await service.set_description(admin, None)
    await service.select_material_type(admin, "book")
    await service.select_access_level(admin, "public")
    return path


def test_storage_rejects_null_absolute_symlink_and_bad_extensions(tmp_path):
    base = tmp_path / "docs"
    base.mkdir()
    safe = base / "safe.pdf"
    safe.write_bytes(PDF)
    external = tmp_path / "outside.pdf"
    external.write_bytes(PDF)
    (base / "link.pdf").symlink_to(external)
    storage = DocumentStorage(base, tmp_path / "temp")
    assert storage.resolve("safe.pdf") == safe.resolve()
    assert storage.resolve(str(safe)) is None  # absolute paths never come from the DB
    assert storage.resolve("safe.pdf\x00extra") is None
    assert storage.resolve("link.pdf") is None
    assert storage.resolve("../outside.pdf") is None
    for extension in ("", "../pdf", "pdf/../../x", "a.b", "\x00pdf", "پی‌دی‌اف"):
        with pytest.raises(StorageError, match="invalid_extension"):
            storage.new_name(extension)


@pytest.mark.parametrize(
    ("extension", "content"),
    [("pdf", b"MZxx%PDF-1.4"), ("pdf", b"\x7fELF%PDF-1.4"), ("docx", b"PKinvalid")],
)
def test_magic_sniffing_rejects_executables_and_false_zip_headers(tmp_path, extension, content):
    path = tmp_path / f"file.{extension}"
    path.write_bytes(content)
    with pytest.raises(UploadValidationError, match="content_mismatch"):
        validate_content(path, extension, UploadPolicy(1024))


def test_missing_staging_file_and_long_display_extension_are_safe(tmp_path):
    with pytest.raises(UploadValidationError, match="download_failed"):
        validate_content(tmp_path / "missing.pdf", "pdf", UploadPolicy(1024))
    assert len(safe_display_name("x." + "e" * 300)) <= 200


async def test_upload_title_and_description_limits_preserve_state(upload, repos):
    service, storage = upload
    category = repos.categories.create("c")
    await service.start(ADMIN)
    await service.select_category(ADMIN, category.id)
    path = storage.staging_path("pdf")
    path.write_bytes(PDF)
    await service.attach_file(ADMIN, path, "file.pdf", "application/pdf")
    with pytest.raises(UploadError, match="title_too_long"):
        await service.set_title(ADMIN, "x" * 201)
    assert service.get(ADMIN).step is UploadStep.SET_TITLE
    await service.set_title(ADMIN, "valid")
    with pytest.raises(UploadError, match="description_too_long"):
        await service.set_description(ADMIN, "x" * 1001)
    assert service.get(ADMIN).step is UploadStep.SET_DESCRIPTION
    await service.set_description(ADMIN, "valid description")


async def test_confirmation_revalidates_category(upload, repos):
    service, storage = upload
    category = repos.categories.create("c")
    staging = await prepare(service, storage, category.id)
    repos.categories.set_active(category.id, False)
    with pytest.raises(UploadError, match="invalid_category"):
        await service.confirm(ADMIN)
    assert staging.exists()
    assert repos.documents.count(active_only=False) == 0


async def test_confirmation_revalidates_duplicate_hash(upload, repos):
    service, storage = upload
    category = repos.categories.create("c")
    staging = await prepare(service, storage, category.id)
    session = service.get(ADMIN)
    repos.documents.create(
        title="other",
        file_name="other.pdf",
        stored_file_path="other.pdf",
        category_id=category.id,
        content_hash=session.content_hash,
    )
    with pytest.raises(UploadError, match="duplicate"):
        await service.confirm(ADMIN)
    assert staging.exists()
    assert repos.documents.count(active_only=False) == 1


async def test_simultaneous_confirmations_cannot_insert_duplicate_content(upload, repos):
    service, storage = upload
    category = repos.categories.create("c")
    await prepare(service, storage, category.id, ADMIN)
    await prepare(service, storage, category.id, OTHER_ADMIN)
    results = await asyncio.gather(
        service.confirm(ADMIN), service.confirm(OTHER_ADMIN), return_exceptions=True
    )
    assert sum(isinstance(result, Document) for result in results) == 1
    errors = [result for result in results if isinstance(result, UploadError)]
    assert len(errors) == 1 and errors[0].code == "duplicate"
    assert repos.documents.count(active_only=False) == 1
    assert len(list(storage.base_dir.iterdir())) == 1
    await service.cancel(ADMIN)
    await service.cancel(OTHER_ADMIN)


async def test_category_overview_reports_real_children_and_direct_documents(repos, settings):
    parent = repos.categories.create("parent")
    repos.categories.create("child1", parent_id=parent.id)
    repos.categories.create("child2", parent_id=parent.id)
    repos.documents.create(
        title="only doc", file_name="a", stored_file_path="a", category_id=parent.id
    )
    service = AdminCategoryService(repos, settings)
    overview = await service.overview(ADMIN)
    row = next(node for node in overview.nodes if node.category.id == parent.id)
    assert row.doc_total == 1 and row.children_total == 2


@pytest.fixture
def client(repos, settings):
    fake = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    register_handlers(
        fake,
        settings,
        repos,
        onboarding_service=OnboardingService(repos.users, membership, settings),
    )
    return fake


async def click(client, data: bytes) -> FakeCallbackEvent:
    event = FakeCallbackEvent(sender_id=ADMIN, data=data)
    await find_callback_handler(client, data)(event)
    return event


async def send(client, text: str = "", message=None) -> FakeEvent:
    event = FakeEvent(sender_id=ADMIN, text=text, message=message)
    await find_admin_router(client)(event)
    return event


def screen(event) -> str:
    output = event.edits or event.replies
    assert output
    return output[-1][0]


def presenter(client):
    return find_admin_router(client).__closure__[0].cell_contents


async def begin_upload(client, repos):
    category = repos.categories.create("upload")
    await click(client, b"broca:adm:add")
    await click(client, f"broca:adm:upcat:{category.id}".encode())
    return category


async def test_document_search_pagination_and_detail_preserve_the_query(client, repos):
    category = repos.categories.create("search category")
    matches = [
        repos.documents.create(
            title=f"match {i}",
            file_name=f"match{i}.pdf",
            stored_file_path=f"match{i}.pdf",
            category_id=category.id,
        )
        for i in range(10)
    ]
    others = [
        repos.documents.create(
            title=f"unrelated {i}",
            file_name=f"other{i}.pdf",
            stored_file_path=f"other{i}.pdf",
            category_id=category.id,
        )
        for i in range(6)
    ]

    def button_data(event):
        output = event.edits or event.replies
        return {require_button_data(b) for row in output[-1][1] for b in row}

    await click(client, b"broca:adm:dsearch")
    first = await send(client, "match")
    assert texts.DOCUMENT_SEARCH_HEADER.format(query="match", total=10) in screen(first)
    assert b"broca:adm:dsearchp:1" in button_data(first)
    assert b"broca:adm:list:all:1" not in button_data(first)

    second = await click(client, b"broca:adm:dsearchp:1")
    second_buttons = button_data(second)
    assert texts.DOCUMENT_SEARCH_HEADER.format(query="match", total=10) in screen(second)
    assert {f"broca:adm:doc:{doc.id}:search".encode() for doc in matches[:2]} <= second_buttons
    assert not {f"broca:adm:doc:{doc.id}:search".encode() for doc in others} & second_buttons
    detail = await click(client, f"broca:adm:doc:{matches[0].id}:search".encode())
    assert b"broca:adm:dsearchp:1" in button_data(detail)
    returned = await click(client, b"broca:adm:dsearchp:1")
    assert button_data(returned) == second_buttons

    # The search prompt remains available for another query until navigation.
    assert texts.DOCUMENT_SEARCH_HEADER.format(query="unrelated", total=6) in screen(
        await send(client, "unrelated")
    )
    await click(client, b"broca:adm:documents")
    assert texts.ADMIN_PENDING_EXPIRED in screen(await click(client, b"broca:adm:dsearchp:1"))


async def test_upload_text_prompt_and_validation_errors_recover(client, repos):
    await begin_upload(client, repos)
    reprompt = await send(client, "not a file")
    assert "ارسال" in screen(reprompt)
    file_event = await send(client, message=make_file_message("a.pdf", "application/pdf", 50))
    assert texts.UPLOAD_ENTER_TITLE in screen(file_event)
    invalid_title = await send(client, "x" * 201)
    assert texts.UPLOAD_ERROR_MESSAGES["title_too_long"] in screen(invalid_title)
    assert texts.UPLOAD_ENTER_DESCRIPTION in screen(await send(client, "valid title"))
    invalid_description = await send(client, "x" * 1001)
    assert texts.UPLOAD_ERROR_MESSAGES["description_too_long"] in screen(invalid_description)
    assert texts.UPLOAD_SELECT_MATERIAL in screen(await send(client, "valid description"))
    await click(client, b"broca:adm:upmat:book")
    await click(client, b"broca:adm:upacc:public")
    assert texts.UPLOAD_SUCCESS.split("{")[0] in screen(await click(client, b"broca:adm:upok"))
    assert repos.documents.count(active_only=False) == 1


async def test_upload_rejects_missing_file_metadata(client, repos):
    await begin_upload(client, repos)
    event = await send(client, message=SimpleNamespace(document=object(), file=None))
    assert texts.UPLOAD_ERROR_MESSAGES["download_failed"] in screen(event)
    assert not client.downloads


async def test_upload_rejects_missing_downloaded_staging_file(client, repos, monkeypatch):
    await begin_upload(client, repos)

    async def no_download(message, file=None):
        return None

    monkeypatch.setattr(client, "download_media", no_download)
    event = await send(client, message=make_file_message("a.pdf", "application/pdf", 50))
    assert texts.UPLOAD_ERROR_MESSAGES["download_failed"] in screen(event)
    assert presenter(client).services.upload.get(ADMIN).step is UploadStep.AWAIT_FILE


@pytest.mark.parametrize(
    "destination", ["panel", "categories", "documents", "users", "exit", "bogus"]
)
async def test_leaving_upload_clears_prompt_session_and_staged_file(client, repos, destination):
    await begin_upload(client, repos)
    await send(client, message=make_file_message("a.pdf", "application/pdf", 50))
    admin = presenter(client)
    session = admin.services.upload.get(ADMIN)
    assert session is not None and session.staging_path is not None
    path = session.staging_path
    assert path.is_file()
    await click(client, f"broca:adm:{destination}".encode())
    assert admin.services.upload.get(ADMIN) is None
    assert admin.prompts.current(ADMIN) is None
    assert not path.exists()


async def test_cancel_command_clears_document_edit_session(client, repos):
    category = repos.categories.create("c")
    document = repos.documents.create(
        title="d", file_name="a.pdf", stored_file_path="a.pdf", category_id=category.id
    )
    await click(client, f"broca:adm:etitle:{document.id}".encode())
    admin = presenter(client)
    assert admin.services.documents.get_edit(ADMIN) is not None
    await find_message_handler(client, "/cancel")(FakeEvent(sender_id=ADMIN, text="/cancel"))
    assert admin.services.documents.get_edit(ADMIN) is None
    assert admin.prompts.current(ADMIN) is None


async def test_large_admin_category_list_is_paginated(client, repos):
    for index in range(21):
        repos.categories.create(f"category-{index:02}")
    first = await click(client, b"broca:adm:catlist")
    buttons = (first.edits or first.replies)[0][1]
    data = {require_button_data(button) for row in buttons for button in row}
    assert b"broca:adm:catlist:1" in data
    assert len(buttons) <= 23
    second = await click(client, b"broca:adm:catlist:1")
    second_buttons = (second.edits or second.replies)[0][1]
    assert b"broca:adm:catlist:0" in {
        require_button_data(button) for row in second_buttons for button in row
    }


async def test_completed_destructive_prompt_is_consumed(client, repos):
    await click(client, b"broca:adm:catnew:root")
    await send(client, "first category")
    assert presenter(client).prompts.current(ADMIN) is None
    await send(client, "unrelated later message")
    assert [category.name for category in repos.categories.list_all()] == ["first category"]


@pytest.mark.parametrize("navigation", ["stats", "audit", "catlist"])
async def test_other_admin_screens_cancel_pending_upload(client, repos, navigation):
    await begin_upload(client, repos)
    await send(client, message=make_file_message("a.pdf", "application/pdf", 50))
    admin = presenter(client)
    session = admin.services.upload.get(ADMIN)
    assert session is not None and session.staging_path is not None
    path = session.staging_path
    await click(client, f"broca:adm:{navigation}".encode())
    assert admin.services.upload.get(ADMIN) is None
    assert admin.prompts.current(ADMIN) is None
    assert not path.exists()


@pytest.mark.parametrize("navigation", [texts.LIBRARY_BUTTON, "/library", "/start"])
async def test_message_navigation_does_not_answer_an_admin_prompt(client, repos, navigation):
    await click(client, b"broca:adm:catnew:root")
    event = FakeEvent(sender_id=ADMIN, text=navigation)
    # Telethon calls both the matching feature handler and the admin catch-all.
    await find_message_handler(client, navigation)(event)
    await find_admin_router(client)(event)
    assert presenter(client).prompts.current(ADMIN) is None
    await send(client, "unrelated later message")
    assert repos.categories.list_all() == []


async def test_library_callback_navigation_cancels_pending_upload(client, repos):
    from telethon import events

    await begin_upload(client, repos)
    await send(client, message=make_file_message("a.pdf", "application/pdf", 50))
    admin = presenter(client)
    session = admin.services.upload.get(ADMIN)
    assert session is not None and session.staging_path is not None
    path = session.staging_path
    event = FakeCallbackEvent(sender_id=ADMIN, data=texts.LIBRARY_CALLBACK_DATA)
    matches = [
        callback
        for callback, builder in client.handlers
        if isinstance(builder, events.CallbackQuery) and builder.match and builder.match(event.data)
    ]
    assert len(matches) == 2  # Telethon invokes both, rather than stopping after the first
    for callback in matches:
        await callback(event)
    assert admin.services.upload.get(ADMIN) is None
    assert admin.prompts.current(ADMIN) is None
    assert not path.exists()


@pytest.mark.parametrize("bad_order", ["²", "9" * 5000, "-1"])
async def test_bad_category_order_reprompts_without_integer_conversion_error(
    client, repos, bad_order
):
    category = repos.categories.create("category")
    await click(client, f"broca:adm:catord:{category.id}".encode())
    assert "ترتیب باید" in screen(await send(client, bad_order))
    await send(client, "7")
    updated = repos.categories.get_by_id(category.id)
    assert updated is not None and updated.sort_order == 7
    assert presenter(client).prompts.current(ADMIN) is None


async def test_cancel_during_hashing_discards_late_upload(upload, repos, monkeypatch):
    import threading

    service, storage = upload
    category = repos.categories.create("c")
    await service.start(ADMIN)
    await service.select_category(ADMIN, category.id)
    path = storage.staging_path("pdf")
    path.write_bytes(PDF)
    original = service._process_file
    started, resume = threading.Event(), threading.Event()

    def delayed_process(*args):
        started.set()
        assert resume.wait(5)
        return original(*args)

    monkeypatch.setattr(service, "_process_file", delayed_process)
    task = asyncio.create_task(service.attach_file(ADMIN, path, "file.pdf", "application/pdf"))
    assert await asyncio.to_thread(started.wait, 5)
    await service.cancel(ADMIN)
    resume.set()
    with pytest.raises(UploadError, match="no_session"):
        await task
    assert not path.exists()
    assert service.get(ADMIN) is None


async def test_upload_cancelled_during_commit_does_not_publish_or_erase_new_session(
    upload, repos, monkeypatch
):
    import threading

    service, storage = upload
    category = repos.categories.create("c")
    staging = await prepare(service, storage, category.id)
    moved, resume = threading.Event(), threading.Event()
    original = storage.commit

    def delayed_commit(*args):
        result = original(*args)
        moved.set()
        assert resume.wait(5)
        return result

    monkeypatch.setattr(storage, "commit", delayed_commit)
    task = asyncio.create_task(service.confirm(ADMIN))
    assert await asyncio.to_thread(moved.wait, 5)
    replacement = await service.start(ADMIN)
    resume.set()
    with pytest.raises(UploadError, match="no_session"):
        await task
    assert service.get(ADMIN) is replacement
    assert not staging.exists() and not list(storage.base_dir.iterdir())
    assert repos.documents.count(active_only=False) == 0


@pytest.mark.parametrize("fail_insert", [False, True])
async def test_finishing_older_upload_does_not_remove_new_session(
    upload, repos, monkeypatch, fail_insert
):
    import threading

    from broca_bot.repositories.errors import DuplicateDocumentError

    service, storage = upload
    category = repos.categories.create("c")
    await prepare(service, storage, category.id)
    started, resume = threading.Event(), threading.Event()
    original = repos.documents.create

    def delayed_insert(**kwargs):
        started.set()
        assert resume.wait(5)
        if fail_insert:
            raise DuplicateDocumentError("simulated concurrent duplicate")
        return original(**kwargs)

    monkeypatch.setattr(repos.documents, "create", delayed_insert)
    task = asyncio.create_task(service.confirm(ADMIN))
    assert await asyncio.to_thread(started.wait, 5)
    replacement = await service.start(ADMIN)
    resume.set()
    if fail_insert:
        with pytest.raises(UploadError, match="duplicate"):
            await task
        assert repos.documents.count(active_only=False) == 0
        assert not list(storage.base_dir.iterdir())
    else:
        await task
        assert repos.documents.count(active_only=False) == 1
    assert service.get(ADMIN) is replacement


async def test_late_file_after_session_cancel_is_removed(upload):
    service, storage = upload
    path = storage.staging_path("pdf")
    path.write_bytes(PDF)
    with pytest.raises(UploadError, match="no_session"):
        await service.attach_file(ADMIN, path, "file.pdf", "application/pdf")
    assert not path.exists()


async def test_cancelled_download_cleans_the_partial_staging_file(client, repos, monkeypatch):
    await begin_upload(client, repos)
    started = asyncio.Event()
    captured = []

    async def delayed_download(message, file=None):
        captured.append(file)
        file.write_bytes(b"partial")
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(client, "download_media", delayed_download)
    task = asyncio.create_task(
        send(client, message=make_file_message("a.pdf", "application/pdf", 50))
    )
    await asyncio.wait_for(started.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert captured and not captured[0].exists()


async def test_concurrent_category_creates_preserve_casefolded_sibling_uniqueness(repos, settings):
    from broca_bot.repositories.models import Category
    from broca_bot.services.admin_common import AdminError

    service = AdminCategoryService(repos, settings)
    outcomes = await asyncio.gather(
        service.create(ADMIN, name="Straße"),
        service.create(OTHER_ADMIN, name="STRASSE"),
        return_exceptions=True,
    )
    assert sum(isinstance(outcome, Category) for outcome in outcomes) == 1
    errors = [outcome for outcome in outcomes if isinstance(outcome, AdminError)]
    assert len(errors) == 1 and errors[0].code == "cat_duplicate_name"
    assert len(repos.categories.list_all()) == 1


async def test_category_move_to_root_and_reactivation_reject_duplicate_siblings(repos, settings):
    from broca_bot.services.admin_common import AdminError

    service = AdminCategoryService(repos, settings)
    root = repos.categories.create("Shared")
    parent = repos.categories.create("parent")
    child = repos.categories.create("shared", parent_id=parent.id)
    with pytest.raises(AdminError, match="cat_duplicate_name"):
        await service.set_parent(ADMIN, child.id, None)
    assert repos.categories.get_by_id(child.id).parent_id == parent.id

    repos.categories.set_active(root.id, False)
    replacement = repos.categories.create("SHARED")
    with pytest.raises(AdminError, match="cat_duplicate_name"):
        await service.activate(ADMIN, root.id)
    assert not repos.categories.get_by_id(root.id).is_active
    assert repos.categories.get_by_id(replacement.id).is_active
