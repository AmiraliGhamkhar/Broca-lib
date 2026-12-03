"""DocumentStorage: safe resolution, atomic staging/commit, deletion, disk errors."""

from __future__ import annotations

import errno

import pytest

from broca_bot.services.storage import DocumentStorage, StorageError


def _make_storage(tmp_path):
    base = tmp_path / "documents"
    base.mkdir()
    (base / "sub").mkdir()
    (base / "sub" / "file.pdf").write_bytes(b"%PDF-1.4 test")
    (base / "root.pdf").write_bytes(b"%PDF-1.4 root")
    return DocumentStorage(base), base


def test_resolves_existing_relative_file(tmp_path):
    storage, base = _make_storage(tmp_path)
    assert storage.resolve("sub/file.pdf") == (base / "sub" / "file.pdf").resolve()
    assert storage.resolve("root.pdf") == (base / "root.pdf").resolve()


def test_rejects_path_traversal(tmp_path):
    storage, base = _make_storage(tmp_path)
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(b"secret")
    assert storage.resolve("../secret.pdf") is None
    assert storage.resolve("sub/../../secret.pdf") is None


def test_rejects_absolute_path_outside_base(tmp_path):
    storage, _base = _make_storage(tmp_path)
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(b"secret")
    assert storage.resolve(str(outside)) is None


def test_rejects_missing_file(tmp_path):
    storage, _base = _make_storage(tmp_path)
    assert storage.resolve("does/not/exist.pdf") is None


def test_rejects_empty_or_none(tmp_path):
    storage, _base = _make_storage(tmp_path)
    assert storage.resolve(None) is None
    assert storage.resolve("") is None


def test_rejects_directory(tmp_path):
    storage, _base = _make_storage(tmp_path)
    assert storage.resolve("sub") is None


def _staging_storage(tmp_path):
    base = tmp_path / "documents"
    temp = tmp_path / "temporary"
    return DocumentStorage(base, temp), base, temp


def test_staging_path_is_unique_and_created(tmp_path):
    storage, _base, temp = _staging_storage(tmp_path)
    first = storage.staging_path("pdf")
    second = storage.staging_path("pdf")
    assert first != second
    assert temp.is_dir()
    assert first.parent == temp.resolve()


def test_commit_moves_file_atomically(tmp_path):
    storage, base, _temp = _staging_storage(tmp_path)
    staging = storage.staging_path("pdf")
    staging.write_bytes(b"%PDF-1.4 data")
    relative = storage.commit(staging, "pdf")
    assert not staging.exists()  # moved, not copied
    committed = base / relative
    assert committed.is_file()
    assert committed.read_bytes() == b"%PDF-1.4 data"
    assert relative.endswith(".pdf")
    assert storage.resolve(relative) == committed.resolve()


def test_commit_generates_unique_names(tmp_path):
    storage, _base, _temp = _staging_storage(tmp_path)
    names = set()
    for _ in range(3):
        staging = storage.staging_path("txt")
        staging.write_bytes(b"hello")
        names.add(storage.commit(staging, "txt"))
    assert len(names) == 3


def test_delete_removes_file(tmp_path):
    storage, base, _temp = _staging_storage(tmp_path)
    staging = storage.staging_path("pdf")
    staging.write_bytes(b"data")
    relative = storage.commit(staging, "pdf")
    assert storage.delete(relative) is True
    assert not (base / relative).exists()


def test_delete_missing_returns_false(tmp_path):
    storage, _base, _temp = _staging_storage(tmp_path)
    assert storage.delete("nope.pdf") is False
    assert storage.delete(None) is False


def test_delete_rejects_traversal(tmp_path):
    storage, _base, _temp = _staging_storage(tmp_path)
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(b"secret")
    assert storage.delete("../secret.pdf") is False
    assert outside.exists()  # not deleted


def test_commit_disk_full_raises_storage_error(tmp_path, monkeypatch):
    storage, _base, _temp = _staging_storage(tmp_path)
    staging = storage.staging_path("pdf")
    staging.write_bytes(b"data")

    def boom(src, dst):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr("broca_bot.services.storage.os.replace", boom)
    with pytest.raises(StorageError) as exc:
        storage.commit(staging, "pdf")
    assert exc.value.code == "disk_full"


def test_cleanup_staging(tmp_path):
    storage, _base, _temp = _staging_storage(tmp_path)
    staging = storage.staging_path("pdf")
    staging.write_bytes(b"data")
    storage.cleanup_staging(staging)
    assert not staging.exists()
    storage.cleanup_staging(staging)  # missing_ok, no raise
    storage.cleanup_staging(None)
