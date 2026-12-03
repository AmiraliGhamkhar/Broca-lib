"""Downloads repository tests: atomic tracking and statistics."""

from __future__ import annotations

import pytest

from broca_bot.repositories.errors import IntegrityViolationError


@pytest.fixture
def user(repos):
    return repos.users.create(111)


@pytest.fixture
def document(repos):
    category = repos.categories.create("دسته")
    return repos.documents.create(
        title="سند", file_name="f.pdf", stored_file_path="f.pdf", category_id=category.id
    )


def test_record_download_increments_counter(repos, user, document):
    repos.downloads.record_download(user.id, document.id)
    repos.downloads.record_download(user.id, document.id)
    assert repos.documents.get_by_id(document.id).download_count == 2
    assert repos.downloads.count_for_document(document.id) == 2
    assert repos.downloads.count_for_user(user.id) == 2


def test_download_returns_row(repos, user, document):
    download = repos.downloads.record_download(user.id, document.id)
    assert download.user_id == user.id
    assert download.document_id == document.id
    assert download.downloaded_at


def test_download_invalid_document_rejected(repos, user):
    with pytest.raises(IntegrityViolationError):
        repos.downloads.record_download(user.id, 9999)


def test_download_invalid_user_rejected(repos, document):
    with pytest.raises(IntegrityViolationError):
        repos.downloads.record_download(9999, document.id)


def test_list_by_user_and_document(repos, user, document):
    repos.downloads.record_download(user.id, document.id)
    assert len(repos.downloads.list_by_user(user.id)) == 1
    assert len(repos.downloads.list_by_document(document.id)) == 1


def test_top_documents_ordered_by_downloads(repos, user):
    category = repos.categories.create("دسته")
    first = repos.documents.create(
        title="a", file_name="a", stored_file_path="a", category_id=category.id
    )
    second = repos.documents.create(
        title="b", file_name="b", stored_file_path="b", category_id=category.id
    )
    repos.downloads.record_download(user.id, second.id)
    repos.downloads.record_download(user.id, second.id)
    repos.downloads.record_download(user.id, first.id)
    top = repos.downloads.top_documents(limit=2)
    assert top[0].id == second.id
    assert top[0].download_count == 2
