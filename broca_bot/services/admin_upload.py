"""Admin upload workflow: a per-admin session state machine.

Flow: select category → send file → title → optional description → material type
→ access level → confirm → persist. The Telegram download itself happens in the
handler (it owns the client); this service validates the staged bytes, generates
storage metadata, and on confirmation atomically commits the file and writes the
database row. Sessions are in memory (an interrupted upload is simply restarted);
no temporary file is ever treated as permanent storage.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TypedDict

from broca_bot.config import Settings
from broca_bot.repositories import Repositories
from broca_bot.repositories.documents import ACCESS_LEVELS, MATERIAL_TYPES
from broca_bot.repositories.errors import CategoryValidationError, DuplicateDocumentError
from broca_bot.repositories.models import Document
from broca_bot.services.admin_common import AdminService
from broca_bot.services.category_tree import category_paths
from broca_bot.services.file_validation import (
    DESCRIPTION_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    UploadPolicy,
    safe_display_name,
    sha256_file,
    validate_content,
    validate_metadata,
)
from broca_bot.services.storage import DocumentStorage, StorageError

logger = logging.getLogger(__name__)
CATEGORY_PAGE_SIZE = 8


class ProcessedUpload(TypedDict):
    file_name: str
    extension: str
    size: int
    hash: str


class UploadStep(Enum):
    SELECT_CATEGORY = "select_category"
    AWAIT_FILE = "await_file"
    SET_TITLE = "set_title"
    SET_DESCRIPTION = "set_description"
    SELECT_MATERIAL_TYPE = "select_material_type"
    SELECT_ACCESS_LEVEL = "select_access_level"
    CONFIRM = "confirm"


class UploadError(Exception):
    """A workflow/state problem (distinct from file-content validation)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class UploadSession:
    admin_id: int
    step: UploadStep = UploadStep.SELECT_CATEGORY
    category_id: int | None = None
    staging_path: Path | None = None
    file_name: str | None = None
    file_extension: str | None = None
    mime_type: str | None = None
    file_size: int = 0
    content_hash: str | None = None
    title: str | None = None
    description: str | None = None
    material_type: str | None = None
    access_level: str | None = None
    extra: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class CategoryOption:
    id: int
    label: str  # full path, e.g. "علوم پایه / ترم اول / آناتومی"


class AdminUploadService(AdminService):
    def __init__(
        self,
        repos: Repositories,
        storage: DocumentStorage,
        policy: UploadPolicy,
        settings: Settings | None = None,
    ) -> None:
        super().__init__(repos, settings)
        self._storage = storage
        self._policy = policy
        self._sessions: dict[int, UploadSession] = {}

    def bind_settings(self, settings: Settings) -> AdminUploadService:
        """Attach validated settings so every step can re-check authorization."""
        self._settings = settings
        return self

    # --- session lifecycle --------------------------------------------------

    def get(self, admin_id: int) -> UploadSession | None:
        self._authorize(admin_id)
        return self._sessions.get(admin_id)

    def precheck(
        self, file_name: str | None, mime_type: str | None, declared_size: int | None
    ) -> str:
        """Validate name/extension/MIME/declared size before downloading."""
        return validate_metadata(file_name, mime_type, declared_size, self._policy)

    async def start(self, admin_id: int) -> UploadSession:
        self._authorize(admin_id)
        await self.cancel(admin_id)
        session = UploadSession(admin_id=admin_id)
        self._sessions[admin_id] = session
        return session

    async def cancel(self, admin_id: int) -> None:
        self._authorize(admin_id)
        session = self._sessions.pop(admin_id, None)
        if session is not None:
            await asyncio.to_thread(self._storage.cleanup_staging, session.staging_path)

    # --- category selection -------------------------------------------------

    async def category_options(
        self, page: int = 0, page_size: int = CATEGORY_PAGE_SIZE, admin_id: int | None = None
    ) -> tuple[list[CategoryOption], int, int]:
        self._authorize(admin_id)
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=True)
        labels = category_paths(categories)
        options = [CategoryOption(c.id, labels[c.id]) for c in categories]
        total_pages = max(1, (len(options) + page_size - 1) // page_size)
        page = max(0, min(page, total_pages - 1))
        start = page * page_size
        return options[start : start + page_size], page, total_pages

    async def select_category(self, admin_id: int, category_id: int) -> UploadSession:
        self._authorize(admin_id)
        session = self._require(admin_id, UploadStep.SELECT_CATEGORY)
        category = await asyncio.to_thread(self._repos.categories.get_by_id, category_id)
        if category is None or not category.is_active:
            raise UploadError("invalid_category")
        session.category_id = category_id
        session.step = UploadStep.AWAIT_FILE
        return session

    # --- file receipt -------------------------------------------------------

    async def attach_file(
        self,
        admin_id: int,
        staging_path: Path,
        file_name: str | None,
        mime_type: str | None,
    ) -> UploadSession:
        self._authorize(admin_id)
        try:
            session = self._require(admin_id, UploadStep.AWAIT_FILE)
            meta = await asyncio.to_thread(self._process_file, staging_path, file_name, mime_type)
            # Cancellation, a new session, or another file can arrive while the
            # worker is hashing. Never attach bytes to a superseded session.
            if self._sessions.get(admin_id) is not session:
                raise UploadError("no_session")
            if session.step is not UploadStep.AWAIT_FILE:
                raise UploadError("wrong_step")
            session.staging_path = staging_path
            session.file_name = meta["file_name"]
            session.file_extension = meta["extension"]
            session.mime_type = mime_type
            session.file_size = meta["size"]
            session.content_hash = meta["hash"]
            session.step = UploadStep.SET_TITLE
            return session
        except BaseException:
            # Includes task cancellation and a session cancelled during download.
            self._storage.cleanup_staging(staging_path)
            raise

    def _process_file(
        self, staging_path: Path, file_name: str | None, mime_type: str | None
    ) -> ProcessedUpload:
        extension = validate_metadata(file_name, mime_type, None, self._policy)
        validate_content(staging_path, extension, self._policy)
        content_hash = sha256_file(staging_path)
        if self._repos.documents.get_by_hash(content_hash) is not None:
            raise UploadError("duplicate")
        return {
            "file_name": safe_display_name(file_name),
            "extension": extension,
            "size": staging_path.stat().st_size,
            "hash": content_hash,
        }

    # --- metadata steps -----------------------------------------------------

    async def set_title(self, admin_id: int, title: str) -> UploadSession:
        self._authorize(admin_id)
        session = self._require(admin_id, UploadStep.SET_TITLE)
        cleaned = title.strip()
        if not cleaned:
            raise UploadError("invalid_title")
        if len(cleaned) > TITLE_MAX_LENGTH:
            raise UploadError("title_too_long")
        session.title = cleaned
        session.step = UploadStep.SET_DESCRIPTION
        return session

    async def set_description(self, admin_id: int, description: str | None) -> UploadSession:
        self._authorize(admin_id)
        session = self._require(admin_id, UploadStep.SET_DESCRIPTION)
        clean = description.strip() if description else None
        if clean and len(clean) > DESCRIPTION_MAX_LENGTH:
            raise UploadError("description_too_long")
        session.description = clean
        session.step = UploadStep.SELECT_MATERIAL_TYPE
        return session

    async def select_material_type(self, admin_id: int, material_type: str) -> UploadSession:
        self._authorize(admin_id)
        session = self._require(admin_id, UploadStep.SELECT_MATERIAL_TYPE)
        if material_type not in MATERIAL_TYPES:
            raise UploadError("invalid_material_type")
        session.material_type = material_type
        session.step = UploadStep.SELECT_ACCESS_LEVEL
        return session

    async def select_access_level(self, admin_id: int, access_level: str) -> UploadSession:
        self._authorize(admin_id)
        session = self._require(admin_id, UploadStep.SELECT_ACCESS_LEVEL)
        if access_level not in ACCESS_LEVELS:
            raise UploadError("invalid_access_level")
        session.access_level = access_level
        session.step = UploadStep.CONFIRM
        return session

    # --- confirmation / persistence ----------------------------------------

    async def confirm(self, admin_id: int) -> Document:
        self._authorize(admin_id)
        session = self._require(admin_id, UploadStep.CONFIRM)
        if (
            session.category_id is None
            or session.staging_path is None
            or not session.title
            or not session.file_name
            or not session.file_extension
            or not session.content_hash
            or not session.material_type
            or not session.access_level
        ):
            raise UploadError("not_ready")
        # Give a useful recoverable error before moving the staged file. The
        # repository repeats these checks under the same write lock as INSERT,
        # so concurrent confirmations cannot both publish the same hash.
        visible = await asyncio.to_thread(self._repos.categories.is_visible, session.category_id)
        self._require_current(admin_id, session)
        if not visible:
            raise UploadError("invalid_category")
        duplicate = await asyncio.to_thread(self._repos.documents.get_by_hash, session.content_hash)
        self._require_current(admin_id, session)
        if duplicate:
            raise UploadError("duplicate")
        relative_path = await asyncio.to_thread(
            self._storage.commit, session.staging_path, session.file_extension
        )
        # Navigation or a new upload may have superseded this session while the
        # file was moving. Do not publish it to the database in that case.
        if self._sessions.get(admin_id) is not session:
            try:
                await asyncio.to_thread(self._storage.delete, relative_path)
            except StorageError:
                logger.warning("could not remove cancelled upload", exc_info=True)
            raise UploadError("no_session")
        try:
            document = await asyncio.to_thread(
                self._repos.documents.create,
                title=session.title,
                description=session.description,
                file_name=session.file_name,
                stored_file_path=relative_path,
                file_extension=session.file_extension,
                mime_type=session.mime_type,
                file_size=session.file_size,
                content_hash=session.content_hash,
                category_id=session.category_id,
                material_type=session.material_type,
                access_level=session.access_level,
                uploader_admin_id=admin_id,
                validate_upload=True,
            )
        except Exception as exc:
            try:
                await asyncio.to_thread(self._storage.delete, relative_path)
            finally:
                self._discard_if_current(admin_id, session)
            if isinstance(exc, CategoryValidationError):
                raise UploadError("invalid_category") from exc
            if isinstance(exc, DuplicateDocumentError):
                raise UploadError("duplicate") from exc
            raise
        await self._audit(admin_id, "document_upload", target_id=document.id, details=session.title)
        self._discard_if_current(admin_id, session)
        return document

    # --- helpers ------------------------------------------------------------

    def _require_current(self, admin_id: int, session: UploadSession) -> None:
        if self._sessions.get(admin_id) is not session:
            raise UploadError("no_session")

    def _discard_if_current(self, admin_id: int, session: UploadSession) -> None:
        if self._sessions.get(admin_id) is session:
            self._sessions.pop(admin_id, None)

    def _require(self, admin_id: int, step: UploadStep) -> UploadSession:
        session = self._sessions.get(admin_id)
        if session is None:
            raise UploadError("no_session")
        if session.step is not step:
            raise UploadError("wrong_step")
        return session
