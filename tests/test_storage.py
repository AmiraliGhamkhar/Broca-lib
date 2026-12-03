"""DocumentStorage must only resolve safe, existing files inside documents/."""

from __future__ import annotations

from broca_bot.services.storage import DocumentStorage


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
