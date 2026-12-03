"""Admin document management: listing, editing, (de)activation, and deletion.

Deletion is **soft by default** (deactivate). Permanent deletion happens only on
an explicit confirmed request and removes both the database row and the stored
file. Title/description edits use a short text-input session; category, material
type, and access level are applied directly from validated callback selections.
Every mutation is recorded in the admin audit log.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from enum import Enum

from broca_bot.repositories import Repositories
from broca_bot.repositories.documents import ACCESS_LEVELS, MATERIAL_TYPES
from broca_bot.repositories.models import Document
from broca_bot.services.category_tree import category_paths
from broca_bot.services.storage import DocumentStorage, StorageError

logger = logging.getLogger(__name__)

DOCUMENT_PAGE_SIZE = 8


class EditStep(Enum):
    AWAIT_TITLE = "await_title"
    AWAIT_DESCRIPTION = "await_description"


class DocumentError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class EditSession:
    admin_id: int
    document_id: int
    step: EditStep


@dataclass(frozen=True)
class DocumentPage:
    documents: list[Document]
    page: int
    total_pages: int
    total: int


class AdminDocumentService:
    def __init__(self, repos: Repositories, storage: DocumentStorage) -> None:
        self._repos = repos
        self._storage = storage
        self._edits: dict[int, EditSession] = {}

    # --- listing / detail ---------------------------------------------------

    async def list_documents(
        self, page: int = 0, page_size: int = DOCUMENT_PAGE_SIZE
    ) -> DocumentPage:
        documents = await asyncio.to_thread(self._repos.documents.list_all, active_only=False)
        total = len(documents)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(0, min(page, total_pages - 1))
        start = page * page_size
        return DocumentPage(documents[start : start + page_size], page, total_pages, total)

    async def get(self, document_id: int) -> Document | None:
        return await asyncio.to_thread(self._repos.documents.get_by_id, document_id)

    async def category_label(self, category_id: int) -> str:
        categories = await asyncio.to_thread(self._repos.categories.list_all, active_only=False)
        return category_paths(categories).get(category_id, "—")

    # --- text-input edit sessions ------------------------------------------

    def get_edit(self, admin_id: int) -> EditSession | None:
        return self._edits.get(admin_id)

    def cancel_edit(self, admin_id: int) -> None:
        self._edits.pop(admin_id, None)

    async def start_edit_title(self, admin_id: int, document_id: int) -> EditSession:
        await self._require_document(document_id)
        self._edits[admin_id] = EditSession(admin_id, document_id, EditStep.AWAIT_TITLE)
        return self._edits[admin_id]

    async def start_edit_description(self, admin_id: int, document_id: int) -> EditSession:
        await self._require_document(document_id)
        self._edits[admin_id] = EditSession(admin_id, document_id, EditStep.AWAIT_DESCRIPTION)
        return self._edits[admin_id]

    async def submit_edit_text(self, admin_id: int, text: str) -> Document:
        session = self._edits.get(admin_id)
        if session is None:
            raise DocumentError("no_edit_session")
        if session.step is EditStep.AWAIT_TITLE:
            cleaned = text.strip()
            if not cleaned:
                raise DocumentError("invalid_title")
            document = await self._apply(
                admin_id, session.document_id, "document_edit_title", title=cleaned[:200]
            )
        else:
            document = await self._apply(
                admin_id,
                session.document_id,
                "document_edit_description",
                description=text.strip(),
            )
        self._edits.pop(admin_id, None)
        return document

    # --- direct mutations ---------------------------------------------------

    async def change_category(self, admin_id: int, document_id: int, category_id: int) -> Document:
        category = await asyncio.to_thread(self._repos.categories.get_by_id, category_id)
        if category is None or not category.is_active:
            raise DocumentError("invalid_category")
        return await self._apply(
            admin_id, document_id, "document_change_category", category_id=category_id
        )

    async def change_material_type(
        self, admin_id: int, document_id: int, material_type: str
    ) -> Document:
        if material_type not in MATERIAL_TYPES:
            raise DocumentError("invalid_material_type")
        return await self._apply(
            admin_id, document_id, "document_change_type", material_type=material_type
        )

    async def change_access_level(
        self, admin_id: int, document_id: int, access_level: str
    ) -> Document:
        if access_level not in ACCESS_LEVELS:
            raise DocumentError("invalid_access_level")
        return await self._apply(
            admin_id, document_id, "document_change_access", access_level=access_level
        )

    async def toggle_active(self, admin_id: int, document_id: int) -> Document:
        document = await self._require_document(document_id)
        new_state = not document.is_active
        await asyncio.to_thread(self._repos.documents.set_active, document_id, new_state)
        await self._audit(
            admin_id,
            "document_activate" if new_state else "document_deactivate",
            document_id,
        )
        return await self._require_document(document_id)

    async def delete_permanently(self, admin_id: int, document_id: int) -> bool:
        document = await self._require_document(document_id)
        # Remove the database row first (cascades download logs), then the file.
        await asyncio.to_thread(self._repos.documents.delete, document_id)
        try:
            await asyncio.to_thread(self._storage.delete, document.stored_file_path)
        except StorageError as exc:
            logger.warning(
                "document id=%s row deleted but file cleanup failed: %s", document_id, exc.code
            )
        await self._audit(admin_id, "document_delete", document_id, details=document.title)
        self.cancel_edit(admin_id)
        return True

    # --- helpers ------------------------------------------------------------

    async def _require_document(self, document_id: int) -> Document:
        document = await self.get(document_id)
        if document is None:
            raise DocumentError("not_found")
        return document

    async def _apply(self, admin_id: int, document_id: int, action: str, **fields) -> Document:
        await self._require_document(document_id)
        if "access_level" in fields:
            await asyncio.to_thread(
                self._repos.documents.set_access_level, document_id, fields.pop("access_level")
            )
        if fields:
            await asyncio.to_thread(self._repos.documents.update, document_id, **fields)
        await self._audit(admin_id, action, document_id)
        return await self._require_document(document_id)

    async def _audit(
        self, admin_id: int, action: str, document_id: int, details: str | None = None
    ) -> None:
        await asyncio.to_thread(
            self._repos.admin_actions.record,
            admin_id,
            action,
            target_id=document_id,
            details=details,
        )
