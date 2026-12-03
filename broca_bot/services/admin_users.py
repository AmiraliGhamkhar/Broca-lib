"""Admin user management: lookup, profile, student override, bans, admin notes.

Student status is **self-declared** at onboarding; an administrator may override
it here (the record keeps its nature — the bot's wording never calls it
verified). Bans are the existing ``users.is_banned`` flag the onboarding gate
already enforces at every entry point, so banning takes effect on the user's
next interaction without touching handler code.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum

from broca_bot.repositories.models import User, UserNote
from broca_bot.services.admin_common import AdminError, AdminService

USER_PAGE_SIZE = 8
RECENT_USER_LIMIT = 10
NOTE_MAX_LENGTH = 500
BAN_REASON_MAX_LENGTH = 200
USERNAME_MAX_LENGTH = 32
NAME_MAX_LENGTH = 64


class UserFilter(Enum):
    RECENT = "recent"
    BANNED = "banned"
    STUDENTS = "students"
    SEARCH = "search"


@dataclass(frozen=True)
class UserPage:
    users: list[User]
    page: int
    total_pages: int
    total: int
    filter: UserFilter


@dataclass(frozen=True)
class UserProfile:
    user: User
    note: UserNote | None
    download_count: int


class SearchResultKind(Enum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    INVALID = "invalid"


@dataclass(frozen=True)
class SearchResult:
    kind: SearchResultKind
    user: User | None = None
    page: UserPage | None = None  # set when the query matched several users


class AdminUserService(AdminService):
    # --- listing ------------------------------------------------------------

    async def list_users(
        self,
        admin_id: int,
        page: int = 0,
        page_size: int = USER_PAGE_SIZE,
        *,
        filter: UserFilter = UserFilter.RECENT,
    ) -> UserPage:
        self._authorize(admin_id)
        banned_only = filter is UserFilter.BANNED
        students_only = filter is UserFilter.STUDENTS
        total = await asyncio.to_thread(
            self._repos.users.count_filtered,
            banned_only=banned_only,
            students_only=students_only,
        )
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(0, min(page, total_pages - 1))
        users = await asyncio.to_thread(
            self._repos.users.list_page,
            limit=page_size,
            offset=page * page_size,
            banned_only=banned_only,
            students_only=students_only,
        )
        return UserPage(users=users, page=page, total_pages=total_pages, total=total, filter=filter)

    async def search_page(
        self,
        admin_id: int,
        query: str,
        page: int = 0,
        page_size: int = USER_PAGE_SIZE,
    ) -> UserPage:
        """One page of substring search results (used by the list pager)."""
        self._authorize(admin_id)
        total = await asyncio.to_thread(self._repos.users.count_search, query)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(0, min(page, total_pages - 1))
        users = await asyncio.to_thread(
            self._repos.users.search_page,
            query,
            limit=page_size,
            offset=page * page_size,
        )
        return UserPage(
            users=users,
            page=page,
            total_pages=total_pages,
            total=total,
            filter=UserFilter.SEARCH,
        )

    async def recent_options(self, admin_id: int, limit: int = RECENT_USER_LIMIT) -> list[User]:
        self._authorize(admin_id)
        return await asyncio.to_thread(self._repos.users.list_page, limit=limit)

    # --- search -------------------------------------------------------------

    async def search(
        self, admin_id: int, raw_query: str, page: int = 0, page_size: int = USER_PAGE_SIZE
    ) -> SearchResult:
        """Exact Telegram-ID lookup first, then username, then paged substring.

        Users type both ways ("6094930586" or "@ali"), so the query is
        normalized once here instead of in the handler. A single exact match
        opens the profile directly; several substring matches come back as a
        paginated list so a broad query never renders an unbounded message.
        """
        self._authorize(admin_id)
        query = raw_query.strip()
        if not query:
            return SearchResult(SearchResultKind.INVALID)
        telegram_id = _as_telegram_id(query)
        if telegram_id is not None:
            user = await asyncio.to_thread(self._repos.users.get_by_telegram_id, telegram_id)
            if user is None:
                return SearchResult(SearchResultKind.NOT_FOUND)
            return SearchResult(SearchResultKind.FOUND, user)
        username = query.lstrip("@").strip()
        if not username or len(username) > USERNAME_MAX_LENGTH or " " in username:
            return SearchResult(SearchResultKind.INVALID)
        user = await asyncio.to_thread(self._repos.users.find_by_username, username)
        if user is not None:
            return SearchResult(SearchResultKind.FOUND, user)
        total = await asyncio.to_thread(self._repos.users.count_search, username)
        if total == 0:
            return SearchResult(SearchResultKind.NOT_FOUND)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(0, min(page, total_pages - 1))
        users = await asyncio.to_thread(
            self._repos.users.search_page,
            username,
            limit=page_size,
            offset=page * page_size,
        )
        return SearchResult(
            SearchResultKind.FOUND,
            page=UserPage(
                users=users,
                page=page,
                total_pages=total_pages,
                total=total,
                filter=UserFilter.SEARCH,
            ),
        )

    # --- profile ------------------------------------------------------------

    async def profile(self, admin_id: int, telegram_id: int) -> UserProfile:
        self._authorize(admin_id)
        user = await self._require_user(admin_id, telegram_id)
        note = await asyncio.to_thread(self._repos.users.get_note, user.id)
        downloads = await asyncio.to_thread(self._repos.downloads.count_for_user, user.id)
        return UserProfile(user=user, note=note, download_count=downloads)

    async def get(self, admin_id: int, telegram_id: int) -> User | None:
        self._authorize(admin_id)
        return await asyncio.to_thread(self._repos.users.get_by_telegram_id, telegram_id)

    # --- mutations ----------------------------------------------------------

    async def set_student_status(
        self, admin_id: int, telegram_id: int, is_student: bool | None
    ) -> User:
        """Manual override of the self-declared student status."""
        admin = self._authorize(admin_id)
        user = await self._require_user(admin, telegram_id)
        await asyncio.to_thread(self._repos.users.set_student_status, telegram_id, is_student)
        state = "unknown" if is_student is None else ("student" if is_student else "non_student")
        await self._audit(
            admin,
            "user_student_override",
            target_id=user.id,
            details=f"{state} (before={_student_label(user.is_isfahan_student)})",
        )
        return await self._require_user(admin, telegram_id)

    async def ban(self, admin_id: int, telegram_id: int, reason: str | None = None) -> User:
        admin = self._authorize(admin_id)
        user = await self._require_user(admin, telegram_id)
        if user.is_banned:
            return user
        clean_reason = " ".join(reason.split()) if reason else None
        if clean_reason and len(clean_reason) > BAN_REASON_MAX_LENGTH:
            raise AdminError("reason_too_long")
        await asyncio.to_thread(self._repos.users.ban, telegram_id, clean_reason)
        await self._audit(
            admin, "user_ban", target_id=user.id, details=clean_reason or _username(user)
        )
        return await self._require_user(admin, telegram_id)

    async def unban(self, admin_id: int, telegram_id: int) -> User:
        admin = self._authorize(admin_id)
        user = await self._require_user(admin, telegram_id)
        if not user.is_banned:
            return user
        await asyncio.to_thread(self._repos.users.unban, telegram_id)
        await self._audit(admin, "user_unban", target_id=user.id, details=_username(user))
        return await self._require_user(admin, telegram_id)

    async def touch_last_seen(self, admin_id: int, telegram_id: int) -> None:
        self._authorize(admin_id)
        await asyncio.to_thread(self._repos.users.touch_last_seen, telegram_id)

    async def set_username(self, admin_id: int, telegram_id: int, username: str) -> User:
        admin = self._authorize(admin_id)
        user = await self._require_user(admin, telegram_id)
        clean = username.strip().lstrip("@")
        if not clean or len(clean) > USERNAME_MAX_LENGTH or " " in clean:
            raise AdminError("invalid_username")
        await asyncio.to_thread(self._repos.users.update_profile, telegram_id, username=clean)
        await self._audit(
            admin,
            "user_profile_update",
            target_id=user.id,
            details=f"username={clean}",
        )
        return await self._require_user(admin, telegram_id)

    async def set_note(self, admin_id: int, telegram_id: int, note: str) -> UserNote:
        admin = self._authorize(admin_id)
        user = await self._require_user(admin, telegram_id)
        clean = note.strip()
        if not clean:
            await asyncio.to_thread(self._repos.users.delete_note, user.id)
            await self._audit(admin, "user_note_clear", target_id=user.id)
            raise AdminError("note_cleared")
        if len(clean) > NOTE_MAX_LENGTH:
            raise AdminError("note_too_long")
        saved = await asyncio.to_thread(
            self._repos.users.set_note, user.id, clean, updated_by=admin_id
        )
        await self._audit(admin, "user_note", target_id=user.id)
        return saved

    # --- helpers ------------------------------------------------------------

    async def _require_user(self, admin_id: int, telegram_id: int) -> User:
        self._authorize(admin_id)
        user = await asyncio.to_thread(self._repos.users.get_by_telegram_id, telegram_id)
        if user is None:
            raise AdminError("user_not_found")
        return user


def _as_telegram_id(query: str) -> int | None:
    candidate = query.lstrip("+").strip()
    if not candidate.isdigit():
        return None
    value = int(candidate)
    return value if value > 0 else None


def _username(user: User) -> str:
    return f"@{user.username}" if user.username else f"id:{user.telegram_id}"


def _student_label(value: bool | None) -> str:
    if value is None:
        return "unknown"
    return "student" if value else "non_student"
