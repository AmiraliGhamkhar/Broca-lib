"""Library browsing: dynamic hierarchical categories, access-filtered document
listings with counts and pagination, and server-side document-request validation.

Security model
--------------
* Category/document listings are always filtered by the user's access level, so
  restricted documents never appear for non-students.
* Entering the library and **requesting a document** re-run the full onboarding
  gate (registration, ban, live membership, student status) — never trust the
  client. Intermediate category navigation uses fast stored-status checks to keep
  browsing responsive, but delivery always re-validates everything.
"""

from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import Enum, auto

from broca_bot.repositories import Repositories
from broca_bot.repositories.models import Category, Document, User
from broca_bot.services.onboarding import (
    LibraryAccess,
    OnboardingOutcome,
    OnboardingService,
    OnboardingStep,
)

DOCUMENTS_PER_PAGE = 5


@dataclass(frozen=True)
class CategoryNode:
    category: Category
    document_count: int  # accessible documents in this category's subtree


@dataclass(frozen=True)
class LibraryView:
    user: User
    category: Category | None  # None = library home (root categories)
    subcategories: list[CategoryNode]
    documents: list[Document]
    page: int
    total_pages: int
    total_documents: int
    parent_id: int | None


class DocumentRequestStatus(Enum):
    GRANTED = auto()
    ONBOARDING_REQUIRED = auto()
    NOT_AVAILABLE = auto()
    ACCESS_DENIED = auto()


@dataclass(frozen=True)
class DocumentRequest:
    status: DocumentRequestStatus
    document: Document | None = None
    user: User | None = None
    onboarding_outcome: OnboardingOutcome | None = None


class LibraryService:
    def __init__(self, repos: Repositories, onboarding: OnboardingService) -> None:
        self._repos = repos
        self._onboarding = onboarding

    async def home(self, telegram_id: int) -> LibraryView | OnboardingOutcome:
        """Library entry: full gate (live membership), then root categories."""
        outcome = await self._onboarding.recheck(telegram_id)
        if outcome.step is not OnboardingStep.READY:
            return outcome
        return await self._build_view(outcome.user, category=None, page=0)

    async def category(
        self, telegram_id: int, category_id: int, page: int
    ) -> LibraryView | OnboardingOutcome | None:
        """A category view. ``None`` means the category is missing/inactive."""
        # Browsing counts as activity; the repository no-ops unless the stored
        # timestamp is already stale, so this stays a single cheap statement.
        await asyncio.to_thread(self._repos.users.touch_last_seen_if_stale, telegram_id)
        user = await self._library_user(telegram_id)
        if user is None:
            return await self._onboarding.recheck(telegram_id)
        category = await asyncio.to_thread(self._repos.categories.get_by_id, category_id)
        if category is None or not category.is_active:
            return None
        return await self._build_view(user, category=category, page=page)

    async def request_document(self, telegram_id: int, document_id: int) -> DocumentRequest:
        """Validate a document request fully server-side before any delivery."""
        outcome = await self._onboarding.recheck(telegram_id)
        if outcome.step is not OnboardingStep.READY:
            return DocumentRequest(
                DocumentRequestStatus.ONBOARDING_REQUIRED, onboarding_outcome=outcome
            )
        document = await asyncio.to_thread(self._repos.documents.get_by_id, document_id)
        if document is None or not document.is_active:
            return DocumentRequest(DocumentRequestStatus.NOT_AVAILABLE)
        if (
            document.access_level == "isfahan_students"
            and outcome.access_level is not LibraryAccess.FULL
        ):
            return DocumentRequest(DocumentRequestStatus.ACCESS_DENIED)
        return DocumentRequest(
            DocumentRequestStatus.GRANTED, document=document, user=outcome.user
        )

    async def record_download(self, user_id: int, document_id: int) -> None:
        await asyncio.to_thread(self._repos.downloads.record_download, user_id, document_id)

    async def _library_user(self, telegram_id: int) -> User | None:
        """Fast path for intermediate navigation: registered, not banned, answered."""
        user = await asyncio.to_thread(self._repos.users.get_by_telegram_id, telegram_id)
        if user is None or user.is_banned or user.is_isfahan_student is None:
            return None
        return user

    async def _build_view(
        self, user: User, *, category: Category | None, page: int
    ) -> LibraryView:
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=True)
        accessible = await asyncio.to_thread(
            self._repos.documents.list_accessible, user.is_isfahan_student
        )
        counts = self._subtree_counts(categories, accessible)

        # Children of the current category (roots when at home); the back target
        # is the current category's parent, which is a different relationship.
        children_parent_id = category.id if category is not None else None
        back_parent_id = category.parent_id if category is not None else None
        children = [c for c in categories if c.parent_id == children_parent_id]
        children.sort(key=lambda c: (c.sort_order, c.name))
        subcategories = [CategoryNode(c, counts.get(c.id, 0)) for c in children]

        documents = (
            [d for d in accessible if d.category_id == category.id]
            if category is not None
            else []
        )
        total = len(documents)
        total_pages = max(1, (total + DOCUMENTS_PER_PAGE - 1) // DOCUMENTS_PER_PAGE)
        page = max(0, min(page, total_pages - 1))
        start = page * DOCUMENTS_PER_PAGE
        page_documents = documents[start : start + DOCUMENTS_PER_PAGE]

        return LibraryView(
            user=user,
            category=category,
            subcategories=subcategories,
            documents=page_documents,
            page=page,
            total_pages=total_pages,
            total_documents=total,
            parent_id=back_parent_id,
        )

    @staticmethod
    def _subtree_counts(
        categories: list[Category], accessible: list[Document]
    ) -> dict[int, int]:
        """Accessible document count per category subtree (memoized DFS)."""
        direct = Counter(d.category_id for d in accessible)
        children: dict[int | None, list[int]] = defaultdict(list)
        for c in categories:
            children[c.parent_id].append(c.id)
        counts: dict[int, int] = {}

        def subtree(category_id: int) -> int:
            if category_id in counts:
                return counts[category_id]
            total = direct.get(category_id, 0)
            for child_id in children.get(category_id, []):
                total += subtree(child_id)
            counts[category_id] = total
            return total

        for c in categories:
            subtree(c.id)
        return counts
