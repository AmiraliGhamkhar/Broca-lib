"""Phase 5 admin handler tests: upload workflow, management, and authorization."""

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
    make_file_message,
    require_button_data,
)

ADMIN = 6094930586  # explicitly configured by the test fixture


@pytest.fixture
def client(repos, settings):
    fake = FakeClient()
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    register_handlers(
        fake, settings, repos, onboarding_service=OnboardingService(repos.users, membership)
    )
    return fake


async def click(client, data: bytes, sender: int = ADMIN):
    event = FakeCallbackEvent(sender_id=sender, data=data)
    await find_callback_handler(client, data)(event)
    return event


async def send(client, text: str = "", message=None, sender: int = ADMIN):
    event = FakeEvent(sender_id=sender, text=text, message=message)
    await find_admin_router(client)(event)
    return event


def seed_doc(repos, settings, category, *, title="سند", access="public"):
    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    staging = storage.staging_path("pdf")
    staging.write_bytes(b"%PDF-1.4 content")
    relative = storage.commit(staging, "pdf")
    return repos.documents.create(
        title=title,
        file_name="a.pdf",
        stored_file_path=relative,
        category_id=category.id,
        access_level=access,
    )


def all_data(buttons):
    return {require_button_data(b) for row in buttons for b in row}


async def start_upload(client, category_id):
    await click(client, b"broca:adm:documents")
    await click(client, b"broca:adm:add")
    await click(client, f"broca:adm:upcat:{category_id}".encode())


# --- authorization -----------------------------------------------------------


async def test_non_admin_callback_rejected(client):
    event = await click(client, b"broca:adm:documents", sender=999)
    assert event.edits == []
    assert any(texts.ADMIN_ONLY in args for args, _kw in event.answers)


async def test_non_admin_message_ignored(client):
    event = await send(client, text="hello", sender=999)
    assert event.replies == []


# --- full upload workflow ----------------------------------------------------


async def test_full_upload_flow(client, repos, settings):
    category = repos.categories.create("علوم پایه")
    await start_upload(client, category.id)

    event = await send(client, message=make_file_message("a.pdf", "application/pdf", 100))
    assert texts.UPLOAD_ENTER_TITLE in event.replies[0][0]
    assert len(client.downloads) == 1

    event = await send(client, text="جزوه آناتومی")
    assert texts.UPLOAD_ENTER_DESCRIPTION in event.replies[0][0]

    await click(client, b"broca:adm:upskip")
    await click(client, b"broca:adm:upmat:lecture_notes")
    await click(client, b"broca:adm:upacc:public")
    event = await click(client, b"broca:adm:upok")

    assert texts.UPLOAD_SUCCESS.format(title="جزوه آناتومی") in event.edits[0][0]
    documents = repos.documents.list_all(active_only=False)
    assert len(documents) == 1
    document = documents[0]
    assert document.access_level == "public"
    assert document.material_type == "lecture_notes"
    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    assert storage.resolve(document.stored_file_path) is not None


async def test_upload_with_description_and_restricted(client, repos):
    category = repos.categories.create("c")
    await start_upload(client, category.id)
    await send(client, message=make_file_message("a.pdf", "application/pdf", 100))
    await send(client, text="عنوان")
    await send(client, text="توضیح کامل")
    await click(client, b"broca:adm:upmat:book")
    await click(client, b"broca:adm:upacc:isfahan_students")
    await click(client, b"broca:adm:upok")
    document = repos.documents.list_all(active_only=False)[0]
    assert document.description == "توضیح کامل"
    assert document.access_level == "isfahan_students"
    assert document.material_type == "book"


# --- upload validation -------------------------------------------------------


async def test_upload_unsupported_extension_rejected_before_download(client, repos):
    category = repos.categories.create("c")
    await start_upload(client, category.id)
    event = await send(client, message=make_file_message("a.exe", "application/octet-stream", 100))
    assert "فرمت فایل پشتیبانی" in event.replies[0][0]
    assert client.downloads == []


async def test_upload_too_large_rejected_before_download(client, repos, settings):
    category = repos.categories.create("c")
    await start_upload(client, category.id)
    big = settings.max_upload_size_bytes + 1
    event = await send(client, message=make_file_message("a.pdf", "application/pdf", big))
    assert "حجم فایل بیش از حد" in event.replies[0][0]
    assert client.downloads == []


async def test_upload_invalid_content_rejected(client, repos):
    category = repos.categories.create("c")
    await start_upload(client, category.id)
    client.download_content = b"MZ fake executable"
    event = await send(client, message=make_file_message("a.pdf", "application/pdf", 100))
    assert "محتوای فایل" in event.replies[0][0]
    assert repos.documents.count() == 0


async def test_upload_no_categories(client, repos):
    event = await click(client, b"broca:adm:add")
    assert texts.UPLOAD_NO_CATEGORIES in event.edits[0][0]


async def test_cancel_upload(client, repos):
    category = repos.categories.create("c")
    await start_upload(client, category.id)
    event = await click(client, b"broca:adm:cancel")
    assert texts.DOCUMENT_MENU in event.edits[0][0]


# --- document management -----------------------------------------------------


async def test_forged_document_id(client):
    event = await click(client, b"broca:adm:doc:999999")
    assert "فایل یافت نشد" in event.edits[0][0]


async def test_list_pagination(client, repos, settings):
    category = repos.categories.create("c")
    for i in range(11):
        seed_doc(repos, settings, category, title=f"سند {i}")
    event = await click(client, b"broca:adm:list:all:0")
    text, buttons = event.edits[0]
    assert "1/2" in text
    assert b"broca:adm:list:all:1" in all_data(buttons)


async def test_edit_title_flow(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category)
    event = await click(client, f"broca:adm:etitle:{document.id}".encode())
    assert texts.ADMIN_DOC_EDIT_PROMPT["title"] in event.edits[0][0]
    event = await send(client, text="عنوان جدید")
    assert "عنوان جدید" in event.replies[0][0]  # detail screen re-rendered
    assert repos.documents.get_by_id(document.id).title == "عنوان جدید"


async def test_change_access_flow(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category, access="public")
    await click(client, f"broca:adm:edacc:{document.id}:isfahan_students".encode())
    assert repos.documents.get_by_id(document.id).access_level == "isfahan_students"


async def test_change_category_flow(client, repos, settings):
    category = repos.categories.create("c")
    other = repos.categories.create("other")
    document = seed_doc(repos, settings, category)
    await click(client, f"broca:adm:edcat:{document.id}:{other.id}".encode())
    assert repos.documents.get_by_id(document.id).category_id == other.id


async def test_toggle_active_flow(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category)
    event = await click(client, f"broca:adm:toggle:{document.id}".encode())
    assert texts.ADMIN_DOC_DEACTIVATED.format(title=document.title) in event.edits[0][0]
    assert repos.documents.get_by_id(document.id).is_active is False


async def test_restore_flow(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category)
    await click(client, f"broca:adm:toggle:{document.id}".encode())
    event = await click(client, f"broca:adm:restore:{document.id}".encode())
    assert texts.ADMIN_DOC_RESTORED.format(title=document.title) in event.edits[0][0]
    assert repos.documents.get_by_id(document.id).is_active is True


async def test_delete_flow(client, repos, settings):
    category = repos.categories.create("c")
    document = seed_doc(repos, settings, category)
    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    path = storage.resolve(document.stored_file_path)

    event = await click(client, f"broca:adm:del:{document.id}".encode())
    assert texts.ADMIN_DOC_DELETE_CONFIRM.format(title=document.title) in event.edits[0][0]
    assert repos.documents.get_by_id(document.id) is not None  # not deleted yet

    event = await click(client, f"broca:adm:delok:{document.id}".encode())
    assert texts.ADMIN_DOC_DELETED.format(title=document.title) in event.edits[0][0]
    assert repos.documents.get_by_id(document.id) is None
    assert path is not None and not path.exists()
