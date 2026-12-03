"""Frozen dataclasses representing database rows.

These are plain data carriers (not an ORM): repositories map ``sqlite3.Row``
objects into them so callers get typed, attribute-access results.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    id: int
    telegram_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    is_isfahan_student: bool | None
    is_banned: bool
    ban_reason: str | None
    banned_at: str | None
    created_at: str
    last_seen_at: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> User:
        student = row["is_isfahan_student"]
        return cls(
            id=row["id"],
            telegram_id=row["telegram_id"],
            username=row["username"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            is_isfahan_student=None if student is None else bool(student),
            is_banned=bool(row["is_banned"]),
            ban_reason=row["ban_reason"],
            banned_at=row["banned_at"],
            created_at=row["created_at"],
            last_seen_at=row["last_seen_at"],
        )


@dataclass(frozen=True)
class Category:
    id: int
    name: str
    description: str | None
    parent_id: int | None
    sort_order: int
    is_active: bool
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Category:
        return cls(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            parent_id=row["parent_id"],
            sort_order=row["sort_order"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class Document:
    id: int
    title: str
    description: str | None
    file_name: str
    stored_file_path: str
    file_extension: str | None
    mime_type: str | None
    file_size: int
    content_hash: str | None
    category_id: int
    material_type: str
    access_level: str
    uploader_admin_id: int | None
    download_count: int
    is_active: bool
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Document:
        return cls(
            id=row["id"],
            title=row["title"],
            description=row["description"],
            file_name=row["file_name"],
            stored_file_path=row["stored_file_path"],
            file_extension=row["file_extension"],
            mime_type=row["mime_type"],
            file_size=row["file_size"],
            content_hash=row["content_hash"],
            category_id=row["category_id"],
            material_type=row["material_type"],
            access_level=row["access_level"],
            uploader_admin_id=row["uploader_admin_id"],
            download_count=row["download_count"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class Download:
    id: int
    user_id: int
    document_id: int
    downloaded_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Download:
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            document_id=row["document_id"],
            downloaded_at=row["downloaded_at"],
        )


@dataclass(frozen=True)
class AdminAction:
    id: int
    admin_telegram_id: int
    action: str
    target_id: int | None
    details: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> AdminAction:
        return cls(
            id=row["id"],
            admin_telegram_id=row["admin_telegram_id"],
            action=row["action"],
            target_id=row["target_id"],
            details=row["details"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class UserNote:
    """A free-text administrator note attached to a user."""

    user_id: int
    note: str
    updated_by: int
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> UserNote:
        return cls(
            user_id=row["user_id"],
            note=row["note"],
            updated_by=row["updated_by"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class CategorySummary:
    """Aggregates an admin needs before deactivating/deleting a category."""

    category: Category
    doc_total: int  # documents directly in this category (active + inactive)
    doc_active: int
    children_total: int  # direct child categories (active + inactive)

