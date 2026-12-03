"""Admin audit trail: paginated, human-labelled view of ``admin_actions``.

The log itself is append-only and written by every service mutation. This service
only reads it and maps stable action names to Persian descriptions; unknown
actions (e.g. from a newer version) are still shown verbatim rather than hidden.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime

from broca_bot.repositories import Repositories
from broca_bot.repositories.models import AdminAction
from broca_bot.services.admin_common import AdminService

AUDIT_PAGE_SIZE = 10

# Stable action name -> Persian label. Keep names stable; they are stored in DB.
ACTION_LABELS = {
    "document_upload": "افزودن فایل",
    "document_edit_title": "ویرایش عنوان فایل",
    "document_edit_description": "ویرایش توضیحات فایل",
    "document_change_category": "تغییر دسته‌بندی فایل",
    "document_change_type": "تغییر نوع محتوا",
    "document_change_access": "تغییر سطح دسترسی",
    "document_activate": "فعال‌سازی فایل",
    "document_deactivate": "غیرفعال‌سازی فایل",
    "document_delete": "حذف دائمی فایل",
    "category_create": "ایجاد دسته‌بندی",
    "category_rename": "تغییر نام دسته‌بندی",
    "category_description": "ویرایش توضیحات دسته‌بندی",
    "category_move": "جابه‌جایی دسته‌بندی",
    "category_reorder": "تغییر ترتیب دسته‌بندی",
    "category_activate": "فعال‌سازی دسته‌بندی",
    "category_deactivate": "غیرفعال‌سازی دسته‌بندی",
    "category_delete": "حذف دسته‌بندی",
    "user_ban": "مسدودسازی کاربر",
    "user_unban": "رفع مسدودی کاربر",
    "user_student_override": "تغییر وضعیت دانشجویی",
    "user_profile_update": "ویرایش پروفایل کاربر",
    "user_note": "ثبت یادداشت کاربر",
    "user_note_clear": "حذف یادداشت کاربر",
}


@dataclass(frozen=True)
class AuditPage:
    entries: list[AdminAction]
    page: int
    total_pages: int
    total: int


class AdminAuditService(AdminService):
    def __init__(self, repos: Repositories, settings) -> None:
        super().__init__(repos, settings)

    async def page(
        self, admin_id: int, page: int = 0, page_size: int = AUDIT_PAGE_SIZE
    ) -> AuditPage:
        self._authorize(admin_id)
        total = await asyncio.to_thread(self._repos.admin_actions.count)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(0, min(page, total_pages - 1))
        entries = await asyncio.to_thread(
            self._repos.admin_actions.list_page,
            limit=page_size,
            offset=page * page_size,
        )
        return AuditPage(entries=entries, page=page, total_pages=total_pages, total=total)

    async def recent(self, admin_id: int, limit: int = 5) -> list[AdminAction]:
        self._authorize(admin_id)
        return await asyncio.to_thread(self._repos.admin_actions.list_recent, limit=limit)

    def label(self, action: AdminAction) -> str:
        """Just the Persian action label (used by the activity feed)."""
        return ACTION_LABELS.get(action.action, action.action)

    def local_time(self, iso_timestamp: str) -> str:
        """Public helper so other screens format timestamps identically."""
        return self._format_time(iso_timestamp)

    def describe(self, action: AdminAction) -> str:
        """One Persian line per entry (label, target, details, local time)."""
        label = ACTION_LABELS.get(action.action, action.action)
        parts = [f"• {label}"]
        if action.target_id is not None:
            parts.append(f"#{action.target_id}")
        if action.details:
            parts.append(f"— {action.details}")
        parts.append(f"({self._format_time(action.created_at)})")
        return " ".join(parts)

    def _format_time(self, iso_timestamp: str) -> str:
        try:
            moment = datetime.fromisoformat(iso_timestamp)
        except ValueError:
            return iso_timestamp
        tz = self._settings.app_timezone
        try:
            local = moment.astimezone(tz)
        except (ValueError, OverflowError):
            return iso_timestamp
        return local.strftime("%Y-%m-%d %H:%M")


__all__ = ["ACTION_LABELS", "AdminAuditService", "AuditPage"]
