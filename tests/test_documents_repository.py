"""Documents repository tests: insertion, validation, access-level filtering."""

from __future__ import annotations

import pytest

from broca_bot.repositories.errors import IntegrityViolationError


@pytest.fixture
def category(repos):
    return repos.categories.create("دستهٔ نمونه")


def _make_doc(repos, category, **overrides):
    defaults = dict(
        title="جزوه",
        file_name="note.pdf",
        stored_file_path="ab/note.pdf",
        category_id=category.id,
    )
    defaults.update(overrides)
    return repos.documents.create(**defaults)


def test_insert_document(repos, category):
    document = _make_doc(
        repos,
        category,
        material_type="lecture_notes",
        access_level="isfahan_students",
        file_size=1234,
        mime_type="application/pdf",
        file_extension=".pdf",
    )
    assert document.id > 0
    assert document.material_type == "lecture_notes"
    assert document.access_level == "isfahan_students"
    assert document.file_size == 1234
    assert document.download_count == 0
    assert document.is_active is True


def test_invalid_material_type_rejected(repos, category):
    with pytest.raises(IntegrityViolationError):
        _make_doc(repos, category, material_type="invalid_type")


def test_invalid_access_level_rejected(repos, category):
    with pytest.raises(IntegrityViolationError):
        _make_doc(repos, category, access_level="secret")


def test_access_level_filtering(repos, category):
    public = _make_doc(repos, category, title="عمومی", access_level="public")
    restricted = _make_doc(repos, category, title="ویژه", access_level="isfahan_students")

    student_view = repos.documents.list_accessible(True)
    assert {d.id for d in student_view} == {public.id, restricted.id}

    other_view = repos.documents.list_accessible(False)
    assert {d.id for d in other_view} == {public.id}

    unknown_view = repos.documents.list_accessible(None)
    assert {d.id for d in unknown_view} == {public.id}


def test_access_filter_by_category_and_type(repos, category):
    other_category = repos.categories.create("دیگر")
    _make_doc(repos, category, access_level="public", material_type="summary")
    _make_doc(repos, other_category, access_level="public", material_type="book")
    result = repos.documents.list_accessible(
        False, category_id=category.id, material_type="summary"
    )
    assert len(result) == 1
    assert result[0].category_id == category.id


def test_inactive_documents_hidden(repos, category):
    document = _make_doc(repos, category, access_level="public")
    repos.documents.set_active(document.id, False)
    assert repos.documents.list_accessible(True) == []
    assert repos.documents.list_accessible(False) == []


def test_set_access_level(repos, category):
    document = _make_doc(repos, category, access_level="isfahan_students")
    repos.documents.set_access_level(document.id, "public")
    assert repos.documents.get_by_id(document.id).access_level == "public"


def test_missing_category_foreign_key(repos):
    with pytest.raises(IntegrityViolationError):
        repos.documents.create(
            title="x", file_name="x.pdf", stored_file_path="x.pdf", category_id=9999
        )


def test_search_by_title(repos, category):
    _make_doc(repos, category, title="آناتومی قلب")
    _make_doc(repos, category, title="فیزیولوژی")
    results = repos.documents.search("قلب")
    assert len(results) == 1
    assert "قلب" in results[0].title


def test_delete_document(repos, category):
    document = _make_doc(repos, category)
    repos.documents.delete(document.id)
    assert repos.documents.get_by_id(document.id) is None
