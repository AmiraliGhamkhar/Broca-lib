"""Handler registration and service composition.

``register_handlers`` builds the membership + onboarding + library + admin
services (unless injected for tests) and wires every handler module. The admin
panel and file-management handlers are registered without the onboarding gate so
configured administrators always keep access, even before completing ordinary
user onboarding.
"""

from __future__ import annotations

from telethon import TelegramClient

from broca_bot.config import Settings
from broca_bot.repositories import Repositories, create_repositories
from broca_bot.repositories.database import Database
from broca_bot.services.admin_documents import AdminDocumentService
from broca_bot.services.admin_upload import AdminUploadService
from broca_bot.services.file_validation import UploadPolicy
from broca_bot.services.library import LibraryService
from broca_bot.services.membership import MembershipService
from broca_bot.services.onboarding import OnboardingService
from broca_bot.services.storage import DocumentStorage


def register_handlers(
    client: TelegramClient,
    settings: Settings,
    repos: Repositories | None = None,
    *,
    onboarding_service: OnboardingService | None = None,
) -> None:
    from broca_bot.handlers import admin, admin_files, library, membership, onboarding, start

    if repos is None:
        database = Database(settings.database_path)
        database.initialize()
        repos = create_repositories(database)
    if onboarding_service is None:
        membership_service = MembershipService(client, settings.channel_username)
        onboarding_service = OnboardingService(repos.users, membership_service)

    storage = DocumentStorage(settings.documents_dir, settings.temporary_dir)
    policy = UploadPolicy(max_size_bytes=settings.max_upload_size_bytes)
    library_service = LibraryService(repos, onboarding_service)
    upload_service = AdminUploadService(repos, storage, policy)
    document_service = AdminDocumentService(repos, storage)

    start.register(client, settings, onboarding_service)
    onboarding.register(client, settings, onboarding_service)
    membership.register(client, settings, onboarding_service)
    library.register(client, settings, library_service, storage)
    admin.register(client, settings, upload_service, document_service)
    admin_files.register(client, settings, upload_service, document_service, storage)
