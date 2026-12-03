"""Admin document management beyond upload: browse, search, review, edit, access.

Phase 5 introduced upload + basic edits. Phase 6 generalizes the panel: a
filterable, paginated document browser (all / active / inactive / no-file),
title search, a **deactivation review queue**, safe (de)activation, permanent
deletion behind explicit confirmation, and full metadata editing with category,
material type, and access-level changes.

All mutations are audited. Access levels and material types are validated
against the canonical tuples in ``repositories.documents`` — the same values the
library enforces — never against strings invented in a handler.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from enum import Enum

from broca_bot.repositories import Repositories
from broca_bot.repositories.documents import ACCESS_LEVELS, MATERIAL_TYPES
from broca_bot.repositories.models import Document
from broca_bot.services.admin_common import AdminError, AdminService, human_size
from broca_bot.services.category_tree import category_paths
from broca_bot.services.storage import DocumentStorage, StorageError

logger = logging.getLogger(__name__)

DOCUMENT_PAGE_SIZE = 8
TITLE_MAX_LENGTH = 200
DESCRIPTION_MAX_LENGTH = 1000


class DocumentFilter(Enum):
    ALL = "all"
    ACTIVE = "active"
    INACTIVE = "inactive"
    MISSING_FILE = "missing"


class EditField(Enum):
    TITLE = "title"
    DESCRIPTION = "description"


@dataclass(frozen=True)
class DocumentPage:
    documents: list[Document]
    page: int
    total_pages: int
    total: int
    filter: DocumentFilter
    query: str | None = None


@dataclass(frozen=True)
class DocumentDetail:
    document: Document
    category_label: str
    has_file: bool
    file_size_label: str


@dataclass(frozen=True)
class EditSession:
    admin_id: int
    document_id: int
    field: EditField


class DocumentError(AdminError):
    """Kept as an alias for the Phase 5 exception name (import compatibility)."""


class AdminDocumentService(AdminService):
    def __init__(self, repos: Repositories, storage: DocumentStorage, settings=None) -> None:
        super().__init__(repos, settings)  # type: ignore[arg-type]
        self._storage = storage
        self._edits: dict[int, EditSession] = {}
        # Settings may be injected later via ``bind_settings`` (registration).

    # --- wiring -------------------------------------------------------------

    def bind_settings(self, settings) -> AdminDocumentService:
        """Attach the validated ``Settings`` (needed for the admin check)."""
        self._settings = settings
        return self

    def _authorize(self, admin_id: int | None) -> int:
        if self._settings is None:  # defensive: never run unauthenticated
            raise AdminError("not_authorized")
        return super()._authorize(admin_id)

    # --- browsing / search --------------------------------------------------

    async def list_documents(
        self,
        admin_id: int | None = None,
        page: int = 0,
        page_size: int = DOCUMENT_PAGE_SIZE,
        *,
        filter: DocumentFilter = DocumentFilter.ALL,
        query: str | None = None,
    ) -> DocumentPage:
        # ``admin_id`` defaults to 0 only so old Phase 5 call sites fail closed.
        self._authorize(admin_id)
        documents = await asyncio.to_thread(self._repos.documents.list_all, active_only=False)
        if filter is DocumentFilter.ACTIVE:
            documents = [d for d in documents if d.is_active]
        elif filter is DocumentFilter.INACTIVE:
            documents = [d for d in documents if not d.is_active]
        elif filter is DocumentFilter.MISSING_FILE:
            documents = [d for d in documents if not self._file_exists(d)]
        if query:
            needle = query.strip().casefold()
            documents = [
                d
                for d in documents
                if needle in d.title.casefold()
                or (d.description is not None and needle in d.description.casefold())
            ]
        total = len(documents)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(0, min(page, total_pages - 1))
        start = page * page_size
        return DocumentPage(
            documents=documents[start : start + page_size],
            page=page,
            total_pages=total_pages,
            total=total,
            filter=filter,
            query=query,
        )

    async def review_queue(
        self, admin_id: int, page: int = 0, page_size: int = DOCUMENT_PAGE_SIZE
    ) -> DocumentPage:
        """Deactivated documents awaiting restore — newest first."""
        self._authorize(admin_id)
        return await self.list_documents(
            admin_id, page, page_size, filter=DocumentFilter.INACTIVE
        )

    async def get(self, admin_id: int | None, document_id: int) -> Document | None:
        self._authorize(admin_id)
        return await asyncio.to_thread(self._repos.documents.get_by_id, document_id)

    async def detail(self, admin_id: int | None, document_id: int) -> DocumentDetail:
        self._authorize(admin_id)
        document = await self._require_document(admin_id, document_id)
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=False)
        label = category_paths(categories).get(document.category_id, "—")
        has_file = self._file_exists(document)
        return DocumentDetail(
            document=document,
            category_label=label,
            has_file=has_file,
            file_size_label=human_size(document.file_size),
        )

    async def category_label(self, admin_id: int | None, category_id: int) -> str:
        self._authorize(admin_id)
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=False)
        return category_paths(categories).get(category_id, "—")

    # --- lifecycle ----------------------------------------------------------

    async def toggle_active(self, admin_id: int, document_id: int) -> Document:
        admin = self._authorize(admin_id)
        document = await self._require_document(admin, document_id)
        new_state = not document.is_active
        await asyncio.to_thread(self._repos.documents.set_active, document_id, new_state)
        await self._audit(
            admin,
            "document_activate" if new_state else "document_deactivate",
            target_id=document_id,
            details=document.title,
        )
        self.cancel_edit(admin_id)
        return await self._require_document(admin, document_id)

    async def deactivate(self, admin_id: int, document_id: int) -> Document:
        document = await self._require_document(self._authorize(admin_id), document_id)
        if not document.is_active:
            return document
        return await self.toggle_active(admin_id, document_id)

    async def restore(self, admin_id: int, document_id: int) -> Document:
        """Restore a deactivated document (alias kept explicit for the panel)."""
        document = await self._require_document(self._authorize(admin_id), document_id)
        if document.is_active:
            return document
        return await self.toggle_active(admin_id, document_id)

    async def delete_permanently(self, admin_id: int, document_id: int) -> bool:
        admin = self._authorize(admin_id)
        document = await self._require_document(admin, document_id)
        # Remove the database row first (cascades download logs), then the file.
        await asyncio.to_thread(self._repos.documents.delete, document_id)
        try:
            await asyncio.to_thread(self._storage.delete, document.stored_file_path)
        except StorageError as exc:
            logger.warning(
                "document id=%s row deleted but file cleanup failed: %s", document_id, exc.code
            )
        await self._audit(
            admin, "document_delete", target_id=document_id, details=document.title
        )
        self.cancel_edit(admin_id)
        return True

    # --- metadata edits -----------------------------------------------------

    async def change_category(self, admin_id: int, document_id: int, category_id: int) -> Document:
        admin = self._authorize(admin_id)
        await self._require_document(admin, document_id)
        category = await asyncio.to_thread(self._repos.categories.get_by_id, category_id)
        if category is None or not category.is_active:
            raise AdminError("invalid_category")
        return await self._apply(
            admin, document_id, "document_change_category", category_id=category_id
        )

    async def change_material_type(
        self, admin_id: int, document_id: int, material_type: str
    ) -> Document:
        if material_type not in MATERIAL_TYPES:
            raise AdminError("invalid_material_type")
        return await self._apply(
            self._authorize(admin_id),
            document_id,
            "document_change_type",
            material_type=material_type,
        )

    async def change_access_level(
        self, admin_id: int, document_id: int, access_level: str
    ) -> Document:
        if access_level not in ACCESS_LEVELS:
            raise AdminError("invalid_access_level")
        return await self._apply(
            self._authorize(admin_id),
            document_id,
            "document_change_access",
            access_level=access_level,
        )

    # --- text-input sessions (title / description) -------------------------

    def get_edit(self, admin_id: int) -> EditSession | None:
        return self._edits.get(admin_id)

    def cancel_edit(self, admin_id: int) -> None:
        self._edits.pop(admin_id, None)

    async def start_edit(self, admin_id: int, document_id: int, field: EditField) -> EditSession:
        await self._require_document(self._authorize(admin_id), document_id)
        session = EditSession(admin_id=admin_id, document_id=document_id, field=field)
        self._edits[admin_id] = session
        return session

    async def start_edit_title(self, admin_id: int, document_id: int) -> EditSession:
        return await self.start_edit(admin_id, document_id, EditField.TITLE)

    async def start_edit_description(self, admin_id: int, document_id: int) -> EditSession:
        return await self.start_edit(admin_id, document_id, EditField.DESCRIPTION)

    async def submit_edit_text(self, admin_id: int, text: str) -> Document:
        admin = self._authorize(admin_id)
        session = self._edits.get(admin_id)
        if session is None:
            raise AdminError("no_edit_session")
        if session.field is EditField.TITLE:
            clean = " ".join(text.split())
            if not clean:
                raise AdminError("invalid_title")
            if len(clean) > TITLE_MAX_LENGTH:
                raise AdminError("title_too_long")
            document = await self._apply(
                admin, session.document_id, "document_edit_title", title=clean
            )
        else:
            clean = text.strip()
            if len(clean) > DESCRIPTION_MAX_LENGTH:
                raise AdminError("description_too_long")
            document = await self._apply(
                admin,
                session.document_id,
                "document_edit_description",
                description=clean,
            )
        self._edits.pop(admin_id, None)
        return document

    # --- helpers ------------------------------------------------------------

    def _file_exists(self, document: Document) -> bool:
        path = self._storage.resolve(document.stored_file_path)
        return path is not None and path.stat().st_size > 0

    async def _require_document(self, admin_id: int, document_id: int) -> Document:
        self._authorize(admin_id)
        document = await asyncio.to_thread(self._repos.documents.get_by_id, document_id)
        if document is None:
            raise AdminError("not_found")
        return document

    async def _apply(
        self, admin_id: int, document_id: int, action: str, **fields
    ) -> Document:
        await self._require_document(admin_id, document_id)
        if "access_level" in fields:
            await asyncio.to_thread(
                self._repos.documents.set_access_level,
                document_id,
                fields.pop("access_level"),
            )
        description = fields.get("description")
        if description is not None and not description.strip():
            # An empty description clears the column; ``update`` skips None.
            await asyncio.to_thread(
                self._repos.documents.update, document_id, description=""
            )
            fields.pop("description")
        if fields:
            await asyncio.to_thread(self._repos.documents.update, document_id, **fields)
        await self._audit(admin_id, action, target_id=document_id)
        return await self._require_document(admin_id, document_id)
