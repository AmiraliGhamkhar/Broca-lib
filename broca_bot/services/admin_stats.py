"""Admin statistics: read-only aggregates computed inside SQLite.

Every number on the statistics screen comes from an aggregate query
(``COUNT``/``SUM``/``GROUP BY``); no table is ever loaded into Python to be
counted. Two helpers are the exception and deliberately so:

* the **storage** figures walk the documents directory on disk (there is no
  filesystem index to query), and
* **category depth** walks the adjacency list in memory — the category table is
  small and bounded by the panel's own 10-level limit, and this is the only
  quantity SQLite cannot express without a recursive CTE per row.

Everything else (users, documents, categories, downloads, per-category counts,
top documents, the daily series) is one query per figure.

The service is framework-free: it returns frozen dataclasses and the handler
renders them, which keeps Persian wording out of the data layer.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from broca_bot.repositories import Repositories
from broca_bot.repositories.documents import CategoryDocumentCount, DocumentStats
from broca_bot.repositories.downloads import DownloadPeriodCounts
from broca_bot.repositories.models import Document
from broca_bot.repositories.users import UserStats
from broca_bot.services.admin_common import AdminService, human_size

TOP_DOCUMENTS_LIMIT = 5


@dataclass(frozen=True)
class CategoryStats:
    """Category totals; ``max_depth`` is counted in levels, not edges."""

    total: int
    active: int
    inactive: int
    max_depth: int


@dataclass(frozen=True)
class StorageInfo:
    documents_dir: str
    files_on_disk: int
    files_bytes: int
    files_label: str
    database_bytes: int
    database_label: str


@dataclass(frozen=True)
class ActivityStream:
    """One page of an activity stream plus enough info to page further."""

    items: list = field(default_factory=list)
    total: int = 0
    page: int = 0
    limit: int = 8


@dataclass(frozen=True)
class ActivityFeed:
    """Recent happenings across the three streams, newest first per stream."""

    registrations: ActivityStream
    downloads: ActivityStream
    admin_actions: ActivityStream


@dataclass(frozen=True)
class StatsView:
    users: UserStats
    documents: DocumentStats
    categories: CategoryStats
    downloads: DownloadPeriodCounts
    top_documents: list[Document]
    documents_by_category: list[CategoryDocumentCount]
    storage: StorageInfo
    audit_entries: int
    daily_downloads: list[tuple[str, int]]


class AdminStatsService(AdminService):
    """Aggregate views for the statistics and activity screens."""

    def __init__(self, repos: Repositories, settings, storage) -> None:
        super().__init__(repos, settings)
        self._storage = storage

    # --- main snapshot -------------------------------------------------------

    async def snapshot(self, admin_id: int) -> StatsView:
        """One round of aggregate queries for the whole statistics screen."""
        self._authorize(admin_id)
        users = await asyncio.to_thread(self._repos.users.stats)
        documents = await asyncio.to_thread(self._repos.documents.stats)
        category_totals = await asyncio.to_thread(self._repos.categories.stats)
        depth = await asyncio.to_thread(self._max_depth)
        downloads = await asyncio.to_thread(self._repos.downloads.period_counts)
        top = await asyncio.to_thread(
            self._repos.downloads.top_documents, limit=TOP_DOCUMENTS_LIMIT
        )
        by_category = await asyncio.to_thread(self._repos.documents.counts_by_category)
        daily = await asyncio.to_thread(self._repos.downloads.daily_counts, days=7)
        audit_entries = await asyncio.to_thread(self._repos.admin_actions.count)
        storage = await asyncio.to_thread(self._storage_info)
        return StatsView(
            users=users,
            documents=documents,
            categories=CategoryStats(
                total=category_totals[0],
                active=category_totals[1],
                inactive=category_totals[2],
                max_depth=depth,
            ),
            downloads=downloads,
            top_documents=top,
            documents_by_category=by_category,
            storage=storage,
            audit_entries=audit_entries,
            daily_downloads=daily,
        )

    async def activity(
        self, admin_id: int, *, page: int = 0, limit: int = 8
    ) -> ActivityFeed:
        """One page of each activity stream, all covering the same window."""
        self._authorize(admin_id)
        offset = max(0, page) * limit
        registrations, downloads, actions, user_total, download_total, audit_total = (
            await asyncio.gather(
                asyncio.to_thread(
                    self._repos.users.list_page, limit=limit, offset=offset
                ),
                asyncio.to_thread(
                    self._repos.downloads.recent, limit=limit, offset=offset
                ),
                asyncio.to_thread(
                    self._repos.admin_actions.list_page, limit=limit, offset=offset
                ),
                asyncio.to_thread(self._repos.users.count),
                asyncio.to_thread(self._repos.downloads.count),
                asyncio.to_thread(self._repos.admin_actions.count),
            )
        )
        return ActivityFeed(
            registrations=ActivityStream(
                items=registrations, total=user_total, page=page, limit=limit
            ),
            downloads=ActivityStream(
                items=downloads, total=download_total, page=page, limit=limit
            ),
            admin_actions=ActivityStream(
                items=actions, total=audit_total, page=page, limit=limit
            ),
        )

    async def documents_by_category(
        self, admin_id: int, *, limit: int | None = None
    ) -> list[CategoryDocumentCount]:
        """Ranked per-category counts (already ordered by the query).

        ``limit=None`` returns every category: the admin screen shows the full
        distribution, including categories that hold no documents.
        """
        self._authorize(admin_id)
        rows = await asyncio.to_thread(self._repos.documents.counts_by_category)
        return rows if limit is None else rows[:limit]

    # --- storage -------------------------------------------------------------

    def _storage_info(self) -> StorageInfo:
        total_bytes = 0
        files = 0
        base = self._storage.base_dir
        if base.exists():
            for path in base.rglob("*"):
                if path.is_file():
                    files += 1
                    try:
                        total_bytes += path.stat().st_size
                    except OSError:
                        continue
        database_bytes = 0
        database_path = self._settings.database_path
        for candidate in (database_path, database_path.with_name(database_path.name + "-wal")):
            try:
                if candidate.exists():
                    database_bytes += candidate.stat().st_size
            except OSError:
                continue
        return StorageInfo(
            documents_dir=str(base),
            files_on_disk=files,
            files_bytes=total_bytes,
            files_label=human_size(total_bytes),
            database_bytes=database_bytes,
            database_label=human_size(database_bytes),
        )

    # --- category depth ------------------------------------------------------

    def _max_depth(self) -> int:
        """Levels in the deepest chain (a single root category counts as 1)."""
        categories = self._repos.categories.list_all(active_only=False)
        if not categories:
            return 0
        parent_of = {c.id: c.parent_id for c in categories}
        deepest = 0
        for category_id in parent_of:
            depth = 1
            seen = {category_id}
            parent = parent_of[category_id]
            while parent is not None and parent in parent_of and parent not in seen:
                seen.add(parent)
                depth += 1
                parent = parent_of[parent]
            deepest = max(deepest, depth)
        return deepest
