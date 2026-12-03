"""SQLite data layer: focused repositories over a shared ``Database`` engine.

No ORM. Each repository owns parameterized SQL for one table/aggregate and
returns frozen dataclasses. Construct them together via ``create_repositories``.
"""

from __future__ import annotations

from dataclasses import dataclass

from broca_bot.repositories.admin_actions import AdminActionsRepository
from broca_bot.repositories.bot_settings import BotSettingsRepository
from broca_bot.repositories.categories import CategoriesRepository
from broca_bot.repositories.database import Database
from broca_bot.repositories.documents import DocumentsRepository
from broca_bot.repositories.downloads import DownloadsRepository
from broca_bot.repositories.users import UsersRepository


@dataclass(frozen=True)
class Repositories:
    """Composition root holding one instance of each repository."""

    users: UsersRepository
    categories: CategoriesRepository
    documents: DocumentsRepository
    downloads: DownloadsRepository
    admin_actions: AdminActionsRepository
    bot_settings: BotSettingsRepository


def create_repositories(db: Database) -> Repositories:
    return Repositories(
        users=UsersRepository(db),
        categories=CategoriesRepository(db),
        documents=DocumentsRepository(db),
        downloads=DownloadsRepository(db),
        admin_actions=AdminActionsRepository(db),
        bot_settings=BotSettingsRepository(db),
    )


__all__ = [
    "AdminActionsRepository",
    "BotSettingsRepository",
    "CategoriesRepository",
    "Database",
    "DocumentsRepository",
    "DownloadsRepository",
    "Repositories",
    "UsersRepository",
    "create_repositories",
]
