"""Admin statistics: one read-only aggregate view over the existing repositories.

No new tables and no denormalized counters: the numbers are computed from the
same rows the library serves, so "documents shown" and "documents counted" can
never drift apart.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from broca_bot.repositories import Repositories
from broca_bot.repositories.downloads import DownloadPeriodCounts
from broca_bot.repositories.models import Category, Document
from broca_bot.repositories.users import UserStats
from broca_bot.services.admin_common import AdminService, human_size

TOP_DOCUMENTS_LIMIT = 5


@dataclass(frozen=True)
class DocumentStats:
    total: int
    active: int
    inactive: int
    public: int
    restricted: int
    total_bytes: int
    size_label: str


@dataclass(frozen=True)
class CategoryStats:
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
class StatsView:
    users: UserStats
    documents: DocumentStats
    categories: CategoryStats
    downloads: DownloadPeriodCounts
    top_documents: list[Document]
    storage: StorageInfo
    audit_entries: int


class AdminStatsService(AdminService):
    def __init__(self, repos: Repositories, settings, storage) -> None:
        super().__init__(repos, settings)
        self._storage = storage

    async def snapshot(self, admin_id: int) -> StatsView:
        self._authorize(admin_id)
        users = await asyncio.to_thread(self._repos.users.stats)
        documents = await asyncio.to_thread(self._repos.documents.list_all, active_only=False)
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=False)
        downloads = await asyncio.to_thread(self._repos.downloads.period_counts)
        top = await asyncio.to_thread(
            self._repos.downloads.top_documents, limit=TOP_DOCUMENTS_LIMIT
        )
        audit_entries = await asyncio.to_thread(self._repos.admin_actions.count)
        storage = await asyncio.to_thread(self._storage_info)
        return StatsView(
            users=users,
            documents=_document_stats(documents),
            categories=_category_stats(categories),
            downloads=downloads,
            top_documents=top,
            storage=storage,
            audit_entries=audit_entries,
        )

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


def _document_stats(documents: list[Document]) -> DocumentStats:
    active = [d for d in documents if d.is_active]
    total_bytes = sum(d.file_size for d in documents)
    return DocumentStats(
        total=len(documents),
        active=len(active),
        inactive=len(documents) - len(active),
        public=sum(1 for d in documents if d.access_level == "public"),
        restricted=sum(1 for d in documents if d.access_level == "isfahan_students"),
        total_bytes=total_bytes,
        size_label=human_size(total_bytes),
    )


def _category_stats(categories: list[Category]) -> CategoryStats:
    by_id = {c.id: c for c in categories}
    depths: dict[int, int] = {}

    def depth(category: Category, seen: frozenset[int]) -> int:
        if category.id in depths:
            return depths[category.id]
        parent = by_id.get(category.parent_id) if category.parent_id is not None else None
        if parent is None or parent.id in seen:
            depths[category.id] = 0
        else:
            depths[category.id] = depth(parent, seen | {category.id}) + 1
        return depths[category.id]

    for category in categories:
        depth(category, frozenset())
    active = sum(1 for c in categories if c.is_active)
    return CategoryStats(
        total=len(categories),
        active=active,
        inactive=len(categories) - active,
        max_depth=(max(depths.values()) + 1) if depths else 0,  # levels, not edges
    )
