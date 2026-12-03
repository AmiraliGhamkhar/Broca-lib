"""Upload validation: extension/MIME/size checks, content sniffing, safe names."""

from __future__ import annotations

import hashlib

import pytest

from broca_bot.services.file_validation import (
    UploadPolicy,
    UploadValidationError,
    extension_of,
    safe_display_name,
    sha256_file,
    validate_content,
    validate_metadata,
)

POLICY = UploadPolicy(max_size_bytes=1024 * 1024)

PDF = b"%PDF-1.4\n1 0 obj\n"
OOXML = b"PK\x03\x04rest-of-zip"
OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest"
TEXT = "سلام دنیا\nhello world\n".encode()
EXE = b"MZ\x90\x00fake executable"


def test_extension_of():
    assert extension_of("a.PDF") == "pdf"
    assert extension_of("a.tar.gz") == "gz"
    assert extension_of("noext") is None
    assert extension_of(None) is None


@pytest.mark.parametrize(
    "name,mime",
    [
        ("a.pdf", "application/pdf"),
        ("a.DOCX", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("a.doc", "application/msword"),
        ("a.ppt", "application/vnd.ms-powerpoint"),
        ("a.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
        ("a.txt", "text/plain"),
        ("a.pdf", "application/octet-stream"),  # generic MIME falls back to sniffing
        ("a.pdf", None),
    ],
)
def test_validate_metadata_accepts_supported(name, mime):
    assert validate_metadata(name, mime, 100, POLICY) == extension_of(name)


def test_unsupported_format():
    with pytest.raises(UploadValidationError) as exc:
        validate_metadata("a.exe", "application/octet-stream", 100, POLICY)
    assert exc.value.code == "unsupported_format"


def test_missing_name():
    with pytest.raises(UploadValidationError) as exc:
        validate_metadata("noext", None, 100, POLICY)
    assert exc.value.code == "missing_name"


def test_too_large_declared():
    with pytest.raises(UploadValidationError) as exc:
        validate_metadata("a.pdf", "application/pdf", POLICY.max_size_bytes + 1, POLICY)
    assert exc.value.code == "too_large"


def test_empty_declared():
    with pytest.raises(UploadValidationError) as exc:
        validate_metadata("a.pdf", "application/pdf", 0, POLICY)
    assert exc.value.code == "empty_file"


def test_mime_mismatch():
    with pytest.raises(UploadValidationError) as exc:
        validate_metadata("a.pdf", "image/png", 100, POLICY)
    assert exc.value.code == "mime_mismatch"


@pytest.mark.parametrize(
    "ext,content",
    [("pdf", PDF), ("docx", OOXML), ("pptx", OOXML), ("doc", OLE2), ("ppt", OLE2), ("txt", TEXT)],
)
def test_validate_content_accepts_real_magic(tmp_path, ext, content):
    path = tmp_path / f"f.{ext}"
    path.write_bytes(content)
    validate_content(path, ext, POLICY)  # no raise


def test_renamed_executable_rejected(tmp_path):
    path = tmp_path / "malware.pdf"
    path.write_bytes(EXE)
    with pytest.raises(UploadValidationError) as exc:
        validate_content(path, "pdf", POLICY)
    assert exc.value.code == "content_mismatch"


def test_text_with_null_bytes_rejected(tmp_path):
    path = tmp_path / "f.txt"
    path.write_bytes(b"hello\x00world")
    with pytest.raises(UploadValidationError) as exc:
        validate_content(path, "txt", POLICY)
    assert exc.value.code == "content_mismatch"


def test_empty_file_rejected(tmp_path):
    path = tmp_path / "f.pdf"
    path.write_bytes(b"")
    with pytest.raises(UploadValidationError) as exc:
        validate_content(path, "pdf", POLICY)
    assert exc.value.code == "empty_file"


def test_actual_size_limit_enforced(tmp_path):
    path = tmp_path / "f.txt"
    path.write_bytes(b"x" * 50)
    small = UploadPolicy(max_size_bytes=10)
    with pytest.raises(UploadValidationError) as exc:
        validate_content(path, "txt", small)
    assert exc.value.code == "too_large"


def test_safe_display_name_strips_paths_and_control_chars():
    assert safe_display_name("../../etc/passwd") == "passwd"
    assert safe_display_name("a\r\nb.pdf") == "ab.pdf"
    assert safe_display_name(None) == "file"
    long = "x" * 300 + ".pdf"
    assert len(safe_display_name(long)) <= 200


def test_sha256_file(tmp_path):
    path = tmp_path / "f.bin"
    path.write_bytes(b"abc")
    assert sha256_file(path) == hashlib.sha256(b"abc").hexdigest()
