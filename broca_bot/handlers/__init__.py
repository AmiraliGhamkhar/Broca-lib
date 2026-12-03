"""Handler registration and service composition.

``register_handlers`` builds the membership + onboarding + library services and
the admin-panel services (unless injected for tests) and wires every handler
module. Admin handlers are registered without the onboarding gate so configured
administrators always keep access, even before completing ordinary onboarding;
each admin action re-checks ``ADMIN_IDS`` server-side.
"""

from __future__ import annotations

from telethon import TelegramClient

from broca_bot import __version__
from broca_bot.config import Settings
from broca_bot.repositories import Repositories, create_repositories
from broca_bot.repositories.database import Database
from broca_bot.services.admin_audit import AdminAuditService
from broca_bot.services.admin_categories import AdminCategoryService
from broca_bot.services.admin_documents import AdminDocumentService
from broca_bot.services.admin_stats import AdminStatsService
from broca_bot.services.admin_upload import AdminUploadService
from broca_bot.services.admin_users import AdminUserService
from broca_bot.services.file_validation import UploadPolicy
from broca_bot.services.library import LibraryService
from broca_bot.services.membership import MembershipService
from broca_bot.services.moderation import ModerationService
from broca_bot.services.onboarding import OnboardingService
from broca_bot.services.storage import DocumentStorage


def register_handlers(
    client: TelegramClient,
    settings: Settings,
    repos: Repositories | None = None,
    *,
    onboarding_service: OnboardingService | None = None,
) -> None:
    from broca_bot.handlers import (
        admin,
        admin_categories,
        admin_core,
        admin_files,
        admin_stats,
        admin_users,
        library,
        membership,
        onboarding,
        start,
    )

    if repos is None:
        database = Database(settings.database_path)
        database.initialize()
        repos = create_repositories(database)
    if onboarding_service is None:
        membership_service = MembershipService(client, settings.channel_username)
        onboarding_service = OnboardingService(repos.users, membership_service, settings)

    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    policy = UploadPolicy(max_size_bytes=settings.max_upload_size_bytes)
    library_service = LibraryService(repos, onboarding_service)
    moderation_service = ModerationService(repos.users)
    upload_service = AdminUploadService(repos, storage, policy).bind_settings(settings)
    document_service = AdminDocumentService(repos, storage).bind_settings(settings)

    admin_services = admin_core.AdminServices(
        version=__version__,
        categories=AdminCategoryService(repos, settings),
        documents=document_service,
        users=AdminUserService(repos, settings),
        stats=AdminStatsService(repos, settings, storage),
        audit=AdminAuditService(repos, settings),
        upload=upload_service,
        storage=storage,
    )

    start.register(client, settings, onboarding_service, moderation_service)
    onboarding.register(client, settings, onboarding_service, moderation_service)
    membership.register(client, settings, onboarding_service, moderation_service)
    library.register(client, settings, library_service, storage, moderation_service)

    # The admin panel: core routes first (panel, menus, callback/message
    # listeners), then feature routers, all sharing one presenter/prompt manager.
    presenter = admin.register(client, settings, admin_services)
    admin_categories.register(presenter)
    admin_files.register(presenter)
    admin_users.register(presenter)
    admin_stats.register(presenter)
