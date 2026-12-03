"""Library browsing: dynamic hierarchical categories, access-filtered document
listings with counts and pagination, and server-side document-request validation.

Security model
--------------
Deliveries are validated **at the moment of sending**, against the database, and
never against what the keyboard implied:

* Category/document listings are always filtered by the user's access level, so
  restricted documents never appear for non-students.
* Entering the library and **requesting a document** re-run the full onboarding
  gate (registration, ban, live membership, student status) — never trust the
  client.
* A document is only deliverable if it is active **and** its category chain
  (itself and every ancestor) is active. A deactivated branch hides its subtree,
  so an ID smuggled into a callback cannot reach a file the library no longer
  shows.
* Repeated and replayed presses are refused for a short window per user and
  document (:meth:`LibraryService.begin_delivery`), so one button cannot be held
  down to farm files or inflate download counts, and an old message's button
  cannot be re-used to re-deliver.
"""

from __future__ import annotations

import asyncio
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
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
CATEGORIES_PER_PAGE = 6

# One deliberate press delivers; a second press for the same document inside this
# window is treated as a repeat (double tap, held finger, or a replayed callback).
DELIVERY_COOLDOWN_SECONDS = 3.0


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
    # Pagination spans two independent lists (subcategories, documents), so each
    # carries its own page count; ``page`` above is the document page.
    category_page: int = 0
    category_total_pages: int = 1
    total_categories: int = 0


@dataclass
class _DeliveryClaim:
    """Server-side record of a delivery made for one document and one user."""

    at: float = field(default_factory=time.monotonic)


class DocumentRequestStatus(Enum):
    GRANTED = auto()
    ONBOARDING_REQUIRED = auto()
    NOT_AVAILABLE = auto()
    ACCESS_DENIED = auto()
    REPEATED = auto()  # same document requested again inside the cooldown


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
        self._deliveries: dict[tuple[int, int], _DeliveryClaim] = {}

    async def home(
        self, telegram_id: int, category_page: int = 0
    ) -> LibraryView | OnboardingOutcome:
        """Library entry: full gate (live membership), then root categories."""
        outcome = await self._onboarding.recheck(telegram_id)
        if outcome.step is not OnboardingStep.READY:
            return outcome
        return await self._build_view(
            outcome.user, category=None, page=0, category_page=category_page
        )

    async def category(
        self, telegram_id: int, category_id: int, page: int, category_page: int = 0
    ) -> LibraryView | OnboardingOutcome | None:
        """A category view. ``None`` means the category is missing or hidden.

        "Hidden" includes any inactive ancestor: the same chain rule that guards
        delivery also guards navigation, so a stale keyboard cannot walk into a
        branch the library has withdrawn.
        """
        # Browsing counts as activity; the repository no-ops unless the stored
        # timestamp is already stale, so this stays a single cheap statement.
        await asyncio.to_thread(self._repos.users.touch_last_seen_if_stale, telegram_id)
        user = await self._library_user(telegram_id)
        if user is None:
            return await self._onboarding.recheck(telegram_id)
        category = await asyncio.to_thread(self._repos.categories.get_by_id, category_id)
        if category is None or not category.is_active:
            return None
        visible = await asyncio.to_thread(self._repos.categories.is_visible, category_id)
        if not visible:
            return None
        return await self._build_view(
            user, category=category, page=page, category_page=category_page
        )

    async def request_document(self, telegram_id: int, document_id: int) -> DocumentRequest:
        """Validate a document request fully server-side **immediately before send**.

        Order matters: identity and status first (so a banned user is routed back
        to onboarding), then existence/visibility, then the access level. Every
        check is a fresh database read — nothing from the keyboard is trusted.
        """
        outcome = await self._onboarding.recheck(telegram_id)
        if outcome.step is not OnboardingStep.READY:
            return DocumentRequest(
                DocumentRequestStatus.ONBOARDING_REQUIRED, onboarding_outcome=outcome
            )
        document = await asyncio.to_thread(self._repos.documents.get_by_id, document_id)
        if document is None or not document.is_active:
            return DocumentRequest(DocumentRequestStatus.NOT_AVAILABLE)
        # The category chain decides reachability: an ID can be forged, but a
        # deactivated branch must stay invisible all the way down.
        visible = await asyncio.to_thread(
            self._repos.categories.is_visible, document.category_id
        )
        if not visible:
            return DocumentRequest(DocumentRequestStatus.NOT_AVAILABLE)
        if (
            document.access_level == "isfahan_students"
            and outcome.access_level is not LibraryAccess.FULL
        ):
            return DocumentRequest(DocumentRequestStatus.ACCESS_DENIED)
        return DocumentRequest(
            DocumentRequestStatus.GRANTED, document=document, user=outcome.user
        )

    # --- anti-replay -------------------------------------------------------

    def begin_delivery(
        self, telegram_id: int, document_id: int, *, now: float | None = None
    ) -> bool:
        """Claim a delivery slot for this (user, document) pair.

        Returns ``True`` the first time and ``False`` for any repeat inside
        :data:`DELIVERY_COOLDOWN_SECONDS`. Called *after* validation and before
        the file is sent, so a rejected request never blocks a later legitimate
        one. State is in-process and keyed by user, so it cannot be forged from
        the client; a restart only clears the cooldown.
        """
        moment = time.monotonic() if now is None else now
        key = (telegram_id, document_id)
        claim = self._deliveries.get(key)
        if claim is not None and moment - claim.at < DELIVERY_COOLDOWN_SECONDS:
            claim.at = moment  # extend: a held button keeps the slot busy
            return False
        self._deliveries[key] = _DeliveryClaim(at=moment)
        self._prune_deliveries(moment)
        return True

    def _prune_deliveries(self, moment: float) -> None:
        """Drop stale claims so the map stays proportional to recent activity."""
        if len(self._deliveries) < 256:
            return
        cutoff = moment - DELIVERY_COOLDOWN_SECONDS
        for key, claim in list(self._deliveries.items()):
            if claim.at < cutoff:
                del self._deliveries[key]

    def release_delivery(self, telegram_id: int, document_id: int) -> None:
        """Forget a claim when sending failed, so the retry is not punished."""
        self._deliveries.pop((telegram_id, document_id), None)

    async def record_download(self, user_id: int, document_id: int) -> None:
        await asyncio.to_thread(self._repos.downloads.record_download, user_id, document_id)

    async def _library_user(self, telegram_id: int) -> User | None:
        """Fast path for intermediate navigation: registered, not banned, answered."""
        user = await asyncio.to_thread(self._repos.users.get_by_telegram_id, telegram_id)
        if user is None or user.is_banned or user.is_isfahan_student is None:
            return None
        return user

    async def _build_view(
        self,
        user: User,
        *,
        category: Category | None,
        page: int,
        category_page: int = 0,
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
        category_total_pages = max(
            1, (len(children) + CATEGORIES_PER_PAGE - 1) // CATEGORIES_PER_PAGE
        )
        category_page = max(0, min(category_page, category_total_pages - 1))
        cat_start = category_page * CATEGORIES_PER_PAGE
        subcategories = [
            CategoryNode(c, counts.get(c.id, 0))
            for c in children[cat_start : cat_start + CATEGORIES_PER_PAGE]
        ]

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
            category_page=category_page,
            category_total_pages=category_total_pages,
            total_categories=len(children),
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
