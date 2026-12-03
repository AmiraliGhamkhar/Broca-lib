"""Upload validation: extension whitelist, MIME checks, content (magic-byte)
sniffing, size limits, safe display filenames, and content hashing.

The format registry is the single place to extend support for additional safe,
readable formats: add a :class:`FormatSpec` entry and it becomes uploadable.
Validation does not trust metadata alone: downloaded bytes are sniffed for
format signatures. These basic checks are not antivirus or full file parsing.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

TITLE_MAX_LENGTH = 200
DESCRIPTION_MAX_LENGTH = 1000

# Content families used for magic-byte sniffing.
_PDF = "pdf"
_OOXML = "ooxml"  # docx / pptx (ZIP container)
_OLE2 = "ole2"  # legacy doc / ppt (OLE2 compound file)
_TEXT = "text"


@dataclass(frozen=True)
class FormatSpec:
    extension: str  # lowercase, no dot
    mime_types: frozenset[str]
    kind: str


# Extensible registry of supported, safe readable formats.
UPLOAD_FORMATS: dict[str, FormatSpec] = {
    spec.extension: spec
    for spec in (
        FormatSpec("pdf", frozenset({"application/pdf"}), _PDF),
        FormatSpec("doc", frozenset({"application/msword"}), _OLE2),
        FormatSpec(
            "docx",
            frozenset({"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
            _OOXML,
        ),
        FormatSpec("ppt", frozenset({"application/vnd.ms-powerpoint"}), _OLE2),
        FormatSpec(
            "pptx",
            frozenset(
                {"application/vnd.openxmlformats-officedocument.presentationml.presentation"}
            ),
            _OOXML,
        ),
        FormatSpec("txt", frozenset({"text/plain"}), _TEXT),
    )
}

# MIME types that carry no real information; fall back to content sniffing.
_GENERIC_MIME = frozenset({"", "application/octet-stream", "binary/octet-stream"})

_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_TEXT_SAMPLE = 65536
_HASH_CHUNK = 1024 * 1024


class UploadValidationError(Exception):
    """Raised when an upload fails validation. ``code`` is a stable identifier."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class UploadPolicy:
    max_size_bytes: int
    allowed_extensions: frozenset[str] = frozenset(UPLOAD_FORMATS)


def extension_of(file_name: str | None) -> str | None:
    if not file_name:
        return None
    ext = os.path.splitext(file_name)[1].lower().lstrip(".")
    return ext or None


def validate_metadata(
    file_name: str | None,
    mime_type: str | None,
    declared_size: int | None,
    policy: UploadPolicy,
) -> str:
    """Validate name/extension/MIME/declared size before downloading.

    Returns the normalized extension; raises :class:`UploadValidationError`.
    """
    ext = extension_of(file_name)
    if ext is None:
        raise UploadValidationError("missing_name")
    if ext not in policy.allowed_extensions or ext not in UPLOAD_FORMATS:
        raise UploadValidationError("unsupported_format")
    if declared_size is not None:
        if declared_size <= 0:
            raise UploadValidationError("empty_file")
        if declared_size > policy.max_size_bytes:
            raise UploadValidationError("too_large")
    mime = (mime_type or "").strip().lower()
    if mime not in _GENERIC_MIME and mime not in UPLOAD_FORMATS[ext].mime_types:
        raise UploadValidationError("mime_mismatch")
    return ext


def validate_content(path: Path, extension: str, policy: UploadPolicy) -> None:
    """Sniff the downloaded bytes and enforce the real size limit."""
    spec = UPLOAD_FORMATS.get(extension)
    if spec is None:
        raise UploadValidationError("unsupported_format")
    if not path.is_file():
        raise UploadValidationError("download_failed")
    size = path.stat().st_size
    if size <= 0:
        raise UploadValidationError("empty_file")
    if size > policy.max_size_bytes:
        raise UploadValidationError("too_large")
    with path.open("rb") as handle:
        header = handle.read(_TEXT_SAMPLE if spec.kind == _TEXT else 16)
    if not _matches_kind(header, spec.kind):
        raise UploadValidationError("content_mismatch")


def _matches_kind(header: bytes, kind: str) -> bool:
    if kind == _PDF:
        return not header.startswith((b"MZ", b"\x7fELF")) and b"%PDF-" in header
    if kind == _OOXML:
        return header.startswith(b"PK\x03\x04")
    if kind == _OLE2:
        return header.startswith(_OLE2_MAGIC)
    if kind == _TEXT:
        if b"\x00" in header:
            return False
        try:
            header.decode("utf-8-sig")
        except UnicodeDecodeError:
            return False
        return True
    return False


def safe_display_name(file_name: str | None) -> str:
    """A sanitized basename for display only — never used as a storage path."""
    name = os.path.basename((file_name or "").replace("\\", "/"))
    name = "".join(ch for ch in name if ch.isprintable() and ch not in "\r\n\t").strip()
    if len(name) > 200:
        base, ext = os.path.splitext(name)
        name = base[: max(0, 200 - len(ext))] + ext[-200:]
    return name or "file"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_HASH_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()
